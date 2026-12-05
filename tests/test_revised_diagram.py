import json
import pathlib
import sys
import types
import unittest
from unittest.mock import patch

from hardware_fakes import config, FakeMachine, Clock
from firmware.shared.actuators import MotorBank
from firmware.shared.hardware import validate_config, Hardware
from firmware.shared.sensors import SensorReader
from firmware.shared.control import Hazard
from firmware.bringup.motor_test import MotorTest
from firmware.hazard.gateway import Gateway
from firmware.shared.diagnostics import HazardSensors


def crc8(data):
    crc = 0
    for byte in data:
        for bit in range(8):
            mix = (crc ^ byte) & 1; crc >>= 1
            if mix: crc ^= 0x8c
            byte >>= 1
    return crc


def rom(family=0x28):
    data = bytes([family]) + bytes(6)
    return data + bytes([crc8(data)])


def tb_config():
    c = config(); c['motor_driver'] = 'TB6612FNG'; c['pins']['motor_standby'] = 14
    return c


def ds_config():
    c = config('hazard'); c['temperature_model'] = 'DS18B20'
    c['pins']['temp_onewire'] = c['pins'].pop('temp_adc')
    c.update(gas_warning_raw=35000, gas_danger_raw=50000)
    return c


class FakeDS:
    def __init__(self):
        self.roms = [rom()]; self.conversions = 0
        self.value = 24.5; self.error = None
    def scan(self): return [value for value in self.roms if value[0] in (0x10, 0x22, 0x28)]
    def convert_temp(self):
        if self.error: raise self.error
        self.conversions += 1
    def read_temp(self, rom):
        if self.error: raise self.error
        return self.value


class HeldLowPin:
    def __init__(self): self.stuck = True; self.level = 0
    def value(self, value=None):
        if value is not None: self.level = value
        return 0 if self.stuck else self.level


class RevisedDiagramTests(unittest.TestCase):
    def ds_reader(self, now=0):
        driver = FakeDS(); clock = Clock(now); machine = FakeMachine()
        wire = types.SimpleNamespace(scan=lambda: driver.roms, crc8=crc8,
                                     pin=machine.Pin(6))
        driver.wire = wire
        modules = dict(onewire=types.SimpleNamespace(OneWire=lambda pin: wire),
                       ds18x20=types.SimpleNamespace(DS18X20=lambda wire: driver))
        context = patch.dict(sys.modules, modules); context.start(); self.addCleanup(context.stop)
        return SensorReader(ds_config(), machine, clock), driver, clock

    def test_ds_held_low_data_faults_and_recovers_without_reusing_temperature(self):
        reader, driver, clock = self.ds_reader()
        line = HeldLowPin(); driver.wire.pin = line
        with self.assertRaises(ValueError): reader.read('temperature')
        line.stuck = False
        self.assertIsNone(reader.read('temperature')['temperature_c'])
        clock.sleep_ms(750)
        self.assertEqual(reader.read('temperature')['temperature_c'], 24.5)
        line.stuck = True; clock.sleep_ms(750)
        with self.assertRaises(ValueError): reader.read('temperature')
        line.stuck = False
        self.assertIsNone(reader.read('temperature')['temperature_c'])

    def test_held_low_temperature_bus_keeps_gas_and_distance_results_available(self):
        reader, driver, clock = self.ds_reader()
        driver.wire.pin = HeldLowPin()
        c = ds_config(); c['pins'].update(trig=11, echo=12)
        c.update(ultrasonic_location='hazard', ultrasonic_model='RCWL-1601', gas_powered=True)
        sensors = HazardSensors(c, FakeMachine(), clock)
        result = sensors.read()
        self.assertEqual(result['sensor_status']['temperature']['state'], 'fault')
        self.assertIsNone(result['temperature_c'])
        self.assertEqual(result['gas_raw'], 12000)
        self.assertEqual(result['distance_cm'], 100)
        self.assertTrue(result['distance_valid'])

    def test_standby_is_low_before_pwm_and_on_stop_or_failure(self):
        machine = FakeMachine(); motors = MotorBank(tb_config(), machine)
        self.assertEqual(machine.events[0], ('pin', 14, 0))
        motors.request(.2, 0); self.assertEqual(machine.pins[14].level, 1)
        motors.stop(1); self.assertEqual(machine.pins[14].level, 0)
        motors.request(-.2, 2); self.assertEqual(machine.pins[14].level, 0)
        motors.request(-.2, 101); self.assertEqual(machine.pins[14].level, 1)
        machine.pwms[5].broken_duty = True
        with self.assertRaises(OSError): motors.request(.2, 102)
        self.assertEqual(machine.pins[14].level, 0)
        self.assertTrue(motors.faulted)

    def test_standby_setup_failure_and_config_pin_checks(self):
        machine = FakeMachine(); machine.fail_pwm_at = 2
        with self.assertRaises(OSError): MotorBank(tb_config(), machine)
        self.assertEqual(machine.pins[14].level, 0)
        for gpio in (None, 19, 25, 26, 5):
            c = tb_config(); c['pins']['motor_standby'] = gpio
            with self.subTest(gpio=gpio), self.assertRaises(ValueError): validate_config(c)
        validate_config(tb_config()); validate_config(ds_config())
        validate_config(config()); validate_config(config('hazard'))

    def test_ds_conversion_is_nonblocking_cached_and_wrap_safe(self):
        reader, driver, clock = self.ds_reader((1 << 30) - 100)
        start = clock.now
        self.assertIsNone(reader.read('temperature')['temperature_c'])
        self.assertEqual(clock.now, start); self.assertEqual(driver.conversions, 1)
        clock.sleep_ms(749); self.assertIsNone(reader.read('temperature')['temperature_c'])
        clock.sleep_ms(1); self.assertEqual(reader.read('temperature')['temperature_c'], 24.5)
        self.assertEqual(driver.conversions, 2)
        clock.sleep_ms(100); self.assertEqual(reader.read('temperature')['temperature_c'], 24.5)

    def test_ds_does_not_accept_stale_conversion_or_reuse_faulted_cache(self):
        reader, driver, clock = self.ds_reader()
        reader.read('temperature'); clock.sleep_ms(750); reader.read('temperature')
        clock.sleep_ms(2100)
        self.assertIsNone(reader.read('temperature')['temperature_c'])
        clock.sleep_ms(750); driver.error = OSError('CRC error')
        with self.assertRaises(OSError): reader.read('temperature')
        driver.error = None
        self.assertIsNone(reader.read('temperature')['temperature_c'])

    def test_ds_wait_starts_after_conversion_command_and_fault_keeps_fan_on(self):
        reader, driver, clock = self.ds_reader()
        command = driver.convert_temp
        def slow_command():
            clock.sleep_ms(30); command()
        driver.convert_temp = slow_command
        hazard = Hazard(warmup_ms=0)
        pending = reader.read('temperature')['temperature_c']
        hazard.update(clock.ticks_ms(), 12000, pending)
        self.assertEqual(hazard.level, 'fault'); self.assertTrue(hazard.fan)
        clock.sleep_ms(720)
        self.assertIsNone(reader.read('temperature')['temperature_c'])
        clock.sleep_ms(30)
        hazard.update(clock.ticks_ms(), 12000, reader.read('temperature')['temperature_c'])
        self.assertEqual(hazard.level, 'normal'); self.assertFalse(hazard.fan)

    def test_tb_standalone_bench_uses_standby_and_stops(self):
        c = tb_config(); c['pins'] = {k:v for k,v in c['pins'].items() if k.startswith('motor_')}
        machine = FakeMachine(); test = MotorTest(c, machine, Clock())
        self.assertEqual(machine.pins[14].level, 0)
        test.pulse('left', .15, 100)
        self.assertIn(('pin',14,1), machine.events)
        self.assertEqual(machine.pins[14].level, 0)

    def test_ds_missing_ambiguous_wrong_family_and_invalid_temperatures_fault(self):
        for roms in ([], [bytes([0x10])+bytes(7)], [bytes([0x28])+bytes(7)] * 2):
            reader, driver, clock = self.ds_reader(); driver.roms = roms
            with self.subTest(roms=roms), self.assertRaises(ValueError): reader.read('temperature')
        for value in (85, -127, float('nan'), 126):
            reader, driver, clock = self.ds_reader(); reader.read('temperature')
            clock.sleep_ms(750); driver.value = value
            with self.subTest(value=value), self.assertRaises(ValueError): reader.read('temperature')

    def test_raw_bus_mixed_family_and_rom_crc_fail_before_broadcast_conversion(self):
        for values in ([rom(), rom(0x01)], [rom()[:-1]+bytes([rom()[-1] ^ 1])]):
            reader, driver, clock = self.ds_reader(); driver.roms = values
            with self.subTest(values=values):
                with self.assertRaises(ValueError): reader.read('temperature')
                self.assertEqual(driver.conversions, 0)

    def test_each_missing_physical_gas_threshold_rejected_by_hardware_and_gateway(self):
        for key in ('gas_warning_raw', 'gas_danger_raw'):
            c = ds_config(); c['gas_model'] = 'MQ-2'
            c.update(gas_warning_raw=35000, gas_danger_raw=50000); del c[key]
            with self.subTest(key=key), self.assertRaises(ValueError): validate_config(c)
            with self.subTest(key=key), self.assertRaises(ValueError): Gateway(c, None, None)

    def test_physical_templates_select_correct_devices_but_require_calibration(self):
        folder = pathlib.Path(__file__).resolve().parents[1] / 'firmware/configs'
        for path in folder.glob('*.json'):
            c = json.loads(path.read_text())
            self.assertIs(c['hardware_confirmed'], False)
            if c['role'] == 'motion':
                self.assertEqual(c['motor_driver'], 'TB6612FNG')
                self.assertNotIn('motor_standby',c['pins'])
                self.assertEqual(c['motor_layout'],'single_channel_parallel')
                self.assertEqual(c['motor_standby_mode'],'hardwired_high')
                self.assertEqual(c['motion_mode'],'timed_demo')
                self.assertIs(c['timed_demo_confirmed'],False)
                c['timed_demo_confirmed']=True
                c['hardware_confirmed'] = True; validate_config(c)
            elif c['role']=='hazard':
                self.assertEqual(c['temperature_model'], 'DS18B20')
                self.assertEqual(c['gas_model'], 'MQ-2')
                self.assertEqual(c['pins']['temp_onewire'], 6)
                for key in ('gas_warning_raw','gas_danger_raw','gas_warmup_ms'):
                    self.assertIsNone(c[key])
                c['hardware_confirmed'] = True
                with self.assertRaises(ValueError): Hardware(c, FakeMachine(), Clock())
            else:
                self.assertIn(c['role'],('rover','gateway'))
                self.assertFalse(c['bench_confirmed'])
                self.assertEqual(c['radio']['auth_key'],'CHANGE-ME')
                if c['role']=='gateway':self.assertEqual(c['pins'],{})
                else:
                    self.assertEqual(c['motor_standby_mode'],'hardwired_high');self.assertNotIn('motor_standby',c['pins'])
                    self.assertEqual(c['pins']['motor_left_pwm'],16);self.assertEqual(c['pins']['motor_right_pwm'],8)
                    self.assertFalse(c['standby_hardwired_confirmed']);self.assertFalse(c['range_guard_confirmed'])


if __name__ == '__main__': unittest.main()

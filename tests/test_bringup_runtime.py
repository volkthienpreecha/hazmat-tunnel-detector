import asyncio
import importlib
import tempfile
import unittest
from unittest.mock import patch
from hardware_fakes import Clock, FakeMachine, config
from firmware.shared.control import Motion, Hazard
from firmware.shared.wifi import start_ap
from firmware.shared.sensors import SensorReader


class WLAN:
    IF_STA, IF_AP = 0, 1
    def __init__(self, kind, network): self.kind, self.network, self.enabled = kind, network, False
    def active(self, value=None):
        if value is None: return self.enabled
        if value and self.kind == self.IF_AP:
            self.network.starts += 1
            if self.network.starts <= self.network.failures: raise OSError('Wifi Internal State Error')
        self.enabled = value
    def disconnect(self):
        self.network.disconnects += 1
        if self.network.disconnect_error: raise OSError('Wi-Fi not started')
    def config(self, **kwargs):
        if self.network.require_enabled and not self.enabled: raise OSError('AP interface disabled')
        if self.network.interrupt_config: raise KeyboardInterrupt()
        self.network.settings = kwargs
    def ifconfig(self): return ('192.168.4.1', '255.255.255.0', '192.168.4.1', '')


class Network:
    def __init__(self, failures=0):
        self.failures, self.starts, self.disconnects, self.settings = failures, 0, 0, {}
        self.disconnect_error = False
        self.require_enabled = False; self.interrupt_config = False
        self.devices = {n: WLAN(n, self) for n in (0, 1)}
        self.WLAN = self.get
    def get(self, kind): return self.devices[kind]
    AP_IF, STA_IF = 1, 0


class BringupRuntimeTests(unittest.TestCase):
    def test_ap_constructor_failure_is_retried_and_old_station_is_disabled(self):
        network = Network(); original = network.WLAN; calls = []
        network.devices[0].active(True)
        def construct(kind):
            if kind == 1:
                calls.append(kind)
                if len(calls) == 1: raise OSError('Wi-Fi initialization failure')
            return original(kind)
        network.WLAN = construct
        ap = start_ap(dict(ap_ssid='Hazmat-Test', ap_password='test-password-long'), network, Clock())
        self.assertTrue(ap.active()); self.assertEqual(len(calls), 2)
        self.assertFalse(network.devices[0].active())

    def test_ap_supports_enabled_interface_requirement_and_interrupt_cleanup(self):
        c = dict(ap_ssid='Hazmat-Test', ap_password='test-password-long')
        network = Network(); network.require_enabled = True
        ap = start_ap(c, network, Clock())
        self.assertTrue(ap.active()); self.assertEqual(network.settings['security'], 3)
        network = Network(); network.require_enabled = True; network.interrupt_config = True
        with self.assertRaises(KeyboardInterrupt): start_ap(c, network, Clock())
        self.assertFalse(network.devices[1].active()); self.assertFalse(network.devices[0].active())

    def test_gas_alarm_clear_dwell_survives_saturated_or_invalid_readings(self):
        h = Hazard(warmup_ms=0)
        h.update(0, 50000, 20); self.assertEqual(h.level, 'danger')
        h.update(100, 65535, 20); self.assertEqual(h.level, 'fault')
        h.update(200, 1000, 20)
        self.assertNotEqual(h.level, 'normal'); self.assertTrue(h.fan)
        h.update(3199, 1000, 20); self.assertTrue(h.fan)
        h.update(3200, 1000, 20); self.assertEqual(h.level, 'normal')

    def test_individual_gas_temperature_and_fan_do_not_need_peer_or_imu(self):
        from firmware.bringup.sensor_test import SensorTest
        from firmware.bringup.fan_test import FanTest
        machine = FakeMachine(); machine.fail_i2c = True
        c = config('hazard'); clock = Clock()
        sensor = SensorTest(c, machine, clock)
        self.assertEqual(sensor.read('gas'), dict(gas_raw=12000, gas_uv=750000))
        self.assertEqual(sensor.read('temperature'), dict(temperature_c=25))
        c.update(fan_installed=True,fan_powered=True)
        fan = FanTest(c, machine, clock)
        fan.on(100); self.assertEqual(machine.pins[9].level, 0)
        class Interrupted(Clock):
            def sleep_ms(self, ms): raise KeyboardInterrupt()
        fan = FanTest(c, machine, Interrupted())
        with self.assertRaises(KeyboardInterrupt): fan.on(100)
        self.assertEqual(machine.pins[9].level, 0)

    def test_unconfirmed_bench_wiring_never_initializes_motor_outputs(self):
        from firmware.bringup.motor_test import MotorTest
        c = config(); c['bench_confirmed'] = False; machine = FakeMachine()
        with self.assertRaises(ValueError): MotorTest(c, machine, Clock())
        self.assertEqual(machine.events, [])

    def test_cold_ap_start_tolerates_already_disconnected_station(self):
        network = Network(); network.disconnect_error = True
        ap = start_ap(dict(ap_ssid='Hazmat-Test', ap_password='test-password-long'), network, Clock())
        self.assertTrue(ap.active())

    def test_motor_pulses_are_independent_bounded_and_stop_on_interrupt(self):
        from firmware.bringup.motor_test import MotorTest
        machine = FakeMachine(); clock = Clock()
        test = MotorTest(config(), machine, clock)
        self.assertTrue(all(pwm.duty == 0 for pwm in machine.pwms.values()))
        test.pulse('left', .15, 100)
        self.assertEqual(clock.now, 100)
        self.assertEqual(machine.pwms[5].duty, 0); self.assertEqual(machine.pwms[6].duty, 0)
        self.assertFalse(any(e[0]=='pwm' and e[1]==6 and e[2]>0 for e in machine.events))
        with self.assertRaises(ValueError): test.pulse('both', .5, 100)
        class InterruptedClock(Clock):
            def sleep_ms(self, ms): raise KeyboardInterrupt()
        test = MotorTest(config(), machine, InterruptedClock())
        with self.assertRaises(KeyboardInterrupt): test.pulse('right', -.15, 100)
        self.assertEqual(machine.pwms[5].duty, 0); self.assertEqual(machine.pwms[6].duty, 0)

    def test_servo_bench_does_not_require_fan_polarity(self):
        from firmware.bringup.servo_test import ServoTest
        c = config('hazard'); c['fan_active_high'] = None; c['pins'] = {'servo':18}
        machine = FakeMachine(); test = ServoTest(c, machine, Clock())
        self.assertEqual(machine.pwms[18].duty, 0)
        self.assertEqual(test.center(), 1500)
        self.assertEqual(test.adjust(5), 1505)
        test.stop(); self.assertEqual(machine.pwms[18].duty, 0)

    def test_custom_safety_limits_are_enforced_without_changing_manual_cap(self):
        m = Motion(safety=dict(min_voltage=7, max_current_a=1, obstacle_cm=40, max_tilt_deg=20))
        m.heartbeat(0)
        m.update(0, dict(distance_cm=50, tilt_deg=0, voltage=6.9, current_a=.2, ready=True, hazard='normal'))
        self.assertFalse(m.command(0, 'arm', {}))
        for change in (dict(min_voltage=True), dict(max_current_a=0), dict(obstacle_cm=0), dict(max_tilt_deg=181)):
            with self.assertRaises(ValueError): Motion(safety=change)

    def test_configured_gas_thresholds_and_rail_faults(self):
        h = Hazard(warmup_ms=0, gas_warning=2000, gas_danger=4000)
        h.update(0, 1000, 20); self.assertEqual(h.level, 'normal')
        h.update(1, 4500, 20); self.assertEqual(h.level, 'danger')
        for raw in (0, 65535):
            h.update(2, raw, 20); self.assertEqual(h.level, 'fault'); self.assertTrue(h.fan)
        with self.assertRaises(ValueError): Hazard(gas_warning=5000, gas_danger=2000)

    def test_ap_recovers_once_and_uses_protected_offline_network(self):
        network = Network(failures=1)
        c = dict(ap_ssid='Hazmat-Test', ap_password='test-password-long')
        ap = start_ap(c, network, Clock())
        self.assertTrue(ap.active()); self.assertEqual(network.starts, 2)
        self.assertEqual(network.settings['security'], 3)
        self.assertEqual(network.settings['key'], 'test-password-long')
        self.assertFalse(network.devices[0].active())

    def test_ap_failure_is_bounded_and_cleans_up(self):
        network = Network(failures=100)
        with self.assertRaises(OSError):
            start_ap(dict(ap_ssid='Hazmat-Test', ap_password='test-password-long'), network, Clock())
        self.assertEqual(network.starts, 2)
        self.assertFalse(network.devices[0].active()); self.assertFalse(network.devices[1].active())
        with self.assertRaises(ValueError): start_ap({'ap_password':'CHANGE-ME'}, network, Clock())

    def test_individual_ultrasonic_does_not_require_i2c_or_gas(self):
        c = config(); c['pins'] = dict(trig=17, echo=16)
        machine = FakeMachine(); machine.fail_i2c = True
        self.assertEqual(SensorReader(c, machine, Clock()).read('ultrasonic'), {'distance_cm':100})

    def test_bringup_imports_do_not_import_machine_or_activate_outputs(self):
        # These scripts may import shared adapters, but machine is only needed
        # once the operator explicitly instantiates a test or invokes a command.
        for name in ('blink','motor_test','servo_test','fan_test','sensor_test','uart_test','wifi_test'):
            with self.subTest(name=name), patch.dict('sys.modules', {'machine':None}):
                importlib.import_module('firmware.bringup.' + name)

    def test_motion_startup_uart_failure_cleans_up_hardware(self):
        from firmware.shared import apps
        class BrokenMachine:
            def UART(self, *args, **kwargs): raise OSError('UART failed')
        class FakeHardware:
            stopped = False
            def __init__(self, c): pass
            def safe(self): self.stopped = True
        hardware = FakeHardware({})
        with patch.object(apps, 'Hardware', return_value=hardware), patch.dict('sys.modules', {'machine':BrokenMachine()}):
            with self.assertRaises(OSError): asyncio.run(apps.motion_main(config()))
        self.assertTrue(hardware.stopped)

    def test_hazard_ap_and_listener_startup_failures_cleanup(self):
        from firmware.shared import apps
        class UART:
            def __init__(self, *args, **kwargs): pass
            def write(self, data): return len(data)
            def read(self, n): return None
        class Machine: pass
        machine = Machine(); machine.UART = UART
        class SafeHardware:
            stopped = False
            def safe(self): self.stopped = True
        c = config('hazard'); c.update(ap_password='test-password-long', operator_token='x'*24)
        for failure in ('ap', 'listener'):
            with self.subTest(failure=failure):
                hardware = SafeHardware(); ap = Network().devices[1]; ap.active(True)
                async def broken_listener(*args): raise OSError('listener failure')
                with patch.object(apps, 'Hardware', return_value=hardware), patch.dict('sys.modules', {'machine':machine}), \
                     patch.object(apps, 'start_ap', side_effect=OSError('AP failed') if failure=='ap' else None, return_value=ap), \
                     patch.object(apps.asyncio, 'start_server', broken_listener):
                    with self.assertRaises(OSError): asyncio.run(apps.hazard_main(c))
                self.assertTrue(hardware.stopped)
                if failure=='listener': self.assertFalse(ap.active())

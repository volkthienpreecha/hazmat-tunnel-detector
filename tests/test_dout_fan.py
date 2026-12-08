import unittest
from hardware_fakes import FakeMachine,Clock,config as hardware_config
from test_control_stream import Hardware,command,config
from firmware.shared.sensors import SensorReader
from firmware.shared.diagnostics import HazardSensors
from firmware.shared.stream import StreamRover,encode_packet,decode_packet
from firmware.shared.control import Hazard


def digital(c):
    return dict(c,gas_output='digital',gas_dout_active_low=True,gas_dout_threshold_raw=12500)


class DoutTests(unittest.TestCase):
    def test_divided_dout_uses_adc_threshold_and_accepts_low_zero(self):
        machine=FakeMachine();reader=SensorReader(digital(hardware_config('hazard')),machine,Clock())
        for raw,want in ((0,True),(5000,True),(12499,True),(12500,False),(20000,False),(40000,False),(65535,False)):
            machine.adc_raw=raw
            value=reader.read('gas')
            self.assertIs(value['gas_triggered'],want)
            self.assertEqual(value['gas_raw'],raw,'retain actual input voltage ADC counts')

    def test_active_high_modules_can_be_configured_without_changing_the_adc_pin(self):
        c=digital(hardware_config('hazard'));c['gas_dout_active_low']=False
        machine=FakeMachine();reader=SensorReader(c,machine,Clock())
        machine.adc_raw=20000;self.assertTrue(reader.read('gas')['gas_triggered'])
        machine.adc_raw=5000;self.assertFalse(reader.read('gas')['gas_triggered'])

    def test_polarity_and_divider_threshold_must_be_explicit_before_gpio(self):
        for patch in (dict(gas_dout_active_low=None),dict(gas_dout_active_low=1),dict(gas_dout_threshold_raw=None),
                      dict(gas_dout_threshold_raw=True),dict(gas_dout_threshold_raw=0)):
            machine=FakeMachine();c=digital(hardware_config('hazard'));c.update(patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):SensorReader(c,machine,Clock()).read('gas')
            self.assertEqual(machine.pins,{})

    def test_digital_zero_is_a_valid_trigger_not_an_analog_rail_fault(self):
        c=digital(hardware_config('hazard'));machine=FakeMachine();machine.adc_raw=0
        value=HazardSensors(c,machine,Clock()).read()
        self.assertIs(value['gas_triggered'],True)
        self.assertEqual(value['sensor_status']['gas']['state'],'digital_on')
        machine.adc_raw=65535
        self.assertEqual(HazardSensors(c,machine,Clock()).read()['sensor_status']['gas']['state'],'digital_off')
        analog=hardware_config('hazard')
        self.assertEqual(HazardSensors(analog,machine,Clock()).read()['sensor_status']['gas']['state'],'fault')

    def test_digital_threshold_alarm_uses_trigger_not_high_adc_voltage(self):
        hazard=Hazard(warmup_ms=0)
        hazard.update(0,65535,23,gas_triggered=False)
        self.assertEqual(hazard.level,'normal')
        hazard.update(100,0,23,gas_triggered=True)
        self.assertEqual(hazard.level,'warning')
        hazard.update(200,0,45,gas_triggered=True)
        self.assertEqual(hazard.level,'danger','temperature danger remains independent')


class AutoFanTests(unittest.TestCase):
    def rover(self,trigger=True):
        hw=Hardware();r=StreamRover(digital(config()),hw)
        r.telemetry.local=dict(gas_output='digital',gas_triggered=trigger,gas_raw=0 if trigger else 40000,
                              temperature_c=23,sensor_status={'gas':dict(state='digital_on' if trigger else 'digital_off',age_ms=0)})
        r.telemetry.last_sample=100
        r.receive(command(1),100)
        return r,hw

    def test_trigger_runs_fan_without_enabling_propulsion_and_auto_clears(self):
        r,hw=self.rover();r.step(100)
        state,fan=hw.applied[-1]
        self.assertTrue(fan);self.assertFalse(state['armed']);self.assertEqual(state['throttle'],0)
        self.assertTrue(r.state(100)['fan_requested']);self.assertFalse(r.state(100)['fan_override'])
        r.telemetry.local.update(gas_triggered=False,sensor_status={'gas':dict(state='digital_off',age_ms=0)})
        r.step(110);self.assertFalse(hw.applied[-1][1])
        r.receive(command(2,fan=True),120);r.step(120)
        self.assertTrue(hw.applied[-1][1],'manual Fan on still forces on')

    def test_stop_timeout_stale_unknown_and_bench_keep_fan_off(self):
        for condition in ('expired','stop','stale','unknown','bench'):
            r,hw=self.rover();now=100
            if condition=='expired':now=600
            elif condition=='stop':r.receive(command(2,stop=True),100)
            elif condition=='stale':r.telemetry.local['sensor_status']['gas']['age_ms']=500
            elif condition=='unknown':r.telemetry.local['gas_triggered']=None
            elif condition=='bench':hw.bench=True
            r.step(now)
            with self.subTest(condition=condition):self.assertFalse(hw.applied[-1][1])

    def test_dout_status_and_real_rail_values_survive_radio_codec(self):
        for triggered,raw in ((True,0),(False,65535)):
            r,hw=self.rover(triggered);r.telemetry.local['gas_raw']=raw;r.step(100)
            state=r.state(100)
            packet=encode_packet('status',b'r'*8,1,state,b'k'*32)
            received=decode_packet(packet,b'k'*32)['data']
            self.assertLessEqual(len(packet),250)
            self.assertEqual(received['gas_output'],'digital')
            self.assertIs(received['gas_triggered'],triggered)
            self.assertEqual(received['gas_raw'],raw)

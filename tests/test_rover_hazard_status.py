"""Live environmental classification must not grant propulsion authority."""
import copy
import unittest
from firmware.shared.rover import RoverNode, RoverHardware
from firmware.shared.wireless import RadioPeer
from hardware_fakes import FakeMachine, Clock
from test_rover_gateway import rover_config, Sensors, Medium, KEY


class RoverHazardStatusTests(unittest.TestCase):
    def node(self, gas=1000, temperature=23):
        c=rover_config();c.update(temperature_warning_c=35,temperature_danger_c=40)
        hardware=Sensors();hardware.bench=True
        values=dict(gas=gas,temperature=temperature)
        original=hardware.read
        hardware.read=lambda:dict(original(),gas_raw=values['gas'],temperature_c=values['temperature'])
        a,b=Medium(b'\x02aaaaa'),Medium(b'\x02bbbbb');a.other=b;b.other=a
        peer=RadioPeer(a,b.mac,KEY,b'rover123')
        node=RoverNode(c,hardware,peer)
        return node,hardware,values

    def test_live_normal_is_reported_while_bench_propulsion_stays_disabled(self):
        node,hardware,_=self.node()
        node.step(0);state=node.state(0)
        self.assertEqual(state['hazard'],'normal')
        self.assertTrue(state['bench']);self.assertFalse(state['motion']['armed'])
        self.assertFalse(state['motion']['outputs_enabled'])
        self.assertEqual(state['motion']['throttle'],0)
        self.assertTrue(all(not state['armed'] and not state['outputs_enabled'] for state,_ in hardware.applied))

    def test_temperature_boundaries_use_35_warning_and_40_danger(self):
        for temp,want in ((34.99,'normal'),(35,'warning'),(39.99,'warning'),(40,'danger')):
            with self.subTest(temp=temp):
                node,_,_=self.node(temperature=temp);node.step(0)
                self.assertEqual(node.state(0)['hazard'],want)

    def test_gas_danger_is_instantaneous_and_temperature_need_not_be_high(self):
        node,_,values=self.node();node.step(0)
        values['gas']=45000;node.step(100)
        self.assertEqual(node.state(100)['hazard'],'danger')
        self.assertEqual(node.hazard.temp,23)

    def test_gas_warning_uses_five_sensor_samples_not_every_loop_tick(self):
        node,_,values=self.node()
        for now in range(0,500,100):node.step(now)
        values['gas']=40000
        for now in range(500,800,100):
            node.step(now)
            self.assertEqual(node.state(now)['hazard'],'normal')
            for tick in range(now+10,now+100,10):node.step(tick)
            self.assertEqual(node.state(now+90)['hazard'],'normal')
        node.step(800)
        self.assertEqual(node.state(800)['hazard'],'warning')

    def test_clear_requires_strict_temperature_and_gas_limits_for_three_seconds(self):
        node,_,values=self.node(gas=45000);node.step(0)
        values.update(gas=27000,temperature=33)
        for now in range(100,4100,100):node.step(now)
        self.assertEqual(node.state(4000)['hazard'],'danger')
        values.update(gas=1000,temperature=32.9)
        node.step(4100)
        for now in range(4200,7100,100):node.step(now)
        self.assertEqual(node.state(7000)['hazard'],'danger')
        node.step(7100)
        self.assertEqual(node.state(7100)['hazard'],'normal')

    def test_missing_sensor_or_adc_rail_reports_fault_instead_of_normal(self):
        for gas,temp in ((None,23),(0,23),(65535,23),(1000,None)):
            with self.subTest(gas=gas,temp=temp):
                node,_,_=self.node(gas,temp);node.step(0)
                self.assertEqual(node.state(0)['hazard'],'fault')
                self.assertFalse(node.state(0)['motion']['outputs_enabled'])

    def test_invalid_temperature_thresholds_fail_before_gpio(self):
        for warning,danger in ((40,35),(35,35),(True,40),(35,float('nan')),(35,126)):
            c=rover_config();c.update(temperature_warning_c=warning,temperature_danger_c=danger)
            machine=FakeMachine()
            with self.subTest(warning=warning,danger=danger),self.assertRaises(ValueError):
                RoverHardware(c,machine,Clock())
            self.assertEqual(machine.events,[])

    def test_legacy_default_temperature_danger_remains_45(self):
        from firmware.shared.control import Hazard
        h=Hazard(warmup_ms=0);h.update(0,1000,40)
        self.assertEqual(h.level,'warning')
        h.update(100,1000,45);self.assertEqual(h.level,'danger')

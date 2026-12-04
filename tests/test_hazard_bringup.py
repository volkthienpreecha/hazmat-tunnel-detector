import unittest
from hardware_fakes import config, FakeMachine, Clock
from firmware.shared.hardware import Hardware, validate_config
from firmware.hazard.gateway import Gateway
from firmware.shared.control import Motion
from firmware.shared.runtime import MotionNode, Peer
from firmware.shared.telemetry import feeds, PERIOD
from simulator.server import Wire, SimHardware


def diagnostic_config():
    c=config('hazard')
    c.update(hazard_mode='diagnostic',diagnostic_confirmed=True,hardware_confirmed=False,
             gas_powered=False,fan_installed=False,ultrasonic_model='RCWL-1601',
             ultrasonic_location='hazard',gas_adc_scale=2)
    c['pins'].update(trig=11,echo=12)
    return c


class HazardBringupTests(unittest.TestCase):
    def test_diagnostic_skips_absent_gas_and_fan_and_keeps_independent_readings(self):
        c=diagnostic_config();machine=FakeMachine();clock=Clock()
        hardware=Hardware(c,machine,clock)
        value=hardware.read()
        self.assertEqual(value['temperature_c'],25)
        self.assertEqual(value['distance_cm'],100)
        self.assertIsNone(value['gas_raw']);self.assertEqual(value['sensor_status']['gas']['state'],'unpowered')
        self.assertFalse(value['fan_installed']);self.assertNotIn(9,machine.pins);self.assertNotIn(5,machine.pins)
        hardware.apply(dict(fan=True));hardware.safe();self.assertNotIn(9,machine.pins)

    def test_diagnostic_faults_do_not_erase_temperature_or_invent_distance(self):
        c=diagnostic_config();machine=FakeMachine();machine.time_pulse_us=lambda *a:-2
        hardware=Hardware(c,machine,Clock());value=hardware.read()
        self.assertEqual(value['temperature_c'],25);self.assertIsNone(value['distance_cm'])
        self.assertFalse(value['distance_valid']);self.assertEqual(value['sensor_status']['distance']['state'],'fault')

    def test_diagnostic_confirmation_and_production_requirements_remain_separate(self):
        for change in (dict(diagnostic_confirmed=False),dict(diagnostic_confirmed='yes'),dict(gas_powered=1),dict(fan_installed=0)):
            c=diagnostic_config();c.update(change);machine=FakeMachine()
            with self.subTest(change=change),self.assertRaises(ValueError):Hardware(c,machine,Clock())
            self.assertEqual(machine.events,[])
        c=diagnostic_config();c.update(hazard_mode='production',hardware_confirmed=True)
        with self.assertRaises(ValueError):Hardware(c,FakeMachine(),Clock())

    def test_isolated_gateway_shows_local_data_but_rejects_all_motion(self):
        c=diagnostic_config();c['operator_token']='local-test-token'
        c.update(gas_warmup_ms=None,gas_warning_raw=None,gas_danger_raw=None)
        g=Gateway(c,Hardware(c,FakeMachine(),Clock()),None);g.step(0);state=g.state()
        self.assertTrue(state['diagnostic']);self.assertFalse(state['connected'])
        self.assertEqual(state['temperature_c'],25);self.assertEqual(state['sensors']['distance_cm'],100)
        self.assertFalse(state['fan_installed']);self.assertIsNone(state['fan'])
        for n,action in enumerate(('arm','drive','inspect','reset','stop')):
            headers={'x-operator-token':'local-test-token','x-operator-session':'test','x-command-seq':str(n)}
            self.assertIn('error',g.command(0,headers,action,{}))

    def test_failed_echo_cannot_revive_cached_distance(self):
        c=diagnostic_config();machine=FakeMachine();clock=Clock();h=Hardware(c,machine,clock)
        self.assertTrue(h.read()['distance_valid'])
        clock.sleep_ms(210)
        def failure(*args):raise OSError('echo failure')
        machine.time_pulse_us=failure
        self.assertFalse(h.read()['distance_valid'])
        clock.sleep_ms(20)
        self.assertFalse(h.read()['distance_valid'])

    def test_gateway_ages_cached_source_range(self):
        c=diagnostic_config();g=Gateway(c,Hardware(c,FakeMachine(),Clock()),None)
        g.step(0);g.now=501
        self.assertFalse(g.state()['sensors']['distance_valid'])
        self.assertIsNone(g.state()['sensors']['distance_cm'])

    def test_absent_fan_bench_rejected_before_gpio(self):
        from firmware.bringup.fan_test import FanTest
        c=diagnostic_config();machine=FakeMachine()
        with self.assertRaises(ValueError):FanTest(c,machine,Clock())
        self.assertEqual(machine.events,[])

    def test_remote_range_mode_stops_on_obstacle_staleness_or_invalid_data(self):
        for change in (dict(distance_cm=10),dict(distance_cm=None),dict(distance_cm=0),dict(distance_cm=float('nan')),dict(distance_valid=False),dict(distance_age_ms=501)):
            m=Motion(motion_mode='hazard_range_guarded');good=dict(ready=True,hazard='normal',distance_cm=100,distance_valid=True,distance_age_ms=0)
            m.heartbeat(0);m.update(0,good);self.assertTrue(m.command(0,'arm',{}));m.command(0,'drive',dict(throttle=.2,steering=0))
            m.heartbeat(20);m.update(20,dict(good,**change))
            with self.subTest(change=change):self.assertFalse(m.armed);self.assertEqual(m.throttle,0)

    def test_node_includes_source_age_and_rejects_missing_distance(self):
        c=dict(motion_mode='hazard_range_guarded',range_guard_confirmed=True)
        a,b=Wire.pair();sender=Peer(a,'hazard');node=MotionNode(c,SimHardware('motion'),Peer(b,'motion'))
        def send(now,**values):
            node.range_probes['fixture']=now
            values['range_probe']='fixture'
            sender.now=now;sender.send('telemetry',dict(hazard='normal',**values));sender.flush();node.step(now);sender.poll(now)
        for now in range(0,500,20):send(now,distance_cm=100,distance_valid=True,distance_age_ms=100)
        self.assertTrue(node.motion.command(480,'arm',{}))
        node.step(900)
        self.assertFalse(node.motion.armed) # 100ms source age +420ms elapsed, peer still fresh.
        send(920);self.assertFalse(node.motion.command(920,'arm',{}))

    def test_real_gateway_node_range_probe_roundtrip(self):
        c=dict(motion_mode='hazard_range_guarded',range_guard_confirmed=True)
        class HazardHardware:
            def read(self):return dict(gas_raw=1000,temperature_c=20,distance_cm=100,distance_valid=True,distance_age_ms=0)
            def apply(self,state):pass
        a,b=Wire.pair();g=Gateway(dict(ultrasonic_location='hazard',gas_warmup_ms=0),HazardHardware(),Peer(a,'hazard'))
        node=MotionNode(c,SimHardware('motion'),Peer(b,'motion'))
        for now in range(0,2000,20):g.step(now);node.step(now)
        self.assertTrue(node.motion.command(1980,'arm',{}))
        self.assertTrue(node.motion.command(1980,'drive',dict(throttle=.2,steering=0)))
        g.step(2000);node.step(2000);self.assertEqual(node.motion.throttle,.2)

    def test_delayed_range_requires_recent_receiver_probe(self):
        c=dict(motion_mode='hazard_range_guarded',range_guard_confirmed=True)
        a,b=Wire.pair();sender=Peer(a,'hazard');node=MotionNode(c,SimHardware('motion'),Peer(b,'motion'))
        sender.send('hello',{});sender.flush();node.step(0)
        node.range_probes['old']=10
        sender.now=10;sender.send('telemetry',dict(hazard='normal',distance_cm=100,distance_valid=True,distance_age_ms=0,range_probe='old'))
        sender.now=610;sender.flush();node.step(610)
        self.assertFalse(node.motion.command(610,'arm',{}))
        self.assertFalse(node.motion.armed)

    def test_cloud_distance_expires_during_network_setup(self):
        from firmware.shared.telemetry import Mailbox,current_feeds
        box=Mailbox(lambda a,b:a-b)
        box.offer(0,dict(hazard='unavailable',fan=None,fan_installed=False,sensors=dict(distance_valid=True,distance_cm=30,distance_age_ms=100)))
        self.assertIn('obstacle-distance',current_feeds(box.latest,400,box.diff))
        self.assertNotIn('obstacle-distance',current_feeds(box.latest,401,box.diff))
        self.assertEqual(current_feeds(box.latest,1000,box.diff)['fan-status'],'NOT_INSTALLED')

    def test_cloud_adds_only_valid_fresh_distance_and_absent_fan_status(self):
        state=dict(hazard='unavailable',fan=None,fan_installed=False,gas_raw=None,temperature_c=24,
                   sensors=dict(distance_cm=30,distance_valid=True,distance_age_ms=100))
        self.assertEqual(feeds(state)['obstacle-distance'],30)
        self.assertEqual(feeds(state)['fan-status'],'NOT_INSTALLED')
        state['sensors']['distance_age_ms']=501
        self.assertNotIn('obstacle-distance',feeds(state))
        self.assertGreaterEqual(PERIOD,15000)


if __name__=='__main__':unittest.main()

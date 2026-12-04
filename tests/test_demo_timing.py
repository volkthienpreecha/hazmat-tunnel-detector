"""Board-owned configurable demo: times cannot grant motion permissions."""
import unittest
from firmware.shared.control import Motion, PERIOD
from firmware.shared.runtime import MotionNode, Peer
from firmware.shared.protocol import encode
from firmware.shared.hardware import Hardware
from simulator.server import Simulation, SimHardware, Wire
from hardware_fakes import FakeMachine, Clock
from test_diagram_only import diagram_config

PROFILE=dict(forward_ms=8000,dwell_ms=5000,max_forward_ms=10000,max_dwell_ms=30000)
REQUEST=dict(forward_ms=8000,dwell_ms=5000,return_enabled=True)

def good(**changes):
    return dict(dict(ready=True,hazard='normal',distance_cm=100,tilt_deg=0,voltage=7.5,current_a=.2),**changes)

class DemoTimingTests(unittest.TestCase):
    def tick(self,m,now,**changes):
        m.heartbeat(now);m.update(now,good(**changes))

    def start(self,retreat=True,request=None,now=0):
        m=Motion(allow_retreat=retreat,motion_mode='timed_demo',demo_timing=PROFILE)
        self.tick(m,now);self.assertTrue(m.command(now,'arm',{}))
        self.assertTrue(m.command(now,'inspect',dict(REQUEST if request is None else request)))
        self.tick(m,now);return m

    def test_selected_eight_five_eight_sequence_countdown_and_disarm(self):
        m=self.start();self.assertEqual(m.throttle,.2)
        self.tick(m,7999);self.assertEqual(m.snapshot()['phase_remaining_ms'],1)
        self.tick(m,8000);self.assertEqual((m.phase,m.throttle),('turnaround',0))
        self.assertEqual(m.snapshot()['phase_remaining_ms'],5000)
        self.tick(m,12999);self.assertEqual(m.throttle,0)
        self.tick(m,13000);self.assertEqual((m.phase,m.throttle),('retreat',-.2))
        self.assertEqual(m.snapshot()['phase_remaining_ms'],8000)
        self.tick(m,21000);self.assertEqual((m.phase,m.throttle,m.armed),('finished',0,False))
        self.assertEqual(m.snapshot()['phase_remaining_ms'],0)
        self.assertEqual(m.snapshot()['demo_run'],REQUEST)

    def test_forward_only_and_reverse_permission_are_independent_of_time(self):
        m=self.start(retreat=False,request=dict(REQUEST,return_enabled=False))
        self.tick(m,8000);self.tick(m,13000)
        self.assertEqual((m.phase,m.throttle,m.armed),('finished',0,False))
        m=Motion(demo_timing=PROFILE)
        self.tick(m,0);m.command(0,'arm',{})
        self.assertFalse(m.command(0,'inspect',REQUEST));self.assertEqual(m.phase,'manual')
        m=self.start(request=dict(REQUEST,return_enabled=False))
        self.tick(m,8000);self.tick(m,13000);self.assertFalse(m.armed)

    def test_malformed_request_and_active_changes_do_not_reconfigure_trip(self):
        for patch in (dict(forward_ms=True),dict(forward_ms=10001),dict(forward_ms=99),dict(forward_ms=1.5),
                      dict(dwell_ms=-1),dict(dwell_ms=30001),dict(dwell_ms=float('nan')),
                      dict(return_enabled=1),dict(extra=5)):
            m=Motion(allow_retreat=True,demo_timing=PROFILE);self.tick(m,0);m.command(0,'arm',{})
            with self.subTest(patch=patch):
                self.assertFalse(m.command(0,'inspect',dict(REQUEST,**patch)));self.assertEqual(m.phase,'manual')
        m=self.start();before=m.snapshot()['demo_run']
        self.assertFalse(m.command(100,'inspect',dict(REQUEST,forward_ms=1000)))
        self.assertEqual(m.snapshot()['demo_run'],before)
        self.tick(m,8000);self.assertFalse(m.command(8001,'inspect',{}))

    def test_hazard_keeps_ventilation_minimum_and_only_returns_elapsed_entry(self):
        m=self.start(request=dict(REQUEST,dwell_ms=100))
        self.tick(m,700,hazard='warning');self.assertEqual(m.phase,'ventilate')
        self.tick(m,5699,hazard='warning');self.assertEqual(m.throttle,0)
        self.tick(m,5700,hazard='warning');self.assertEqual(m.throttle,-.2)
        self.tick(m,6400,hazard='warning');self.assertEqual(m.phase,'finished')
        m=self.start(request=dict(REQUEST,dwell_ms=6000))
        self.tick(m,8000);self.tick(m,9000,hazard='danger')
        self.tick(m,14999,hazard='danger');self.assertEqual(m.throttle,0)
        self.tick(m,15000,hazard='danger');self.assertEqual(m.throttle,-.2)

    def test_stop_peer_loss_restart_and_clock_rollover_keep_existing_gates(self):
        for at in (100,8100,13100):
            m=self.start()
            if at>=8000:self.tick(m,8000)
            if at>=13000:self.tick(m,13000)
            self.tick(m,at);m.update(at+1000,good())
            self.assertFalse(m.armed);self.assertEqual(m.throttle,0)
            self.tick(m,at+1020);self.assertFalse(m.armed)
        m=self.start();self.assertTrue(m.command(10,'stop',{}));self.tick(m,20)
        self.assertTrue(m.latched);self.assertFalse(m.command(20,'arm',{}))
        start=PERIOD-1000;m=self.start(now=start)
        self.tick(m,7000);self.assertEqual(m.phase,'turnaround')
        self.tick(m,12000);self.assertEqual(m.phase,'retreat')
        self.tick(m,20000);self.assertEqual(m.phase,'finished')

    def test_new_profile_does_not_relax_legacy_empty_inspect(self):
        m=Motion(allow_retreat=True,motion_mode='timed_demo',demo_timing=PROFILE)
        self.tick(m,0);m.command(0,'arm',{});self.assertTrue(m.command(0,'inspect',{}));self.tick(m,0)
        self.tick(m,5000);self.assertEqual(m.phase,'turnaround')
        self.tick(m,5500);self.assertEqual(m.phase,'retreat')
        with self.assertRaises(ValueError):Motion(motion_mode='timed_demo',inspection_ms=8000,demo_timing=PROFILE)

    def test_legacy_subminimum_duration_does_not_advertise_unusable_defaults(self):
        m=Motion(inspection_ms=1)
        self.assertEqual(m.snapshot()['demo_timing']['forward_ms'],100)
        self.tick(m,0);m.command(0,'arm',{});self.assertTrue(m.command(0,'inspect',{}));self.tick(m,0)
        self.tick(m,1);self.assertEqual(m.phase,'turnaround')

    def test_bad_profile_rejected_before_hardware_outputs(self):
        for value in (True,{},dict(PROFILE,forward_ms=True),dict(PROFILE,forward_ms=1),dict(PROFILE,max_forward_ms=120001),
                      dict(PROFILE,dwell_ms=30001),dict(PROFILE,other=1)):
            c=diagram_config();c['demo_timing']=value;machine=FakeMachine()
            with self.subTest(value=value),self.assertRaises(ValueError):Hardware(c,machine,Clock())
            self.assertEqual(machine.events,[])

class DemoIntegrationTests(unittest.TestCase):
    def test_gateway_and_real_nodes_convey_run_and_block_unknown_or_stale_limits(self):
        sim=Simulation(allow_retreat=True,timed_demo=True,demo_timing=PROFILE)
        for now in range(0,1800,20):sim.step(now)
        headers={'x-operator-token':'demo-token','x-operator-session':'demo','x-command-seq':'0'}
        self.assertTrue(sim.gateway.command(1800,headers,'arm',{}).get('queued'))
        for now in range(1800,2100,20):sim.step(now)
        headers['x-command-seq']='1';self.assertTrue(sim.gateway.command(2100,headers,'inspect',REQUEST).get('queued'))
        for now in range(2100,2400,20):sim.step(now)
        self.assertEqual(sim.motion.snapshot()['demo_run'],REQUEST)
        self.assertEqual(sim.gateway.state()['motion']['demo_run'],REQUEST)
        for broken in (None,dict(PROFILE,max_forward_ms=True)):
            sim.gateway.motion['demo_timing']=broken;headers['x-command-seq']=str(int(headers['x-command-seq'])+1)
            self.assertIn('error',sim.gateway.command(2400,headers,'inspect',REQUEST))
        sim.gateway.motion_at=None;headers['x-command-seq']='4'
        self.assertIn('error',sim.gateway.command(2400,headers,'inspect',REQUEST))

    def test_new_snapshot_fits_hardware_telemetry_and_ack_frames(self):
        m=Motion(allow_retreat=True,demo_timing=PROFILE);state=m.snapshot()
        data=dict(distance_cm=123.456,tilt_deg=1.234,voltage=7.654,current_a=.345,
                  acceleration_g=[.123456789,-.123456789,1.23456789],gyro_dps=[12.1234567,-23.1234567,34.1234567],
                  distance_valid=True,distance_age_ms=499,range_probe='a'*32+':123456789',motion=state)
        self.assertLessEqual(len(encode(dict(v=1,kind='telemetry',session='a'*32,seq=2147483646,data=data))),1024)
        self.assertLessEqual(len(encode(dict(v=1,kind='ack',session='a'*32,seq=2147483646,data=dict(seq=2147483646,accepted=True,motion=state)))),1024)

if __name__=='__main__':unittest.main()

"""USB bench boundaries: no production actuator can be reached by UART commands."""
import copy
import json
import pathlib
import unittest
from hardware_fakes import FakeMachine, Clock
from test_hazard_bringup import diagnostic_config
from firmware.shared.hardware import Hardware
from firmware.shared.runtime import Peer
from firmware.hazard.gateway import Gateway
from simulator.server import Wire

ROOT=pathlib.Path(__file__).resolve().parents[1]

def motion_config():
    c=json.loads((ROOT/'firmware/configs/adafruit_feather_esp32s3_tft.motion.json').read_text())
    c['bench_mode']='communication_only'
    return c

class MotionBenchTests(unittest.TestCase):
    def test_hardware_bench_never_constructs_outputs_even_when_apply_is_nonzero(self):
        c=motion_config();before=copy.deepcopy(c);machine=FakeMachine()
        h=Hardware(c,machine,Clock());h.apply(dict(throttle=.5,steering=1));h.safe()
        self.assertEqual(machine.events,[]);self.assertEqual(c,before)
        self.assertEqual(h.read()['motion_sensor_status'],'not_installed')

    def test_invalid_bench_selectors_or_confirmed_hardware_fail_before_gpio(self):
        for change in (dict(bench_mode=True),dict(bench_mode='typo'),dict(hardware_confirmed=True),dict(bench_confirmed=True)):
            c=motion_config();c.update(change);machine=FakeMachine()
            with self.subTest(change=change),self.assertRaises(ValueError):Hardware(c,machine,Clock())
            self.assertEqual(machine.events,[])

    def test_bidirectional_production_frames_commands_rejected_and_safe_stop_acknowledged(self):
        from firmware.shared.bench import MotionBenchNode
        c=motion_config();hc=diagnostic_config();hc.update(bench_mode='communication_only',bench_confirmed=False,operator_token='local-test-token')
        a,b=Wire.pair();g=Gateway(hc,Hardware(hc,FakeMachine(),Clock()),Peer(a,'hazard'))
        node=MotionBenchNode(c,Peer(b,'motion'))
        for now in range(0,1200,20):g.step(now);node.step(now)
        state=g.state();self.assertTrue(state['connected']);self.assertTrue(state['diagnostic'])
        self.assertEqual(state['motion']['motion_mode'],'communication_only')
        self.assertFalse(state['motion']['outputs_enabled']);self.assertFalse(g.healthy())
        self.assertEqual(state['hazard'],'unavailable')
        for n,action in enumerate(('arm','drive','inspect','reset','stop')):
            now=1400+n*400
            g.peer.flush();g.last_bench_stop=now
            sent_seq=g.peer.seq
            self.assertTrue(g.peer.send(action,dict(throttle=.2,steering=1)))
            g.peer.flush()
            for tick in range(now,now+200,20):
                node.step(tick);g.step(tick)
                if g.last_ack and g.last_ack.get('seq')==sent_seq:break
            ack=g.state()['last_ack'];self.assertIsNotNone(ack)
            self.assertEqual(ack['seq'],sent_seq)
            self.assertEqual(ack['accepted'],action=='stop')
            self.assertEqual(ack['motion']['throttle'],0);self.assertFalse(ack['motion']['armed'])
            for next_tick in range(tick+20,now+400,20):node.step(next_tick);g.step(next_tick)
        g.now=5000;self.assertFalse(g.state()['connected'])
        self.assertIn('error',g.command(3000,{'x-operator-token':hc.get('operator_token')},'arm',{}))

    def test_uart_cannot_be_routed_to_actuator_pins_or_swapped(self):
        for pins in ({'uart_tx':5},{'uart_tx':18},{'uart_tx':2,'uart_rx':1},{'uart_tx':9}):
            c=motion_config();c['pins'].update(pins);machine=FakeMachine()
            with self.subTest(pins=pins),self.assertRaises(ValueError):Hardware(c,machine,Clock())
            self.assertEqual(machine.events,[])

    def test_bench_rejects_empty_hazard_telemetry(self):
        from firmware.shared.bench import MotionBenchNode
        from firmware.shared.protocol import encode
        a,b=Wire.pair();sender=Peer(a,'hazard');node=MotionBenchNode(motion_config(),Peer(b,'motion'))
        a.write(encode(dict(v=1,kind='hello',session='hazard',seq=0,data={})))
        a.write(encode(dict(v=1,kind='telemetry',session='hazard',seq=1,data={})))
        node.step(0);node.step(20)
        self.assertFalse(node.snapshot(20)['peer_connected'])

    def test_bench_queues_both_command_acks(self):
        from firmware.shared.bench import MotionBenchNode
        from firmware.shared.protocol import encode
        a,b=Wire.pair();sender=Peer(a,'hazard');node=MotionBenchNode(motion_config(),Peer(b,'motion'))
        a.write(encode(dict(v=1,kind='hello',session='hazard',seq=0,data={})))
        node.step(0);node.step(20)
        a.write(encode(dict(v=1,kind='arm',session='hazard',seq=2,data={}))+
                encode(dict(v=1,kind='stop',session='hazard',seq=3,data={})))
        acks=[]
        for now in range(40,500,20):
            node.step(now)
            acks.extend(frame['data'] for frame,changed in sender.poll(now) if frame['kind']=='ack')
        self.assertEqual([(d['seq'],d['accepted']) for d in acks],[(2,False),(3,True)])

    def test_gateway_bench_probe_ack_is_matched_fresh_and_cleared_on_restart(self):
        from firmware.shared.bench import MotionBenchNode
        from firmware.shared.protocol import encode
        hc=diagnostic_config();hc.update(bench_mode='communication_only',bench_confirmed=False)
        a,b=Wire.pair();g=Gateway(hc,Hardware(hc,FakeMachine(),Clock()),Peer(a,'hazard'))
        node=MotionBenchNode(motion_config(),Peer(b,'motion'))
        for now in range(0,900,20):g.step(now);node.step(now)
        self.assertTrue(g.state()['bench_link']['stop_acknowledged'])
        g.now=2000
        self.assertFalse(g.state()['bench_link']['stop_acknowledged']);self.assertIsNone(g.state()['last_ack'])
        b.write(encode(dict(v=1,kind='hello',session='new-motion',seq=0,data={})))
        for now in range(2000,2200,20):g.step(now)
        self.assertIsNone(g.state()['last_ack']);self.assertFalse(g.state()['bench_link']['stop_acknowledged'])

    def test_ordinary_hazard_diagnostics_still_ignore_peer(self):
        class ForbiddenPeer:
            def poll(self,now):raise AssertionError('isolated diagnostics used UART')
            def send(self,*args):raise AssertionError('isolated diagnostics used UART')
        c=diagnostic_config();g=Gateway(c,Hardware(c,FakeMachine(),Clock()),ForbiddenPeer())
        g.step(0);self.assertFalse(g.state()['connected'])



class SignalTests(unittest.TestCase):
    def test_disconnected_confirmation_is_per_invocation_and_constructor_is_inert(self):
        from firmware.bringup.signal_test import SignalTest
        c=motion_config();machine=FakeMachine();before=copy.deepcopy(c)
        with self.assertRaises(ValueError):SignalTest(c,machine,Clock())
        test=SignalTest(c,machine,Clock(),loads_disconnected=True)
        self.assertEqual(machine.events,[]);self.assertEqual(c,before)

    def test_pwm_direction_and_servo_signals_use_requested_pins_and_cleanup(self):
        from firmware.bringup.signal_test import SignalTest
        class Observe(Clock):
            def sleep_ms(clock,ms):
                observations.append((clock.now,{g:p.level for g,p in machine.pins.items()},
                                     {g:(p.freq,p.duty) for g,p in machine.pwms.items()}))
                super().sleep_ms(ms)
        machine=FakeMachine();observations=[];clock=Observe()
        test=SignalTest(motion_config(),machine,clock,loads_disconnected=True)
        test.motor_pwm(.25,40)
        self.assertIn((1000,16383),[v[2][5] for v in observations])
        self.assertTrue(all(v[1][9]==v[1][10]==0 for v in observations))
        self.assertTrue(machine.pwms[5].detached);self.assertEqual(machine.pins[5].level,0)
        observations.clear();test.direction(1,40)
        self.assertTrue(all(v[1][5]==0 and v[1][9]==1 and v[1][10]==0 for v in observations))
        observations.clear();test.direction(-1,40)
        self.assertTrue(all(v[1][5]==0 and v[1][9]==0 and v[1][10]==1 for v in observations))
        observations.clear();test.servo(1500,40)
        self.assertIn((50,4915),[v[2][18] for v in observations])
        self.assertTrue(machine.pwms[18].detached)
        self.assertTrue(all(p.level==0 for p in machine.pins.values()))
        self.assertFalse(test.c['hardware_confirmed']);self.assertFalse(test.c['bench_confirmed'])

    def test_combined_rover_signals_preserve_sensor_pins_and_hold_standby_low(self):
        from firmware.bringup.signal_test import SignalTest
        c=motion_config();c.update(role='rover',rover_mode='bench')
        c['pins'].update(motor_pwm=17,motor_a=16,motor_b=10,motor_standby=14,servo=35)
        machine=FakeMachine();test=SignalTest(c,machine,Clock(),loads_disconnected=True)
        self.assertEqual(machine.events,[])
        test.motor_pwm(.25,20);test.direction(1,20);test.servo(1500,20)
        self.assertEqual(set(machine.pins),{17,16,10,14,35})
        self.assertTrue(machine.pwms[17].detached);self.assertTrue(machine.pwms[35].detached)
        self.assertFalse(any(event==('pin',14,1) for event in machine.events))
        c['rover_mode']='production'
        with self.assertRaises(ValueError):SignalTest(c,FakeMachine(),Clock(),loads_disconnected=True)

    def test_rover_servo35_signal_test_starts_inert_and_cleans_up_50hz_pwm(self):
        from firmware.bringup.signal_test import SignalTest
        c=motion_config();c.update(role='rover',rover_mode='bench')
        c['pins'].update(motor_pwm=17,motor_a=16,motor_b=10,motor_standby=14,servo=35)
        machine=FakeMachine();test=SignalTest(c,machine,Clock(),loads_disconnected=True)
        self.assertEqual(machine.events,[])
        test.servo(1500,20)
        self.assertEqual(set(machine.pins),{35});self.assertEqual(machine.pwms[35].freq,50)
        self.assertEqual(machine.pwms[35].duty,0);self.assertTrue(machine.pwms[35].detached)
        self.assertFalse(c['hardware_confirmed']);self.assertFalse(c['bench_confirmed'])

    def test_signal_pin_mapping_is_fixed_and_cannot_change_after_validation(self):
        from firmware.bringup.signal_test import SignalTest
        c=motion_config();c['pins']['servo']=6
        with self.assertRaises(ValueError):SignalTest(c,FakeMachine(),Clock(),loads_disconnected=True)
        c=motion_config();machine=FakeMachine()
        test=SignalTest(c,machine,Clock(),loads_disconnected=True)
        c['pins']['servo']=6
        test.servo(1500,20)
        self.assertNotIn(6,machine.pins);self.assertIn(18,machine.pins)

    def test_failed_cleanup_retains_pin_for_retry_and_blocks_new_signals(self):
        from firmware.bringup.signal_test import SignalTest
        machine=FakeMachine()
        class FaultClock(Clock):
            def sleep_ms(clock,ms):
                pin=machine.pins[9];original=pin.value
                def fail_once(value=None):
                    pin.value=original
                    if value==0:raise OSError('transient low write failure')
                    return original(value)
                pin.value=fail_once
                super().sleep_ms(ms)
        test=SignalTest(motion_config(),machine,FaultClock(),loads_disconnected=True)
        with self.assertRaises(OSError):test.direction(1,10)
        self.assertEqual(machine.pins[9].level,1)
        with self.assertRaises(OSError):test.stop()
        self.assertEqual(machine.pins[9].level,0)
        with self.assertRaises(OSError):test.motor_pwm(.2,20)

    def test_signal_bounds_interrupts_and_setup_failure_cleanup(self):
        from firmware.bringup.signal_test import SignalTest
        for method,value,ms in (('motor_pwm',.8,10),('direction',2,10),('servo',2500,10),('servo',1500,2001)):
            machine=FakeMachine();test=SignalTest(motion_config(),machine,Clock(),loads_disconnected=True)
            with self.subTest(method=method,value=value),self.assertRaises(ValueError):getattr(test,method)(value,ms)
            self.assertEqual(machine.events,[])
        class InterruptedClock(Clock):
            def sleep_ms(self,ms):raise KeyboardInterrupt()
        for method,value in (('motor_pwm',.2),('direction',-1),('servo',1500)):
            machine=FakeMachine();test=SignalTest(motion_config(),machine,InterruptedClock(),loads_disconnected=True)
            with self.assertRaises(KeyboardInterrupt):getattr(test,method)(value,40)
            self.assertTrue(all(p.level==0 for p in machine.pins.values()))
            self.assertTrue(all(p.detached for p in machine.pwms.values()))
        machine=FakeMachine();machine.fail_pwm_at=1
        test=SignalTest(motion_config(),machine,Clock(),loads_disconnected=True)
        with self.assertRaises(OSError):test.motor_pwm(.2,40)
        self.assertTrue(all(p.level==0 for p in machine.pins.values()))

if __name__=='__main__':unittest.main()

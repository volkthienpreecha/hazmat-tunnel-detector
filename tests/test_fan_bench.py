import copy
import json
import unittest
from hardware_fakes import FakeMachine,Clock
from test_rover_gateway import rover_config,Medium,Sensors,KEY
from firmware.shared.wireless import RadioPeer
from firmware.shared.usb import USBSession


def fan_config():
    c=rover_config();c.update(rover_mode='fan_test',fan_installed=True,fan_powered=True,fan_test_confirmed=True)
    return c


class FanHardwareTests(unittest.TestCase):
    def test_explicit_fan_only_mode_starts_off_and_never_creates_motor_or_servo_gpio(self):
        from firmware.shared.rover import RoverHardware
        c=fan_config();m=FakeMachine();h=RoverHardware(c,m,Clock())
        self.assertEqual(set(m.pins),{9});self.assertEqual(m.pwms,{})
        self.assertEqual(m.pins[9].level,0);h.apply(dict(armed=True,throttle=.2,steering=1),True)
        self.assertEqual(m.pins[9].level,1);h.safe();self.assertEqual(m.pins[9].level,0)
        self.assertIsNone(h.motors);self.assertIsNone(h.servo)
        self.assertFalse(c['hardware_confirmed']);self.assertFalse(c['bench_confirmed'])

    def test_each_fan_test_gate_must_be_true_before_any_gpio(self):
        from firmware.shared.rover import RoverHardware
        for key in ('fan_installed','fan_powered','fan_test_confirmed'):
            for value in (False,None,1):
                c=fan_config();c[key]=value;m=FakeMachine()
                with self.subTest(key=key,value=value),self.assertRaises(ValueError):RoverHardware(c,m,Clock())
                self.assertEqual(m.events,[])


class FanNodeTests(unittest.TestCase):
    def setUp(self):
        from firmware.shared.rover import RoverNode
        from firmware.shared.operator import OperatorGateway
        a,b=Medium(b'\x02aaaaa'),Medium(b'\x02bbbbb');a.other=b;b.other=a
        h=Sensors();h.bench=True
        self.h=h;self.r=RoverNode(fan_config(),h,RadioPeer(a,b.mac,KEY,b'rover123'))
        self.usb=USBSession('b'*16,lambda:'challenge1');self.g=OperatorGateway(RadioPeer(b,a.mac,KEY,b'gateway1'),self.usb);self.seq=0
        self.run_ticks(0,1000,False);self.command(1000,'hello');self.run_ticks(1000,1200)

    def command(self,now,action,payload=None):
        if payload is None:payload={'challenge':self.usb.challenge} if action=='hello' else {}
        wire=dict(v=1,session='a'*16,seq=self.seq,gateway_session='b'*16,action=action,payload=payload);self.seq+=1
        self.g.feed_usb(b'@HZ1 '+json.dumps(wire).encode()+b'\n',now)

    def run_ticks(self,start,end,heartbeat=True):
        for now in range(start,end,10):
            if heartbeat and now%100==0:self.command(now,'heartbeat')
            self.r.step(now);self.g.step(now)

    def test_fan_command_is_accepted_in_selected_test_mode_but_arm_drive_reset_stay_rejected(self):
        self.command(1200,'fan',{'on':True});self.run_ticks(1200,1400)
        self.assertTrue(self.h.applied[-1][1]);state=self.r.state(1390)
        self.assertTrue(state['bench']);self.assertTrue(state['fan']);self.assertFalse(state['fan_requested'])
        self.assertEqual(state['sensor_status']['fan']['state'],'commanded_only')
        self.assertFalse(state['motion']['armed']);self.assertFalse(state['motion']['outputs_enabled'])
        for action,payload in (('arm',{}),('drive',dict(throttle=.2,steering=0)),('reset',{})):
            self.command(1400,action,payload)
        self.run_ticks(1400,1500)
        self.assertFalse(self.r.motion.armed);self.assertEqual(self.r.motion.throttle,0)
        self.assertTrue(any(r.get('stage')=='rover' and r.get('accepted') for r in self.usb.responses))
        self.assertGreaterEqual(sum(r.get('accepted') is False for r in self.usb.responses),3)

    def test_fan_permission_survives_slow_loops_without_extending_250ms_deadline(self):
        # Native sensor/USB work delays loop iterations. Keep USB alive while
        # exercising real framing, receiver permits and both radio peers.
        for now in range(1200,3000,120):
            self.command(now,'heartbeat');self.r.step(now);self.g.step(now)
        request_seq=self.seq
        self.command(2880,'fan',{'on':True})
        for now in range(3000,3480,120):
            self.command(now,'heartbeat');self.r.step(now);self.g.step(now)
        self.assertTrue(self.h.applied[-1][1])
        self.assertTrue(any(row.get('request_seq')==request_seq and row.get('stage')=='rover'
                            and row.get('accepted') for row in self.usb.responses))
        self.assertFalse(self.r.motion.armed)

    def test_stop_in_same_usb_batch_supersedes_unsent_fan_on(self):
        self.h.applied.clear()
        self.command(1200,'fan',{'on':True});self.command(1200,'stop')
        self.run_ticks(1200,1400)
        self.assertTrue(self.r.motion.latched)
        self.assertFalse(any(fan for motion,fan in self.h.applied))
        self.assertFalse(self.r.motion.armed)

    def test_fan_stays_on_across_radio_delay_without_relaxing_receiver_lease(self):
        clock=[1200]
        class DelayedMedium(Medium):
            def send(self,packet):
                if self.connected and self.other.connected:
                    self.other.queue.append((clock[0]+60,self.mac,packet))
                return True
            def recv(self):
                if self.queue and self.queue[0][0]<=clock[0]:
                    due,mac,packet=self.queue.pop(0);return mac,packet
                return None,None
        a,b=DelayedMedium(self.r.peer.transport.mac),DelayedMedium(self.g.peer.transport.mac)
        a.other=b;b.other=a;self.r.peer.transport=a;self.g.peer.transport=b
        def ticks(start,end):
            for now in range(start,end,10):
                clock[0]=now
                if now%100==0:self.command(now,'heartbeat')
                self.r.step(now);self.g.step(now)
        ticks(1200,2000)
        clock[0]=2000;self.command(2000,'fan',{'on':True})
        ticks(2000,2600)
        self.assertTrue(self.h.applied[-1][1])
        self.assertTrue(self.r.fan_override)
        self.assertFalse(self.r.motion.armed)
        # Complete radio loss must still remove authority within the existing bound.
        a.connected=False;ticks(2600,2900)
        self.assertFalse(self.h.applied[-1][1])

    def test_fan_pulse_expires_without_being_extended_by_duplicate_on_requests(self):
        self.command(1200,'fan',{'on':True});self.run_ticks(1200,1600)
        self.command(1600,'fan',{'on':True});self.run_ticks(1600,6500)
        self.assertFalse(self.h.applied[-1][1]);self.assertFalse(self.r.fan_override)

    def test_usb_radio_estop_and_disarm_all_turn_test_fan_off(self):
        for loss in ('usb','radio','stop','disarm'):
            with self.subTest(loss=loss):
                self.setUp();self.command(1200,'fan',{'on':True});self.run_ticks(1200,1400)
                self.assertTrue(self.h.applied[-1][1])
                if loss=='radio':self.r.peer.transport.connected=False
                if loss in ('stop','disarm'):self.command(1400,loss)
                self.run_ticks(1400,2100,heartbeat=loss!='usb')
                self.assertFalse(self.h.applied[-1][1]);self.assertFalse(self.r.motion.armed)
                if loss=='stop':
                    self.command(2100,'fan',{'on':True});self.run_ticks(2100,2300)
                    self.assertFalse(self.h.applied[-1][1])

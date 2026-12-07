import copy
import json
import unittest
from hardware_fakes import FakeMachine,Clock
from firmware.shared.wireless import RadioPeer,decode_packet
from firmware.shared.usb import USBSession

KEY=b'0123456789abcdef0123456789abcdef'
PROFILE=dict(forward_ms=8000,dwell_ms=5000,max_forward_ms=10000,max_dwell_ms=30000)

def rover_config():
    return dict(role='rover',board='adafruit_feather_esp32s3_tft',rover_mode='bench',hardware_confirmed=False,bench_confirmed=False,
                diagnostic_confirmed=False,fan_installed=False,gas_powered=False,temperature_model='DS18B20',ultrasonic_location='hazard',ultrasonic_model='RCWL-1601',
                gas_adc_scale=2,gas_warmup_ms=0,gas_warning_raw=30000,gas_danger_raw=45000,fan_active_high=True,
                motor_driver='TB6612FNG',motor_layout='dual_channel',motor_standby_mode='hardwired_high',motor_reversal_dead_ms=100,
                motor_left_inverted=False,motor_right_inverted=False,motor_left_pwm_limit=.2,motor_right_pwm_limit=.2,
                standby_hardwired_confirmed=False,range_guard_confirmed=False,allow_clear_path_retreat=False,demo_timing=PROFILE,
                display=dict(enabled=False),
                pins=dict(gas_adc=5,temp_onewire=6,fan=9,trig=11,echo=12,motor_left_pwm=16,motor_left_a=17,motor_left_b=18,motor_right_pwm=8,motor_right_a=14,motor_right_b=15,servo=37),
                radio=dict(peer_mac='020000000002',pmk='11'*16,lmk='22'*16,auth_key=KEY.hex(),channel=6))

class HardwareTests(unittest.TestCase):
    def test_manual_ceiling_is_validated_before_gpio(self):
        from firmware.shared.rover import RoverHardware
        for limit in (0,.51,True,None,float('nan')):
            c=rover_config();c['manual_throttle_limit']=limit;machine=FakeMachine()
            with self.subTest(limit=limit),self.assertRaises(ValueError):RoverHardware(c,machine,Clock())
            self.assertEqual(machine.events,[])
    def test_rover_bench_inert_and_combined_pin_conflicts_rejected(self):
        from firmware.shared.rover import RoverHardware
        c=rover_config();machine=FakeMachine();h=RoverHardware(c,machine,Clock())
        h.apply(dict(armed=True,throttle=.2,steering=1),True);h.safe()
        self.assertEqual(machine.events,[]);self.assertFalse(h.read()['distance_valid'])
        for pin,value in (('motor_left_pwm',5),('motor_right_a',9),('servo',18),('servo',35)):
            bad=copy.deepcopy(c);bad['pins'][pin]=value;machine=FakeMachine()
            with self.subTest(pin=pin),self.assertRaises(ValueError):RoverHardware(bad,machine,Clock())
            self.assertEqual(machine.events,[])

    def test_old_shared_channel_or_gpio14_standby_map_is_rejected_before_gpio(self):
        from firmware.shared.rover import RoverHardware
        c=rover_config();c['pins']['motor_standby']=14
        machine=FakeMachine()
        with self.assertRaises(ValueError):RoverHardware(c,machine,Clock())
        self.assertEqual(machine.events,[])
        c=rover_config();c['motor_layout']='single_channel_parallel'
        with self.assertRaises(ValueError):RoverHardware(c,FakeMachine(),Clock())

    def test_dual_rover_requires_at_least_100ms_reversal_delay_before_gpio(self):
        from firmware.shared.rover import RoverHardware
        for dead in (0,99):
            c=rover_config();c.update(rover_mode='production',hardware_confirmed=True,gas_powered=True,fan_installed=True,
                                     standby_hardwired_confirmed=True,range_guard_confirmed=True,motor_reversal_dead_ms=dead)
            machine=FakeMachine()
            with self.subTest(dead=dead),self.assertRaises(ValueError):RoverHardware(c,machine,Clock())
            self.assertEqual(machine.events,[])

    def test_requested_servo37_and_fan9_are_valid_without_enabling_bench_outputs(self):
        from firmware.shared.rover import RoverHardware
        c=rover_config();c['pins']['servo']=37;c['display']=dict(enabled=False)
        machine=FakeMachine()
        try:hardware=RoverHardware(c,machine,Clock())
        except ValueError as error:self.fail('requested GPIO37 servo must be accepted: '+str(error))
        hardware.apply(dict(armed=True,throttle=.2,steering=1),True)
        self.assertEqual(machine.events,[]);self.assertEqual(c['pins']['fan'],9)
        self.assertFalse(c['hardware_confirmed']);self.assertFalse(c['bench_confirmed'])

    def test_miso_reuse_is_rover_servo_only_with_tft_explicitly_disabled(self):
        from firmware.shared.boards import validate_pins,PROFILES
        for board in PROFILES:
            c=dict(role='rover',board=board,pins=dict(servo=37),display=dict(enabled=False))
            validate_pins(c,('servo',))
            for display in ({},dict(enabled=True),dict(enabled=0),None):
                bad=dict(c,display=display)
                with self.subTest(board=board,display=display),self.assertRaises(ValueError):validate_pins(bad,('servo',))
            for role in ('motion','hazard','gateway'):
                with self.subTest(role=role),self.assertRaises(ValueError):validate_pins(dict(c,role=role),('servo',))
            with self.assertRaises(ValueError):validate_pins(dict(c,pins=dict(fan=37)),('fan',))

    def test_servo_adapter_rejects_tft_conflict_before_gpio(self):
        from firmware.shared.actuators import ServoOutput
        c=rover_config();c['pins']['servo']=37;c['display']=dict(enabled=True);machine=FakeMachine()
        with self.assertRaises(ValueError):ServoOutput(c,machine)
        self.assertEqual(machine.events,[])

    def test_production_requires_physical_gates_and_both_pwm_low_first(self):
        from firmware.shared.rover import RoverHardware
        c=rover_config();c.update(rover_mode='production',hardware_confirmed=True,gas_powered=True,fan_installed=True)
        machine=FakeMachine()
        with self.assertRaises(ValueError):RoverHardware(c,machine,Clock())
        self.assertEqual(machine.events,[])
        c.update(standby_hardwired_confirmed=True,range_guard_confirmed=True)
        machine=FakeMachine();h=RoverHardware(c,machine,Clock())
        self.assertEqual(machine.events[0],('pin',16,0));self.assertEqual(machine.pwms[16].duty,0);self.assertEqual(machine.pwms[8].duty,0);self.assertEqual(machine.pwms[37].duty,0)
        h.apply(dict(armed=False,throttle=0,steering=0),True)
        self.assertEqual(machine.pwms[37].duty,0);self.assertEqual(machine.pins[14].level,0);self.assertNotIn(10,machine.pins)

class Medium:
    def __init__(self,mac):self.mac=mac;self.queue=[];self.other=None;self.channel=6;self.connected=True
    def send(self,p):
        if self.connected and self.other.connected:self.other.queue.append((self.mac,p))
        return True
    def recv(self):return self.queue.pop(0) if self.queue else (None,None)

class Sensors:
    def __init__(self):self.distance=100;self.gas=1000;self.applied=[];self.bench=False
    def read(self):return dict(temperature_c=23,gas_raw=self.gas,gas_uv=750000,fan_installed=True,
                              distance_cm=self.distance,distance_valid=True,distance_age_ms=0,
                              sensor_status={k:dict(state='ok',age_ms=0) for k in ('temperature','gas','distance','fan')})
    def apply(self,state,fan):self.applied.append((dict(state),fan))
    def safe(self):pass

class NodeTests(unittest.TestCase):
    def test_gateway_first_startup_completes_radio_handshake_without_usb_or_movement(self):
        from firmware.shared.rover import RoverNode
        from firmware.shared.operator import OperatorGateway
        for feed_usb,drop_first in ((False,False),(True,False),(False,True),(True,True)):
            with self.subTest(production_usb_poll=feed_usb,first_announcement_lost=drop_first):
                a,b=Medium(b'\x02aaaaa'),Medium(b'\x02bbbbb');a.other=b;b.other=a
                dropped=[];send=a.send
                def deliver(packet):
                    if drop_first and not dropped and decode_packet(packet,KEY,b'gateway1')['kind']=='hello':
                        dropped.append(True);return True
                    return send(packet)
                a.send=deliver
                hardware=Sensors();config=rover_config();config['motion_mode']='manual_rc'
                rover=RoverNode(config,hardware,RadioPeer(a,b.mac,KEY,b'rover123'))
                gateway=OperatorGateway(RadioPeer(b,a.mac,KEY,b'gateway1'),USBSession('b'*16,lambda:'c'*16))
                for now in range(0,1000,10):
                    if feed_usb:gateway.feed_usb(b'',now)
                    gateway.step(now);rover.step(now)
                self.assertTrue(gateway.state(990)['radio_connected'],'gateway-first boot must establish authenticated roundtrip telemetry')
                self.assertIsNotNone(rover.peer.last_rx);self.assertIsNotNone(gateway.peer.last_rx)
                self.assertTrue(all(not state['armed'] and state['throttle']==0 for state,fan in hardware.applied))

    def test_configured_manual_half_duty_keeps_obstacle_and_default_limits(self):
        for limit,expected in ((.5,.5),(.2,0)):
            r,g=self.setup_nodes(manual_throttle_limit=limit)
            self.command(1000,'hello');self.run_ticks(1000,1200)
            self.command(1200,'arm');self.run_ticks(1200,1300)
            self.command(1300,'drive',dict(throttle=.5,steering=0));self.run_ticks(1300,1400)
            self.assertEqual(r.motion.throttle,expected)
            self.assertEqual(r.motion.snapshot()['manual_throttle_limit'],limit)
            self.hardware.distance=10;self.run_ticks(1400,1500)
            self.assertFalse(r.motion.armed);self.assertEqual(r.motion.throttle,0)
    def setup_nodes(self,**settings):
        from firmware.shared.rover import RoverNode
        from firmware.shared.operator import OperatorGateway
        a,b=Medium(b'\x02aaaaa'),Medium(b'\x02bbbbb');a.other=b;b.other=a
        rp=RadioPeer(a,b.mac,KEY,b'rover123');gp=RadioPeer(b,a.mac,KEY,b'gateway1')
        c=rover_config();c['rover_mode']='production';c.update(settings)
        self.hardware=Sensors();r=RoverNode(c,self.hardware,rp)
        usb=USBSession('b'*16,lambda:'challenge1');g=OperatorGateway(gp,usb)
        self.r,self.g,self.usb,self.seq=r,g,usb,0
        for now in range(0,1000,10):r.step(now);g.step(now)
        return r,g

    def command(self,now,action,payload=None):
        if payload is None:payload={'challenge':self.usb.challenge} if action=='hello' else {}
        data=b'@HZ1 '+json.dumps(dict(v=1,session='a'*16,seq=self.seq,gateway_session='b'*16,action=action,payload=payload)).encode()+b'\n';self.seq+=1
        self.g.feed_usb(data,now)

    def run_ticks(self,start,end,heartbeat=True):
        for now in range(start,end,10):
            if heartbeat and now%100==0:self.command(now,'heartbeat')
            self.r.step(now);self.g.step(now)

    def test_busy_slot_does_not_postpone_due_permit_or_heartbeat(self):
        r,g=self.setup_nodes(motion_mode='manual_rc')
        for node,kind in ((r,'telemetry'),(g,'heartbeat')):
            with self.subTest(kind=kind):
                peer=node.peer
                send=peer.transport.send
                self.assertIsNotNone(peer.send('stop',{}))
                peer.transport.send=lambda packet:False
                node.step(1000)
                self.assertEqual(peer.pending[0],'stop')
                peer.transport.send=send
                dest=peer.transport.other
                dest.queue.clear()
                node.step(1010)
                frames=[decode_packet(packet,KEY,bytes.fromhex(peer.receiver.session)) for _,packet in dest.queue]
                self.assertEqual([frame['kind'] for frame in frames],['stop','hello',kind],
                                 'stop stays first; session announcement and due data both leave in the same tick')

    def test_live_usb_radio_arm_drive_obstacle_and_fan_cannot_suppress_auto(self):
        r,g=self.setup_nodes();self.command(1000,'hello');self.run_ticks(1000,1200)
        self.assertTrue(g.state(1190)['radio_connected'])
        self.command(1200,'arm');self.run_ticks(1200,1300);self.assertTrue(r.motion.armed)
        self.command(1300,'drive',dict(throttle=.2,steering=0));self.run_ticks(1300,1400);self.assertEqual(r.motion.throttle,.2)
        self.hardware.distance=10;self.run_ticks(1400,1500);self.assertEqual(r.motion.throttle,0);self.assertFalse(r.motion.armed)
        self.command(1500,'fan',{'on':False});self.hardware.gas=50000;self.run_ticks(1500,1700)
        self.assertTrue(self.hardware.applied[-1][1])

    def test_configured_40c_danger_stops_drive_and_reaches_gateway(self):
        r,g=self.setup_nodes(temperature_warning_c=35,temperature_danger_c=40)
        self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.command(1300,'drive',dict(throttle=.2,steering=0));self.run_ticks(1300,1400)
        self.assertEqual(r.motion.throttle,.2)
        read=self.hardware.read
        self.hardware.read=lambda:dict(read(),temperature_c=40)
        self.run_ticks(1400,1600)
        self.assertEqual(r.state(1590)['hazard'],'danger')
        self.assertEqual(g.state(1590)['rover']['hazard'],'danger')
        self.assertFalse(r.motion.armed);self.assertEqual(r.motion.throttle,0)
        self.assertTrue(self.hardware.applied[-1][1])

    def test_usb_or_radio_loss_and_estop_do_not_resume(self):
        for loss in ('usb','radio','stop'):
            r,g=self.setup_nodes();self.command(1000,'hello');self.run_ticks(1000,1200)
            self.command(1200,'arm');self.run_ticks(1200,1300)
            self.command(1300,'drive',dict(throttle=.2,steering=0));self.run_ticks(1300,1400)
            if loss=='radio':r.peer.transport.connected=False
            if loss=='stop':self.command(1400,'stop')
            self.run_ticks(1400,1900,heartbeat=loss!='usb')
            self.assertFalse(r.motion.armed);self.assertEqual(r.motion.throttle,0)
            r.peer.transport.connected=True;self.run_ticks(1900,2300)
            self.assertFalse(r.motion.armed)
            if loss=='stop':self.assertTrue(r.motion.latched)

    def test_channel_change_after_telemetry_keeps_state_available_but_disarmed(self):
        r,g=self.setup_nodes();self.assertIsNotNone(g.remote)
        g.peer.transport.channel=11;g.step(1010)
        state=g.state(1010)
        self.assertFalse(state['radio_connected']);self.assertIsNone(state['rover'])

    def test_authenticated_ack_refreshes_control_age_without_refreshing_sensor_telemetry(self):
        r,g=self.setup_nodes()
        r.peer.flush(1550)
        self.assertIsNotNone(r.peer.send('ack',dict(seq=0,accepted=True,motion=r._snapshot())))
        r.peer.flush(1550)
        replay=g.peer.transport.queue[-1]
        g.step(1550)
        state=g.state(1550)
        self.assertIn('control_peer_age_ms',state)
        self.assertEqual(state['control_peer_age_ms'],0)
        self.assertGreaterEqual(state['peer_age_ms'],500)
        self.assertFalse(state['radio_connected'])
        self.assertFalse(state['rover']['sensors']['distance_valid'])
        self.assertIsNone(state['rover']['sensors']['distance_cm'])
        self.assertIsNone(g.cloud_state(1550))
        # Replayed and unauthenticated traffic must not renew control freshness.
        g.peer.transport.queue.append(replay);g.step(1650)
        self.assertEqual(g.state(1650)['control_peer_age_ms'],100)
        mac,packet=replay
        g.peer.transport.queue.append((mac,packet[:-1]+bytes([packet[-1]^1])))
        g.step(1660)
        self.assertEqual(g.state(1660)['control_peer_age_ms'],110)
        self.assertEqual(g.state(2050)['control_peer_age_ms'],500)
        self.assertIsNone(g.cloud_state(2050))

    def test_control_age_is_unavailable_without_authenticated_traffic_or_while_scanning(self):
        r,g=self.setup_nodes()
        self.assertIn('control_peer_age_ms',g.state(990))
        self.assertIsInstance(g.state(990)['control_peer_age_ms'],int)
        g.scanning=True
        self.assertIsNone(g.state(990)['control_peer_age_ms'])
        g.scanning=False;g.peer.invalidate()
        self.assertIsNone(g.state(1000)['control_peer_age_ms'])
        r.peer.flush(1000);r.peer.send('hello',{});r.peer.flush(1000);g.step(1000)
        self.assertIsNone(g.state(1000)['control_peer_age_ms'],'hello alone grants no control freshness')

    def test_rearm_after_drive_expiry_does_not_reuse_previous_deadline(self):
        r,g=self.setup_nodes();self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.command(1300,'drive',dict(throttle=.2,steering=0));self.run_ticks(1300,1900)
        self.assertFalse(r.motion.armed)
        self.command(1900,'arm');self.run_ticks(1900,2000)
        self.assertTrue(r.motion.armed);self.assertEqual(r.motion.throttle,0)

    def test_reset_uses_obstacle_sample_from_same_tick_and_keeps_stop_latched(self):
        r,g=self.setup_nodes();self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'stop');self.run_ticks(1200,1300);self.assertTrue(r.motion.latched)
        self.hardware.distance=3;self.command(1300,'reset');self.run_ticks(1300,1400)
        self.assertTrue(r.motion.latched);self.assertFalse(r.motion.armed)

    def test_old_receiver_permit_cannot_revive_a_delayed_drive(self):
        r,g=self.setup_nodes();self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'arm');self.run_ticks(1200,1300)
        permit=g.remote['permit']
        self.run_ticks(1300,1800)
        g.peer.now=1800;g.peer.send('drive',dict(throttle=.2,steering=0,permit=permit));g.peer._flush()
        self.run_ticks(1800,1900)
        self.assertIsNone(r.motion.last_drive)
        self.assertEqual(r.motion.throttle,0)

    def test_drive_keeps_final_rover_ack_without_a_redundant_queued_usb_ack(self):
        r,g=self.setup_nodes();self.command(1000,'hello');self.run_ticks(1000,1200)
        self.usb.responses.clear();arm_seq=self.seq
        self.command(1200,'arm')
        self.assertTrue(any(row.get('request_seq')==arm_seq and row.get('stage')=='queued'
                            and row.get('accepted') is True for row in self.usb.responses))
        self.run_ticks(1200,1300)
        self.assertTrue(r.motion.armed)
        self.usb.responses.clear();drive_seq=self.seq
        self.command(1300,'drive',dict(throttle=.2,steering=1))
        self.assertFalse(any(row.get('request_seq')==drive_seq and row.get('stage')=='queued'
                             for row in self.usb.responses))
        self.run_ticks(1300,1400)
        self.assertEqual((r.motion.throttle,r.motion.steering),(.2,1))
        self.assertTrue(any(row.get('request_seq')==drive_seq and row.get('stage')=='rover'
                            and row.get('accepted') is True for row in self.usb.responses))
        self.usb.responses.clear();stop_seq=self.seq
        self.command(1400,'stop')
        self.assertTrue(any(row.get('request_seq')==stop_seq and row.get('stage')=='queued'
                            and row.get('accepted') is True for row in self.usb.responses))

if __name__=='__main__':unittest.main()

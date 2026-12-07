"""RC commands cross the real USB/radio boundary without sensor authority."""
import copy
import unittest

from hardware_fakes import Clock, FakeMachine
import test_rover_gateway as gateway_fixtures
from firmware.shared.control import Motion, configured_motion_mode
from firmware.shared.rover import RoverHardware
from firmware.shared.wireless import _motion, _unmotion, encode_packet, decode_packet


class ManualMotionTests(unittest.TestCase):
    def test_rc_ignores_all_environment_inputs_but_requires_live_peer_and_ready(self):
        motion=Motion(motion_mode='manual_rc')
        motion.heartbeat(0)
        inputs=dict(ready=True,hazard='danger',distance_cm=0,distance_valid=False,
                    tilt_deg=180,voltage=0,current_a=100)
        motion.update(0,inputs)
        self.assertTrue(motion.command(0,'arm',{}))
        self.assertTrue(motion.command(0,'drive',dict(throttle=.2,steering=-1)))
        motion.update(1,inputs)
        self.assertEqual((motion.throttle,motion.steering),(.2,-1))
        self.assertFalse(motion.command(1,'inspect',{}))
        motion.update(2,dict(ready=False))
        self.assertFalse(motion.armed)
        motion.update(1000,dict(ready=True))
        self.assertFalse(motion.command(1000,'arm',{}))
        with self.assertRaises(ValueError):configured_motion_mode(dict(motion_mode='manual_rc'))


class ManualHardwareTests(unittest.TestCase):
    def config(self):
        c=gateway_fixtures.rover_config()
        c.update(rover_mode='production',motion_mode='manual_rc',hardware_confirmed=True,
                 standby_hardwired_confirmed=True)
        for key in ('gas_adc_scale','gas_warmup_ms','gas_warning_raw','gas_danger_raw'):
            c.pop(key)
        return c

    def test_rc_needs_motor_confirmations_but_no_sensor_or_fan_calibration(self):
        c=self.config();machine=FakeMachine();hardware=RoverHardware(c,machine,Clock())
        self.assertEqual(machine.pins[9].level,0)
        hardware.apply(dict(armed=True,throttle=.2,steering=1),True)
        hardware.safe()
        self.assertEqual(machine.pwms[16].duty,0)
        self.assertEqual(machine.pwms[8].duty,0)
        self.assertEqual(machine.pwms[37].duty,0)
        self.assertEqual(machine.pins[9].level,0)
        for key in ('hardware_confirmed','standby_hardwired_confirmed'):
            bad=copy.deepcopy(c);bad[key]=False;machine=FakeMachine()
            with self.subTest(key=key),self.assertRaises(ValueError):RoverHardware(bad,machine,Clock())
            self.assertEqual(machine.events,[])

    def test_unknown_mode_and_nonboolean_sensor_flags_fail_before_gpio(self):
        for key,value in (('motion_mode','manual'),('gas_powered',None),('fan_installed',0)):
            c=gateway_fixtures.rover_config()
            c.update(rover_mode='production',hardware_confirmed=True,standby_hardwired_confirmed=True,
                     range_guard_confirmed=True,gas_powered=True,fan_installed=True)
            c[key]=value;machine=FakeMachine()
            with self.subTest(key=key),self.assertRaises(ValueError):RoverHardware(c,machine,Clock())
            self.assertEqual(machine.events,[])


class ManualRadioTests(unittest.TestCase):
    setup_nodes=gateway_fixtures.NodeTests.setup_nodes
    command=gateway_fixtures.NodeTests.command
    run_ticks=gateway_fixtures.NodeTests.run_ticks

    def start(self):
        r,g=self.setup_nodes(motion_mode='manual_rc',manual_throttle_limit=.5)
        self.command(1000,'hello');self.run_ticks(1000,1200)
        return r,g

    def test_usb_arm_steer_drive_and_reset_work_with_missing_or_dangerous_sensors(self):
        for reading in ({},dict(gas_raw=None,temperature_c=None,distance_cm=None,distance_valid=False),
                        dict(gas_raw=60000,temperature_c=100,distance_cm=2,distance_valid=True,distance_age_ms=0)):
            with self.subTest(reading=reading):
                r,g=self.start();self.hardware.read=lambda:dict(reading)
                self.run_ticks(1200,1400)
                self.command(1400,'arm');self.run_ticks(1400,1500)
                self.assertTrue(r.motion.armed)
                self.command(1500,'drive',dict(throttle=.5,steering=1));self.run_ticks(1500,1600)
                self.assertEqual((r.motion.throttle,r.motion.steering),(.5,1))
                self.assertEqual(g.state(1590)['rover']['motion']['motion_mode'],'manual_rc')
                self.assertFalse(self.hardware.applied[-1][1])
                self.command(1600,'inspect',dict(forward_ms=1000,dwell_ms=1000,return_enabled=False));self.run_ticks(1600,1700)
                self.assertEqual(r.motion.phase,'manual')
                self.command(1700,'stop');self.run_ticks(1700,1800)
                self.assertTrue(r.motion.latched)
                self.command(1800,'reset');self.run_ticks(1800,1900)
                self.assertFalse(r.motion.latched)

    def test_rc_fan_is_manual_and_link_loss_stop_disarm_and_drive_expiry_still_stop(self):
        for loss in ('usb','radio','stop','disarm','expiry'):
            with self.subTest(loss=loss):
                r,g=self.start();self.hardware.gas=60000
                self.run_ticks(1200,1400)
                self.assertFalse(self.hardware.applied[-1][1])
                self.command(1400,'arm');self.run_ticks(1400,1500)
                self.command(1500,'drive',dict(throttle=.5,steering=-1));self.run_ticks(1500,1600)
                self.assertEqual(r.motion.throttle,.5)
                self.command(1600,'fan',dict(on=True));self.run_ticks(1600,1700)
                self.assertTrue(self.hardware.applied[-1][1])
                if loss=='radio':r.peer.transport.connected=False
                if loss in ('stop','disarm'):self.command(1700,loss)
                self.run_ticks(1700,2300,heartbeat=loss!='usb')
                self.assertFalse(r.motion.armed)
                self.assertEqual((r.motion.throttle,r.motion.steering),(0,0))
                self.assertFalse(self.hardware.applied[-1][1])
                r.peer.transport.connected=True;self.run_ticks(2300,2500)
                self.assertFalse(r.motion.armed)
                if loss=='stop':self.assertTrue(r.motion.latched)

    def test_drive_expiry_after_a_delayed_tick_also_clears_the_manual_fan(self):
        r,g=self.start()
        self.command(1200,'arm');self.run_ticks(1200,1500)
        self.command(1500,'drive',dict(throttle=.5,steering=1));self.run_ticks(1500,1600)
        self.command(1600,'fan',dict(on=True));self.run_ticks(1600,1900)
        self.assertEqual(r.motion.throttle,.5)
        self.assertTrue(self.hardware.applied[-1][1])
        # A fresh radio permission can arrive after the drive itself expires.
        g.step(1950);r.step(2050)
        self.assertEqual(r.motion.reason,'command expired')
        self.assertFalse(r.motion.armed)
        self.assertFalse(self.hardware.applied[-1][1])

    def test_invalid_online_heartbeat_preserves_but_never_renews_valid_grant(self):
        for mode in ('manual_rc','hazard_range_guarded'):
            with self.subTest(mode=mode):
                r,g=self.setup_nodes(motion_mode=mode)
                self.command(1000,'hello');self.run_ticks(1000,1200)
                self.command(1200,'arm');self.run_ticks(1200,1300)
                self.assertTrue(r.motion.armed)
                granted_at=r.operator_at
                expired_permit=min(r.permits,key=r.permits.get)
                self.assertGreaterEqual(1300-r.permits[expired_permit],250)
                for now,permit in ((1300,2147483646),(1310,expired_permit)):
                    g.peer.flush(now)
                    seq=g.peer.send('heartbeat',dict(operator_online=True,permit=permit,probe=900))
                    self.assertIsNotNone(seq)
                    g.peer.flush(now);r.step(now)
                    self.assertEqual(r.operator_at,granted_at)
                    self.assertTrue(r.motion.armed)
                r.step(granted_at+250)
                self.assertFalse(r.motion.armed)
                if mode=='manual_rc':self.assertEqual(r.motion.reason,'gateway link lost')

    def test_offline_heartbeat_immediately_revokes_a_valid_grant(self):
        r,g=self.start()
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.assertTrue(r.motion.armed)
        g.peer.flush(1300)
        seq=g.peer.send('heartbeat',dict(operator_online=False,permit=g.remote['permit'],probe=900))
        self.assertIsNotNone(seq)
        g.peer.flush(1300);r.step(1300)
        self.assertIsNone(r.operator_at)
        self.assertFalse(r.motion.armed)
        self.assertEqual(r.motion.reason,'USB lease expired')

    def test_usb_arm_uses_queued_radio_telemetry_before_selecting_its_permit(self):
        r,g=self.start();self.run_ticks(1200,1300)
        old_permit=g.remote['permit']
        self.command(1380,'heartbeat')
        # The gateway has not polled again, while the rover publishes a new
        # permit. The cached permit will be expired when ARM reaches the rover.
        expires=r.permits[old_permit]+250
        r.step(expires)
        self.assertEqual(g.remote['permit'],old_permit)
        self.assertIsNone(r._permit(old_permit,expires))
        self.command(expires,'arm');g.step(expires);r.step(expires+10)
        self.assertTrue(r.motion.armed)
        self.assertEqual(r.motion.throttle,0)

    def test_refreshing_radio_before_usb_stop_never_flushes_an_older_drive(self):
        r,g=self.start()
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.assertTrue(r.motion.armed)
        self.hardware.applied.clear()
        sent=[];send=g.peer.transport.send
        def record(packet):
            sent.append(decode_packet(packet,gateway_fixtures.KEY,r.peer.session)['kind'])
            return send(packet)
        g.peer.transport.send=record
        seq=g.peer.send('drive',dict(throttle=.2,steering=1,permit=g.remote['permit']))
        self.assertIsNotNone(seq)
        r.step(1300)
        self.command(1300,'stop');g.step(1300);r.step(1310)
        self.assertTrue(r.motion.latched)
        self.assertIn('stop',sent)
        self.assertNotIn('drive',sent,'stop must replace the pending drive before transmission')
        self.assertFalse(any(state['throttle'] or state['steering'] for state,fan in self.hardware.applied))

    def test_continuous_drive_acknowledgements_cannot_starve_fresh_radio_permits(self):
        r,g=self.start()
        self.command(1200,'arm');g.step(1200);r.step(1200);g.step(1210)
        self.assertTrue(r.motion.armed)
        for now in range(1300,2300,100):
            previous=g.remote['permit']
            self.usb.responses.clear()
            self.command(now,'heartbeat')
            drive_seq=self.seq
            self.command(now,'drive',dict(throttle=.5,steering=1))
            # Each drive and its ACK collide with a due telemetry publication.
            g.step(now);r.step(now);g.step(now+10)
            self.assertNotEqual(g.remote['permit'],previous,'ACK must not occupy the only radio slot for this tick')
            self.assertTrue(r.motion.armed)
            self.assertEqual((r.motion.throttle,r.motion.steering),(.5,1))
            self.assertTrue(any(row.get('request_seq')==drive_seq and row.get('stage')=='rover'
                                and row.get('accepted') is True for row in self.usb.responses))


class ManualWireTests(unittest.TestCase):
    def test_new_mode_roundtrips_and_legacy_shapes_remain_guarded(self):
        compact=_motion(dict(motion_mode='manual_rc',manual_throttle_limit=.5))
        self.assertEqual(len(compact),18)
        self.assertEqual(_unmotion(compact)['motion_mode'],'manual_rc')
        for length in (16,17):
            decoded=_unmotion(compact[:length])
            self.assertEqual(decoded['motion_mode'],'hazard_range_guarded')
            self.assertEqual(decoded['manual_throttle_limit'],.2 if length==16 else .5)
        for flag in (-1,2,True,None):
            bad=list(compact);bad[17]=flag
            with self.subTest(flag=flag),self.assertRaises(ValueError):_unmotion(bad)

    def test_rc_ack_packet_is_authenticated_and_fits_radio_limit(self):
        key=b'0123456789abcdef0123456789abcdef'
        packet=encode_packet('ack',b'rover123',b'gateway1',2147483646,
                             dict(seq=2147483646,accepted=True,motion=dict(motion_mode='manual_rc')),key)
        self.assertLessEqual(len(packet),250)
        self.assertEqual(decode_packet(packet,key,b'gateway1')['data']['motion']['motion_mode'],'manual_rc')


if __name__=='__main__':unittest.main()

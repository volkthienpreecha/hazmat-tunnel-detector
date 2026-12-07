"""RC commands cross the real USB/radio boundary without sensor authority."""
import copy
import unittest

from hardware_fakes import Clock, FakeMachine
import rover_fakes as gateway_fixtures
from firmware.shared.control import Motion, configured_motion_mode
from firmware.shared.rover import RoverHardware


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


if __name__=='__main__':unittest.main()

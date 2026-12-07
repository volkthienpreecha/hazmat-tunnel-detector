import unittest
from hardware_fakes import FakeMachine,Clock
from rover_fakes import rover_config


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

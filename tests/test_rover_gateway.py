import copy
import unittest
from hardware_fakes import FakeMachine,Clock
from rover_fakes import rover_config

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

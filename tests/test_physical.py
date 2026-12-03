import unittest
from hardware_fakes import FakeMachine, Clock, config
from firmware.shared.actuators import MotorBank, ServoOutput, FanOutput
from firmware.shared.hardware import Hardware, validate_config
from firmware.shared.boards import validate_pins


class PhysicalTests(unittest.TestCase):
    def test_failed_pwm_stop_clears_directions_detaches_and_latches(self):
        machine = FakeMachine(); motors = MotorBank(config(), machine)
        motors.request(.2, 0); machine.pwms[5].broken_duty = True
        motors.stop(100)
        self.assertEqual(machine.pwms[5].duty, 0)
        self.assertTrue(machine.pwms[5].detached)
        self.assertEqual((machine.pins[9].level, machine.pins[10].level), (0, 0))
        self.assertEqual(machine.pwms[6].duty, 0)
        with self.assertRaises(OSError): motors.request(.2, 200)

    def test_invalid_sensor_settings_fail_before_actuator_setup(self):
        for changes in (dict(shunt_ohms=0), dict(shunt_ohms=True),
                        dict(imu_address=True), dict(power_address=128)):
            with self.subTest(changes=changes):
                c = config(); c.update(changes); machine = FakeMachine()
                with self.assertRaises(ValueError): Hardware(c, machine=machine, clock=Clock())
                self.assertEqual(machine.events, [])

    def test_boot_disabled_and_independent_motor_inversion_and_limit(self):
        machine = FakeMachine(); c = config()
        c.update(motor_right_inverted=True, motor_left_pwm_limit=.15)
        motors = MotorBank(c, machine)
        self.assertTrue(all(p.duty == 0 for p in machine.pwms.values()))
        motors.request(.4, 0)
        self.assertEqual((machine.pins[9].level, machine.pins[10].level), (1, 0))
        self.assertEqual((machine.pins[11].level, machine.pins[12].level), (0, 1))
        self.assertEqual(machine.pwms[5].duty, int(.15 * 65535))
        self.assertEqual(machine.pwms[6].duty, int(.4 * 65535))
        self.assertEqual(machine.pwms[5].freq, 1000)

    def test_reversal_is_nonblocking_and_stop_does_not_bypass_dead_time(self):
        machine = FakeMachine(); motors = MotorBank(config(), machine)
        motors.request(.2, 0); motors.stop(10); motors.request(-.2, 20)
        self.assertEqual(machine.pwms[5].duty, 0)
        motors.request(-.2, 109); self.assertEqual(machine.pwms[5].duty, 0)
        motors.request(-.2, 110); self.assertGreater(machine.pwms[5].duty, 0)
        self.assertEqual((machine.pins[9].level, machine.pins[10].level), (0, 1))
        for index, event in enumerate(machine.events):
            if event == ('pin', 10, 1):
                self.assertIn(('pwm', 5, 0), machine.events[:index])

    def test_reversal_across_rollover(self):
        machine = FakeMachine(); motors = MotorBank(config(), machine)
        motors.request(.2, (1 << 30) - 50)
        motors.request(-.2, (1 << 30) - 10)
        motors.request(-.2, 89); self.assertEqual(machine.pwms[5].duty, 0)
        motors.request(-.2, 90); self.assertGreater(machine.pwms[5].duty, 0)

    def test_motor_initialization_failure_leaves_both_enable_pins_low(self):
        machine = FakeMachine(); machine.fail_pwm_at = 2
        with self.assertRaises(OSError): MotorBank(config(), machine)
        self.assertEqual((machine.pins[5].level, machine.pins[6].level), (0, 0))
        self.assertEqual(machine.pwms[5].duty, 0)

    def test_servo_asymmetric_inverted_calibration_and_clamping(self):
        machine = FakeMachine(); c = config()
        c.update(servo_min_us=1400, servo_center_us=1500, servo_max_us=1650, servo_inverted=True)
        servo = ServoOutput(c, machine)
        self.assertEqual(machine.pwms[18].duty, 0)
        self.assertEqual(servo.set(1), 1400)
        self.assertEqual(servo.set(-1), 1650)
        self.assertEqual(servo.set_us(3000), 1650)
        self.assertEqual(servo.set_us(500), 1400)
        self.assertEqual(machine.pwms[18].freq, 50)

    def test_fan_polarity(self):
        for active_high in (True, False):
            machine = FakeMachine(); c = config('hazard'); c['fan_active_high'] = active_high
            fan = FanOutput(c, machine)
            fan.set(True); self.assertEqual(machine.pins[9].level, int(active_high))
            fan.set(False); self.assertEqual(machine.pins[9].level, int(not active_high))

    def test_gpio_profiles_reserve_usb_buttons_display_and_adc2(self):
        for reverse in (False, True):
            c = config(reverse=reverse); validate_config(c)
            for gpio in (0, 13, 19, 20, 26, 33, 35, 36, 37, 45, 48):
                c = config(reverse=reverse); c['pins']['servo'] = gpio
                with self.subTest(reverse=reverse, gpio=gpio), self.assertRaises(ValueError): validate_config(c)
            c = config('hazard', reverse); c['pins']['gas_adc'] = 18
            with self.assertRaises(ValueError): validate_config(c)
            c = config('hazard', reverse); c['pins']['fan'] = 4 if reverse else 41
            with self.assertRaises(ValueError): validate_config(c)

    def test_invalid_settings_and_display_conflicts(self):
        changes = [dict(servo_min_us=1550), dict(servo_max_us=1490),
                   dict(motor_left_pwm_limit=True), dict(motor_right_inverted='false'),
                   dict(motor_reversal_dead_ms=-1), dict(fan_active_high=None),
                   dict(gas_warning_raw=45000, gas_danger_raw=30000)]
        for change in changes:
            c = config('hazard' if 'fan_active_high' in change or 'gas_warning_raw' in change else 'motion'); c.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError): validate_config(c)
        c = config('hazard'); c['display'] = dict(enabled=True, sck=5)
        with self.assertRaises(ValueError): validate_config(c)

    def test_subset_does_not_require_unrelated_sensors(self):
        c = config(); c['pins'] = {'servo': 18}
        validate_pins(c, ('servo',))
        with self.assertRaises(ValueError): validate_config(c)

    def test_sensor_initialization_failure_stops_created_actuators(self):
        machine = FakeMachine(); machine.fail_i2c = True
        with self.assertRaises(OSError): Hardware(config(), machine=machine, clock=Clock())
        self.assertEqual(machine.pwms[5].duty, 0)
        self.assertEqual(machine.pwms[6].duty, 0)

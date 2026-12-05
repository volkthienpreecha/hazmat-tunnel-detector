"""Finite, physically confirmed actuator tests for the final dual-channel rover."""
import copy
import json
import pathlib
import unittest

from hardware_fakes import Clock, FakeMachine


ROOT = pathlib.Path(__file__).resolve().parents[1]


def bench_config():
    c = json.loads((ROOT / 'firmware/configs/adafruit_feather_esp32s3_tft.rover.json').read_text())
    c.update(rover_mode='bench', hardware_confirmed=False, bench_confirmed=False,
             motor_driver='TB6612FNG', motor_layout='dual_channel',
             motor_standby_mode='hardwired_high', motor_reversal_dead_ms=100,
             fan_installed=True, fan_powered=True)
    c.pop('motor_inverted', None); c.pop('motor_pwm_limit', None)
    c['radio'] = dict(peer_mac='020000000002', pmk='11' * 16, lmk='22' * 16,
                      auth_key='33' * 32, channel=6)
    c['display']['enabled'] = False
    c['pins'] = dict(gas_adc=5, temp_onewire=6, fan=9, trig=11, echo=12,
                     motor_left_pwm=16, motor_left_a=17, motor_left_b=18,
                     motor_right_pwm=8, motor_right_a=14, motor_right_b=15, servo=35)
    return c


class ObserveClock(Clock):
    def __init__(self, machine):
        super().__init__(); self.machine = machine; self.samples = []

    def sleep_ms(self, ms):
        self.samples.append((self.now, ms,
                             {g: p.level for g, p in self.machine.pins.items()},
                             {g: (p.freq, p.duty) for g, p in self.machine.pwms.items()}))
        super().sleep_ms(ms)


class RoverBringupTests(unittest.TestCase):
    def helper(self, c=None, machine=None, clock=None):
        from firmware.bringup.rover_test import RoverTest
        return RoverTest(bench_config() if c is None else c,
                         FakeMachine() if machine is None else machine,
                         Clock() if clock is None else clock)

    def test_constructor_is_inert_and_snapshots_validated_config(self):
        c = bench_config(); before = copy.deepcopy(c); machine = FakeMachine()
        test = self.helper(c, machine)
        self.assertEqual(machine.events, []); self.assertEqual(c, before)
        c['pins']['fan'] = 18; c['fan_active_high'] = False
        test.fan(1, confirmed=True)
        self.assertEqual(set(machine.pins), {9})
        self.assertIn(('pin', 9, 1), machine.events)
        self.assertFalse(test.c['hardware_confirmed']); self.assertFalse(test.c['bench_confirmed'])

    def test_unsafe_profiles_rejected_before_gpio(self):
        for change in (dict(rover_mode='production'), dict(rover_mode='fan_test'),
                       dict(hardware_confirmed=True), dict(bench_confirmed=True),
                       dict(motor_standby_mode='gpio'), dict(motor_layout='single_channel_parallel')):
            c = bench_config(); c.update(change); machine = FakeMachine()
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.helper(c, machine)
            self.assertEqual(machine.events, [])
        c = bench_config(); c['pins']['motor_left_a'] = 14; machine = FakeMachine()
        with self.assertRaises(ValueError): self.helper(c, machine)
        self.assertEqual(machine.events, [])

    def test_each_invocation_needs_explicit_physical_confirmation(self):
        machine = FakeMachine(); test = self.helper(machine=machine)
        for method, args in ((test.fan, (1,)), (test.servo, (1500, 1)), (test.motor, ('left', .15, 1))):
            with self.assertRaises(ValueError): method(*args)
            with self.assertRaises(ValueError): method(*args, confirmed=1)
        self.assertEqual(machine.events, [])
        test.fan(1, confirmed=True); before = list(machine.events)
        with self.assertRaises(ValueError): test.fan(1)
        self.assertEqual(machine.events, before)

    def test_fan_only_touches_gpio9_and_expires_at_one_second(self):
        machine = FakeMachine(); clock = ObserveClock(machine)
        test = self.helper(machine=machine, clock=clock); test.fan(confirmed=True)
        self.assertEqual(set(machine.pins), {9}); self.assertEqual(machine.pwms, {})
        self.assertEqual(machine.events[0], ('pin', 9, 0))
        self.assertTrue(all(sample[2][9] == 1 for sample in clock.samples))
        self.assertEqual(clock.now, 1000); self.assertEqual(machine.pins[9].level, 0)

    def test_fan_requires_installed_and_powered_before_gpio(self):
        for key in ('fan_installed', 'fan_powered'):
            for value in (False, None, 1):
                c = bench_config(); c[key] = value; machine = FakeMachine()
                if key == 'fan_installed' and value is not False:
                    with self.assertRaises(ValueError): self.helper(c, machine)
                else:
                    test = self.helper(c, machine)
                    with self.assertRaises(ValueError): test.fan(1, confirmed=True)
                self.assertEqual(machine.events, [])

    def test_servo_only_touches_gpio35_at_50hz_with_zero_initial_duty(self):
        for pulse, duty in ((1400, 4587), (1500, 4915), (1600, 5242)):
            machine = FakeMachine(); clock = ObserveClock(machine)
            test = self.helper(machine=machine, clock=clock)
            test.servo(pulse, 21, confirmed=True)
            self.assertEqual(set(machine.pins), {35})
            self.assertEqual(machine.events[0], ('pwm', 35, 0))
            self.assertTrue(all(sample[3][35] == (50, duty) for sample in clock.samples))
            self.assertEqual(clock.now, 21); self.assertEqual(machine.pwms[35].duty, 0)

    def test_motor_initializes_both_channels_low_but_only_selected_channel_runs(self):
        for selected, active, inactive in (('left', 16, 8), ('right', 8, 16)):
            machine = FakeMachine(); clock = ObserveClock(machine)
            test = self.helper(machine=machine, clock=clock)
            test.motor(selected, confirmed=True)
            self.assertEqual(set(machine.pins), {16, 17, 18, 8, 14, 15})
            self.assertEqual(machine.events[:2], [('pin', 16, 0), ('pin', 8, 0)])
            self.assertTrue(all(sample[3][active][1] == 9830 and sample[3][inactive][1] == 0
                                for sample in clock.samples))
            self.assertEqual(clock.now, 250)
            self.assertTrue(all(p.duty == 0 for p in machine.pwms.values()))
            self.assertTrue(all(p.level == 0 for p in machine.pins.values()))

    def test_opposite_motor_pulse_keeps_adapter_and_waits_100ms_after_stop(self):
        machine = FakeMachine(); clock = ObserveClock(machine)
        test = self.helper(machine=machine, clock=clock)
        test.motor('left', .2, 20, confirmed=True); pwm = machine.pwms[16]; other = machine.pwms[8]
        clock.samples.clear(); test.motor('left', -.2, 150, confirmed=True)
        self.assertIs(machine.pwms[16], pwm)
        self.assertIs(machine.pwms[8], other)
        before = [sample for sample in clock.samples if sample[0] < 120]
        after = [sample for sample in clock.samples if sample[0] >= 120]
        self.assertTrue(before); self.assertTrue(after)
        self.assertTrue(all(sample[3][16][1] == 0 for sample in before))
        self.assertTrue(all(sample[3][16][1] == 13107 and sample[2][17] == 0 and sample[2][18] == 1
                            for sample in after))
        self.assertTrue(all(sample[1] <= 10 for sample in clock.samples))

    def test_invalid_pulse_arguments_fail_before_any_gpio(self):
        cases = (('fan', (0,)), ('fan', (1001,)), ('fan', (True,)),
                 ('servo', (1499, 20)), ('servo', (1500, 1001)), ('servo', (1500, 0)),
                 ('motor', ('both', .1, 20)), ('motor', ('drive', .1, 20)),
                 ('motor', ('left', .201, 20)), ('motor', ('right', -.201, 20)),
                 ('motor', ('left', True, 20)), ('motor', ('left', float('nan'), 20)),
                 ('motor', ('left', .15, 501)), ('motor', ('left', .15, 0)))
        for method, args in cases:
            machine = FakeMachine(); test = self.helper(machine=machine)
            with self.subTest(method=method, args=args), self.assertRaises(ValueError):
                getattr(test, method)(*args, confirmed=True)
            self.assertEqual(machine.events, [])

    def test_interrupt_stops_created_outputs_and_latches_future_pulses(self):
        class InterruptClock(Clock):
            def sleep_ms(self, ms): raise KeyboardInterrupt()
        for method, args in (('fan', (20,)), ('servo', (1500, 20)), ('motor', ('left', .15, 20))):
            machine = FakeMachine(); test = self.helper(machine=machine, clock=InterruptClock())
            with self.assertRaises(KeyboardInterrupt): getattr(test, method)(*args, confirmed=True)
            self.assertTrue(all(p.level == 0 for p in machine.pins.values()))
            self.assertTrue(all(p.duty == 0 for p in machine.pwms.values()))
            before = list(machine.events)
            with self.assertRaises(OSError): test.fan(1, confirmed=True)
            self.assertEqual(machine.events, before)

    def test_cleanup_attempts_every_created_output_after_one_stop_fails(self):
        machine = FakeMachine(); test = self.helper(machine=machine)
        test.motor('right', .1, 1, confirmed=True); test.fan(1, confirmed=True)
        test.servo(1500, 1, confirmed=True)
        machine.pwms[35].broken_duty = True
        machine.pwms[8].duty = 100; machine.pins[9].level = 1
        with self.assertRaises(OSError): test.stop()
        self.assertTrue(machine.pwms[35].detached)
        self.assertEqual(machine.pwms[8].duty, 0); self.assertEqual(machine.pins[9].level, 0)
        before = list(machine.events)
        with self.assertRaises(OSError): test.motor('left', confirmed=True)
        self.assertEqual(machine.events, before)

    def test_motor_setup_failure_cleans_partial_bank_and_latches(self):
        machine = FakeMachine(); machine.fail_pwm_at = 2
        test = self.helper(machine=machine)
        with self.assertRaises(OSError): test.motor('left', confirmed=True)
        self.assertTrue(all(p.level == 0 for p in machine.pins.values()))
        self.assertTrue(all(p.duty == 0 for p in machine.pwms.values()))
        with self.assertRaises(OSError): test.fan(1, confirmed=True)
        self.assertNotIn(9, machine.pins)

    def test_active_low_fan_and_failed_off_write_return_to_inactive_and_latch(self):
        c = bench_config(); c['fan_active_high'] = False; machine = FakeMachine()
        class FailOffClock(Clock):
            def sleep_ms(clock, ms):
                pin = machine.pins[9]; original = pin.value
                def fail_once(value=None):
                    pin.value = original
                    if value == 1: raise OSError('fan off write failed')
                    return original(value)
                pin.value = fail_once
                super().sleep_ms(ms)
        test = self.helper(c, machine, FailOffClock())
        with self.assertRaises(OSError): test.fan(1, confirmed=True)
        self.assertEqual(machine.events[0], ('pin', 9, 1))
        self.assertIn(('pin', 9, 0), machine.events)
        self.assertEqual(machine.pins[9].level, 1)
        before = list(machine.events)
        with self.assertRaises(OSError): test.servo(confirmed=True)
        self.assertEqual(machine.events, before)

    def test_servo_setup_failure_leaves_selected_pin_inactive_and_latches(self):
        machine = FakeMachine(); machine.fail_pwm_at = 1
        test = self.helper(machine=machine)
        with self.assertRaises(OSError): test.servo(confirmed=True)
        self.assertEqual(set(machine.pins), {35})
        self.assertEqual(machine.pins[35].level, 0)
        with self.assertRaises(OSError): test.motor('right', confirmed=True)

    def test_motor_fault_stops_both_channels_and_prevents_another_pulse(self):
        machine = FakeMachine(); clock = ObserveClock(machine)
        test = self.helper(machine=machine, clock=clock)
        test.motor('left', .1, 1, confirmed=True)
        machine.pwms[16].broken_duty = True
        with self.assertRaises(OSError): test.motor('right', confirmed=True)
        self.assertTrue(machine.pwms[16].detached)
        self.assertEqual(machine.pwms[8].duty, 0)
        self.assertTrue(all(p.level == 0 for p in machine.pins.values()))
        with self.assertRaises(OSError): test.fan(1, confirmed=True)
        self.assertNotIn(9, machine.pins)


if __name__ == '__main__': unittest.main()

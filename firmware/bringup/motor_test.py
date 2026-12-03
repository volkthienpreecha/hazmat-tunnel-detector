"""REPL: test=MotorTest(); test.pulse('left', .15, 300); test.stop()."""
from .common import environment, confirm, duration, number, elapsed, MotorBank


class MotorTest:
    def __init__(self, c=None, machine=None, clock=None):
        c, machine, self.clock = environment(c, machine, clock)
        names = tuple('motor_' + side + '_' + suffix for side in ('left', 'right') for suffix in ('pwm', 'a', 'b'))
        if c.get('motor_driver', 'L298N') == 'TB6612FNG': names += ('motor_standby',)
        confirm(c, names); self.motors = MotorBank(c, machine)

    def stop(self):
        self.motors.stop(self.clock.ticks_ms())
        if self.motors.faulted: raise OSError('motor output fault latched; check driver and restart')

    def pulse(self, side, throttle=.15, duration_ms=300):
        self.stop()
        if side not in ('left', 'right', 'both'): raise ValueError('select left, right or both')
        if not number(throttle, -.2, .2): raise ValueError('bench throttle must be within +/-0.2')
        duration(duration_ms)
        start = self.clock.ticks_ms()
        try:
            while elapsed(self.clock.ticks_ms(), start) < duration_ms:
                self.motors.request(throttle, self.clock.ticks_ms(), None if side == 'both' else side)
                self.clock.sleep_ms(10)
        finally: self.stop()

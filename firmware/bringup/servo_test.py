"""REPL: test=ServoTest(); test.center(); test.adjust(5); test.stop()."""
from .common import environment, confirm, ServoOutput


class ServoTest:
    def __init__(self, c=None, machine=None, clock=None):
        c, machine, _ = environment(c, machine, clock)
        confirm(c, ('servo',)); self.servo = ServoOutput(c, machine)
        self.current_us = self.servo.center

    def center(self):
        try: self.current_us = self.servo.set_us(self.servo.center); return self.current_us
        except BaseException: self.stop(); raise

    def adjust(self, delta_us):
        if type(delta_us) is not int or not -20 <= delta_us <= 20: raise ValueError('use adjustments of at most 20us')
        try: self.current_us = self.servo.set_us(self.current_us + delta_us); return self.current_us
        except BaseException: self.stop(); raise

    def settings(self):
        return dict(servo_min_us=self.servo.low, servo_center_us=self.servo.center,
                    servo_max_us=self.servo.high, current_us=self.current_us)

    def stop(self): self.servo.off()

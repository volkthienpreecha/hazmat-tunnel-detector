"""REPL: test=FanTest(); test.on(1000); test.off(). No speed PWM."""
from .common import environment, confirm, duration, FanOutput


class FanTest:
    def __init__(self, c=None, machine=None, clock=None):
        c, machine, self.clock = environment(c, machine, clock)
        if c.get('fan_installed') is not True or c.get('fan_powered') is not True:
            raise ValueError('confirm fan installed and powered before testing')
        confirm(c, ('fan',)); self.fan = FanOutput(c, machine)

    def on(self, duration_ms=1000):
        duration(duration_ms, 5000)
        try: self.fan.set(True); self.clock.sleep_ms(duration_ms)
        finally: self.off()

    def off(self): self.fan.set(False)

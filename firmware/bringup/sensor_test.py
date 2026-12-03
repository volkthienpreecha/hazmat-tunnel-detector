"""REPL: test=SensorTest(); test.read('gas') or another individual sensor."""
from .common import environment, SensorReader


class SensorTest:
    def __init__(self, c=None, machine=None, clock=None):
        c, machine, clock = environment(c, machine, clock)
        self.sensors = SensorReader(c, machine, clock)

    def read(self, name):
        value = self.sensors.read(name); print(value); return value

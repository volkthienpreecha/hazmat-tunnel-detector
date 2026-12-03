"""Explicit bounded onboard-red-LED test; no fan/motor/servo activity."""
from .common import environment, validate_pins


def blink(c=None, count=3, machine=None, clock=None):
    c, machine, clock = environment(c, machine, clock)
    if type(count) is not int or not 1 <= count <= 10: raise ValueError('count must be 1..10')
    selected = dict(c, pins=dict(c.get('pins', {}), led=13))
    validate_pins(selected, ('led',)); pin = machine.Pin(13, machine.Pin.OUT, value=0)
    try:
        for _ in range(count):
            pin.value(1); clock.sleep_ms(150); pin.value(0); clock.sleep_ms(150)
    finally: pin.value(0)

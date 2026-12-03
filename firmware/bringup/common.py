try:
    from shared.boards import validate_pins
    from shared.actuators import MotorBank, ServoOutput, FanOutput, motor_pin_names
    from shared.sensors import SensorReader
    from shared.runtime import load_config, Peer
    from shared.control import number, elapsed
except ImportError:
    from firmware.shared.boards import validate_pins
    from firmware.shared.actuators import MotorBank, ServoOutput, FanOutput, motor_pin_names
    from firmware.shared.sensors import SensorReader
    from firmware.shared.runtime import load_config, Peer
    from firmware.shared.control import number, elapsed


def environment(c=None, machine=None, clock=None):
    if c is None: c = load_config()
    if machine is None: import machine
    if clock is None: import time as clock
    return c, machine, clock


def confirm(c, names):
    if c.get('bench_confirmed') is not True:
        raise ValueError('confirm selected bench wiring and set bench_confirmed true first')
    validate_pins(c, names)


def duration(ms, maximum=2000):
    if type(ms) is not int or not 1 <= ms <= maximum: raise ValueError('invalid bounded test duration')
    return ms

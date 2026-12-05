"""Finite REPL bench pulses; confirm the physical setup for EACH invocation.

RoverTest() is inert. With the rover lifted/secured and the selected supply
and load checked, call e.g. test.motor('left', confirmed=True). Persistent
hardware/bench flags stay false; no test runs automatically on import.
"""
from .common import environment, duration, number, elapsed, MotorBank, ServoOutput, FanOutput
try:
    from shared.rover import validate_rover
except ImportError:
    from firmware.shared.rover import validate_rover


def _snapshot(value):
    if isinstance(value, dict): return {key: _snapshot(item) for key, item in value.items()}
    if isinstance(value, list): return [_snapshot(item) for item in value]
    if isinstance(value, tuple): return tuple(_snapshot(item) for item in value)
    return value


class RoverTest:
    def __init__(self, c=None, machine=None, clock=None):
        c, self.machine, self.clock = environment(c, machine, clock)
        self.c = _snapshot(c)
        validate_rover(self.c)
        if (self.c.get('rover_mode') != 'bench' or
                self.c.get('hardware_confirmed') is not False or
                self.c.get('bench_confirmed') is not False or
                self.c.get('motor_layout') != 'dual_channel' or
                self.c.get('motor_standby_mode') != 'hardwired_high' or
                self.c.get('display', {}).get('enabled') is not False or
                self.c.get('motor_reversal_dead_ms', 100) < 100):
            raise ValueError('use the unconfirmed final dual-channel rover bench profile')
        self._motors = self._servo = self._fan = None
        self.failed = False

    def _ready(self, confirmed):
        if confirmed is not True:
            raise ValueError('physically confirm this individual actuator test with confirmed=True')
        if self.failed: raise OSError('rover bench fault latched; inspect hardware and restart')

    def stop(self):
        """Attempt every existing output even if a previous stop fails."""
        failed = False
        if self._motors is not None:
            try:
                self._motors.stop(self.clock.ticks_ms())
                if self._motors.faulted: failed = True
            except BaseException: failed = True
        if self._servo is not None:
            try: self._servo.off()
            except BaseException:
                failed = True
                try: self._servo.pwm.deinit()
                except BaseException: pass
                try: self.machine.Pin(self.c['pins']['servo'], self.machine.Pin.OUT, value=0)
                except BaseException: pass
        if self._fan is not None:
            try: self._fan.set(False)
            except BaseException:
                failed = True
                try:
                    self.machine.Pin(self.c['pins']['fan'], self.machine.Pin.OUT,
                                     value=int(not self.c['fan_active_high']))
                except BaseException: pass
        if failed:
            self.failed = True
            raise OSError('rover bench cleanup fault; disconnect power and inspect hardware')

    def _pulse(self, kind, ms, value=None, channel=None):
        interrupted = False
        try:
            if kind == 'fan':
                if self._fan is None: self._fan = FanOutput(self.c, self.machine)
                self._fan.set(True)
            elif kind == 'servo':
                if self._servo is None: self._servo = ServoOutput(self.c, self.machine)
                self._servo.set_us(value)
            else:
                # Keep this adapter between calls: it owns reversal history.
                if self._motors is None: self._motors = MotorBank(self.c, self.machine)
            started = self.clock.ticks_ms()
            while elapsed(self.clock.ticks_ms(), started) < ms:
                if kind == 'motor':
                    self._motors.request(value, self.clock.ticks_ms(), side=channel)
                remaining = ms - elapsed(self.clock.ticks_ms(), started)
                if remaining > 0: self.clock.sleep_ms(min(10, remaining))
        except BaseException:
            self.failed = True
            interrupted = True
            raise
        finally:
            try: self.stop()
            except BaseException:
                # Preserve the initiating exception, including KeyboardInterrupt.
                if not interrupted: raise

    def fan(self, duration_ms=1000, confirmed=False):
        self._ready(confirmed); duration(duration_ms, 1000)
        if self.c.get('fan_installed') is not True or self.c.get('fan_powered') is not True:
            raise ValueError('confirm fan installed and powered before testing')
        self._pulse('fan', duration_ms)

    def servo(self, pulse_us=1500, duration_ms=500, confirmed=False):
        self._ready(confirmed); duration(duration_ms, 1000)
        if type(pulse_us) is not int or pulse_us not in (1400, 1500, 1600):
            raise ValueError('servo bench pulse must be 1400/1500/1600us')
        self._pulse('servo', duration_ms, pulse_us)

    def motor(self, channel, throttle=.15, duration_ms=250, confirmed=False):
        self._ready(confirmed); duration(duration_ms, 500)
        if channel not in ('left', 'right'): raise ValueError('select left or right only')
        if not number(throttle, -.2, .2): raise ValueError('motor bench throttle must be within +/-20%')
        self._pulse('motor', duration_ms, throttle, channel)

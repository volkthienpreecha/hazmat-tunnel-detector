"""L298N, MG90S and switched fan adapters. Importing never touches hardware."""
from .control import number, elapsed


def validate_motors(c):
    for side in ('left', 'right'):
        if type(c.get('motor_' + side + '_inverted', False)) is not bool:
            raise ValueError('motor polarity must be boolean')
        if not number(c.get('motor_' + side + '_pwm_limit', .5), .01, .5):
            raise ValueError('motor PWM limit must be .01..0.5')
    dead = c.get('motor_reversal_dead_ms', 100)
    if type(dead) is not int or not 0 <= dead <= 1000: raise ValueError('invalid reversal dead time')


def validate_servo(c):
    low, center, high = (c.get('servo_' + k + '_us', v) for k, v in
                         (('min', 1400), ('center', 1500), ('max', 1600)))
    if not all(type(v) is int for v in (low, center, high)) or not 500 <= low < center < high <= 2500:
        raise ValueError('servo limits must satisfy 500 <= min < center < max <= 2500')
    if type(c.get('servo_inverted', False)) is not bool: raise ValueError('servo inversion must be boolean')


def validate_actuators(c):
    if c.get('role') == 'motion': validate_motors(c); validate_servo(c)
    elif type(c.get('fan_active_high')) is not bool:
        raise ValueError('confirm MOSFET polarity: fan_active_high must be boolean')


class MotorChannel:
    def __init__(self, pwm, a, b, inverted=False, limit=.5, dead_ms=100):
        self.pwm, self.a, self.b = pwm, a, b
        self.inverted, self.limit, self.dead_ms = inverted, limit, dead_ms
        self.sign = 0; self.last_sign = 0; self.off_at = None

    def stop(self, now):
        self.pwm.duty_u16(0)
        self.a.value(0); self.b.value(0)
        if self.sign: self.off_at = now
        self.sign = 0

    def request(self, throttle, now):
        if not number(throttle, -1, 1):
            self.stop(now); raise ValueError('invalid motor throttle')
        duty = min(abs(throttle), self.limit)
        sign = (1 if throttle > 0 else -1) if throttle else 0
        if self.inverted: sign = -sign
        if not sign: self.stop(now); return
        if self.sign and sign != self.sign: self.stop(now)
        if self.last_sign and sign != self.last_sign and self.off_at is not None:
            if elapsed(now, self.off_at) < self.dead_ms: return
        if sign != self.sign:
            self.pwm.duty_u16(0)
            self.a.value(sign > 0); self.b.value(sign < 0)
        self.pwm.duty_u16(int(duty * 65535))
        self.sign = sign; self.last_sign = sign


class MotorBank:
    def __init__(self, c, machine):
        validate_motors(c)
        self.channels = {}; self.enables = []; self.pwms = []
        pins = c['pins']; P = machine.Pin
        try:
            # Both EN pins are driven low before either channel is configured.
            for side in ('left', 'right'):
                self.enables.append(P(pins['motor_' + side + '_pwm'], P.OUT, value=0))
            for index, side in enumerate(('left', 'right')):
                a = P(pins['motor_' + side + '_a'], P.OUT, value=0)
                b = P(pins['motor_' + side + '_b'], P.OUT, value=0)
                pwm = machine.PWM(self.enables[index], freq=1000, duty_u16=0)
                self.pwms.append(pwm)
                self.channels[side] = MotorChannel(pwm, a, b,
                    c.get('motor_' + side + '_inverted', False),
                    c.get('motor_' + side + '_pwm_limit', .5), c.get('motor_reversal_dead_ms', 100))
        except BaseException:
            self.stop(0); raise

    def request(self, throttle, now, side=None):
        if side is not None and side not in self.channels: raise ValueError('select left or right motor')
        try:
            for name, channel in self.channels.items():
                channel.request(throttle if side is None or name == side else 0, now)
        except BaseException:
            self.stop(now); raise

    def stop(self, now):
        # Attempt every enable, even if one peripheral has failed.
        for channel in self.channels.values():
            try: channel.stop(now)
            except Exception: pass
        for pwm in self.pwms:
            try: pwm.duty_u16(0)
            except Exception: pass
        for enable in self.enables:
            try: enable.value(0)
            except Exception: pass


class ServoOutput:
    def __init__(self, c, machine):
        validate_servo(c)
        self.low = c.get('servo_min_us', 1400); self.center = c.get('servo_center_us', 1500)
        self.high = c.get('servo_max_us', 1600); self.inverted = c.get('servo_inverted', False)
        self.pwm = machine.PWM(machine.Pin(c['pins']['servo']), freq=50, duty_u16=0)

    def set_us(self, pulse):
        if not number(pulse, 0, 10000): raise ValueError('invalid servo pulse')
        pulse = max(self.low, min(self.high, int(pulse)))
        self.pwm.duty_u16(int(pulse / 20000 * 65535))
        return pulse

    def set(self, steering):
        if not number(steering, -1, 1): raise ValueError('invalid steering')
        if self.inverted: steering = -steering
        span = self.center - self.low if steering < 0 else self.high - self.center
        return self.set_us(self.center + steering * span)

    def off(self): self.pwm.duty_u16(0)


class FanOutput:
    def __init__(self, c, machine):
        if type(c.get('fan_active_high')) is not bool: raise ValueError('confirm fan trigger polarity first')
        self.active_high = c['fan_active_high']
        self.pin = machine.Pin(c['pins']['fan'], machine.Pin.OUT, value=int(not self.active_high))

    def set(self, on):
        if type(on) is not bool: raise ValueError('fan command must be boolean')
        self.pin.value(int(on == self.active_high))

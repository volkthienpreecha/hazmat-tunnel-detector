"""Small deterministic MicroPython interfaces for adapter tests."""
import struct


class Clock:
    def __init__(self, now=0): self.now = now
    def ticks_ms(self): return self.now % (1 << 30)
    def sleep_ms(self, ms): self.now += ms
    def sleep_us(self, us): pass


class PinFactory:
    OUT, IN = 1, 0
    def __init__(self, machine): self.machine = machine
    def __call__(self, gpio, mode=None, value=None):
        machine = self.machine
        if gpio not in machine.pins:
            machine.pins[gpio] = FakePin(machine, gpio)
        pin = machine.pins[gpio]
        if value is not None: pin.value(value)
        return pin


class FakePin:
    def __init__(self, machine, gpio): self.machine, self.gpio, self.level = machine, gpio, 0
    def value(self, value=None):
        if value is None: return self.level
        self.level = int(bool(value)); self.machine.events.append(('pin', self.gpio, self.level))


class FakePWM:
    def __init__(self, machine, pin, freq, duty_u16):
        self.machine, self.pin, self.freq, self.duty = machine, pin, freq, duty_u16
        self.broken_duty = False; self.detached = False
        machine.events.append(('pwm', pin.gpio, duty_u16))
    def duty_u16(self, value):
        if self.broken_duty: raise OSError('PWM setter failed')
        self.duty = value; self.machine.events.append(('pwm', self.pin.gpio, value))
    def deinit(self):
        self.duty = 0; self.detached = True; self.machine.events.append(('deinit', self.pin.gpio, 0))


class FakeMachine:
    def __init__(self):
        self.events, self.pins, self.pwms = [], {}, {}
        self.Pin = PinFactory(self); self.fail_pwm_at = None; self.fail_i2c = False
        self.adc_raw = 12000; self.adc_uv = 750000
        owner = self
        class ADC:
            ATTN_11DB = 3
            def __init__(self, pin): self.pin = pin
            def atten(self, value): pass
            def read_u16(self): return owner.adc_raw
            def read_uv(self): return owner.adc_uv
        self.ADC = ADC
    def PWM(self, pin, freq, duty_u16=0):
        if len(self.pwms) + 1 == self.fail_pwm_at: raise OSError('PWM setup failure')
        value = FakePWM(self, pin, freq, duty_u16); self.pwms[pin.gpio] = value; return value
    def I2C(self, *args, **kwargs):
        if self.fail_i2c: raise OSError('missing I2C')
        return self
    def readfrom_mem(self, address, register, length):
        if register == 0x0f: return b'\x6c'
        if register == 0x28: return struct.pack('<hhh', 0, 0, 16384)
        if register == 0x22: return b'\0' * 6
        if register == 2: return struct.pack('>H', 16000)
        if register == 1: return struct.pack('>H', 1000)
        return b'\0' * length
    def writeto_mem(self, *args): pass
    def time_pulse_us(self, *args): return 5800


def config(role='motion', reverse=False):
    pins = dict(uart_tx=39 if reverse else 1, uart_rx=38 if reverse else 2,
                sda=3 if reverse else 42, scl=4 if reverse else 41,
                i2c_power=7 if reverse else 21,
                motor_left_pwm=5, motor_left_a=9, motor_left_b=10,
                motor_right_pwm=6, motor_right_a=11, motor_right_b=12,
                servo=18, trig=17, echo=16)
    if role == 'hazard':
        pins = dict(uart_tx=pins['uart_tx'], uart_rx=pins['uart_rx'], gas_adc=5, temp_adc=6, fan=9)
    return dict(role=role, board='adafruit_feather_esp32s3_'+('reverse_tft' if reverse else 'tft'),
                hardware_confirmed=True, bench_confirmed=True, pins=pins,
                temperature_model='TMP36', gas_warmup_ms=0, gas_adc_scale=1,
                fan_active_high=True, display={'enabled': False})

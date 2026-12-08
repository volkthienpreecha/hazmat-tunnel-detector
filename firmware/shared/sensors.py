"""Independent real sensor reads. No machine imports or GPIO activity at import."""
import math
import struct
from .boards import validate_pins, profile


def tmp36_c(microvolts): return (microvolts / 1000000 - .5) * 100
def imu_decode(data): return [v * .000061 for v in struct.unpack('<hhh', data)]
def power_decode(bus, shunt, ohms):
    signed = shunt - 65536 if shunt & 32768 else shunt
    return (bus >> 3) * .004, signed * .00001 / ohms


class SensorReader:
    def __init__(self, c, machine, clock):
        self.c, self.machine, self.clock = c, machine, clock
        self.adcs = {}; self.i2c = None; self.imu_ready = False; self.power_ready = False
        self.trig = None; self.echo = None
        self.temperature = None
        self.distance_at=None;self.distance_value=None;self.range_attempt=None

    def adc(self, name):
        validate_pins(self.c, (name,))
        if name not in self.adcs:
            adc = self.machine.ADC(self.machine.Pin(self.c['pins'][name]))
            adc.atten(self.machine.ADC.ATTN_11DB); self.adcs[name] = adc
        return self.adcs[name]

    def bus(self):
        if self.i2c is None:
            validate_pins(self.c, ('sda', 'scl'))
            power = self.c['pins'].get('i2c_power', profile(self.c)['i2c_power'])
            if power is not None:
                if power != profile(self.c)['i2c_power']: raise ValueError('invalid I2C power GPIO')
                self.machine.Pin(power, self.machine.Pin.OUT, value=1); self.clock.sleep_ms(10)
            self.i2c = self.machine.I2C(0, sda=self.machine.Pin(self.c['pins']['sda']),
                scl=self.machine.Pin(self.c['pins']['scl']), freq=100000, timeout=10000)
        return self.i2c

    def read(self, name):
        if name == 'gas':
            mode=self.c.get('gas_output','analog')
            if mode not in ('analog','digital'):raise ValueError('select gas output mode')
            if mode=='digital':
                low=self.c.get('gas_dout_active_low');threshold=self.c.get('gas_dout_threshold_raw')
                if type(low) is not bool or type(threshold) is not int or not 1<=threshold<=65534:
                    raise ValueError('confirm DOUT polarity and divided ADC threshold')
            adc = self.adc('gas_adc')
            value=dict(gas_raw=adc.read_u16(), gas_uv=adc.read_uv() if hasattr(adc, 'read_uv') else None)
            if mode=='digital':
                if type(value['gas_raw']) is not int or not 0<=value['gas_raw']<=65535:raise ValueError('invalid DOUT ADC reading')
                value.update(gas_output='digital',gas_triggered=value['gas_raw']<threshold if low else value['gas_raw']>=threshold)
            return value
        if name == 'temperature':
            if self.c.get('temperature_model') == 'DS18B20':
                if self.temperature is None:
                    from .temperature import DS18B20Reader
                    self.temperature = DS18B20Reader(self.c, self.machine, self.clock)
                return dict(temperature_c=self.temperature.read())
            if self.c.get('temperature_model') != 'TMP36': raise ValueError('select DS18B20 or TMP36 temperature sensor')
            adc = self.adc('temp_adc')
            return dict(temperature_c=tmp36_c(adc.read_uv()))
        if name == 'ultrasonic':
            rcwl=self.c.get('ultrasonic_model')=='RCWL-1601'
            now=self.clock.ticks_ms()
            if rcwl and self.range_attempt is not None and (now-self.range_attempt)%(1<<30)<200:
                return dict(distance_cm=self.distance_value)
            if self.trig is None:
                validate_pins(self.c, ('trig', 'echo'))
                P = self.machine.Pin
                self.trig = P(self.c['pins']['trig'], P.OUT, value=0); self.echo = P(self.c['pins']['echo'], P.IN)
            self.range_attempt=now
            self.distance_at=None;self.distance_value=None
            if rcwl and self.echo.value():
                self.distance_at=None;self.distance_value=None
                return dict(distance_cm=None)
            self.trig.value(0); self.clock.sleep_us(2); self.trig.value(1)
            self.clock.sleep_us(10); self.trig.value(0)
            pulse = self.machine.time_pulse_us(self.echo, 1, 50000 if rcwl else 20000)
            distance=pulse/58 if pulse>0 else None
            if rcwl and (distance is None or not 2<=distance<=450):distance=None
            self.distance_value=distance;self.distance_at=self.clock.ticks_ms() if distance is not None else None
            return dict(distance_cm=distance)
        if name == 'imu':
            bus = self.bus(); address = self.c.get('imu_address', 0x6a)
            if not self.imu_ready:
                if bus.readfrom_mem(address, 0x0f, 1)[0] != 0x6c: raise ValueError('LSM6DSO/DSOX identity mismatch')
                for register, value in ((0x12, 0x44), (0x10, 0x40), (0x11, 0x40)):
                    bus.writeto_mem(address, register, bytes([value]))
                self.imu_ready = True
            acc = imu_decode(bus.readfrom_mem(address, 0x28, 6))
            gyro = [v * .00875 for v in struct.unpack('<hhh', bus.readfrom_mem(address, 0x22, 6))]
            tilt = math.degrees(math.atan2(math.sqrt(acc[0]**2 + acc[1]**2), acc[2]))
            return dict(acceleration_g=acc, gyro_dps=gyro, tilt_deg=tilt)
        if name == 'power':
            bus = self.bus(); address = self.c.get('power_address', 0x40)
            if not self.power_ready:
                bus.writeto_mem(address, 0, struct.pack('>H', 0x399f)); self.power_ready = True
            raw = struct.unpack('>H', bus.readfrom_mem(address, 2, 2))[0]
            shunt = struct.unpack('>H', bus.readfrom_mem(address, 1, 2))[0]
            if raw & 1: raise ValueError('INA219 overflow')
            ohms = self.c.get('shunt_ohms', .1)
            if not isinstance(ohms, (int, float)) or isinstance(ohms, bool) or not .001 <= ohms <= 10:
                raise ValueError('invalid shunt resistance')
            voltage, current = power_decode(raw, shunt, ohms)
            return dict(voltage=voltage, current_a=current)
        raise ValueError('select gas, temperature, ultrasonic, imu or power')

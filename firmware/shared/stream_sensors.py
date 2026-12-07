"""Bounded single-probe temperature acquisition for the control-stream runtime."""
from .temperature import DS18B20Reader
from .sensors import SensorReader


class BoundedTemperature(DS18B20Reader):
    def start(self):
        # The rover has exactly one externally powered DS18B20. READ_ROM has a
        # fixed eight-byte transfer instead of a potentially repeated bus search.
        self.bus.pin.value(1);self.clock.sleep_us(100)
        if not self.bus.pin.value():raise ValueError('temperature data bus held low')
        self.bus.reset();self.bus.writebyte(0x33)
        rom=bytearray(8);self.bus.readinto(rom)
        if rom[0]!=0x28 or self.bus.crc8(rom):raise ValueError('invalid single-probe ROM')
        self.rom=rom;self.driver.convert_temp();self.started=self.clock.ticks_ms()


class StreamSensorReader(SensorReader):
    def read(self,name):
        if name=='temperature' and self.c.get('temperature_model')=='DS18B20' and self.temperature is None:
            self.temperature=BoundedTemperature(self.c,self.machine,self.clock)
        return super().read(name)

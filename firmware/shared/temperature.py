"""Externally powered DS18B20: asynchronous conversion, conservative faulting.

MicroPython onewire/ds18x20 modules are required on device. A single DS18B20
must be on the bus; parasite power and mixed/multiple probes are unsupported.
"""
from .control import elapsed, number
from .boards import validate_pins


class DS18B20Reader:
    def __init__(self, c, machine, clock):
        validate_pins(c, ('temp_onewire',))
        import onewire
        import ds18x20
        self.bus = onewire.OneWire(machine.Pin(c['pins']['temp_onewire']))
        self.driver = ds18x20.DS18X20(self.bus)
        self.clock = clock
        self.started = None; self.value = None; self.rom = None; self.sample_at = None

    def start(self):
        # A held-low bus can look like repeated ROM-search collisions and keep
        # scan() busy past the rover watchdog. Release it and fail immediately;
        # other sensors and the radio must still be able to report this fault.
        self.bus.pin.value(1)
        self.clock.sleep_us(100)
        if not self.bus.pin.value():
            raise ValueError('temperature data bus held low')
        # DS18X20.scan() filters other families; inspect the raw bus before
        # convert_temp() broadcasts SKIP_ROM to every attached device.
        roms = self.bus.scan()
        if len(roms) != 1 or len(roms[0]) != 8 or roms[0][0] != 0x28 or self.bus.crc8(roms[0]):
            raise ValueError('one DS18B20 probe required on the temperature bus')
        self.rom = roms[0]
        self.driver.convert_temp()
        self.started = self.clock.ticks_ms()

    def read(self):
        now = self.clock.ticks_ms()
        try:
            if self.started is None:
                self.start(); return None
            age = elapsed(now, self.started)
            if age > 2000:
                self.value = None; self.start(); return None
            if age < 750: return self.value
            value = self.driver.read_temp(self.rom)  # Built-in driver checks scratchpad CRC.
            # 85C is also the power-up scratchpad value: require inspection,
            # rather than treating a brownout/reconnected probe as a fresh sample.
            if not number(value, -55, 125) or value == 85:
                raise ValueError('invalid or power-up DS18B20 reading')
            self.start()
            self.value = value
            self.sample_at = self.clock.ticks_ms()
            return value
        except BaseException:
            self.started = None; self.value = None; self.rom = None; self.sample_at = None
            raise

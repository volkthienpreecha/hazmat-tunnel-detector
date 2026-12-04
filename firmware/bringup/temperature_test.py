"""Independent DS18B20 DQ6 diagnostic. Eight bounded conversions, no other I/O."""
def run(samples=8):
    if type(samples) is not int or not 1 <= samples <= 120: raise ValueError('samples must be1..120')
    from machine import Pin
    import time, onewire, ds18x20
    bus=onewire.OneWire(Pin(6)); driver=ds18x20.DS18X20(bus)
    for n in range(samples):
        roms=bus.scan()
        print('ONEWIRE_SCAN',n+1,[rom.hex() for rom in roms])
        if len(roms)!=1 or roms[0][0]!=0x28 or bus.crc8(roms[0]):
            print('TEMPERATURE unavailable: one valid DS18B20 required on GPIO6')
            time.sleep_ms(1000);continue
        try:
            driver.convert_temp();time.sleep_ms(800)
            value=driver.read_temp(roms[0])
            print('TEMPERATURE_C',value,'status','ok' if -55<=value<=125 else 'invalid')
        except Exception as exc:print('TEMPERATURE_ERROR',str(exc))
        time.sleep_ms(200)
    print('TEMPERATURE_TEST_DONE')

if __name__=='__main__':run()

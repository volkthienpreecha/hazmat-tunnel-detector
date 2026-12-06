"""Feather header allowlists; see docs/hardware.md for official source links.

These are proposed wiring profiles, not evidence of the assembled board variant.
Internal display/SPI, USB, memory, LED, NeoPixel and button pins stay reserved.
The combined rover may use GPIO35/MOSI or GPIO37/MISO for servo with TFT disabled.
"""
COMMON = (5, 6, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18)
PROFILES = {
    'adafruit_feather_esp32s3_tft': {
        'uart_tx': 1, 'uart_rx': 2, 'sda': 42, 'scl': 41, 'i2c_power': 21,
        'adc1': (1, 2, 5, 6, 8, 9, 10),
        'display': dict(sck=36, mosi=35, cs=7, dc=39, reset=40, backlight=45, power=21)},
    'adafruit_feather_esp32s3_reverse_tft': {
        'uart_tx': 39, 'uart_rx': 38, 'sda': 3, 'scl': 4, 'i2c_power': 7,
        'adc1': (3, 4, 5, 6, 8, 9, 10),
        'display': dict(sck=36, mosi=35, cs=42, dc=40, reset=41, backlight=45, power=7)},
}


def profile(c):
    name = c.get('board')
    if not isinstance(name, str) or name not in PROFILES: raise ValueError('select the confirmed regular or reverse TFT Feather board profile')
    return PROFILES[name]


def validate_pins(c, names):
    """Validate only selected signals for a standalone test, without touching GPIO."""
    board = profile(c); pins = c.get('pins', {}); seen = set()
    usable = COMMON + (board['uart_tx'], board['uart_rx'], board['sda'], board['scl'])
    for name in names:
        gpio = pins.get(name)
        if type(gpio) is not int: raise ValueError('unset/invalid GPIO: ' + name)
        if name == 'i2c_power':
            if gpio != board['i2c_power']: raise ValueError('incorrect onboard I2C power GPIO')
        elif name == 'led':
            if gpio != 13: raise ValueError('onboard red LED is GPIO13')
        elif name == 'servo' and gpio in (board['display']['mosi'], 37) and c.get('role') == 'rover':
            display = c.get('display')
            if not isinstance(display, dict) or display.get('enabled') is not False:
                raise ValueError('GPIO%d servo requires display.enabled false; SPI pins are reserved' % gpio)
        elif gpio not in usable:
            raise ValueError('reserved/unavailable GPIO for ' + name)
        if gpio == board['sda'] and name != 'sda': raise ValueError('onboard I2C SDA is dedicated to the bus')
        if gpio == board['scl'] and name != 'scl': raise ValueError('onboard I2C SCL is dedicated to the bus')
        if name in ('gas_adc', 'temp_adc') and gpio not in board['adc1']:
            raise ValueError('analog sensor requires exposed ADC1 GPIO (Wi-Fi uses ADC2)')
        if gpio in seen: raise ValueError('conflicting GPIO assignments')
        seen.add(gpio)


def validate_display(c):
    display = c.get('display', {})
    if type(display.get('enabled', False)) is not bool: raise ValueError('display.enabled must be boolean')
    if not display.get('enabled', False): return
    expected = profile(c)['display']
    for key, gpio in expected.items():
        if type(display.get(key)) is not int or display[key] != gpio:
            raise ValueError('incorrect display GPIO: ' + key)
    if display.get('spi_id') not in (1, 2): raise ValueError('invalid display SPI bus')
    if (display.get('width'), display.get('height')) != (240, 135):
        raise ValueError('unsupported TFT geometry')

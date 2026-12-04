"""Raw MQ-2 bench test, gated by explicit power and divider confirmation."""
from .common import environment, confirm, number, SensorReader


def run(samples=10,c=None,machine=None,clock=None):
    c,machine,clock=environment(c,machine,clock)
    if c.get('gas_powered') is not True:raise ValueError('MQ-2 heater5V supply must be present and confirmed')
    if not number(c.get('gas_adc_scale'),.1,100):raise ValueError('confirm divider inverse scale')
    if type(samples) is not int or not 1<=samples<=120:raise ValueError('samples must be1..120')
    confirm(c,('gas_adc',));reader=SensorReader(c,machine,clock)
    for n in range(samples):
        value=reader.read('gas');raw=value['gas_raw'];uv=value['gas_uv']
        print('GAS_RAW',raw,'ADC_UV',uv,'ESTIMATED_AO_UV',uv*c['gas_adc_scale'] if uv is not None else None,
              'status','invalid_rail' if raw in (0,65535) else 'raw_only_warmup_and_calibration_required')
        clock.sleep_ms(1000)

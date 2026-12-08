"""Independent Hazard sensor sampling and stationary bench validation."""
from .boards import validate_pins, validate_display
from .control import number, elapsed
from .sensors import SensorReader


def validate_diagnostic(c):
    if c.get('role') != 'hazard' or c.get('diagnostic_confirmed') is not True:
        raise ValueError('confirm stationary Hazard diagnostic wiring first')
    for key in ('gas_powered','fan_installed'):
        if type(c.get(key)) is not bool: raise ValueError('explicit boolean required: ' + key)
    model=c.get('temperature_model')
    if model not in ('DS18B20','TMP36'): raise ValueError('select supported temperature sensor')
    required=['temp_onewire' if model=='DS18B20' else 'temp_adc','trig','echo']
    allowed=('temp_onewire','temp_adc','trig','echo','gas_adc','fan','uart_tx','uart_rx','i2c_power')
    pins=c.get('pins',{})
    if any(k not in allowed and v is not None for k,v in pins.items()):raise ValueError('unrelated diagnostic GPIO')
    for key in allowed:
        if pins.get(key) is not None and key not in required:required.append(key)
    validate_pins(c,required);validate_display(c)
    if c['gas_powered'] and not number(c.get('gas_adc_scale'),.1,100):raise ValueError('confirm gas divider scale')


class HazardSensors:
    """One failed/missing sensor never erases another sensor's real result."""
    def __init__(self,c,machine,clock):
        self.c,self.clock=c,clock
        self.reader=SensorReader(c,machine,clock)
        self.started=clock.ticks_ms()

    def read(self):
        out=dict(gas_raw=None,gas_uv=None,gas_sensor_uv=None,temperature_c=None,
                 distance_cm=None,distance_valid=False,distance_age_ms=None,
                 fan_installed=self.c.get('fan_installed',True))
        status={}
        for name in ('temperature','distance','gas'):
            if name=='gas' and self.c.get('gas_powered',True) is False:
                status[name]=dict(state='unpowered',age_ms=None);continue
            if name=='distance' and self.c.get('ultrasonic_location')!='hazard':
                status[name]=dict(state='not_installed',age_ms=None);continue
            try:
                value=self.reader.read('ultrasonic' if name=='distance' else name)
                now=self.clock.ticks_ms()
                if name=='temperature':
                    temp=value.get('temperature_c')
                    at=getattr(self.reader.temperature,'sample_at',None) if self.c.get('temperature_model')=='DS18B20' else now
                    age=elapsed(now,at) if at is not None else None
                    if temp is None:status[name]=dict(state='converting',age_ms=age);continue
                    if not number(temp,-55,125) or age is None or age>2000:raise ValueError('invalid or stale temperature')
                    out['temperature_c']=temp;status[name]=dict(state='ok',age_ms=age)
                elif name=='distance':
                    distance=value.get('distance_cm');at=self.reader.distance_at
                    age=elapsed(now,at) if at is not None else None
                    if not number(distance,2,450) or age is None or age>500:raise ValueError('no valid fresh echo')
                    out.update(distance_cm=distance,distance_valid=True,distance_age_ms=age)
                    status[name]=dict(state='ok',age_ms=age)
                else:
                    raw=value.get('gas_raw')
                    digital=value.get('gas_output')=='digital'
                    if not number(raw,0 if digital else 1,65535 if digital else 65534):raise ValueError('ADC rail or invalid gas sample')
                    out.update(value)
                    uv=value.get('gas_uv');scale=self.c.get('gas_adc_scale')
                    if number(uv,0,3300000) and number(scale,.1,100):out['gas_sensor_uv']=uv*scale
                    warmup=self.c.get('gas_warmup_ms')
                    state=('digital_on' if value['gas_triggered'] else 'digital_off') if digital else 'uncalibrated' if not number(warmup,0,86400000) else 'warming' if elapsed(now,self.started)<warmup else 'ok'
                    status[name]=dict(state=state,age_ms=0)
            except Exception:
                digital=name=='gas' and self.c.get('gas_output')=='digital'
                if digital:out.update(gas_output='digital',gas_triggered=None)
                status[name]=dict(state='digital_fault' if digital else 'fault',age_ms=None)
        status['fan']=dict(state=('output_disabled' if self.c.get('hazard_mode')=='diagnostic' else 'commanded_only') if out['fan_installed'] else 'not_installed',age_ms=None)
        out['sensor_status']=status
        return out

    def safe(self):
        if self.reader.trig is not None:self.reader.trig.value(0)

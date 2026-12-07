"""Shared rover configuration and inert sensor fixtures."""
KEY=b'0123456789abcdef0123456789abcdef'
PROFILE=dict(forward_ms=8000,dwell_ms=5000,max_forward_ms=10000,max_dwell_ms=30000)

def rover_config():
    return dict(role='rover',board='adafruit_feather_esp32s3_tft',rover_mode='bench',hardware_confirmed=False,bench_confirmed=False,
                diagnostic_confirmed=False,fan_installed=False,gas_powered=False,temperature_model='DS18B20',ultrasonic_location='hazard',ultrasonic_model='RCWL-1601',
                gas_adc_scale=2,gas_warmup_ms=0,gas_warning_raw=30000,gas_danger_raw=45000,fan_active_high=True,
                motor_driver='TB6612FNG',motor_layout='dual_channel',motor_standby_mode='hardwired_high',motor_reversal_dead_ms=100,
                motor_left_inverted=False,motor_right_inverted=False,motor_left_pwm_limit=.2,motor_right_pwm_limit=.2,
                standby_hardwired_confirmed=False,range_guard_confirmed=False,allow_clear_path_retreat=False,demo_timing=PROFILE,
                display=dict(enabled=False),
                pins=dict(gas_adc=5,temp_onewire=6,fan=9,trig=11,echo=12,motor_left_pwm=16,motor_left_a=17,motor_left_b=18,motor_right_pwm=8,motor_right_a=14,motor_right_b=15,servo=37),
                radio=dict(peer_mac='020000000002',pmk='11'*16,lmk='22'*16,auth_key=KEY.hex(),channel=6))


class Sensors:
    def __init__(self):self.distance=100;self.gas=1000;self.applied=[];self.bench=False
    def read(self):return dict(temperature_c=23,gas_raw=self.gas,gas_uv=750000,fan_installed=True,
                              distance_cm=self.distance,distance_valid=True,distance_age_ms=0,
                              sensor_status={k:dict(state='ok',age_ms=0) for k in ('temperature','gas','distance','fan')})
    def apply(self,state,fan):self.applied.append((dict(state),fan))
    def safe(self):pass

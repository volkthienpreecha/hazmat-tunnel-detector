"""Production hardware facade. Constructor failures stop created drive outputs."""
from .control import number, validate_mission, safety_limits, gas_thresholds, configured_motion_mode
from .boards import validate_pins, validate_display, profile
from .actuators import MotorBank, ServoOutput, FanOutput, validate_actuators, motor_pin_names
from .sensors import SensorReader, tmp36_c, imu_decode, power_decode

MOTION_PINS = ('uart_tx','uart_rx','sda','scl','motor_left_pwm','motor_left_a','motor_left_b','motor_right_pwm','motor_right_a','motor_right_b','servo','trig','echo')
HAZARD_PINS = ('uart_tx','uart_rx','gas_adc','temp_adc','fan')

def validate_config(c):
    role = c.get('role')
    if role not in ('motion', 'hazard'): raise ValueError('role must be motion or hazard')
    if 'bench_mode' in c:
        from .bench import validate_bench
        validate_bench(c)
        if role=='motion':return
    if role=='hazard':
        mode=c.get('hazard_mode','production')
        if mode not in ('production','diagnostic'):raise ValueError('invalid Hazard mode')
        if mode=='diagnostic':
            from .diagnostics import validate_diagnostic
            validate_diagnostic(c);return
        if c.get('gas_powered',True) is not True or c.get('fan_installed',True) is not True:
            raise ValueError('production requires powered gas sensor and installed fan')
    if role == 'motion':
        mode = configured_motion_mode(c)
        validate_mission(c.get('allow_clear_path_retreat',False), c.get('inspection_ms',5000), c.get('turnaround_ms',500))
        from .demo import timing_profile
        timing_profile(c.get('demo_timing'),c.get('inspection_ms',5000),c.get('turnaround_ms',500))
        safety_limits(c.get('safety'))
        if not number(c.get('shunt_ohms', .1), .001, 10): raise ValueError('invalid shunt resistance')
        for key, default in (('imu_address', 0x6a), ('power_address', 0x40)):
            value = c.get(key, default)
            if type(value) is not int or not 1 <= value <= 127: raise ValueError('invalid I2C address: ' + key)
    if c.get('hardware_confirmed') is not True: raise ValueError('confirm board, pinout and power design first')
    profile(c)
    required = HAZARD_PINS
    if role == 'motion':
        required = ('uart_tx','uart_rx','servo') + motor_pin_names(c)
        if mode == 'sensor_guarded': required += ('sda','scl','trig','echo')
    if role == 'hazard' and c.get('temperature_model') == 'DS18B20':
        required = ('uart_tx','uart_rx','gas_adc','temp_onewire','fan')
    if role=='hazard' and c.get('ultrasonic_location')=='hazard':required += ('trig','echo')
    pins = c.get('pins', {})
    allowed = required + ('i2c_power',)
    if any(k not in allowed and v is not None for k,v in pins.items()): raise ValueError('GPIO assigned to an unrelated role')
    names = list(required)
    if pins.get('i2c_power') is not None: names.append('i2c_power')
    validate_pins(c, names); validate_display(c); validate_actuators(c)
    if role == 'hazard':
        if c.get('temperature_model') not in ('TMP36','DS18B20'): raise ValueError('select TMP36 or DS18B20 explicitly')
        if not number(c.get('gas_warmup_ms'),0,86400000) or not number(c.get('gas_adc_scale'),.1,100): raise ValueError('gas warmup and divider scale required')
        gas_thresholds(c)

class Hardware:
    def __init__(self, c, machine=None, clock=None):
        validate_config(c)
        if machine is None: import machine
        if clock is None: import time as clock
        self.config, self.machine, self.time = c, machine, clock
        self.motion_bench=c.get('role')=='motion' and c.get('bench_mode')=='communication_only'
        self.motors = None; self.servo = None; self.fan = None
        self.hazard_sensors=None;self.diagnostic=c.get('role')=='hazard' and c.get('hazard_mode')=='diagnostic'
        try:
            if self.motion_bench:return
            if self.diagnostic:
                from .diagnostics import HazardSensors
                self.hazard_sensors=HazardSensors(c,machine,clock);return
            if c['role'] == 'motion':
                self.motors = MotorBank(c, machine)
                self.servo = ServoOutput(c, machine)
            else:
                self.fan = FanOutput(c, machine); self.fan.set(True)
            self.sensors = SensorReader(c, machine, clock)
            if c['role'] == 'motion':
                if configured_motion_mode(c) == 'sensor_guarded':
                    self.sensors.read('imu'); self.sensors.read('power')
            else:
                self.sensors.adc('gas_adc'); self.sensors.read('temperature')
                if c.get('ultrasonic_location')=='hazard':
                    from .diagnostics import HazardSensors
                    self.hazard_sensors=HazardSensors(c,machine,clock)
        except BaseException:
            self.safe(); raise

    def read(self):
        if self.motion_bench:return dict(motion_sensor_status='not_installed')
        if self.hazard_sensors is not None:return self.hazard_sensors.read()
        if self.config['role'] == 'motion' and self.config.get('motion_mode') in ('timed_demo','hazard_range_guarded'):
            return dict(distance_cm=None,tilt_deg=None,voltage=None,current_a=None,motion_sensor_status='not_installed')
        out = {}
        names = ('ultrasonic','imu','power') if self.config['role'] == 'motion' else ('gas','temperature')
        for name in names: out.update(self.sensors.read(name))
        return out

    def apply(self, state):
        if self.diagnostic or self.motion_bench:return
        try:
            if self.config['role'] == 'hazard': self.fan.set(state['fan']); return
            self.motors.request(state['throttle'], self.time.ticks_ms())
            self.servo.set(state['steering'])
        except BaseException:
            self.safe(); raise

    def safe(self):
        if self.hazard_sensors is not None:self.hazard_sensors.safe()
        if self.motors is not None: self.motors.stop(self.time.ticks_ms())
        if self.servo is not None:
            try: self.servo.off()
            except Exception: pass
        if self.fan is not None:
            try: self.fan.set(True)
            except Exception: pass

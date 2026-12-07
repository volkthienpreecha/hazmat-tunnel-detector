"""Combined rover: inert sensor bench, explicit fan-only test, or gated production."""
from .actuators import MotorBank,ServoOutput,FanOutput,validate_motors,validate_servo
from .boards import validate_pins,validate_display
from .control import Motion,Hazard,elapsed,number,gas_thresholds,temperature_thresholds,safety_limits
from .demo import timing_profile
from .diagnostics import HazardSensors
from .radio import radio_options

PINS=('gas_adc','temp_onewire','fan','trig','echo','motor_left_pwm','motor_left_a','motor_left_b','motor_right_pwm','motor_right_a','motor_right_b','servo')
EXPECTED=(5,6,9,11,12,16,17,18,8,14,15,37)


def validate_rover(c):
    if c.get('role')!='rover' or c.get('rover_mode') not in ('bench','fan_test','production'):raise ValueError('select rover mode')
    if c.get('motion_mode','hazard_range_guarded') not in ('hazard_range_guarded','manual_rc'):raise ValueError('select rover motion mode')
    validate_pins(c,PINS);validate_display(c);radio_options(c)
    pins=c['pins']
    if set(pins)!=set(PINS) or any(pins[name]!=gpio for name,gpio in zip(PINS,EXPECTED)):
        raise ValueError('verify rover sensors5/6/9/11/12, motorA16/17/18, motorB8/14/15, servo37')
    if c.get('motor_driver')!='TB6612FNG' or c.get('motor_layout')!='dual_channel' or c.get('motor_standby_mode')!='hardwired_high':
        raise ValueError('combined rover requires dual-channel TB6612 with STBY tied to3.3V')
    validate_motors(c);validate_servo(c);timing_profile(c.get('demo_timing'));safety_limits(c.get('safety'));temperature_thresholds(c)
    if not number(c.get('manual_throttle_limit',.2),.01,.5):raise ValueError('manual throttle limit must be .01..0.5')
    if c.get('motor_reversal_dead_ms',100)<100:raise ValueError('rover requires at least100ms motor reversal delay')
    if c.get('temperature_model')!='DS18B20' or c.get('ultrasonic_model')!='RCWL-1601' or c.get('ultrasonic_location')!='hazard':
        raise ValueError('select existing onboard temperature and distance wiring')
    for key in ('gas_powered','fan_installed','diagnostic_confirmed','allow_clear_path_retreat'):
        if type(c.get(key)) is not bool:raise ValueError('explicit boolean required: '+key)
    if c.get('rover_mode') in ('bench','fan_test'):
        if c.get('hardware_confirmed') is not False or c.get('bench_confirmed') is not False:raise ValueError('bench confirmation flags must remain false')
        if c['rover_mode']=='fan_test':
            for key in ('fan_installed','fan_powered','fan_test_confirmed'):
                if c.get(key) is not True:raise ValueError('fan-only physical confirmation required: '+key)
    else:
        required=('hardware_confirmed','standby_hardwired_confirmed')
        if c.get('motion_mode')!='manual_rc':required+=('range_guard_confirmed','gas_powered','fan_installed')
        for key in required:
            if c.get(key) is not True:raise ValueError('physical confirmation required: '+key)
        if type(c.get('fan_active_high')) is not bool:raise ValueError('confirm fan polarity')
        if c.get('motion_mode')!='manual_rc':
            if not number(c.get('gas_adc_scale'),.1,100) or not number(c.get('gas_warmup_ms'),0,86400000):raise ValueError('calibrate gas scale/warmup')
            gas_thresholds(c)


class RoverHardware:
    def __init__(self,c,machine=None,clock=None):
        validate_rover(c)
        if machine is None:import machine
        if clock is None:import time as clock
        self.c,self.machine,self.clock=c,machine,clock;self.bench=c['rover_mode']!='production';self.fan_test=c['rover_mode']=='fan_test'
        self.motors=self.servo=self.fan=self.reader=None
        try:
            if not self.bench:
                self.motors=MotorBank(c,machine);self.servo=ServoOutput(c,machine);self.fan=FanOutput(c,machine);self.fan.set(c.get('motion_mode')!='manual_rc')
            elif self.fan_test:
                self.fan=FanOutput(c,machine);self.fan.set(False)
            if not self.bench or c.get('diagnostic_confirmed') is True:
                sensors=dict(c);sensors['hazard_mode']='diagnostic' if self.bench else 'production'
                self.reader=HazardSensors(sensors,machine,clock)
        except BaseException:self.safe();raise

    def read(self):
        if self.reader is not None:return self.reader.read()
        return dict(temperature_c=None,gas_raw=None,gas_uv=None,distance_cm=None,distance_valid=False,distance_age_ms=None,
                    fan_installed=self.c['fan_installed'],sensor_status={key:dict(state='not_installed',age_ms=None) for key in ('temperature','gas','distance','fan')})

    def apply(self,state,fan):
        if self.bench:
            if self.fan_test:self.fan.set(fan)
            return
        try:
            self.motors.request(state['throttle'],self.clock.ticks_ms())
            if state['armed']:self.servo.set(state['steering'])
            else:self.servo.off()
            self.fan.set(fan)
        except BaseException:self.safe();raise

    def safe(self):
        if self.motors is not None:self.motors.stop(self.clock.ticks_ms())
        if self.servo is not None:
            try:self.servo.off()
            except Exception:pass
        if self.fan is not None:
            try:self.fan.set(not (self.fan_test or self.c.get('motion_mode')=='manual_rc'))
            except Exception:pass
        if self.reader is not None:self.reader.safe()


class RoverNode:
    def __init__(self,c,hardware,peer,clock=None):
        self.c,self.hardware,self.peer=c,hardware,peer;self.bench=hardware.bench;self.fan_test=c.get('rover_mode')=='fan_test'
        self.clock=clock
        self.manual_rc=c.get('motion_mode','hazard_range_guarded')=='manual_rc'
        self.motion=Motion(c.get('allow_clear_path_retreat',False),c.get('inspection_ms',5000),c.get('turnaround_ms',500),
                           c.get('safety'),c.get('motion_mode','hazard_range_guarded'),c.get('demo_timing'))
        self.motion.manual_limit=c.get('manual_throttle_limit',.2)
        try:warning,danger=(30000,45000) if self.bench and c.get('gas_warning_raw') is None and c.get('gas_danger_raw') is None else gas_thresholds(c)
        except ValueError:
            if not self.manual_rc:raise
            warning,danger=30000,45000
        temp_warning,temp_danger=temperature_thresholds(c)
        warmup=c.get('gas_warmup_ms',60000)
        if self.manual_rc and not number(warmup,0,86400000):warmup=60000
        self.hazard=Hazard(0 if self.bench else warmup,warning,danger,temp_warning,temp_danger)
        self.local={};self.last_sample=None;self.last_send=None;self.operator_at=None;self.drive_at=None
        self.permits={};self.next_permit=0;self.probe=0;self.responses=[];self.fan_override=False;self.fan_at=None
        self.channel=getattr(getattr(peer,'transport',None),'channel',None)

    def _stop_manual_fan(self):
        if self.fan_test or self.manual_rc:self.fan_override=False;self.fan_at=None

    def _fan(self):
        if self.fan_test or self.manual_rc:return self.fan_override
        return None if self.bench else self.hazard.fan or self.fan_override

    def _permit(self,value,now):
        at=self.permits.get(value) if type(value) is int else None
        return at if at is not None and elapsed(now,at)<250 else None

    def _snapshot(self):
        state=self.motion.snapshot();state['outputs_enabled']=not self.bench and self.motion.armed
        return state

    def state(self,now,permit=0):
        local=self.local;age=elapsed(now,self.last_sample) if self.last_sample is not None else None
        distance_age=local.get('distance_age_ms')
        distance_age=distance_age+age if type(distance_age) is int and age is not None else None
        valid=local.get('distance_valid') is True and type(distance_age) is int and 0<=distance_age<=500
        statuses={}
        for key,value in local.get('sensor_status',{}).items():
            statuses[key]=dict(value)
            if type(value.get('age_ms')) is int and age is not None:statuses[key]['age_ms']=value['age_ms']+age
        if self.fan_test:statuses['fan']=dict(state='commanded_only',age_ms=None)
        return dict(hazard=self.hazard.level,temperature_c=local.get('temperature_c'),gas_raw=local.get('gas_raw'),
                    gas_uv=local.get('gas_uv'),fan_installed=self.c.get('fan_installed',False),fan_requested=False if self.fan_test or self.manual_rc else self.hazard.fan,
                    fan_override=self.fan_override,fan=self._fan(),
                    sensor_status=statuses,sensors=dict(distance_cm=local.get('distance_cm') if valid else None,distance_valid=valid,distance_age_ms=distance_age),
                    motion=self._snapshot(),permit=permit,probe=self.probe,bench=self.bench)

    def step(self,now):
        m=self.motion;peer=self.peer
        # Read local safety inputs first. A renewal or stop can arrive during
        # a blocking sensor read. Poll it before deciding authority, and check
        # every permit against its original issue time at read completion.
        if self.last_sample is None or elapsed(now,self.last_sample)>=100:
            try:self.local=self.hardware.read()
            except Exception:self.local={}
            if self.clock is not None:now=self.clock()
            self.last_sample=now;self.hazard.update(now,self.local.get('gas_raw'),self.local.get('temperature_c'))
        channel=getattr(peer.transport,'channel',None)
        if channel!=self.channel:
            m.halt('radio channel changed');self._stop_manual_fan();self.operator_at=None;self.drive_at=None;peer.invalidate();self.channel=channel
            self.responses=[];self.permits={}
        commands=[]
        frames=peer.poll(now)
        if self.clock is not None:now=self.clock()
        for frame,changed in frames:
            if changed:
                if any(command['kind']=='stop' for command in commands):m.command(now,'stop',{})
                m.halt('peer restarted');self._stop_manual_fan();self.operator_at=None;self.drive_at=None
                commands=[];self.responses=[];self.permits={}
            if frame['kind']=='heartbeat':
                data=frame['data'];self.probe=data['probe'];at=self._permit(data.get('permit'),now)
                if data.get('operator_online') is not True:self.operator_at=None
                elif at is not None:self.operator_at=at;m.heartbeat(now)
                # An unusable online permit cannot revoke an earlier valid
                # grant. Its original issue time still expires after250ms.
            elif frame['kind'] in ('arm','drive','inspect','stop','disarm','reset','fan'):commands.append(frame)
        operator=self.operator_at is not None and elapsed(now,self.operator_at)<250
        current=self.state(now)
        inputs=dict(current['sensors'],ready=operator and (self.manual_rc or bool(self.local)) and not self.bench,hazard=current['hazard'])
        if self.manual_rc and not self.bench and not operator:
            inputs['ready_reason']='USB lease expired' if self.operator_at is None else 'gateway link lost'
        if m.phase=='manual' and self.drive_at is not None and elapsed(now,self.drive_at)>=450:m.halt('command expired');self._stop_manual_fan()
        m.update(now,inputs)
        if not operator:m.halt('USB lease expired');self._stop_manual_fan()
        if not m.armed:self.drive_at=None
        replies=[]
        for frame in commands:
            kind,data=frame['kind'],frame['data'];at=self._permit(data.get('permit'),now);ok=False
            if kind=='stop':ok=m.command(now,'stop',{});self._stop_manual_fan();self.drive_at=None
            elif kind=='disarm':m.halt('disarmed');self._stop_manual_fan();self.drive_at=None;ok=True
            elif kind=='fan' and self.fan_test and at is not None and operator and (not m.latched or not data['on']):
                if data['on']:
                    if not self.fan_override:self.fan_at=now
                    self.fan_override=True
                else:self._stop_manual_fan()
                ok=True
            elif at is not None and not self.bench and operator:
                if kind=='fan':
                    if not self.manual_rc or not m.latched or not data['on']:self.fan_override=data['on'];ok=True
                else:
                    payload={k:v for k,v in data.items() if k!='permit'}
                    ok=m.command(now,kind,payload)
                    if ok and kind=='drive':self.drive_at=at
                    elif ok and kind in ('arm','reset'):self.drive_at=None
            replies.append((frame['seq'],ok))
        m.update(now,inputs)
        if self.bench:m.halt('hardware disabled')
        if not m.armed:self.drive_at=None
        if self.fan_test and (m.latched or self.fan_at is None or elapsed(now,self.fan_at)>=5000):self._stop_manual_fan()
        self.hardware.apply(self._snapshot(),self._fan())
        for seq,accepted in replies:
            if len(self.responses)<8:self.responses.append(dict(seq=seq,accepted=accepted,motion=self._snapshot()))
        if self.responses and peer.send('ack',self.responses[0]) is not None:
            self.responses.pop(0)
            # Release the single outbound slot before publishing a fresh permit.
            peer.flush(now)
        if self.last_send is None or elapsed(now,self.last_send)>=50:
            permit=self.next_permit
            if peer.send('telemetry',self.state(now,permit)) is not None:
                self.permits={key:at for key,at in self.permits.items() if elapsed(now,at)<500}
                self.permits[permit]=now
                self.next_permit+=1
                self.last_send=now
        # Publish fresh permits/ACKs before the next potentially slow sensor tick.
        peer.flush(now)

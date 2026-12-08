"""Pure, deterministic safety and mission logic with configurable thresholds."""
from .demo import timing_profile, timing_request

PERIOD=1<<30

def elapsed(now,then):return (now-then)%PERIOD

def number(value,low,high):
    return type(value) in (int,float) and value==value and low<=value<=high

def gas_thresholds(config):
    physical = config.get('gas_model') == 'MQ-2' or config.get('temperature_model') == 'DS18B20'
    warning = config.get('gas_warning_raw') if physical else config.get('gas_warning_raw',30000)
    danger = config.get('gas_danger_raw') if physical else config.get('gas_danger_raw',45000)
    if not number(warning,1,65534) or not number(danger,1,65534) or warning >= danger:
        raise ValueError('explicit gas thresholds must satisfy 0 < warning < danger < 65535')
    return warning, danger

def temperature_thresholds(config):
    warning=config.get('temperature_warning_c',35)
    danger=config.get('temperature_danger_c',45)
    if not number(warning,-40,125) or not number(danger,-40,125) or warning>=danger:
        raise ValueError('temperature warning must be below danger within -40..125C')
    return warning,danger

def validate_mission(allow_retreat,inspection_ms,turnaround_ms):
    if type(allow_retreat) is not bool:raise ValueError('allow_clear_path_retreat must be boolean')
    for name,value,lo,hi in (('inspection_ms',inspection_ms,1,120000),('turnaround_ms',turnaround_ms,100,10000)):
        if type(value) is not int or not lo<=value<=hi:raise ValueError('invalid '+name)

def configured_motion_mode(c):
    mode = c.get('motion_mode','sensor_guarded')
    if mode not in ('sensor_guarded','timed_demo','hazard_range_guarded'): raise ValueError('invalid motion mode')
    if mode in ('timed_demo','hazard_range_guarded'):
        confirm='range_guard_confirmed' if mode=='hazard_range_guarded' else 'timed_demo_confirmed'
        if c.get(confirm) is not True:
            raise ValueError('confirm motion mode and its absent tilt/power sensing')
        if type(c.get('inspection_ms',5000)) is not int or not 1 <= c.get('inspection_ms',5000) <= 5000:
            raise ValueError('timed demo entry must be at most 5000ms')
    return mode

def safety_limits(values=None):
    defaults=dict(min_voltage=6.4,max_current_a=3,obstacle_cm=25,max_tilt_deg=30)
    if values is None:return defaults
    if not isinstance(values,dict) or any(k not in defaults for k in values):raise ValueError('invalid safety settings')
    limits=dict(defaults);limits.update(values)
    for name,low,high in (('min_voltage',.1,30),('max_current_a',.01,10),('obstacle_cm',1,600),('max_tilt_deg',1,90)):
        if not number(limits[name],low,high):raise ValueError('invalid safety '+name)
    return limits

class Motion:
    def __init__(self,allow_retreat=False,inspection_ms=5000,turnaround_ms=500,safety=None,motion_mode='sensor_guarded',demo_timing=None):
        validate_mission(allow_retreat,inspection_ms,turnaround_ms)
        if motion_mode not in ('sensor_guarded','timed_demo','hazard_range_guarded','manual_rc'):raise ValueError('invalid motion mode')
        if motion_mode in ('timed_demo','hazard_range_guarded') and inspection_ms>5000:raise ValueError('entry must be at most5000ms')
        self.mode=motion_mode;self.manual_limit=.5 if motion_mode=='sensor_guarded' else .2
        self.safety=safety_limits(safety)
        self.inspection_ms=inspection_ms;self.turnaround_ms=turnaround_ms
        self.demo_timing=timing_profile(demo_timing,inspection_ms,turnaround_ms)
        self.demo_run=dict(forward_ms=inspection_ms,dwell_ms=turnaround_ms,return_enabled=allow_retreat)
        self.now=0
        self.entry_at=None;self.return_ms=0
        self.allow_retreat=allow_retreat;self.armed=False;self.latched=False
        self.throttle=0;self.steering=0;self.phase='idle';self.reason='startup'
        self.last_peer=None;self.last_drive=None;self.phase_at=0;self.inputs={};self.manual=(0,0)
    def heartbeat(self,now):self.last_peer=now
    def fault(self,now,allow_hazard=False):
        i=self.inputs
        if self.last_peer is None or elapsed(now,self.last_peer)>=1000:return 'peer timeout'
        if i.get('ready') is not True:return i.get('ready_reason','sensors not ready')
        if self.mode=='manual_rc':return None
        if self.mode=='hazard_range_guarded':
            if i.get('distance_valid') is not True or not number(i.get('distance_cm'),2,450) or not number(i.get('distance_age_ms'),0,500):return 'remote distance unavailable or stale'
            if i['distance_cm']<self.safety['obstacle_cm']:return 'obstacle'
        if self.mode=='sensor_guarded':
            for key,lo,hi in [('distance_cm',0,600),('tilt_deg',-180,180),('voltage',0,30),('current_a',-10,10)]:
                if not number(i.get(key),lo,hi):return 'invalid '+key
            if abs(i['tilt_deg'])>=self.safety['max_tilt_deg']:return 'tilt limit'
            if i['voltage']<self.safety['min_voltage'] or abs(i['current_a'])>self.safety['max_current_a']:return 'power limit'
            if not allow_hazard and i['distance_cm']<self.safety['obstacle_cm']:return 'obstacle'
        if i.get('hazard') not in (('normal','warning','danger') if allow_hazard else ('normal',)):return 'hazard '+str(i.get('hazard'))
        return None
    def halt(self,reason,phase='idle'):
        self.throttle=0;self.steering=0;self.manual=(0,0);self.armed=False;self.phase=phase;self.reason=reason;self.last_drive=None
        self.entry_at=None;self.return_ms=0
    def command(self,now,action,payload):
        self.now=now
        if action=='stop':self.latched=True;self.halt('emergency stop');return True
        if action=='reset':
            if self.fault(now):return False
            self.latched=False;self.halt('reset');return True
        if self.latched:return False
        if action=='arm':
            if self.armed or self.fault(now):return False
            self.manual=(0,0);self.throttle=0;self.steering=0
            self.armed=True;self.phase='manual';self.last_drive=None;self.reason='armed';return True
        if action=='drive':
            if not self.armed or self.phase!='manual' or self.fault(now):return False
            t=payload.get('throttle');s=payload.get('steering')
            if not number(t,-self.manual_limit,self.manual_limit) or not number(s,-1,1):self.halt('invalid drive');return False
            self.manual=(t,s);self.last_drive=now;return True
        if action=='inspect':
            if self.mode=='manual_rc':return False
            if not self.armed or self.phase!='manual' or self.fault(now):return False
            if not isinstance(payload,dict):return False
            try:
                run=timing_request(payload,self.demo_timing,self.allow_retreat) if payload else dict(forward_ms=self.inspection_ms,dwell_ms=self.turnaround_ms,return_enabled=self.allow_retreat)
            except ValueError:return False
            self.demo_run=run
            self.throttle=0;self.steering=0;self.manual=(0,0);self.last_drive=None
            self.entry_at=None;self.return_ms=0
            self.phase='inspect';self.phase_at=now;self.reason='autonomous inspection';return True
        return False
    def update(self,now,inputs):
        self.now=now;self.inputs=inputs
        if self.latched:self.halt('emergency stop');return
        mission=self.phase in ('inspect','turnaround','ventilate','retreat')
        # A completed, disarmed mission remains visible during residual gas alarms.
        # command('arm') still requires normal inputs through fault(now).
        fatal=self.fault(now,allow_hazard=mission or self.phase=='finished')
        if fatal:self.halt(fatal);return
        if not self.armed:self.throttle=0;return
        if self.phase=='manual':
            if self.last_drive is None:self.throttle=0;self.steering=0;return
            if elapsed(now,self.last_drive)>=500:self.halt('command expired');return
            self.throttle,self.steering=self.manual
        elif self.phase=='inspect':
            if self.mode=='sensor_guarded' and inputs['distance_cm']<self.safety['obstacle_cm']:self.halt('obstacle');return
            travelled=0 if self.entry_at is None else min(elapsed(now,self.entry_at),self.demo_run['forward_ms'])
            if inputs['hazard']!='normal':
                self.return_ms=travelled
                self.phase='ventilate';self.phase_at=now;self.throttle=0;self.reason='hazard detected'
            elif travelled>=self.demo_run['forward_ms']:
                self.return_ms=travelled
                self.phase='turnaround';self.phase_at=now;self.throttle=0;self.reason='entry time reached'
            else:
                if self.entry_at is None:self.entry_at=now
                self.throttle=.2
            self.steering=0
        elif self.phase in ('turnaround','ventilate'):
            self.throttle=0;self.steering=0
            if self.mode=='sensor_guarded' and inputs['distance_cm']<self.safety['obstacle_cm']:self.halt('obstacle');return
            if self.phase=='turnaround' and inputs['hazard']!='normal':
                self.phase='ventilate';self.phase_at=now;self.reason='hazard detected'
            pause=max(5000,self.demo_run['dwell_ms']) if self.phase=='ventilate' else self.demo_run['dwell_ms']
            if elapsed(now,self.phase_at)>=pause:
                if not self.demo_run['return_enabled']:self.halt('retreat path not enabled','finished')
                elif self.return_ms==0:self.halt('no entry travel','finished')
                else:self.phase='retreat';self.phase_at=now;self.throttle=-.2;self.reason='timed reverse exit'
        elif self.phase=='retreat':
            self.throttle=-.2;self.steering=0
            if elapsed(now,self.phase_at)>=self.return_ms:self.halt('inspection complete','finished')
    def snapshot(self):
        remaining=0
        if self.armed:
            if self.phase=='inspect':remaining=self.demo_run['forward_ms']-(elapsed(self.now,self.entry_at) if self.entry_at is not None else 0)
            elif self.phase in ('turnaround','ventilate'):
                pause=max(5000,self.demo_run['dwell_ms']) if self.phase=='ventilate' else self.demo_run['dwell_ms']
                remaining=pause-elapsed(self.now,self.phase_at)
            elif self.phase=='retreat':remaining=self.return_ms-elapsed(self.now,self.phase_at)
        return dict(demo_timing=dict(self.demo_timing),demo_run=dict(self.demo_run),phase_remaining_ms=max(0,remaining),armed=self.armed,latched=self.latched,throttle=self.throttle,steering=self.steering,phase=self.phase,reason=self.reason,retreat_enabled=self.allow_retreat,motion_mode=self.mode,manual_throttle_limit=self.manual_limit)

class Hazard:
    def __init__(self,warmup_ms=60000,gas_warning=30000,gas_danger=45000,temp_warning=35,temp_danger=45):
        if not number(warmup_ms,0,86400000):raise ValueError('invalid gas warmup')
        if not number(gas_warning,1,65534) or not number(gas_danger,1,65534) or gas_warning>=gas_danger:raise ValueError('gas warning must be below danger')
        if not number(temp_warning,-40,125) or not number(temp_danger,-40,125) or temp_warning>=temp_danger:raise ValueError('invalid temperature thresholds')
        self.warmup_ms=warmup_ms;self.gw=gas_warning;self.gd=gas_danger;self.tw=temp_warning;self.td=temp_danger
        self.level='warming';self.fan=True;self.samples=[];self.clear_at=None;self.started=None;self.gas=None;self.temp=None
        self.alarm='normal'
    def update(self,now,gas,temp,gas_triggered=None):
        if self.started is None:self.started=now
        self.gas=gas;self.temp=temp
        # Rail values indicate saturation/short/open possibilities. Floating
        # disconnected analog inputs can still look plausible; bench bias/checks required.
        digital=type(gas_triggered) is bool
        if (not digital and not number(gas,1,65534)) or not number(temp,-40,125):
            self.level='fault';self.fan=True;self.clear_at=None;self.samples=[];return
        if elapsed(now,self.started)<self.warmup_ms:self.level='warming';self.fan=True;return
        if digital:
            self.samples=[]
            target='danger' if temp>=self.td else 'warning' if gas_triggered or temp>=self.tw else 'normal'
            clear=not gas_triggered and temp<self.tw-2
        else:
            self.samples.append(gas)
            if len(self.samples)>5:self.samples.pop(0)
            avg=sum(self.samples)/len(self.samples)
            target='danger' if gas>=self.gd or temp>=self.td else ('warning' if avg>=self.gw or temp>=self.tw else 'normal')
            clear=avg<self.gw*.9 and temp<self.tw-2
        if target=='danger' or (target=='warning' and self.alarm!='danger'):
            self.alarm=target;self.clear_at=None
        elif self.alarm in ('danger','warning'):
            if clear:
                if self.clear_at is None:self.clear_at=now
                if elapsed(now,self.clear_at)>=3000:self.alarm='normal'
            else:self.clear_at=None
        else:self.alarm=target
        self.level=self.alarm
        self.fan=self.level!='normal'

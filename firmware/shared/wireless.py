"""Shared authenticated telemetry codec for the current control stream."""
import hashlib
from .control import number

PHASES=('idle','manual','inspect','turnaround','ventilate','retreat','finished')
HAZARDS=('fault','unavailable','warming','normal','warning','danger')
STATES=('not_installed','ok','converting','fault','unpowered','warming','uncalibrated','output_disabled','commanded_only','digital_on','digital_off','digital_fault')
REASONS=('fault','startup','armed','reset','emergency stop','peer timeout','gateway link lost','USB lease expired','obstacle',
         'hazard fault','hazard unavailable','sensors not ready','local sensor fault','command expired','disarmed',
         'inspection complete','entry time reached','retreat path not enabled','autonomous inspection','hazard detected',
         'timed reverse exit','peer restarted','radio channel changed','hardware disabled','invalid drive',
         'remote distance unavailable or stale','no entry travel')


def _mac_key(key):
    if not isinstance(key,bytes) or len(key)!=32:raise ValueError('32-byte authentication key required')
    return key+b'\0'*32


def _tag(data,key):
    block=_mac_key(key)
    inner=hashlib.sha256(bytes(x^0x36 for x in block)+data).digest()
    return hashlib.sha256(bytes(x^0x5c for x in block)+inner).digest()[:16]


def _equal(a,b):
    if len(a)!=len(b):return False
    value=0
    for x,y in zip(a,b):value|=x^y
    return value==0


def _integer(v,low,high):
    if type(v) is not int or not low<=v<=high:raise ValueError('invalid integer')
    return v


def _flag(v):return bool(_integer(v,0,1))

def _float(v,low,high):
    if not number(v,low,high):raise ValueError('invalid number')
    return v


def _code(items,value,default=0):
    try:return items.index(value)
    except ValueError:return default


def _enum(items,value):return items[_integer(value,0,len(items)-1)]

def _reading(value,low,high):return round(value,3) if number(value,low,high) else None

def _motion(m):
    p=m.get('demo_timing',{});r=m.get('demo_run',{})
    return [int(m.get('armed') is True),int(m.get('latched') is True),_float(m.get('throttle',0),-.5,.5),
            _float(m.get('steering',0),-1,1),_code(PHASES,m.get('phase')),_code(REASONS,m.get('reason')),
            int(m.get('retreat_enabled') is True),m.get('phase_remaining_ms',0),
            p.get('forward_ms',8000),p.get('dwell_ms',5000),p.get('max_forward_ms',10000),p.get('max_dwell_ms',30000),
            r.get('forward_ms',8000),r.get('dwell_ms',5000),int(r.get('return_enabled') is True),int(m.get('outputs_enabled') is True),
            _float(m.get('manual_throttle_limit',.2),.01,.5),int(m.get('motion_mode')=='manual_rc')]


def _unmotion(a):
    if not isinstance(a,list) or len(a) not in (16,17,18):raise ValueError('invalid motion')
    m=dict(armed=_flag(a[0]),latched=_flag(a[1]),throttle=_float(a[2],-.5,.5),steering=_float(a[3],-1,1),
           phase=_enum(PHASES,a[4]),reason=_enum(REASONS,a[5]),retreat_enabled=_flag(a[6]),
           phase_remaining_ms=_integer(a[7],0,120000),motion_mode='manual_rc' if len(a)==18 and _flag(a[17]) else 'hazard_range_guarded',manual_throttle_limit=.2 if len(a)==16 else _float(a[16],.01,.5),
           demo_timing=dict(forward_ms=_integer(a[8],100,120000),dwell_ms=_integer(a[9],100,30000),
                            max_forward_ms=_integer(a[10],100,120000),max_dwell_ms=_integer(a[11],100,30000)),
           demo_run=dict(forward_ms=_integer(a[12],1,120000),dwell_ms=_integer(a[13],100,30000),return_enabled=_flag(a[14])),
           outputs_enabled=_flag(a[15]))
    return m


def _status(s):
    out=[]
    for key in ('temperature','gas','distance','fan'):
        value=s.get(key,{})
        out.append(_code(STATES,value.get('state')))
        age=value.get('age_ms');out.append(min(age,9999) if type(age) is int and age>=0 else None)
    return out


def _state(s):
    d=s.get('sensors',{});digital=s.get('gas_output')=='digital'
    return [_code(HAZARDS,s.get('hazard')),_reading(s.get('temperature_c'),-55,125),
            s.get('gas_raw') if type(s.get('gas_raw')) is int and (0 if digital else 1)<=s['gas_raw']<=(65535 if digital else 65534) else None,
            s.get('gas_uv') if type(s.get('gas_uv')) is int and 0<=s['gas_uv']<=3300000 else None,
            _reading(d.get('distance_cm'),2,450),d.get('distance_age_ms') if type(d.get('distance_age_ms')) is int and 0<=d['distance_age_ms']<=9999 else None,
            int(d.get('distance_valid') is True),int(s.get('fan_installed') is True),int(s.get('fan_requested') is True),
            int(s.get('fan_override') is True),None if s.get('fan') is None else int(s['fan'] is True),
            _status(s.get('sensor_status',{})),_motion(s.get('motion',{})),_integer(s.get('permit',0),0,2147483646),_integer(s.get('probe',0),0,2147483646),int(s.get('bench',True) is True)]


def _unstate(a):
    if not isinstance(a,list) or len(a)!=16 or not isinstance(a[11],list) or len(a[11])!=8:raise ValueError('invalid state')
    status={}
    for i,key in enumerate(('temperature','gas','distance','fan')):
        age=a[11][i*2+1]
        status[key]=dict(state=_enum(STATES,a[11][i*2]),age_ms=None if age is None else _integer(age,0,9999))
    d=dict(distance_cm=None if a[4] is None else _float(a[4],2,450),distance_valid=_flag(a[6]),
           distance_age_ms=None if a[5] is None else _integer(a[5],0,9999))
    digital=status['gas']['state'].startswith('digital_')
    state=dict(hazard=_enum(HAZARDS,a[0]),temperature_c=None if a[1] is None else _float(a[1],-55,125),
                gas_raw=None if a[2] is None else _integer(a[2],0 if digital else 1,65535 if digital else 65534),gas_uv=None if a[3] is None else _integer(a[3],0,3300000),
                fan_installed=_flag(a[7]),fan_requested=_flag(a[8]),fan_override=_flag(a[9]),fan=None if a[10] is None else _flag(a[10]),
                sensor_status=status,sensors=d,motion=_unmotion(a[12]),permit=_integer(a[13],0,2147483646),probe=_integer(a[14],0,2147483646),bench=_flag(a[15]))

    if digital:state.update(gas_output='digital',gas_triggered=True if status['gas']['state']=='digital_on' else False if status['gas']['state']=='digital_off' else None)
    return state

"""250-byte authenticated ESP-NOW framing, bound to both devices' boot nonces."""
import hashlib
import json
import struct
from .protocol import Receiver
from .control import elapsed,number

MAX_PACKET=250
HEADER=22
KINDS=('hello','heartbeat','telemetry','arm','drive','inspect','stop','reset','ack','disarm','fan')
PHASES=('idle','manual','inspect','turnaround','ventilate','retreat','finished')
HAZARDS=('fault','unavailable','warming','normal','warning','danger')
STATES=('not_installed','ok','converting','fault','unpowered','warming','uncalibrated','output_disabled','commanded_only')
REASONS=('fault','startup','armed','reset','emergency stop','peer timeout','gateway link lost','USB lease expired','obstacle',
         'hazard fault','hazard unavailable','sensors not ready','local sensor fault','command expired','disarmed',
         'inspection complete','entry time reached','retreat path not enabled','autonomous inspection','hazard detected',
         'timed reverse exit','peer restarted','radio channel changed','hardware disabled','invalid drive',
         'remote distance unavailable or stale','no entry travel')
ZERO=b'\0'*8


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

def _json(value):
    # The compact wire vocabulary contains no strings or arbitrary dictionaries.
    if value is None:return 'null'
    if isinstance(value,(list,tuple)):return '['+','.join(_json(x) for x in value)+']'
    if type(value) is bool:return '1' if value else '0'
    if number(value,-1e10,1e10):return str(value)
    raise ValueError('invalid compact value')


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
    d=s.get('sensors',{})
    return [_code(HAZARDS,s.get('hazard')),_reading(s.get('temperature_c'),-55,125),
            s.get('gas_raw') if type(s.get('gas_raw')) is int and 1<=s['gas_raw']<=65534 else None,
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
    return dict(hazard=_enum(HAZARDS,a[0]),temperature_c=None if a[1] is None else _float(a[1],-55,125),
                gas_raw=None if a[2] is None else _integer(a[2],1,65534),gas_uv=None if a[3] is None else _integer(a[3],0,3300000),
                fan_installed=_flag(a[7]),fan_requested=_flag(a[8]),fan_override=_flag(a[9]),fan=None if a[10] is None else _flag(a[10]),
                sensor_status=status,sensors=d,motion=_unmotion(a[12]),permit=_integer(a[13],0,2147483646),probe=_integer(a[14],0,2147483646),bench=_flag(a[15]))


def _payload(kind,d):
    if kind=='drive':return [_float(d.get('throttle'),-.5,.5),_float(d.get('steering'),-1,1),_integer(d.get('permit'),0,2147483646)]
    if kind=='heartbeat':return [int(d.get('operator_online') is True),_integer(d.get('permit'),0,2147483646),_integer(d.get('probe',0),0,2147483646)]
    if kind=='fan':
        if type(d.get('on')) is not bool:raise ValueError('fan must be boolean')
        return [int(d['on']),_integer(d.get('permit'),0,2147483646)]
    if kind=='inspect':
        if set(d)!=set(('forward_ms','dwell_ms','return_enabled','permit')) or type(d['return_enabled']) is not bool:raise ValueError('invalid inspect')
        return [_integer(d['forward_ms'],100,120000),_integer(d['dwell_ms'],100,30000),int(d['return_enabled']),_integer(d.get('permit'),0,2147483646)]
    if kind=='telemetry':return _state(d)
    if kind=='ack':return [_integer(d.get('seq'),0,2147483646),int(d.get('accepted') is True),_motion(d.get('motion',{}))]
    if kind in ('arm','reset'):return [_integer(d.get('permit'),0,2147483646)]
    if d:raise ValueError('unexpected payload')
    return []


def _unpayload(kind,a):
    if not isinstance(a,list):raise ValueError('payload must be array')
    if kind=='telemetry':return _unstate(a)
    if kind=='ack' and len(a)==3:return dict(seq=_integer(a[0],0,2147483646),accepted=_flag(a[1]),motion=_unmotion(a[2]))
    if kind=='drive' and len(a)==3:return dict(throttle=_float(a[0],-.5,.5),steering=_float(a[1],-1,1),permit=_integer(a[2],0,2147483646))
    if kind=='heartbeat' and len(a)==3:return dict(operator_online=_flag(a[0]),permit=_integer(a[1],0,2147483646),probe=_integer(a[2],0,2147483646))
    if kind=='fan' and len(a)==2:return dict(on=_flag(a[0]),permit=_integer(a[1],0,2147483646))
    if kind=='inspect' and len(a)==4:return dict(forward_ms=_integer(a[0],100,120000),dwell_ms=_integer(a[1],100,30000),return_enabled=_flag(a[2]),permit=_integer(a[3],0,2147483646))
    if kind in ('arm','reset') and len(a)==1:return dict(permit=_integer(a[0],0,2147483646))
    if kind in ('hello','stop','disarm') and not a:return {}
    raise ValueError('invalid payload shape')


def encode_packet(kind,source,target,seq,data,key):
    if kind not in KINDS or not isinstance(source,bytes) or len(source)!=8 or not isinstance(target,bytes) or len(target)!=8:
        raise ValueError('invalid radio header')
    _integer(seq,0,2147483646)
    body=struct.pack('>BB8s8sI',2,KINDS.index(kind),source,target,seq)+_json(_payload(kind,data)).encode()
    packet=body+_tag(body,key)
    if len(packet)>MAX_PACKET:raise ValueError('radio packet too large')
    return packet


def decode_packet(packet,key,own_session):
    if not isinstance(packet,bytes) or not HEADER+18<=len(packet)<=MAX_PACKET:raise ValueError('invalid radio size')
    if not _equal(_tag(packet[:-16],key),packet[-16:]):raise ValueError('radio authentication failed')
    version,index,source,target,seq=struct.unpack('>BB8s8sI',packet[:HEADER])
    if version!=2 or index>=len(KINDS) or (index!=0 and target!=own_session) or source==ZERO:raise ValueError('wrong radio boot/header')
    _integer(seq,0,2147483646);kind=KINDS[index]
    try:data=_unpayload(kind,json.loads(packet[HEADER:-16].decode()))
    except (TypeError,IndexError,KeyError,UnicodeError):raise ValueError('malformed radio body')
    return dict(v=1,kind=kind,session=source.hex(),seq=seq,data=data)


class RadioPeer:
    """One bounded datagram slot; no movement survives a new session/channel."""
    def __init__(self,transport,peer_mac,key,session):
        if not isinstance(peer_mac,bytes) or len(peer_mac)!=6:raise ValueError('peer MAC required')
        _mac_key(key)
        if not isinstance(session,bytes) or len(session)!=8 or session==ZERO:raise ValueError('boot nonce required')
        self.transport=transport;self.peer_mac=peer_mac;self.key=key;self.session=session
        self.receiver=Receiver();self.seq=0;self.now=0;self.last_rx=None;self.last_hello=None;self.pending=None;self.errors=0

    def invalidate(self):self.pending=None;self.last_rx=None

    def send(self,kind,data):
        if kind!='hello' and self.receiver.session is None:return None
        priority=kind in ('stop','disarm')
        if self.pending is not None:
            old=self.pending[0]
            if old=='stop' and kind!='stop':return None
            if not priority and not (old in ('hello','telemetry') and kind!='hello'):return None
        target=bytes.fromhex(self.receiver.session) if self.receiver.session else ZERO
        packet=encode_packet(kind,self.session,target,self.seq,data,self.key)
        seq=self.seq;self.seq+=1
        if self.seq>=2147483647:raise OSError('radio sequence exhausted; reboot disarmed')
        self.pending=(kind,packet,self.now,target)
        if kind=='hello':self.last_hello=self.now
        return seq

    def _flush(self):
        if self.pending is None:return
        kind,packet,at,target=self.pending
        if kind not in ('hello','stop','disarm') and elapsed(self.now,at)>=200:
            self.pending=None;return
        current=bytes.fromhex(self.receiver.session) if self.receiver.session else ZERO
        if kind!='hello' and target!=current:self.pending=None;return
        try:
            if self.transport.send(packet):self.pending=None
        except OSError:self.errors+=1

    def flush(self,now):
        self.now=now;self._flush()

    def poll(self,now,flush=True):
        self.now=now
        if flush:self._flush()
        out=[]
        for _ in range(4):
            try:mac,data=self.transport.recv()
            except OSError:
                # Preserve receiver replay history, but no partially received
                # batch or queued command may survive a driver failure.
                self.errors+=1;self.invalidate();return []
            if mac is None:break
            if mac!=self.peer_mac:self.errors+=1;continue
            try:frame=decode_packet(bytes(data),self.key,self.session)
            except (ValueError,TypeError):self.errors+=1;continue
            if self.receiver.accept(frame):
                changed=self.receiver.changed
                if changed:self.pending=None
                if frame['kind']!='hello':self.last_rx=now
                out.append((frame,changed))
        if self.pending is None and (self.last_hello is None or elapsed(now,self.last_hello)>=500):
            self.send('hello',{})
            # Announce this session before the caller can replace HELLO with
            # telemetry. USB batching passes flush=False to retain stop priority.
            if flush:self._flush()
        return out

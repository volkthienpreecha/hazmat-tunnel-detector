"""Continuous desired-state control. No permits, arming round trips or USB lease."""
import json
import struct
from .control import elapsed,number
from .wireless import _tag,_equal,_state,_unstate

PROTOCOL='control_stream_v1'
USB_PREFIX=b'@RC1 '
COMMAND_TIMEOUT_MS=500
MAX_LINE=1024
CONTROL_FIELDS=('v','session','seq','throttle','steering','fan','enabled','stop','reset')


def identity(value):
    return isinstance(value,str) and len(value)==16 and all(c in '0123456789abcdef' for c in value)


def validate_control(c):
    if not isinstance(c,dict) or set(c)!=set(CONTROL_FIELDS):raise ValueError('invalid control fields')
    if type(c['v']) is not int or c['v']!=1 or not identity(c['session']):raise ValueError('invalid control version/session')
    if type(c['seq']) is not int or not 0<=c['seq']<2147483647:raise ValueError('invalid control sequence')
    if not number(c['throttle'],-.5,.5) or not number(c['steering'],-1,1):raise ValueError('invalid control range')
    if any(type(c[k]) is not bool for k in ('fan','enabled','stop','reset')):raise ValueError('invalid control flag')
    if (not c['enabled'] or c['reset'] or c['stop']) and c['throttle']!=0:raise ValueError('disabled/reset/stop must be neutral')
    if (c['reset'] or c['stop']) and c['enabled']:raise ValueError('reset/stop cannot enable outputs')
    return c


def expand_control(c):
    if isinstance(c,list):
        if len(c)!=6 or type(c[5]) is not int or not 0<=c[5]<=15:raise ValueError('invalid compact controls')
        v,session,seq,throttle,steering,flags=c
        c=dict(v=v,session=session,seq=seq,throttle=throttle,steering=steering,
               enabled=bool(flags&1),fan=bool(flags&2),stop=bool(flags&4),reset=bool(flags&8))
    return validate_control(c)


def usb_control(c):
    c=validate_control(c)
    flags=int(c['enabled'])+2*int(c['fan'])+4*int(c['stop'])+8*int(c['reset'])
    wire=[1,c['session'],c['seq'],c['throttle'],c['steering'],flags]
    return USB_PREFIX+json.dumps(wire,separators=(',',':')).encode()+b'\n'


def pack_usb_state(s):
    return [1,'s',s['gateway_session'],s['rover_session'],s['channel'],s['peer_age_ms'],
            None if s['rover'] is None else _state(s['rover']),s['last_control_seq'],s['command_age_ms'],s['control_session']]


def unpack_usb_state(p):
    if not isinstance(p,list) or len(p)!=10 or type(p[0]) is not int or p[:2]!=[1,'s']:raise ValueError('invalid stream USB state')
    _,_,gateway,rover_id,channel,age,raw,seq,command_age,control_session=p
    if not identity(gateway) or (rover_id is not None and not identity(rover_id)):raise ValueError('invalid stream identity')
    if control_session is not None and not identity(control_session):raise ValueError('invalid control identity')
    if type(channel) is not int or not 1<=channel<=11:raise ValueError('invalid channel')
    for value in (age,command_age,seq):
        if value is not None and (type(value) is not int or not 0<=value<2147483647):raise ValueError('invalid stream age/sequence')
    remote=None if raw is None else _unstate(raw);m=(remote or {}).get('motion',{})
    return dict(v=1,type='state',protocol=PROTOCOL,gateway_session=gateway,rover_session=rover_id,
                channel=channel,peer_age_ms=age,control_peer_age_ms=age,usb_connected=True,
                radio_connected=remote is not None and age is not None and age<1000,
                bench=True if remote is None else remote['bench'],rover=remote,
                last_control_seq=seq,command_age_ms=command_age,control_session=control_session,
                applied_throttle=m.get('throttle',0),applied_steering=m.get('steering',0),
                latched=m.get('latched',False),manual_throttle_limit=m.get('manual_throttle_limit',.2),fan=(remote or {}).get('fan',False))


def read_usb_batch(endpoint):
    data=bytearray()
    for _ in range(17):
        part=endpoint.read()
        if len(data)+len(part)>8192:raise ValueError('USB backlog exceeds control budget')
        data.extend(part)
        if len(part)<512:return data
    raise ValueError('USB backlog did not drain')


class ControlLines:
    def __init__(self):self.buffer=bytearray();self.discard=False
    def feed(self,data):
        out=[]
        for byte in data:
            if byte==10:
                if not self.discard and self.buffer.startswith(USB_PREFIX):
                    try:out.append(expand_control(json.loads(self.buffer[len(USB_PREFIX):].decode())))
                    except (ValueError,TypeError,KeyError,UnicodeError):pass
                self.buffer=bytearray();self.discard=False
            elif not self.discard:
                self.buffer.append(byte)
                if len(self.buffer)>=MAX_LINE:self.discard=True
        return out


class Sequence:
    """Neutral handover; duplicates never renew a command's receipt deadline."""
    def __init__(self):self.session=None;self.seq=-1;self.retired=[]
    def accept(self,session,seq,neutral=True):
        if session!=self.session:
            if not neutral or session in self.retired:return False
            if self.session is not None:self.retired.append(self.session)
            self.retired=self.retired[-32:]
            self.session=session;self.seq=-1
        if seq<=self.seq:return False
        self.seq=seq;return True


def encode_packet(kind,session,seq,data,key,target=b'\0'*8):
    if kind not in ('control','status') or not isinstance(session,bytes) or len(session)!=8:raise ValueError('invalid stream header')
    if type(seq) is not int or not 0<=seq<2147483647:raise ValueError('invalid packet sequence')
    if kind=='control':
        c=validate_control(data)
        payload=[c[k] for k in CONTROL_FIELDS[1:]]
    else:
        # Preserve the existing sensor codec; omit autonomous mission fields on
        # this manual-RC wire protocol so the authenticated frame fits250bytes.
        payload=_state(data);m=payload[12]
        payload[12]=[m[0],m[1],m[2],m[3],m[5],m[16]]
        payload[13]=0 if data.get('last_control_seq') is None else data['last_control_seq']+1
        payload[14]=min(data.get('command_age_ms') or 0,999999)
        payload.append(data.get('control_session'))
    if not isinstance(target,bytes) or len(target)!=8:raise ValueError('invalid target boot identity')
    body=struct.pack('>3sB8s8sI',b'RC1',0 if kind=='control' else 1,session,target,seq)+json.dumps(payload,separators=(',',':')).encode()
    packet=body+_tag(body,key)
    if len(packet)>250:raise ValueError('stream packet exceeds250bytes')
    return packet


def decode_packet(packet,key,own_session=None):
    if not isinstance(packet,bytes) or not 42<=len(packet)<=250:raise ValueError('invalid stream packet')
    if not _equal(_tag(packet[:-16],key),packet[-16:]):raise ValueError('stream authentication failed')
    magic,kind,session,target,seq=struct.unpack('>3sB8s8sI',packet[:24])
    if magic!=b'RC1' or kind not in (0,1) or not 0<=seq<2147483647:raise ValueError('invalid stream header')
    try:
        p=json.loads(packet[24:-16].decode())
        if kind==0:
            if not isinstance(p,list) or len(p)!=8:raise ValueError('invalid control body')
            data=validate_control(dict(zip(CONTROL_FIELDS,[1]+p)))
        else:
            if not isinstance(p,list) or len(p)!=17 or not isinstance(p[12],list) or len(p[12])!=6:raise ValueError('invalid status body')
            control_session=p.pop()
            if control_session is not None and not identity(control_session):raise ValueError('invalid control session')
            last_seq=p[13]-1 if type(p[13]) is int and p[13]>0 else None
            age=p[14]
            m=p[12];p[12]=[m[0],m[1],m[2],m[3],1 if m[0] else 0,m[4],0,0,8000,5000,10000,30000,8000,5000,0,m[0],m[5],1]
            p[13]=p[14]=0;data=_unstate(p)
            data['last_control_seq']=last_seq;data['command_age_ms']=age if last_seq is not None else None
            data['control_session']=control_session
    except (KeyError,IndexError,TypeError,UnicodeError):raise ValueError('invalid stream payload')
    if own_session is not None and kind==0 and target!=own_session:
        neutral=not data['enabled'] and data['throttle']==0 and not data['fan'] and not data['reset']
        if not neutral:raise ValueError('command for another rover boot')
    return dict(kind='control' if kind==0 else 'status',session=session.hex(),seq=seq,data=data)


class StreamPeer:
    """Immediate encrypted-unicast transport, without a HELLO/permit handshake."""
    def __init__(self,transport,session):
        self.transport=transport;self.session=session;self.seq=0;self.receiver=Sequence();self.last_rx=None;self.errors=0;self.backlogged=False
    def send(self,kind,data):
        target=bytes.fromhex(self.receiver.session) if kind=='control' and self.receiver.session else b'\0'*8
        if kind=='control' and target==b'\0'*8 and (data['enabled'] or data['fan'] or data['reset']):return False
        packet=encode_packet(kind,self.session,self.seq,data,self.transport.options['auth_key'],target)
        self.seq+=1
        return self.transport.send(packet)
    def poll(self,now):
        out=[];self.backlogged=False
        for _ in range(65):
            mac,packet=self.transport.recv()
            if mac is None:return out
            if len(out)>=64:self.backlogged=True;return []
            if mac!=self.transport.options['peer_mac']:self.errors+=1;continue
            try:f=decode_packet(bytes(packet),self.transport.options['auth_key'],self.session)
            except (ValueError,TypeError):self.errors+=1;continue
            if self.receiver.accept(f['session'],f['seq']):
                self.last_rx=now;out.append(f)
        self.backlogged=True;return []


class StreamRover:
    def __init__(self,c,hardware):
        if c.get('motion_mode')!='manual_rc':raise ValueError('control stream requires explicit manual_rc profile')
        # Samples are independent of command delivery; only fresh close range blocks forward.
        from .rover import RoverTelemetry
        self.telemetry=RoverTelemetry(c,hardware)
        self.hardware=hardware;self.sequence=Sequence();self.command=None;self.last_at=None;self.latched=False;self.expired=True
        self.limit=c.get('manual_throttle_limit',.2);self.steering=0
    def receive(self,c,now):
        try:validate_control(c)
        except (ValueError,TypeError):return False
        if not self.sequence.accept(c['session'],c['seq']):return False
        self.command=dict(c);self.last_at=now;self.expired=False
        if c['stop']:self.latched=True
        elif c['reset']:self.latched=False
        self.steering=c['steering'];return True
    def fail(self):
        self.last_at=None;self.expired=True;self.hardware.safe()
    def step(self,now):
        c=self.command or {}
        if self.last_at is None or elapsed(now,self.last_at)>=COMMAND_TIMEOUT_MS:self.expired=True
        fresh=not self.expired
        enabled=fresh and not self.latched and c.get('enabled',False) and not self.hardware.bench
        m=self.telemetry.motion
        m.armed=enabled;m.latched=self.latched;m.throttle=max(-self.limit,min(self.limit,c.get('throttle',0))) if enabled else 0
        m.steering=self.steering;m.phase='manual' if enabled else 'idle'
        m.reason='emergency stop' if self.latched else 'hardware disabled' if self.hardware.bench else 'command expired' if not fresh else 'armed' if enabled else 'disarmed'
        if m.throttle>0:
            local=self.telemetry.local;distance=local.get('distance_cm');age=local.get('distance_age_ms')
            sampled=self.telemetry.last_sample
            age=age+elapsed(now,sampled) if type(age) is int and age>=0 and sampled is not None else None
            if local.get('distance_valid') is True and number(distance,2,450) and distance<5 and number(age,0,500):
                m.throttle=0;m.reason='obstacle'
        self.telemetry.fan_override=bool(fresh and not self.latched and not self.hardware.bench and c.get('fan',False))
        local=self.telemetry.local;gas=local.get('sensor_status',{}).get('gas',{});age=gas.get('age_ms')
        age=age+elapsed(now,self.telemetry.last_sample) if type(age) is int and age>=0 and self.telemetry.last_sample is not None else None
        self.telemetry.fan_auto=bool(fresh and not self.latched and not self.hardware.bench and local.get('gas_output')=='digital'
                                     and local.get('gas_triggered') is True and gas.get('state')=='digital_on' and number(age,0,499))
        self.hardware.apply(self.telemetry._snapshot(),self.telemetry._fan())
    def sample(self,now,clock=None):
        self.step(now)
        # RCWL's two bounded50ms echo phases plus bounded single-ROM temperature
        # work fit inside150ms. Never begin that work near the control deadline.
        if not self.expired and elapsed(now,self.last_at)>=350:return False
        try:self.telemetry.local=self.hardware.read()
        except Exception:self.telemetry.local={}
        if clock is not None:now=clock()
        self.telemetry.last_sample=now
        self.telemetry.hazard.update(now,self.telemetry.local.get('gas_raw'),self.telemetry.local.get('temperature_c'),
                                    gas_triggered=self.telemetry.local.get('gas_triggered'))
        self.step(now)
        return True
    def state(self,now):
        state=self.telemetry.state(now)
        state['last_control_seq']=self.sequence.seq if self.command else None
        state['command_age_ms']=None if self.last_at is None else max(500 if self.expired else 0,elapsed(now,self.last_at))
        state['control_session']=self.sequence.session
        return state


class StreamGateway:
    def __init__(self,peer):
        self.peer=peer;self.lines=ControlLines();self.sequence=Sequence();self.remote=None;self.remote_at=None
    def feed_usb(self,data,now):
        # Do not buffer/replay commands or synthesize a heartbeat. A new browser
        # must first send disabled neutral; every renewal comes from the browser.
        controls=self.lines.feed(data)
        accepted=[]
        for c in controls:
            if self.sequence.accept(c['session'],c['seq']):accepted.append(c)
        # Preserve an emergency stop even if another state shared its USB batch.
        if accepted:
            stop=next((c for c in reversed(accepted) if c['stop']),None)
            self.peer.send('control',stop or accepted[-1])
    def step(self,now):
        for frame in self.peer.poll(now):
            if frame['kind']=='status':self.remote=frame['data'];self.remote_at=now
    def state(self,now):
        age=None if self.remote_at is None else elapsed(now,self.remote_at)
        remote=None if self.remote is None else dict(self.remote)
        if remote is not None:
            remote['sensor_status']={k:dict(v) for k,v in remote.get('sensor_status',{}).items()}
            for value in remote['sensor_status'].values():
                if type(value.get('age_ms')) is int:value['age_ms']+=age
            remote['sensors']=dict(remote['sensors']);distance=remote['sensors'].get('distance_age_ms')
            if type(distance) is int:remote['sensors']['distance_age_ms']=distance+age
        m=(remote or {}).get('motion',{})
        return dict(v=1,type='state',protocol=PROTOCOL,gateway_session=self.peer.session.hex(),
                    rover_session=self.peer.receiver.session,usb_connected=True,
                    radio_connected=age is not None and age<1000,peer_age_ms=age,control_peer_age_ms=age,
                    channel=self.peer.transport.options['channel'],bench=True if remote is None else remote['bench'],rover=remote,
                    last_control_seq=(remote or {}).get('last_control_seq'),command_age_ms=(remote or {}).get('command_age_ms'),
                    control_session=(remote or {}).get('control_session'),
                    applied_throttle=m.get('throttle',0),applied_steering=m.get('steering',0),
                    latched=m.get('latched',False),manual_throttle_limit=m.get('manual_throttle_limit',.2),
                    fan=(remote or {}).get('fan',False))

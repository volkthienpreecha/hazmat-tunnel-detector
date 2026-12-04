"""Board runtime and UART transport shared with simulator integration tests."""
import json
from .protocol import FrameParser, Receiver, encode
from .control import Motion,Hazard,elapsed,configured_motion_mode

class Peer:
    def __init__(self,uart,session):
        self.uart=uart;self.session=session;self.seq=0;self.parser=FrameParser();self.receiver=Receiver()
        self.last_rx=None;self.now=0;self.last_hello=None;self.pending=None;self.offset=0;self.pending_kind=None;self.pending_at=0
    def send(self,kind,data):
        prefix=b''
        priority=kind=='stop' or (kind=='drive' and data.get('throttle')==0 and data.get('steering')==0)
        replace_telemetry=kind in ('arm','drive','inspect','reset') and self.pending_kind in ('hello','telemetry','ack')
        if (priority or replace_telemetry) and self.pending is not None:
            # Abort a partially sent JSON frame before the priority stop frame.
            if self.offset:prefix=b'\n'
            self.pending=None;self.offset=0
        if self.pending is not None:return False
        if kind=='telemetry' and (self.last_hello is None or elapsed(self.now,self.last_hello)>=1000):kind='hello';data={}
        if kind=='hello':self.last_hello=self.now
        self.pending=prefix+encode(dict(v=1,kind=kind,session=self.session,seq=self.seq,data=data));self.offset=0
        self.pending_kind=kind;self.pending_at=self.now;self.seq+=1
        return True
    def flush(self):
        if self.pending is not None:
            if self.pending_kind in ('arm','drive','inspect','reset') and elapsed(self.now,self.pending_at)>=200:
                # Never allow a delayed command to become fresh motion at the receiver.
                self.pending=b'\n' if self.offset else b'';self.offset=0;self.pending_kind='discard'
            n=self.uart.write(self.pending[self.offset:]) or 0;self.offset+=n
            if self.offset>=len(self.pending):self.pending=None
    def poll(self,now):
        self.now=now;self.flush();data=self.uart.read(256) or b'';out=[]
        for frame in self.parser.feed(data):
            if self.receiver.accept(frame):
                self.last_rx=now;out.append((frame,self.receiver.changed))
        return out

def load_config():
    with open('config.local.json') as f:return json.load(f)

class MotionNode:
    def __init__(self,c,hardware,peer):
        self.motion=Motion(c.get('allow_clear_path_retreat',False),c.get('inspection_ms',5000),c.get('turnaround_ms',500),c.get('safety'),configured_motion_mode(c),c.get('demo_timing'));self.hardware=hardware;self.peer=peer
        self.last_sample=None;self.last_send=None;self.sensors={};self.hazard='fault';self.hazard_at=None
        self.remote_range={};self.range_received=None;self.range_probes={};self.probe_seq=0
    def step(self,now):
        m=self.motion;peer=self.peer
        for frame,changed in peer.poll(now):
            if changed:m.halt('peer restarted');self.hazard_at=None;self.remote_range={};self.range_received=None;self.range_probes={}
            if frame['kind']=='telemetry':
                value=frame['data'].get('hazard')
                if value in ('normal','warning','danger','warming','fault'):
                    self.hazard=value;self.hazard_at=now;m.heartbeat(now)
                    if self.motion.mode=='hazard_range_guarded':
                        d=frame['data'];age=d.get('distance_age_ms')
                        probe=d.get('range_probe')
                        issued=self.range_probes.get(probe) if isinstance(probe,str) else None
                        # Receiver-issued probe bounds the full round trip, including
                        # sender queueing, partial writes and receiver backlog.
                        age=age+elapsed(now,issued) if type(age) is int and issued is not None else None
                        if d.get('distance_valid') is True and type(age) is int and 0<=age<=500:
                            self.remote_range=dict(distance_cm=d.get('distance_cm'),distance_valid=True,distance_age_ms=age)
                            self.range_received=now
                        else:self.remote_range={};self.range_received=None
            elif frame['kind'] in ('arm','drive','inspect','stop','reset'):
                ok=m.command(now,frame['kind'],frame['data']);peer.send('ack',dict(seq=frame['seq'],accepted=ok,motion=m.snapshot()))
        if self.last_sample is None or elapsed(now,self.last_sample)>=100:
            try:self.sensors=self.hardware.read()
            except Exception:self.sensors={}
            if self.motion.mode in ('timed_demo','hazard_range_guarded') and self.sensors:
                self.sensors=dict(distance_cm=None,tilt_deg=None,voltage=None,current_a=None,motion_sensor_status='not_installed')
            self.last_sample=now
        healthy=bool(self.sensors) and self.hazard_at is not None and elapsed(now,self.hazard_at)<1000
        inputs=dict(self.sensors,hazard=self.hazard,ready=healthy)
        if self.motion.mode=='hazard_range_guarded':
            inputs.update(self.remote_range)
            if self.range_received is None:inputs.update(distance_cm=None,distance_valid=False,distance_age_ms=None)
            else:inputs['distance_age_ms']=self.remote_range['distance_age_ms']+elapsed(now,self.range_received)
        m.update(now,inputs);self.hardware.apply(m.snapshot())
        if self.last_send is None or elapsed(now,self.last_send)>=200:
            packet=dict(self.sensors,motion=m.snapshot())
            if self.motion.mode=='hazard_range_guarded':packet.update({k:inputs.get(k) for k in ('distance_cm','distance_valid','distance_age_ms')})
            if self.motion.mode=='hazard_range_guarded':
                self.range_probes={k:v for k,v in self.range_probes.items() if elapsed(now,v)<=500}
                probe=peer.session+':'+str(self.probe_seq);self.probe_seq+=1
                packet['range_probe']=probe
                if peer.send('telemetry',packet) and peer.pending_kind=='telemetry':self.range_probes[probe]=now
            else:peer.send('telemetry',packet)
            self.last_send=now

async def run_motion(c,hardware,peer):
    import asyncio,time,machine
    if c.get('bench_mode')=='communication_only':
        from .bench import MotionBenchNode
        node=MotionBenchNode(c,peer)
    else:node=MotionNode(c,hardware,peer)
    watchdog=machine.WDT(timeout=2000)
    try:
        while True:
            node.step(time.ticks_ms());watchdog.feed();await asyncio.sleep_ms(20)
    finally:hardware.safe()

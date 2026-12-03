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
        self.motion=Motion(c.get('allow_clear_path_retreat',False),c.get('inspection_ms',5000),c.get('turnaround_ms',500),c.get('safety'),configured_motion_mode(c));self.hardware=hardware;self.peer=peer
        self.last_sample=None;self.last_send=None;self.sensors={};self.hazard='fault';self.hazard_at=None
    def step(self,now):
        m=self.motion;peer=self.peer
        for frame,changed in peer.poll(now):
            if changed:m.halt('peer restarted');self.hazard_at=None
            if frame['kind']=='telemetry':
                value=frame['data'].get('hazard')
                if value in ('normal','warning','danger','warming','fault'):
                    self.hazard=value;self.hazard_at=now;m.heartbeat(now)
            elif frame['kind'] in ('arm','drive','inspect','stop','reset'):
                ok=m.command(now,frame['kind'],frame['data']);peer.send('ack',dict(seq=frame['seq'],accepted=ok,motion=m.snapshot()))
        if self.last_sample is None or elapsed(now,self.last_sample)>=100:
            try:self.sensors=self.hardware.read()
            except Exception:self.sensors={}
            if self.motion.mode=='timed_demo' and self.sensors:
                self.sensors=dict(distance_cm=None,tilt_deg=None,voltage=None,current_a=None,motion_sensor_status='not_installed')
            self.last_sample=now
        healthy=bool(self.sensors) and self.hazard_at is not None and elapsed(now,self.hazard_at)<1000
        m.update(now,dict(self.sensors,hazard=self.hazard,ready=healthy));self.hardware.apply(m.snapshot())
        if self.last_send is None or elapsed(now,self.last_send)>=200:
            peer.send('telemetry',dict(self.sensors,motion=m.snapshot()));self.last_send=now

async def run_motion(c,hardware,peer):
    import asyncio,time,machine
    node=MotionNode(c,hardware,peer);watchdog=machine.WDT(timeout=2000)
    try:
        while True:
            node.step(time.ticks_ms());watchdog.feed();await asyncio.sleep_ms(20)
    finally:hardware.safe()

"""Communication-only bench runtime. Never imports or creates actuator adapters."""
from .boards import validate_pins, profile
from .control import elapsed


def validate_bench(c):
    if c.get('bench_mode') != 'communication_only':
        raise ValueError('invalid bench mode')
    if c.get('hardware_confirmed') is not False or c.get('bench_confirmed') is not False:
        raise ValueError('communication bench requires hardware/bench confirmations false')
    if c.get('role') not in ('motion','hazard'):
        raise ValueError('invalid bench role')
    if c['role']=='hazard' and c.get('hazard_mode')!='diagnostic':
        raise ValueError('Hazard communication bench requires stationary diagnostics')
    validate_pins(c,('uart_tx','uart_rx'))
    board=profile(c);pins=c['pins']
    if any(pins[key]!=board[key] for key in ('uart_tx','uart_rx')):
        raise ValueError('bench UART must use dedicated board TX/RX pins')
    if any(value in (pins['uart_tx'],pins['uart_rx']) for key,value in pins.items() if key not in ('uart_tx','uart_rx') and value is not None):
        raise ValueError('bench UART conflicts with another configured signal')


class MotionBenchNode:
    def __init__(self,c,peer):
        validate_bench(c)
        if c['role']!='motion':raise ValueError('Motion bench only')
        self.peer=peer;self.last_send=None;self.hazard_at=None;self.last_ack=None
        self.stopped=False;self.responses=[];self.dropped_acks=0

    def snapshot(self,now):
        age=elapsed(now,self.hazard_at) if self.hazard_at is not None else None
        return dict(armed=False,latched=self.stopped,throttle=0,steering=0,phase='idle',
                    reason='communication bench: outputs disabled',motion_mode='communication_only',
                    retreat_enabled=False,outputs_enabled=False,peer_age_ms=age,
                    peer_connected=age is not None and age<1000)

    def step(self,now):
        for frame,changed in self.peer.poll(now):
            if changed:self.hazard_at=None;self.responses=[]
            kind=frame['kind']
            if kind=='telemetry' and frame['data'].get('hazard') in ('normal','warning','danger','warming','fault'):
                self.hazard_at=now
            elif kind in ('arm','drive','inspect','stop','reset'):
                if kind=='stop':self.stopped=True
                if len(self.responses)<8:
                    self.responses.append(dict(seq=frame['seq'],accepted=kind=='stop',motion=self.snapshot(now)))
                else:self.dropped_acks+=1
            elif kind=='ack':self.last_ack=frame['data']
        if self.responses and self.peer.send('ack',self.responses[0]):self.responses.pop(0)
        if not self.responses and (self.last_send is None or elapsed(now,self.last_send)>=200):
            self.peer.send('telemetry',dict(motion=self.snapshot(now),bench_mode='communication_only',
                           motion_sensor_status='not_installed',dropped_acks=self.dropped_acks))
            self.last_send=now

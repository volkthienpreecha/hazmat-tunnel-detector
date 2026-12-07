"""External gateway: USB requests are local; cloud telemetry grants no authority."""
from .control import elapsed
from .demo import timing_request


class OperatorGateway:
    def __init__(self,peer,usb):
        self.peer,self.usb=peer,usb;self.remote=None;self.remote_at=None;self.roundtrip=0
        self.pending={};self.probes={};self.probe_seq=0;self.last_heartbeat=None;self.last_announce=None;self.last_state=None
        self.channel=getattr(peer.transport,'channel',None);self.scanning=False

    def _disarm(self):
        self.peer.send('disarm',{});self.pending={}

    def _fresh(self,now):
        return self.remote is not None and self.remote_at is not None and elapsed(now,self.remote_at)+self.roundtrip<500 and not self.scanning

    def feed_usb(self,data,now):
        if self.usb.expire(now):self._disarm()
        requests=self.usb.feed(data,now)
        # Read the newest permit before selecting command authority. Keep any
        # queued movement unsent until this whole USB batch can replace it.
        self._receive(now,flush=False)
        for request in requests:
            action=request['action'];payload=request['payload']
            if action in ('hello','heartbeat'):
                if action=='hello':self.usb.ack(request,True)
                continue
            if action not in ('stop','disarm'):
                remote=self.remote or {}
                fan_test=action=='fan' and remote.get('bench') is True and remote.get('fan_installed') is True and remote.get('sensor_status',{}).get('fan',{}).get('state')=='commanded_only'
                if not self._fresh(now) or (remote.get('bench',True) and not fan_test):
                    self.usb.ack(request,False,'rejected','fresh non-bench rover required');continue
                manual_rc=remote.get('motion',{}).get('motion_mode')=='manual_rc'
                if action in ('arm','drive','inspect','reset') and not manual_rc and self.remote['hazard']!='normal':
                    self.usb.ack(request,False,'rejected','normal local hazard state required');continue
                if action=='inspect':
                    if manual_rc:
                        self.usb.ack(request,False,'rejected','manual RC mode');continue
                    try:timing_request(payload,self.remote['motion']['demo_timing'],self.remote['motion']['retreat_enabled'])
                    except (ValueError,KeyError):self.usb.ack(request,False,'rejected','invalid timing or return permission');continue
            if len(self.pending)>=8 and action not in ('stop','disarm'):
                self.usb.ack(request,False,'rejected','radio command queue busy');continue
            data=dict(payload)
            if action not in ('stop','disarm'):data['permit']=self.remote['permit']
            seq=self.peer.send(action,data)
            if seq is None:self.usb.ack(request,False,'rejected','radio busy or awaiting peer');continue
            if action in ('stop','disarm'):self.pending={}
            self.pending[seq]=(request,now,self.usb.owner)
            if action!='drive':self.usb.ack(request,True,'queued')

    def _receive(self,now,flush=True):
        channel=getattr(self.peer.transport,'channel',None)
        if channel!=self.channel:
            self._disarm();self.remote=None;self.remote_at=None;self.probes={};self.peer.invalidate();self.channel=channel
        for frame,changed in self.peer.poll(now,flush=flush):
            if changed:self.remote=None;self.remote_at=None;self.pending={};self.probes={}
            if frame['kind']=='telemetry':
                data=frame['data'];at=self.probes.get(data.get('probe'))
                if at is not None and elapsed(now,at)<500:
                    self.remote=data;self.remote_at=now;self.roundtrip=elapsed(now,at)
            elif frame['kind']=='ack':
                ack=frame['data'];record=self.pending.pop(ack['seq'],None)
                if record is not None:
                    request,at,owner=record
                    if owner==self.usb.owner and self.usb.live(now) and elapsed(now,at)<500:
                        reason=None
                        if not ack['accepted'] and not ack['motion']['armed']:
                            reason='rover reports '+ack['motion']['reason']
                        self.usb.ack(request,ack['accepted'],'rover',reason)

    def step(self,now):
        if self.usb.expire(now):self._disarm()
        self._receive(now)
        self.pending={key:value for key,value in self.pending.items() if elapsed(now,value[1])<500}
        self.probes={key:at for key,at in self.probes.items() if elapsed(now,at)<500}
        if self.last_heartbeat is None or elapsed(now,self.last_heartbeat)>=50:
            probe=self.probe_seq
            permit=self.remote.get('permit',0) if self.remote else 0
            if self.peer.send('heartbeat',dict(operator_online=self.usb.live(now) and not self.scanning,permit=permit,probe=probe)) is not None:
                self.probes[probe]=now
                self.probe_seq+=1
                self.last_heartbeat=now
        # USB requests were already batched, so queued stop priority is retained.
        # Do not leave the heartbeat permission waiting through another USB tick.
        self.peer.flush(now)

    def state(self,now):
        fresh=self._fresh(now);remote=None
        age=elapsed(now,self.remote_at) if self.remote_at is not None else None
        if self.remote is not None:
            remote=dict(self.remote);remote['sensors']=dict(self.remote['sensors']);remote['motion']=dict(self.remote['motion'])
            remote['sensor_status']={key:dict(value) for key,value in self.remote['sensor_status'].items()}
            for value in remote['sensor_status'].values():
                if type(value.get('age_ms')) is int:value['age_ms']+=age+self.roundtrip
            distance=remote['sensors'];source=distance.get('distance_age_ms')
            if type(source) is int:distance['distance_age_ms']=source+age+self.roundtrip
            if not fresh or type(distance.get('distance_age_ms')) is not int or distance['distance_age_ms']>500:
                distance['distance_valid']=False;distance['distance_cm']=None
        return dict(v=1,type='state',gateway_session=self.usb.gateway_session,rover_session=self.peer.receiver.session,
                    usb_connected=self.usb.live(now),radio_connected=fresh,peer_age_ms=None if age is None else age+self.roundtrip,channel=self.channel,
                    control_peer_age_ms=None if self.scanning or self.peer.last_rx is None else elapsed(now,self.peer.last_rx),
                    bench=True if self.remote is None else self.remote.get('bench',True),rover=remote)

    def cloud_state(self,now):
        if not self._fresh(now):return None
        state=self.state(now)['rover'];state['source_max_age_ms']=max(0,500-elapsed(now,self.remote_at)-self.roundtrip)
        return state

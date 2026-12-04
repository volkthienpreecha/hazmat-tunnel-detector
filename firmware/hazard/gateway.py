"""Environmental controller and single-operator UART gateway."""
try:
    from shared.demo import timing_request
    from shared.control import Hazard,elapsed,number,gas_thresholds
except ImportError:
    from firmware.shared.demo import timing_request
    from firmware.shared.control import Hazard,elapsed,number,gas_thresholds

class Gateway:
    def __init__(self,config,hardware,peer,simulation=False):
        self.config=config;self.hardware=hardware;self.peer=peer;self.simulation=simulation
        self.communication_bench=config.get('bench_mode')=='communication_only';self.last_bench_stop=None;self.bench_probe_seq=None;self.bench_ack_seq=None;self.bench_ack_at=None;self.last_ack_at=None
        self.diagnostic=config.get('hazard_mode')=='diagnostic';self.local={}
        warning,danger=(30000,45000) if self.diagnostic else gas_thresholds(config)
        self.hazard=Hazard(warmup_ms=0 if self.diagnostic else config.get('gas_warmup_ms',60000),gas_warning=warning,gas_danger=danger);self.now=0
        self.sensors={};self.motion={'armed':False,'latched':False,'throttle':0,'steering':0,'phase':'idle','reason':'awaiting motion board'}
        self.motion_at=None;self.last_sample=None;self.last_send=None;self.owner=None;self.owner_at=None;self.events=[];self.event_seq=0;self.previous=None;self.last_ack=None;self.command_sequences={}
    def event(self,text):
        self.event_seq+=1;self.events.append(dict(id=self.event_seq,ms=self.now,text=text))
        if len(self.events)>40:self.events.pop(0)
    def step(self,now):
        self.now=now
        for frame,changed in (() if (self.diagnostic and not self.communication_bench) or self.peer is None else self.peer.poll(now)):
            if changed:
                self.last_ack=None;self.last_ack_at=None;self.bench_probe_seq=None;self.bench_ack_seq=None;self.bench_ack_at=None
                self.owner=None;self.motion_at=None;self.motion=dict(self.motion,armed=False,throttle=0,phase='idle',reason='motion board restarted',retreat_enabled=None);self.event('Motion board session changed')
            if frame['kind']=='telemetry':
                data=frame['data'];motion=data.get('motion')
                if isinstance(motion,dict) and type(motion.get('armed')) is bool and number(motion.get('throttle'),-.5,.5) and number(motion.get('steering'),-1,1):
                    self.motion=motion;self.sensors=data;self.motion_at=now
            elif frame['kind']=='ack':
                self.last_ack=frame['data'];self.last_ack_at=now
                ack=frame['data'];motion=ack.get('motion',{})
                if (self.communication_bench and type(ack.get('seq')) is int and ack['seq']==self.bench_probe_seq
                    and ack.get('accepted') is True and isinstance(motion,dict) and motion.get('armed') is False
                    and motion.get('throttle')==0 and motion.get('steering')==0 and motion.get('outputs_enabled') is False
                    and motion.get('motion_mode')=='communication_only'):
                    self.bench_ack_seq=ack['seq'];self.bench_ack_at=now
        if self.last_sample is None or elapsed(now,self.last_sample)>=100:
            try:local=self.hardware.read()
            except Exception:local={}
            self.local=local
            self.hazard.update(now,local.get('gas_raw'),local.get('temperature_c'));self.last_sample=now
            if self.diagnostic:self.hazard.level='unavailable'
            self.hardware.apply({'fan':self.hazard.fan})
        if (not self.diagnostic or self.communication_bench) and self.peer is not None and (self.last_send is None or elapsed(now,self.last_send)>=200):
            packet={'hazard':'fault' if self.diagnostic else self.hazard.level}
            if self.config.get('ultrasonic_location')=='hazard':
                packet.update(self.range_state())
                probe=self.sensors.get('range_probe')
                if isinstance(probe,str) and len(probe)<=64:packet['range_probe']=probe
            self.peer.send('telemetry',packet);self.last_send=now
        if self.communication_bench and self.peer is not None and self.motion_at is not None and (self.last_bench_stop is None or elapsed(now,self.last_bench_stop)>=1000):
            seq=self.peer.seq
            if self.peer.send('stop',{}):self.last_bench_stop=now;self.bench_probe_seq=seq
        state=(self.hazard.level,self.motion.get('phase'),self.motion.get('reason'))
        if state!=self.previous:self.event(' / '.join(str(x) for x in state));self.previous=state
    def healthy(self):return not self.diagnostic and self.motion_at is not None and elapsed(self.now,self.motion_at)<1000 and self.hazard.level=='normal' and self.motion.get('motion_mode') in ('sensor_guarded','timed_demo','hazard_range_guarded')
    def command(self,now,headers,action,payload):
        self.now=now
        if headers.get('x-operator-token')!=self.config['operator_token']:return {'error':'unauthorized'}
        if self.diagnostic:return {'error':'stationary diagnostics: motion commands disabled'}
        session=headers.get('x-operator-session','')
        if not isinstance(session,str) or not 1<=len(session)<=64:return {'error':'operator session required'}
        try:seq=int(headers.get('x-command-seq',''))
        except (ValueError,TypeError):return {'error':'command sequence required'}
        if not 0<=seq<2147483647 or seq<=self.command_sequences.get(session,-1):return {'error':'stale command sequence'}
        if session not in self.command_sequences and len(self.command_sequences)>=8:return {'error':'operator session limit; restart gateway'}
        self.command_sequences[session]=seq
        if action not in ('arm','drive','inspect','stop','reset'):return {'error':'unknown action'}
        if not isinstance(payload,dict):return {'error':'invalid payload'}
        if action=='drive' and (not number(payload.get('throttle'),-.5,.5) or not number(payload.get('steering'),-1,1)):return {'error':'invalid drive'}
        if action not in ('stop',):
            if not self.healthy():return {'error':'fresh normal telemetry required'}
            if self.owner is not None and self.owner!=session and elapsed(now,self.owner_at)<2000:return {'error':'another operator holds control'}
            if action in ('drive','inspect') and self.owner!=session:return {'error':'arm first'}
        if action=='inspect' and payload:
            limits=self.motion.get('demo_timing')
            if not isinstance(limits,dict):return {'error':'fresh Motion timing capability required'}
            try:timing_request(payload,limits,self.motion.get('retreat_enabled'))
            except ValueError as error:return {'error':str(error)}
        if not self.peer.send(action,payload):return {'error':'UART busy, command not queued'}
        if action=='stop':self.owner=None
        else:self.owner=session;self.owner_at=now
        if action!='drive':self.event('Requested '+action)
        return {'queued':True,'action':action}
    def range_state(self):
        data={k:self.local.get(k) for k in ('distance_cm','distance_valid','distance_age_ms')}
        age=data['distance_age_ms']
        if type(age) is int and self.last_sample is not None:
            age+=elapsed(self.now,self.last_sample);data['distance_age_ms']=age
        if type(age) is not int or not 0<=age<=500:
            data['distance_valid']=False;data['distance_cm']=None
        return data
    def state(self):
        age=elapsed(self.now,self.motion_at) if self.motion_at is not None else None
        retreat=self.motion.get('retreat_enabled')
        if age is None or age>=1000 or type(retreat) is not bool:retreat=None
        motion_mode=self.motion.get('motion_mode')
        if age is None or age>=1000 or motion_mode not in ('sensor_guarded','timed_demo','hazard_range_guarded','communication_only'):motion_mode=None
        ack_age=elapsed(self.now,self.last_ack_at) if self.last_ack_at is not None else None
        bench_age=elapsed(self.now,self.bench_ack_at) if self.bench_ack_at is not None else None
        bench_ok=(self.communication_bench and age is not None and age<1000 and bench_age is not None and bench_age<1000
                  and self.bench_ack_seq==self.bench_probe_seq and self.last_bench_stop is not None and elapsed(self.now,self.last_bench_stop)<1000)
        sensors={k:v for k,v in self.sensors.items() if k!='motion'}
        if self.config.get('ultrasonic_location')=='hazard':sensors.update(self.range_state())
        return dict(mode='simulation' if self.simulation else 'hardware',diagnostic=self.diagnostic,uptime_ms=self.now,peer_age_ms=age,connected=(not self.diagnostic or self.communication_bench) and age is not None and age<1000,
                    hazard=self.hazard.level,fan=None if self.diagnostic else self.hazard.fan,fan_requested=self.hazard.fan,fan_installed=self.config.get('fan_installed',True),gas_raw=self.hazard.gas,temperature_c=self.hazard.temp,
                    sensors=sensors,sensor_status=self.local.get('sensor_status',{}),gas_uv=self.local.get('gas_uv'),gas_sensor_uv=self.local.get('gas_sensor_uv'),motion=self.motion,events=self.events,last_ack=None if self.communication_bench and (age is None or age>=1000 or ack_age is None or ack_age>=1000) else self.last_ack,
                    bench_link=dict(enabled=self.communication_bench,probe_seq=self.bench_probe_seq,ack_seq=self.bench_ack_seq,stop_acknowledged=bench_ok),
                    retreat_enabled=retreat,motion_mode=motion_mode,local_age_ms=elapsed(self.now,self.last_sample) if self.last_sample is not None else None)
    def request(self,path,headers,obj):
        if path=='/api/command':return self.command(self.now,headers,obj.get('action'),obj.get('payload',{}))
        return {'error':'scenario endpoint only available in simulation'}

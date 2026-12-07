"""Application USB lines, isolated from REPL noise and never evaluated as code."""
import json
from .control import elapsed,number

PREFIX=b'@HZ1 '
MAX_LINE=2048
USB_LEASE_MS=200
ACTIONS=('hello','heartbeat','arm','drive','inspect','stop','disarm','reset','fan')
ACK_STAGES=('queued','rover','rejected')


def encode_usb(message):
    if message.get('type')=='state' and message.get('protocol')=='control_stream_v1':
        from .stream import pack_usb_state
        return PREFIX+json.dumps(pack_usb_state(message),separators=(',',':')).encode()+b'\n'
    if 'action' in message:
        if not _valid_request(message):raise ValueError('invalid application request')
        action=message['action'];payload=message['payload']
        if action=='hello':payload=payload['challenge']
        elif action=='drive':payload=[payload['throttle'],payload['steering']]
        elif action=='fan':payload=payload['on']
        message=[1,message['seq'],message['session'],message['gateway_session'],ACTIONS.index(action),payload]
    elif message.get('type')=='ack':
        if not _valid_ack(message):raise ValueError('invalid application acknowledgement')
        compact=[1,'a',message['gateway_session'],message['session'],message['request_seq'],int(message['accepted']),ACK_STAGES.index(message['stage'])]
        if 'reason' in message:compact.append(message['reason'])
        message=compact
    elif message.get('type')=='state' and message.get('rover') is not None:
        from .wireless import _state
        message=dict(message);message['rover_compact']=_state(message.pop('rover'))
    packet=PREFIX+json.dumps(message,separators=(',',':')).encode()+b'\n'
    if len(packet)>MAX_LINE:raise ValueError('USB line too large')
    return packet


def expand_usb(message):
    if isinstance(message,list):
        if len(message)>1 and message[1]=='s':
            from .stream import unpack_usb_state
            return unpack_usb_state(message)
        if len(message)>1 and message[1]=='a':
            if len(message) not in (7,8) or type(message[5]) is not int or message[5] not in (0,1) or type(message[6]) is not int or not 0<=message[6]<len(ACK_STAGES):raise ValueError('invalid compact acknowledgement')
            compact=message
            message=dict(v=compact[0],type='ack',gateway_session=compact[2],session=compact[3],request_seq=compact[4],accepted=compact[5]==1,stage=ACK_STAGES[compact[6]])
            if len(compact)==8:message['reason']=compact[7]
            if not _valid_ack(message):raise ValueError('invalid compact acknowledgement')
            return message
        if len(message)!=6 or type(message[4]) is not int or not 0<=message[4]<len(ACTIONS):raise ValueError('invalid compact request')
        action=ACTIONS[message[4]];payload=message[5]
        if action=='hello':payload=dict(challenge=payload)
        elif action=='drive':
            if not isinstance(payload,list) or len(payload)!=2:raise ValueError('invalid compact drive')
            payload=dict(throttle=payload[0],steering=payload[1])
        elif action=='fan':payload=dict(on=payload)
        message=dict(v=message[0],seq=message[1],session=message[2],gateway_session=message[3],action=action,payload=payload)
        if not _valid_request(message):raise ValueError('invalid compact request')
    if not isinstance(message,dict):raise ValueError('invalid USB message')
    if 'rover_compact' in message:
        from .wireless import _unstate
        message=dict(message);message['rover']=_unstate(message.pop('rover_compact'))
    return message


def _hex(value):return isinstance(value,str) and len(value)==16 and all(c in '0123456789abcdef' for c in value)


def valid_payload(action,p):
    if not isinstance(p,dict):return False
    if action=='hello':return set(p)=={'challenge'} and isinstance(p['challenge'],str) and len(p['challenge'])<=64
    if action=='drive':return set(p)=={'throttle','steering'} and number(p['throttle'],-.5,.5) and number(p['steering'],-1,1)
    if action=='fan':return set(p)=={'on'} and type(p['on']) is bool
    if action=='inspect':return (set(p)=={'forward_ms','dwell_ms','return_enabled'} and type(p['return_enabled']) is bool
                                and type(p['forward_ms']) is int and 100<=p['forward_ms']<=120000
                                and type(p['dwell_ms']) is int and 100<=p['dwell_ms']<=30000)
    return not p


def _valid_request(value):
    return (isinstance(value,dict) and set(value)==set(('v','session','seq','gateway_session','action','payload'))
            and type(value['v']) is int and value['v']==1 and _hex(value['session']) and _hex(value['gateway_session'])
            and type(value['seq']) is int and 0<=value['seq']<2147483647
            and value['action'] in ACTIONS and valid_payload(value['action'],value['payload']))


def _valid_ack(value):
    fields=set(('v','type','gateway_session','session','request_seq','accepted','stage'))
    return (isinstance(value,dict) and set(value) in (fields,fields|{'reason'})
            and type(value['v']) is int and value['v']==1 and value['type']=='ack'
            and _hex(value['gateway_session']) and _hex(value['session'])
            and type(value['request_seq']) is int and 0<=value['request_seq']<2147483647
            and type(value['accepted']) is bool and value['stage'] in ACK_STAGES
            and ('reason' not in value or isinstance(value['reason'],str) and len(value['reason'])<=96))


class USBSession:
    def __init__(self,gateway_session,nonce):
        if not _hex(gateway_session):raise ValueError('gateway boot identity required')
        self.gateway_session=gateway_session;self.nonce=nonce;self.challenge=nonce()
        self.owner=None;self.last_rx=None;self.sequences={};self.buffer=bytearray();self.discard=False;self.responses=[]

    def hello(self):return dict(v=1,type='hello',gateway_session=self.gateway_session,challenge=self.challenge)

    def live(self,now):return self.owner is not None and self.last_rx is not None and elapsed(now,self.last_rx)<USB_LEASE_MS

    def expire(self,now):
        if self.owner is not None and not self.live(now):
            self.owner=None;self.last_rx=None;self.challenge=self.nonce();self.responses=[];return True
        return False

    def ack(self,request,accepted,stage='queued',reason=None):
        out=dict(v=1,type='ack',gateway_session=self.gateway_session,request_seq=request['seq'],session=request['session'],accepted=accepted,stage=stage)
        if reason:out['reason']=reason[:96]
        if len(self.responses)<8:self.responses.append(out)

    def _request(self,value,now):
        if not _valid_request(value) or value['gateway_session']!=self.gateway_session:return None
        seq=value['seq'];session=value['session'];action=value['action'];p=value['payload']
        if seq<=self.sequences.get(session,-1):return None
        if action=='hello':
            if p['challenge']!=self.challenge or (self.owner is not None and self.owner!=session):return None
            if session not in self.sequences and len(self.sequences)>=8:
                self.ack(value,False,'rejected','USB session limit; restart gateway disarmed');return None
            self.owner=session;self.last_rx=now
        elif self.owner!=session or not self.live(now):return None
        self.sequences[session]=seq;self.last_rx=now
        return value

    def feed(self,data,now):
        self.expire(now);out=[]
        if isinstance(data,str):data=data.encode()
        for byte in data:
            if byte==10:
                if not self.discard and self.buffer.startswith(PREFIX):
                    try:request=self._request(expand_usb(json.loads(self.buffer[len(PREFIX):].decode())),now)
                    except (ValueError,TypeError,KeyError,UnicodeError):request=None
                    if request:out.append(request)
                self.buffer=bytearray();self.discard=False
            elif not self.discard:
                self.buffer.append(byte)
                if len(self.buffer)>=MAX_LINE:self.buffer=bytearray();self.discard=True
        return out


class StdioUSB:
    """Bounded poll/read/write work; independent rover leases cover USB stalls."""
    def __init__(self,stdin=None,stdout=None,poller=None):
        if stdin is None:
            import sys
            stdin,stdout=sys.stdin,sys.stdout
        if poller is None:
            import select
            poller=select.poll();poller.register(stdin,select.POLLIN)
        self.stdin,self.stdout,self.poller=stdin,stdout,poller
        self.pending=b'';self.offset=0;self.state=None;self.queue=[];self.queued_lines=0

    def read(self):
        data=bytearray()
        for _ in range(512):
            if not self.poller.poll(0):break
            ch=self.stdin.read(1)
            if not ch:break
            data.extend(ch.encode() if isinstance(ch,str) else ch)
        return data

    def offer(self,message):
        line=encode_usb(message)
        if message.get('type')=='state':self.state=line
        elif len(self.queue)<8:self.queue.append(line)

    def flush(self,chunks=4):
        # Native ESP32 USB Serial/JTAG has a64B FIFO. Each write must flush
        # that FIFO; a larger native write can time out and silently lose bytes.
        # Keep a bounded256B tick while servicing the host between packets.
        for _ in range(chunks):
            if not self.pending:
                # Reuse the remainder of this tick after a short ACK. Reserve
                # a latest-state slot under sustained command/reply pressure.
                if self.state is not None and (not self.queue or self.queued_lines>=3):
                    self.pending=self.state;self.state=None;self.queued_lines=0
                elif self.queue:
                    self.pending=self.queue.pop(0);self.queued_lines=min(3,self.queued_lines+1)
                else:break
                self.offset=0
            chunk=self.pending[self.offset:self.offset+64]
            n=self.stdout.write(chunk.decode())
            if n is None:n=len(chunk)
            if n<=0:break
            self.offset+=n
            if self.offset>=len(self.pending):self.pending=b'';self.offset=0

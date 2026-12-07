"""Local-only serial/Web-Streams fallback and optional independent cloud publisher."""
import argparse
import base64
from collections import deque
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import logging
from logging.handlers import QueueHandler,QueueListener,RotatingFileHandler
from pathlib import Path
from queue import SimpleQueue
import secrets
import threading
import sys
import time
import urllib.request
from urllib.parse import parse_qs,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from firmware.shared.usb import PREFIX,MAX_LINE,encode_usb,expand_usb,valid_payload
from firmware.shared.telemetry import feeds,options
from firmware.shared.stream import USB_PREFIX as STREAM_PREFIX,expand_control,usb_control

ROOT=Path(__file__).resolve().parents[1]
MAX_CONNECTIONS=32
CONNECTION_IDLE_S=2
WRITE_WAIT_S=.08
CONTROL_KEYS=frozenset(('w','a','s','d','arrowup','arrowleft','arrowdown','arrowright','c','f','escape',' '))
INPUT_EVENTS=frozenset(('key_down','key_up','held_retry','controls_paused'))


def log_entry(kind,**details):
    return json.dumps(dict(at=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),kind=kind,**details))


def rotating_log(name,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    output=RotatingFileHandler(path,maxBytes=2_000_000,backupCount=3,encoding='utf-8')
    queue=SimpleQueue()
    logger=logging.getLogger(name);logger.setLevel(logging.INFO);logger.propagate=False
    logger.addHandler(QueueHandler(queue))
    return logger,QueueListener(queue,output),output


def open_usb_port(serial_module,path):
    port=serial_module.Serial(port=None,baudrate=115200,timeout=.05,write_timeout=.2,exclusive=True)
    port.dtr=False;port.rts=False;port.port=path;port.open()
    return port


def identified_opener(identity,vid,pid,ports,open_port):
    def reopen():
        matches=[p.device for p in ports() if p.serial_number==identity and p.vid==vid and p.pid==pid]
        if len(matches)!=1:raise OSError('identified gateway missing or ambiguous')
        return open_port(matches[0])
    return reopen


def link_snapshot(state):
    rover=state.get('rover')
    motion=rover.get('motion') if isinstance(rover,dict) else None
    motion=motion if isinstance(motion,dict) else {}
    return dict(
        **{key:state.get(key) for key in ('channel','usb_connected','radio_connected',
                                         'peer_age_ms','control_peer_age_ms','bench')},
        **{key:motion.get(key) for key in ('armed','latched','phase','reason','motion_mode')},
        **{key:rover.get(key) for key in ('permit','probe') if isinstance(rover,dict)},
    )


class Bridge:
    def __init__(self,serial,reconnect=None,link_logger=None,input_logger=None,stream_mode=False):
        self.serial=serial;self.lock=threading.Lock();self.write_lock=threading.Lock()
        self.stream_mode=stream_mode;self.stream_owner=None
        self.changed=threading.Condition(self.lock)
        self.clock=time.monotonic;self.connections={};self.last_connection=None
        self.rows=deque(maxlen=64);self.cursor=0;self.buffer=bytearray();self.discard=False
        self.latest=None;self.latest_at=None;self.last_request=None;self.running=True
        self.connected=True;self.generation=0;self.reconnect=reconnect
        self.retry_at=None;self.retry_delay=.5
        self.events=deque(maxlen=32)
        self.link_logger=link_logger
        self.input_logger=input_logger
        self.last_motion_output=None
        self.last_drive_at=None
        self.counts=dict(serial_errors=0,serial_reopens=0,write_timeouts=0,read_overruns=0,radio_offline=0,radio_session_changes=0)

    def _event(self,kind,**details):
        # Caller holds the bridge lock. Keep credentials and application payloads
        # out of this bounded diagnostic history.
        event=dict(at=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),kind=kind,**details)
        self.events.append(event)
        if self.link_logger is not None:self.link_logger.info(json.dumps(event))

    def status(self):
        with self.lock:
            age=None if self.latest_at is None else max(0,int(self.clock()*1000)-self.latest_at)
            return dict(connected=self.connected,generation=self.generation,state_age_ms=age,
                        counts=dict(self.counts),events=list(self.events))

    def _input(self,kind,**details):
        if self.input_logger is not None:self.input_logger.info(log_entry(kind,**details))

    def record_inputs(self,records,connection):
        if not isinstance(records,list) or not 0<len(records)<=16:raise ValueError('invalid input batch')
        for record in records:
            if (not isinstance(record,dict) or set(record)!={'event','key','client_ms'}
                    or record['event'] not in INPUT_EVENTS
                    or not (record['key'] is None if record['event']=='controls_paused' else record['key'] in CONTROL_KEYS)
                    or type(record['client_ms']) is not int or not 0<=record['client_ms']<2**53):
                raise ValueError('invalid control input')
        with self.lock:
            self._prune_connections()
            if connection not in self.connections:raise ValueError('local connection expired')
            for record in records:
                self._input('browser_input',**record)

    def ingest(self,data,now,generation=None):
        with self.changed:
            if generation is not None and (not self.connected or generation!=self.generation):return
            self.cursor+=1;self.rows.append((self.cursor,bytes(data)))
            for byte in data:
                if byte==10:
                    if not self.discard and self.buffer.startswith(PREFIX):
                        try:value=expand_usb(json.loads(self.buffer[len(PREFIX):]))
                        except (ValueError,TypeError,KeyError,IndexError,UnicodeError):value=None
                        if self.input_logger is not None and isinstance(value,dict) and value.get('type')=='ack':
                            self._input('usb_ack',**{key:value.get(key) for key in
                                        ('request_seq','stage','accepted','reason','gateway_session')},
                                        operator_session=value.get('session'))
                        if isinstance(value,dict) and value.get('v')==1 and value.get('type')=='state':
                            previous=self.latest
                            if previous is not None:
                                gap_ms=now-self.latest_at
                                if gap_ms>500:self._event('gateway_state_gap',gap_ms=gap_ms,**link_snapshot(value))
                                if previous.get('radio_connected') is True and value.get('radio_connected') is False:
                                    self.counts['radio_offline']+=1;self._event('radio_offline',**link_snapshot(value))
                                if previous.get('usb_connected') is True and value.get('usb_connected') is False:
                                    self._event('operator_lease_lost',**link_snapshot(value))
                                if any(previous.get(k)!=value.get(k) for k in ('gateway_session','rover_session')):
                                    self.counts['radio_session_changes']+=1
                                    self._event('radio_session_changed',gateway_changed=previous.get('gateway_session')!=value.get('gateway_session'),
                                                rover_changed=previous.get('rover_session')!=value.get('rover_session'),**link_snapshot(value))
                                if previous.get('channel')!=value.get('channel'):
                                    self._event('radio_channel_changed',previous_channel=previous.get('channel'),**link_snapshot(value))
                                if link_snapshot(previous)['armed'] is True and link_snapshot(value)['armed'] is False:
                                    self._event('rover_disarmed',**link_snapshot(value))
                            if value.get('radio_connected') is True and (previous is None or previous.get('radio_connected') is not True):
                                self._event('radio_online',**link_snapshot(value))
                            if self.input_logger is not None and value.get('radio_connected') is True:
                                rover=value.get('rover')
                                motion=rover.get('motion') if isinstance(rover,dict) else None
                                if isinstance(motion,dict):
                                    output={key:motion.get(key) for key in ('armed','outputs_enabled','throttle','steering','reason')}
                                    if output!=self.last_motion_output or (previous or {}).get('radio_connected') is not True:
                                        self._input('rover_reported_output',**output)
                                        self.last_motion_output=output
                            self.latest=value;self.latest_at=now
                    self.buffer=bytearray();self.discard=False
                elif not self.discard:
                    self.buffer.append(byte)
                    if len(self.buffer)>=MAX_LINE:self.buffer=bytearray();self.discard=True
            self.changed.notify_all()

    def _prune_connections(self):
        now=self.clock()
        self.connections={key:at for key,at in self.connections.items() if now-at<CONNECTION_IDLE_S}

    def _connection(self,connection):
        if connection is None:return # Legacy local host helpers use the shared token.
        self._prune_connections()
        if connection not in self.connections:raise ValueError('local serial connection closed or expired')
        self.connections[connection]=self.clock()

    def open_connection(self):
        with self.lock:
            self._prune_connections()
            if len(self.connections)>=MAX_CONNECTIONS:raise OSError('too many local serial connections')
            connection=secrets.token_hex(16);self.connections[connection]=self.clock()
            return connection

    def read(self,after,wait_ms=0,connection=None):
        if not 0<=wait_ms<=100:raise ValueError('invalid local read wait')
        with self.changed:
            self._connection(connection)
            if not self.running:raise OSError('local serial connection unavailable')
            if self.cursor<=after and self.running and wait_ms:
                self.changed.wait(timeout=wait_ms/1000)
            self._connection(connection)
            if not self.running:raise OSError('local serial connection unavailable')
            link=dict(connected=self.connected,generation=self.generation)
            if self.rows and after<self.rows[0][0]-1:
                self.counts['read_overruns']+=1;self._event('browser_read_overrun')
                return dict(cursor=self.cursor,lost=True,data='',**link)
            data=b''.join(value for cursor,value in self.rows if cursor>after)
            return dict(cursor=self.cursor,lost=False,data=base64.b64encode(data).decode(),**link)

    def write(self,data,connection=None,expires_at=None):
        if self.stream_mode:return self.write_stream(data,connection,expires_at)
        with self.lock:
            if not self.running or not self.connected:raise OSError('local serial connection unavailable')
            generation=self.generation
        deadline=min(expires_at if expires_at is not None else float('inf'),self.clock()+WRITE_WAIT_S)
        if not isinstance(data,bytes) or len(data)>MAX_LINE or not data.startswith(PREFIX) or not data.endswith(b'\n') or b'\n' in data[:-1]:raise ValueError('one protocol line required')
        if any(byte<32 or byte>126 for byte in data[:-1]):raise ValueError('REPL control bytes forbidden')
        try:value=expand_usb(json.loads(data[len(PREFIX):]))
        except (ValueError,UnicodeError):raise ValueError('invalid protocol JSON')
        if not isinstance(value,dict) or set(value)!=set(('v','session','seq','gateway_session','action','payload')) or value['v']!=1 or not valid_payload(value['action'],value['payload']):raise ValueError('invalid application request')
        if value['action'] not in ('hello','heartbeat','arm','drive','inspect','stop','disarm','reset','fan'):raise ValueError('unknown request')
        def identity(value):return isinstance(value,str) and len(value)==16 and all(c in '0123456789abcdef' for c in value)
        if type(value['v']) is not int or not identity(value['session']) or not identity(value['gateway_session']) or type(value['seq']) is not int or not 0<=value['seq']<2147483647:raise ValueError('invalid request identity/sequence')
        if value['action']=='hello' and not identity(value['payload'].get('challenge')):raise ValueError('invalid gateway challenge')
        data=encode_usb(value)
        remaining=deadline-self.clock()
        def expired():
            with self.lock:self.counts['write_timeouts']+=1;self._event('write_deadline')
            raise OSError('local serial write queue expired')
        if remaining<=0 or not self.write_lock.acquire(timeout=remaining):expired()
        try:
            if self.clock()>=deadline:expired()
            with self.lock:
                self._connection(connection)
                if not self.running or not self.connected or generation!=self.generation:raise OSError('local serial connection unavailable')
            try:
                if self.serial.write(data)!=len(data):raise OSError('partial serial write; control lease will expire')
            except OSError as error:
                self.serial_lost('write',error);raise
            with self.lock:
                if not self.connected or generation!=self.generation:raise OSError('USB connection changed during write')
                self.last_request=value;self.last_connection=connection
                action=value['action']
                if action not in ('hello','heartbeat'):
                    self._input('usb_command',action=action,seq=value['seq'],gateway_session=value['gateway_session'],
                                operator_session=value['session'],**(value['payload'] if action in ('drive','fan') else {}))
                if action=='drive':self.last_drive_at=self.clock()
                if action in ('disarm','stop') and self.last_drive_at is not None:
                    since_drive_ms=int((self.clock()-self.last_drive_at)*1000)
                    if since_drive_ms<=2000:
                        self._event('operator_stop_after_drive',action=action,since_drive_ms=since_drive_ms,
                                    **link_snapshot(self.latest or {}))
                    self.last_drive_at=None
        finally:self.write_lock.release()

    def write_stream(self,data,connection,expires_at=None):
        if not isinstance(data,bytes) or not data.startswith(STREAM_PREFIX) or not data.endswith(b'\n') or b'\n' in data[:-1] or len(data)>1024:
            raise ValueError('one stream control line required')
        if any(byte<32 or byte>126 for byte in data[:-1]):raise ValueError('REPL bytes forbidden')
        try:c=expand_control(json.loads(data[len(STREAM_PREFIX):]))
        except (ValueError,TypeError,KeyError):raise ValueError('invalid stream command')
        deadline=min(expires_at if expires_at is not None else float('inf'),self.clock()+WRITE_WAIT_S)
        if not self.write_lock.acquire(timeout=max(0,deadline-self.clock())):raise OSError('stream write busy')
        try:
            if self.clock()>=deadline:raise OSError('stream write expired')
            with self.lock:
                self._connection(connection)
                if not self.running or not self.connected:raise OSError('gateway USB unavailable')
                if self.stream_owner is not None and self.stream_owner!=connection and self.stream_owner in self.connections:
                    raise ValueError('another browser owns stream controls')
                old=self.last_request
                if self.stream_owner==connection and old and old.get('session')==c['session'] and c['seq']<=old['seq']:return
                self.stream_owner=connection
            try:
                if self.serial.write(usb_control(c))!=len(usb_control(c)):raise OSError('partial stream write')
            except OSError as error:self.serial_lost('write',error);raise
            with self.lock:
                self.last_request=c;self.last_connection=connection
                self._input('stream_control',**{k:c[k] for k in ('seq','throttle','steering','fan','enabled','stop','reset')})
        finally:self.write_lock.release()

    def disconnect(self,connection=None):
        # Revoke before waiting on serial: an older HTTP handler may still be
        # queued behind a write when the browser cancels or closes its stream.
        with self.changed:
            if connection is not None:self.connections.pop(connection,None)
            self.changed.notify_all()
        if not self.write_lock.acquire(timeout=WRITE_WAIT_S):return
        try:
            with self.lock:
                request=self.last_request
                if connection is not None and connection!=self.last_connection:return
            if request is not None:
                if self.stream_mode:
                    stop=dict(request,seq=request['seq']+1,throttle=0,enabled=False,fan=False,reset=False)
                    data=usb_control(stop)
                else:
                    stop=dict(request,seq=request['seq']+1,action='disarm',payload={})
                    data=encode_usb(stop)
                try:
                    if self.serial.write(data)==len(data):
                        with self.lock:self.last_request=stop
                except OSError:pass
        finally:self.write_lock.release()

    def serial_lost(self,operation='read',error=None):
        with self.changed:
            if not self.connected:return
            self.connected=False;self.generation+=1;self.cursor+=1
            self.counts['serial_errors']+=1
            self._event('serial_error',operation=operation,error_type=type(error).__name__ if error is not None else 'unknown',errno=getattr(error,'errno',None))
            self.rows.clear();self.buffer=bytearray();self.discard=False
            self.latest=None;self.latest_at=None;self.last_request=None;self.last_connection=None
            self.last_drive_at=None
            self.last_motion_output=None
            self.retry_delay=.5;self.retry_at=self.clock()+self.retry_delay
            if self.reconnect is None:self.running=False
            self.changed.notify_all()
        print('Gateway USB interrupted; controls revoked, waiting for the same device',flush=True)

    def pump_once(self):
        if not self.connected:
            if self.reconnect is None or self.clock()<self.retry_at:return
            try:
                with self.write_lock:
                    try:self.serial.close()
                    except OSError:pass # A revoked OS handle must not block reopen.
                    port=self.reconnect()
                    with self.changed:
                        if not self.running:port.close();return
                        self.serial=port;self.connected=True
                        self.counts['serial_reopens']+=1;self._event('serial_reopened')
                        self.retry_at=None;self.retry_delay=.5;self.changed.notify_all()
                print('Identified gateway USB reopened; waiting for fresh telemetry',flush=True)
            except OSError:
                self.retry_delay=min(self.retry_delay*2,5);self.retry_at=self.clock()+self.retry_delay
            return
        with self.lock:generation=self.generation
        try:
            data=self.serial.read(1)
            waiting=min(getattr(self.serial,'in_waiting',0),4095)
            if data and waiting:data+=self.serial.read(waiting)
        except Exception as error:
            self.serial_lost('read',error);return
        if data:self.ingest(data,int(time.monotonic()*1000),generation)

    def pump(self):
        while self.running:
            self.pump_once()
            if not self.connected and self.running:time.sleep(.05)


def cloud_values(bridge,now):
    with bridge.lock:
        value=bridge.latest;at=bridge.latest_at
        if value is None or at is None or not 0<=now-at<500 or value.get('radio_connected') is not True:return None
        peer=value.get('peer_age_ms')
        if type(peer) is not int or peer<0 or peer+now-at>=500:return None
        raw=value.get('rover')
        if not isinstance(raw,dict):return None
        state=dict(raw);state['sensors']=dict(raw.get('sensors',{}))
        age=state['sensors'].get('distance_age_ms')
        if type(age) is int:state['sensors']['distance_age_ms']=age+now-at
        return feeds(state)



def local_state(bridge,now,wall_now):
    """Read-only sensor snapshot; polling never renews link or measurement ages."""
    with bridge.lock:
        value=bridge.latest;at=bridge.latest_at;running=bridge.running
    checked_ms=int(wall_now*1000)
    def iso(ms):return datetime.fromtimestamp(ms/1000,timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    age=now-at if type(at) is int else None
    peer=value.get('peer_age_ms') if isinstance(value,dict) else None
    age_valid=type(age) is int and age>=0 and type(peer) is int and peer>=0
    link_age=age+peer if age_valid else None
    live=running and age_valid and link_age<500 and value.get('radio_connected') is True
    raw=value.get('rover') if isinstance(value,dict) else None
    if not isinstance(raw,dict):raw=None
    try:values=feeds(raw) if raw is not None else {}
    except (KeyError,TypeError,AttributeError):values={}
    statuses=raw.get('sensor_status',{}) if raw is not None else {}
    sensors=raw.get('sensors',{}) if raw is not None else {}
    link_left=500-link_age if live else 0
    out={}
    fields=(('gas-level','gas',500),('temperature','temperature',2000),('obstacle-distance','distance',500),
            ('hazard-status',None,500),('fan-status',None,500))
    for key,sensor,limit in fields:
        status=statuses.get(sensor,{}) if isinstance(statuses,dict) and sensor else {}
        source=status.get('age_ms') if isinstance(status,dict) else None
        if sensor=='distance':source=sensors.get('distance_age_ms') if isinstance(sensors,dict) else None
        if sensor is None:source=peer
        source=source+age if type(source) is int and source>=0 and type(age) is int and age>=0 else None
        reading=values.get(key)
        state='fresh'
        if raw is None:state='empty'
        elif not live:state='stale'
        elif reading is None:state='empty'
        elif source is None:state='invalid'
        elif source>=limit:state='stale'
        left=min(link_left,limit-source) if source is not None and state=='fresh' else 0
        out[key]=dict(status=state,value=reading if state=='fresh' else None,
                      sampledAt=iso(checked_ms-source) if source is not None else None,
                      expiresAt=iso(checked_ms+max(0,left)),quality=status.get('state') if isinstance(status,dict) else None)
    hazard=out['hazard-status']
    if hazard['status']=='fresh' and hazard['value'] in ('normal','warning','danger'):
        environmental=[out['gas-level'],out['temperature']]
        missing=next((feed for feed in environmental if feed['status']!='fresh'),None)
        if missing is not None:
            hazard.update(status=missing['status'],value=None,expiresAt=iso(checked_ms))
        else:
            hazard['expiresAt']=min(hazard['expiresAt'],*(feed['expiresAt'] for feed in environmental))
    return dict(mode='local',checkedAt=iso(checked_ms),freshnessMs=500,radio_connected=bool(live),
                expiresAt=iso(checked_ms+max(0,link_left)),feeds=out)


def cloud_loop(bridge,config):
    while bridge.running:
        started=time.monotonic();values=cloud_values(bridge,int(started*1000))
        if values is not None:
            body=json.dumps({'feeds':[dict(key=k,value=str(v)) for k,v in values.items()]}).encode()
            request=urllib.request.Request('https://io.adafruit.com/api/v2/'+config['username']+'/groups/default/data',data=body,
                                           headers={'X-AIO-Key':config['key'],'Content-Type':'application/json'},method='POST')
            try:
                with urllib.request.urlopen(request,timeout=5) as response:
                    if not 200<=response.status<300:raise OSError('cloud publish rejected')
            except Exception:print('Cloud publish unavailable; local control remains independent',flush=True)
        while bridge.running and time.monotonic()-started<15:time.sleep(.1)


def handler(bridge,token,port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def authorized_origin(self):
            origin='http://127.0.0.1:'+str(port)
            return self.headers.get('Host')=='127.0.0.1:'+str(port) and self.headers.get('Origin') in (None,origin)
        def reply(self,status,data,kind='application/json'):
            body=json.dumps(data).encode() if kind=='application/json' else data
            self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if not self.authorized_origin():return self.reply(403,dict(error='origin rejected'))
            path=self.path.split('?',1)[0]
            if path=='/bridge/session':
                try:connection=bridge.open_connection()
                except OSError:return self.reply(503,dict(error='too many local serial connections'))
                return self.reply(200,dict(token=token,cursor=bridge.cursor,connection=connection,connected=bridge.connected,generation=bridge.generation))
            if path=='/bridge/read':
                if not secrets.compare_digest(self.headers.get('X-Bridge-Token',''),token):return self.reply(403,dict(error='local bridge token required'))
                try:
                    query=parse_qs(urlsplit(self.path).query)
                    after=int(query['after'][0]);wait_ms=int(query.get('wait',['0'])[0])
                    if after<0:raise ValueError()
                    value=bridge.read(after,wait_ms,self.headers.get('X-Bridge-Connection'))
                except (ValueError,KeyError):return self.reply(400,dict(error='invalid or closed local read'))
                except OSError:return self.reply(503,dict(error='local serial connection unavailable'))
                return self.reply(200,value)
            if path=='/bridge/status':
                if not secrets.compare_digest(self.headers.get('X-Bridge-Token',''),token):return self.reply(403,dict(error='local bridge token required'))
                return self.reply(200,bridge.status())
            if path=='/api/state':return self.reply(200,local_state(bridge,int(time.monotonic()*1000),time.time()))
            names={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/operator.js':('operator.js','text/javascript'),'/style.css':('style.css','text/css')}
            if path=='/bridge-client.js':return self.reply(200,(ROOT/'tools/bridge-client.js').read_bytes(),'text/javascript')
            if path=='/stream-controls.js':return self.reply(200,(ROOT/'cloud/stream-controls.js').read_bytes(),'text/javascript')
            if path not in names:return self.reply(404,dict(error='not found'))
            name,mime=names[path];file=ROOT/'dist'/name
            if not file.exists():return self.reply(503,dict(error='Run npm run build:cloud first'))
            body=file.read_bytes()
            if path=='/':
                body=body.replace(b'data-mode="cloud"',b'data-mode="local"').replace(b'Cloud monitor',b'Local console')
                body=body.replace(b'Adafruit IO monitoring',b'Live ESP-NOW monitoring')
                body=body.replace(b'Connecting to cloud',b'Connecting to rover').replace(b'Connecting to Adafruit IO',b'Waiting for local telemetry')
                body=body.replace(b'<script src="/operator.js"',b'<script src="/bridge-client.js" defer></script><script src="/operator.js"')
                if bridge.stream_mode:body=body.replace(b'src="/operator.js"',b'src="/stream-controls.js"')
            return self.reply(200,body,mime)
        def do_POST(self):
            expires_at=bridge.clock()+WRITE_WAIT_S
            if not self.authorized_origin() or not secrets.compare_digest(self.headers.get('X-Bridge-Token',''),token):return self.reply(403,dict(error='local bridge token/origin required'))
            if self.headers.get('Content-Type')!='application/json':return self.reply(400,dict(error='JSON required'))
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<4096:raise ValueError()
                value=json.loads(self.rfile.read(size))
                connection=self.headers.get('X-Bridge-Connection')
                if self.path=='/bridge/write':bridge.write(base64.b64decode(value['data'],validate=True),connection,expires_at)
                elif self.path=='/bridge/input':bridge.record_inputs(value,connection)
                elif self.path=='/bridge/disconnect':bridge.disconnect(connection)
                else:return self.reply(404,dict(error='not found'))
            except OSError:return self.reply(503,dict(error='local serial connection temporarily unavailable'))
            except (ValueError,KeyError,TypeError):return self.reply(400,dict(error='application serial request rejected'))
            self.reply(200,dict(ok=True))
    return Handler


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial_port');parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--control-stream',action='store_true',help='Use the continuous-control firmware and local UI')
    parser.add_argument('--cloud-config',type=Path,help='Optional private cloud JSON; disable gateway cloud publisher before using')
    parser.add_argument('--link-log',type=Path,default=ROOT/'artifacts'/'espnow-link.jsonl',
                        help='Path for rotating gateway and rover link diagnostics')
    args=parser.parse_args()
    if not 1024<=args.port<=65535:parser.error('choose localhost port1024..65535')
    try:import serial
    except ImportError:parser.error('pyserial required; use the existing hardware-tools virtual environment')
    from serial.tools import list_ports
    identities=[p for p in list_ports.comports() if p.device==args.serial_port and p.serial_number]
    port=open_usb_port(serial,args.serial_port)
    reconnect=None
    if len(identities)==1:
        info=identities[0]
        reconnect=identified_opener(info.serial_number,info.vid,info.pid,list_ports.comports,lambda path:open_usb_port(serial,path))
    logger,listener,log_file=rotating_log('espnow.link',args.link_log)
    input_logger,input_listener,input_file=rotating_log('espnow.input',args.link_log.with_name('espnow-input.jsonl'))
    bridge=Bridge(port,reconnect,logger,input_logger,stream_mode=args.control_stream);token=secrets.token_urlsafe(24)
    server=ThreadingHTTPServer(('127.0.0.1',args.port),handler(bridge,token,args.port))
    listener.start()
    input_listener.start()
    bridge._event('bridge_started',port=args.serial_port)
    bridge._input('bridge_started',port=args.serial_port)
    threading.Thread(target=bridge.pump,daemon=True).start()
    if args.cloud_config:
        value=json.loads(args.cloud_config.read_text());c=options(dict(role='gateway',cloud=value.get('cloud',value)))
        if c is None:parser.error('enabled private cloud credentials required')
        threading.Thread(target=cloud_loop,args=(bridge,c),daemon=True).start()
    print('Local operator bridge: http://127.0.0.1:'+str(args.port)+' (no ESP32 actuation is enabled by this bridge)',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        bridge.disconnect();bridge.running=False;server.server_close()
        with bridge.write_lock:bridge.serial.close()
        listener.stop()
        input_listener.stop()
        log_file.close()
        input_file.close()

if __name__=='__main__':main()

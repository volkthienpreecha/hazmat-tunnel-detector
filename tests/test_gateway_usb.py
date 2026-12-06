import json
import unittest

class USBTests(unittest.TestCase):
    def request(self,seq=0,action='hello',payload=None,challenge='challenge1',session='a'*16,gateway='b'*16):
        if payload is None:payload={'challenge':challenge} if action=='hello' else {}
        return b'@HZ1 '+json.dumps(dict(v=1,session=session,seq=seq,gateway_session=gateway,action=action,payload=payload)).encode()+b'\n'

    def test_noise_partial_frames_sequence_and_boot_must_not_authorize(self):
        from firmware.shared.usb import USBSession
        u=USBSession('b'*16,lambda:'challenge1')
        line=self.request()
        self.assertEqual(u.feed(b'MicroPython REPL\n'+line[:8],0),[])
        self.assertEqual(u.feed(line[8:],10)[0]['action'],'hello');self.assertTrue(u.live(10))
        self.assertEqual(u.feed(self.request(seq=0,action='arm'),20),[])
        self.assertEqual(u.feed(self.request(seq=1,action='arm',gateway='c'*16),20),[])
        self.assertEqual(u.feed(self.request(seq=1,action='drive',payload=dict(throttle=.51,steering=0)),20),[])
        self.assertEqual(u.feed(self.request(seq=2,action='drive',payload=dict(throttle=.2,steering=0)),20)[0]['action'],'drive')
        self.assertEqual(u.feed(self.request(seq=3,action='drive',payload=dict(throttle=.5,steering=0)),30)[0]['payload']['throttle'],.5)

    def test_expiry_changes_challenge_and_cannot_replay_queued_arm(self):
        from firmware.shared.usb import USBSession
        challenges=iter(('challenge1','challenge2','challenge3'))
        u=USBSession('b'*16,lambda:next(challenges));u.feed(self.request(),0)
        self.assertTrue(u.expire(250));self.assertFalse(u.live(250))
        self.assertEqual(u.feed(self.request(seq=1,action='arm'),260),[])
        self.assertEqual(u.feed(self.request(seq=2),260),[])
        self.assertEqual(u.feed(self.request(seq=3,challenge='challenge2'),260)[0]['action'],'hello')
        self.assertEqual(u.feed(self.request(seq=1,action='drive',payload=dict(throttle=.2,steering=0)),270),[])

    def test_oversize_json_bad_types_and_other_owner_never_drive(self):
        from firmware.shared.usb import USBSession
        u=USBSession('b'*16,lambda:'challenge1');u.feed(self.request(),0)
        self.assertEqual(u.feed(b'@HZ1 '+b'a'*3000+b'\n',10),[])
        self.assertEqual(u.feed(b'@HZ1 []\n@HZ1 {invalid}\n',20),[])
        self.assertEqual(u.feed(self.request(seq=1,session='c'*16),30),[])
        self.assertEqual(u.feed(self.request(seq=1,action='fan',payload={'on':False}),40)[0]['payload'],{'on':False})
        self.assertEqual(u.feed(self.request(seq=2,action='drive',payload={'throttle':True,'steering':0}),50),[])

class OutputTests(unittest.TestCase):
    def test_small_ack_frames_share_one_bounded_usb_tick(self):
        from firmware.shared.usb import StdioUSB,encode_usb
        class Writer:
            def __init__(self):self.writes=[]
            def write(self,data):self.writes.append(data);return len(data)
        writer=Writer();endpoint=StdioUSB(object(),writer,object())
        messages=[dict(v=1,type='ack',gateway_session='b'*16,session='a'*16,
                       request_seq=n,accepted=True,stage='rover') for n in (1,2)]
        messages.append(dict(type='state',sample=1))
        for message in messages:endpoint.offer(message)
        endpoint.flush()
        self.assertEqual(''.join(writer.writes).encode(),b''.join(encode_usb(m) for m in messages),
                         'short ACKs must not waste the remaining USB tick and starve telemetry')
        self.assertLessEqual(len(writer.writes),4)
        self.assertTrue(all(len(chunk.encode())<=64 for chunk in writer.writes))

    def test_command_load_cannot_starve_latest_state_or_exceed_fifo_budget(self):
        from firmware.shared.usb import StdioUSB,PREFIX
        class Writer:
            def __init__(self):self.data='';self.writes=[]
            def write(self,data):self.data+=data;self.writes.append(data);return len(data)
        writer=Writer();endpoint=StdioUSB(object(),writer,object());buffer='';received=[]
        for now in range(0,4000,50):
            if now%100==0:
                for stage in ('queued','rover'):
                    endpoint.offer(dict(v=1,type='ack',gateway_session='b'*16,session='a'*16,
                                        request_seq=now,accepted=True,stage=stage))
            if now%200==0:endpoint.offer(dict(type='state',sample=now,padding='x'*350))
            writer.writes=[];endpoint.flush()
            self.assertLessEqual(len(writer.writes),4)
            self.assertTrue(all(len(chunk.encode())<=64 for chunk in writer.writes))
            buffer+=writer.data;writer.data=''
            while '\n' in buffer:
                line,buffer=buffer.split('\n',1)
                frame=json.loads(line[len(PREFIX):])
                if isinstance(frame,dict) and frame.get('type')=='state':received.append((now,frame['sample']))
        self.assertGreaterEqual(len(received),15,'ACK pressure must leave regular telemetry slots')
        self.assertLessEqual(max(b[0]-a[0] for a,b in zip(received,received[1:])),400)
        self.assertTrue(all(now-sample<500 for now,sample in received))

    def test_state_is_not_discarded_when_heartbeat_ack_has_same_cadence(self):
        from firmware.shared.usb import StdioUSB,PREFIX,expand_usb
        class Poll:
            def poll(self,timeout):return []
        class Writer:
            def __init__(self):self.data=''
            def write(self,data):self.data+=data;return len(data)
        writer=Writer();endpoint=StdioUSB(object(),writer,Poll())
        for now in range(0,4000,10):
            if now%100==0:
                endpoint.offer(dict(v=1,type='ack',gateway_session='b'*16,session='a'*16,
                                    request_seq=now,accepted=True,stage='queued'))
                endpoint.offer(dict(type='state',padding='x'*1000))
            if now%500==0:endpoint.offer(dict(type='hello'))
            endpoint.flush()
        frames=[expand_usb(json.loads(line[len(PREFIX):])) for line in writer.data.encode().split(b'\n')[:-1] if line.startswith(PREFIX)]
        self.assertGreater(sum(frame.get('type')=='state' for frame in frames),10)

    def test_hello_ack_can_complete_within_lease_behind_large_state(self):
        from firmware.shared.usb import StdioUSB,expand_usb
        class Poll:
            def poll(self,timeout):return []
        class Writer:
            def __init__(self):self.data=''
            def write(self,data):self.data+=data;return len(data)
        writer=Writer();endpoint=StdioUSB(object(),writer,Poll())
        endpoint.offer(dict(type='state',padding='x'*1800));endpoint.flush()
        endpoint.offer(dict(v=1,type='ack',gateway_session='b'*16,session='a'*16,
                            request_seq=7,accepted=True,stage='queued'))
        for _ in range(12):endpoint.flush() #120ms loop budget: reply must finish before200mslease.
        self.assertTrue(any(expand_usb(json.loads(line[5:])).get('request_seq')==7 for line in writer.data.splitlines()))

    def test_input_tick_can_receive_hello_and_heartbeat_without_backlog(self):
        from firmware.shared.usb import StdioUSB,USBSession
        line=USBTests().request()
        data=line+USBTests().request(seq=1,action='heartbeat')
        class Input:
            def __init__(self):self.data=data.decode()
            def read(self,n):value=self.data[:n];self.data=self.data[n:];return value
        source=Input()
        class Poll:
            def poll(self,timeout):return [1] if source.data else []
        endpoint=StdioUSB(source,object(),Poll());u=USBSession('b'*16,lambda:'challenge1')
        requests=u.feed(endpoint.read(),0)
        self.assertEqual([r['action'] for r in requests],['hello','heartbeat'])

    def test_large_state_uses_compact_wire_payload_and_expands_losslessly(self):
        from firmware.shared.usb import encode_usb,expand_usb
        from firmware.shared.wireless import _state,_unstate
        from test_rover_gateway import rover_config,Sensors
        from firmware.shared.rover import RoverNode
        from types import SimpleNamespace
        node=RoverNode(rover_config(),Sensors(),SimpleNamespace(transport=SimpleNamespace(channel=6)))
        node.local=Sensors().read();node.last_sample=0
        state=dict(type='state',rover=node.state(0),v=1)
        packet=encode_usb(state)
        self.assertLess(len(packet),400)
        self.assertEqual(expand_usb(json.loads(packet[5:]))['rover'],_unstate(_state(state['rover'])))

    def test_native_usb_fifo_writes_are_packet_sized(self):
        from firmware.shared.usb import StdioUSB
        class Poll:
            def poll(self,timeout):return []
        class Writer:
            def __init__(self):self.data=''
            def write(self,data):
                if len(data)>64:raise AssertionError('native USB FIFO requires flush per64B write')
                self.data+=data;return len(data)
        writer=Writer();endpoint=StdioUSB(object(),writer,Poll())
        endpoint.offer(dict(type='state',padding='x'*1800))
        for _ in range(8):endpoint.flush()
        self.assertEqual(json.loads(writer.data[5:])['padding'],'x'*1800)

    def test_ack_identifies_owning_usb_tab(self):
        from firmware.shared.usb import USBSession
        u=USBSession('b'*16,lambda:'challenge1')
        u.ack(dict(seq=1,session='a'*16),True)
        self.assertEqual(u.responses[0]['session'],'a'*16)

if __name__=='__main__':unittest.main()

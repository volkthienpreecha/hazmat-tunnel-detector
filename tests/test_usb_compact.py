import asyncio
import json
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from firmware.shared.usb import PREFIX,USBSession,encode_usb,expand_usb
from tools.operator_bridge import Bridge


def request(seq=0,action='hello',payload=None):
    if payload is None:payload=dict(challenge='c'*16) if action=='hello' else {}
    return dict(v=1,seq=seq,session='a'*16,gateway_session='b'*16,action=action,payload=payload)


def line(value):return PREFIX+json.dumps(value,separators=(',',':')).encode()+b'\n'


class CompactUSBTests(unittest.TestCase):
    def test_each_action_has_a_lossless_compact_request_with_fixed_action_indexes(self):
        cases=(('hello',dict(challenge='c'*16),'c'*16),('heartbeat',{},{}),('arm',{},{}),
               ('drive',dict(throttle=.5,steering=-1),[.5,-1]),
               ('inspect',dict(forward_ms=1000,dwell_ms=500,return_enabled=False),
                dict(forward_ms=1000,dwell_ms=500,return_enabled=False)),
               ('stop',{},{}),('disarm',{},{}),('reset',{},{}),('fan',dict(on=True),True))
        for index,(action,payload,compact_payload) in enumerate(cases):
            with self.subTest(action=action):
                original=request(2147483646,action,payload)
                compact=[1,2147483646,'a'*16,'b'*16,index,compact_payload]
                self.assertEqual(json.loads(encode_usb(original)[len(PREFIX):]),compact)
                self.assertEqual(expand_usb(compact),original)
                self.assertEqual(expand_usb(original),original)
                if action in ('hello','heartbeat','drive'):self.assertLessEqual(len(encode_usb(original)),100)

    def test_compact_input_preserves_usb_authentication_replay_limits_and_200ms_expiry(self):
        u=USBSession('b'*16,lambda:'c'*16)
        self.assertEqual(u.feed(line([1,0,'a'*16,'b'*16,0,'c'*16]),0),[request()])
        self.assertEqual(u.feed(line([1,1,'a'*16,'b'*16,3,[.5,-1]]),100),
                         [request(1,'drive',dict(throttle=.5,steering=-1))])
        self.assertEqual(u.feed(line([1,1,'a'*16,'b'*16,3,[.5,-1]]),110),[])
        self.assertEqual(u.feed(line([1,2,'d'*16,'b'*16,2,{}]),120),[])
        self.assertEqual(u.feed(line([1,2,'a'*16,'d'*16,2,{}]),130),[])
        self.assertEqual(u.last_rx,100)
        self.assertTrue(u.live(299));self.assertFalse(u.live(300))
        self.assertEqual(u.feed(line([1,2,'a'*16,'b'*16,2,{}]),300),[])

    def test_malformed_compact_requests_never_renew_or_reach_application_logic(self):
        base=[1,1,'a'*16,'b'*16,3,[.2,0]]
        bad=[]
        for index,values in ((0,(True,2)),(1,(True,-1,2147483647,1.5)),
                             (2,('bad',None)),(3,('bad',None)),(4,(True,-1,9,3.0)),
                             (5,([True,0],[.51,0],[float('nan'),0],[0,float('inf')],[.2],{},[.2,0,0]))):
            for value in values:
                malformed=list(base);malformed[index]=value;bad.append(malformed)
        bad.extend((base[:-1],base+[0],[1,1,'a'*16,'b'*16,0,{}],
                    [1,1,'a'*16,'b'*16,8,1],[1,1,'a'*16,'b'*16,1,[]],
                    [1,1,'a'*16,'b'*16,4,dict(forward_ms=1000,dwell_ms=500,return_enabled=1)]))
        u=USBSession('b'*16,lambda:'c'*16);u.feed(line(request()),0)
        for value in bad:
            with self.subTest(value=value),self.assertRaises(ValueError):expand_usb(value)
            self.assertEqual(u.feed(line(value),10),[])
        self.assertEqual(u.last_rx,0)

    def test_bridge_accepts_both_request_forms_and_serial_receives_compact_frames(self):
        class Port:
            def __init__(self):self.writes=[]
            def write(self,data):self.writes.append(data);return len(data)
        bridge=Bridge(Port());u=USBSession('b'*16,lambda:'c'*16)
        bridge.write(line(request()))
        bridge.write(line([1,1,'a'*16,'b'*16,3,[.5,-1]]))
        accepted=[]
        for packet in bridge.serial.writes:
            self.assertIsInstance(json.loads(packet[len(PREFIX):]),list)
            self.assertLessEqual(len(packet),100)
            accepted.extend(u.feed(packet,0))
        self.assertEqual(accepted,[request(),request(1,'drive',dict(throttle=.5,steering=-1))])
        self.assertEqual(bridge.last_request,request(1,'drive',dict(throttle=.5,steering=-1)))
        bridge.disconnect()
        self.assertEqual(u.feed(bridge.serial.writes[-1],10)[0]['action'],'disarm')


class GatewayClockTests(unittest.TestCase):
    def test_gateway_timestamps_completed_usb_reads_instead_of_backdating_fresh_input(self):
        import firmware.shared.remote_apps as apps
        from test_rover_gateway import rover_config
        class EndLoop(Exception):pass
        clock=[0];sessions=[]
        class Endpoint:
            def read(self):clock[0]+=149;return line(request(payload=dict(challenge='b'*16)))
            def offer(self,message):pass
            def flush(self):raise EndLoop()
        class Radio:
            channel=6;sta=object()
            options=dict(peer_mac=b'123456',auth_key=b'0123456789abcdef0123456789abcdef',channel=6)
            def recv(self):return None,None
            def send(self,data):return True
            def close(self):pass
        def session(*args):
            value=USBSession(*args);sessions.append(value);return value
        c=rover_config();c.update(role='gateway',pins={})
        with patch.dict(sys.modules,dict(machine=SimpleNamespace(WDT=lambda **kwargs:object()))), \
             patch.object(time,'ticks_ms',side_effect=lambda:clock[0],create=True), \
             patch.object(time,'ticks_diff',side_effect=lambda a,b:a-b,create=True), \
             patch.object(apps,'StdioUSB',return_value=Endpoint()), \
             patch.object(apps,'EspNowTransport',return_value=Radio()), \
             patch.object(apps,'USBSession',side_effect=session), \
             patch.object(apps.os,'urandom',return_value=bytes.fromhex('b'*16)):
            with self.assertRaises(EndLoop):asyncio.run(apps.gateway_main(c))
        self.assertEqual(sessions[0].last_rx,149)


if __name__=='__main__':unittest.main()

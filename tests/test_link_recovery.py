import asyncio
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from firmware.shared import radio,remote_apps
from test_rover_gateway import rover_config,KEY,Sensors


class LinkRecoveryTests(unittest.TestCase):
    def policy(self):
        cls=getattr(radio,'LinkRecovery',None)
        self.assertIsNotNone(cls,'sustained radio loss needs automatic recovery')
        return cls()

    def test_three_second_loss_backoff_and_fresh_packets_cancel_recovery(self):
        recovery=self.policy()
        self.assertFalse(recovery.due(100,None))
        self.assertFalse(recovery.due(3099,None))
        self.assertTrue(recovery.due(3100,None))
        self.assertFalse(recovery.due(9099,None))
        self.assertTrue(recovery.due(9100,None))
        self.assertFalse(recovery.due(9200,9200))
        self.assertFalse(recovery.due(12199,9200))
        self.assertTrue(recovery.due(12200,9200))

    def test_recent_authenticated_packets_prevent_restart_and_scanning_defers_it(self):
        recovery=self.policy()
        for now in range(0,20000,100):self.assertFalse(recovery.due(now,now))
        self.assertFalse(recovery.due(50000,None,scanning=True))
        self.assertFalse(recovery.due(52999,None))
        self.assertTrue(recovery.due(53000,None))

    def test_restart_closes_old_transport_and_uses_new_nonce_and_empty_queue(self):
        restart=getattr(remote_apps,'restart_peer',None)
        self.assertIsNotNone(restart,'recovery must rebuild the radio and invalidate old authority')
        from firmware.shared.wireless import RadioPeer,encode_packet,decode_packet
        class Transport:
            options=dict(peer_mac=b'123456',auth_key=KEY)
            def __init__(self):self.closed=False
            def close(self):self.closed=True
        old=Transport();new=Transport()
        with patch.object(remote_apps,'EspNowTransport',return_value=new),patch.object(remote_apps.os,'urandom',return_value=b'newboot1'):
            transport,peer=restart(rover_config(),old)
        self.assertTrue(old.closed);self.assertIs(transport,new)
        self.assertIsNone(peer.pending);self.assertIsNone(peer.receiver.session)
        old_packet=encode_packet('drive',b'gateway1',b'oldboot1',10,dict(throttle=.5,steering=1,permit=1),KEY)
        with self.assertRaises(ValueError):decode_packet(old_packet,KEY,peer.session)

    def test_failed_radio_initialization_stays_offline_for_backoff_retry(self):
        restart=getattr(remote_apps,'restart_peer',None)
        self.assertIsNotNone(restart)
        old=SimpleNamespace(close=lambda:None)
        with patch.object(remote_apps,'EspNowTransport',side_effect=OSError('temporary radio failure')):
            transport,peer=restart(rover_config(),old)
        self.assertIsNone(transport.sta)
        self.assertEqual(transport.recv(),(None,None))
        self.assertFalse(transport.send(b'old movement'))
        self.assertIsNone(peer.last_rx)

    def test_invalid_pairing_configuration_does_not_enter_offline_retry(self):
        c=rover_config();c['radio']['channel']=12
        with self.assertRaises(ValueError):remote_apps.open_radio(c)

    def test_production_loops_recover_without_actuation_and_keep_watchdog(self):
        self.assertTrue(hasattr(radio,'LinkRecovery'),'runtime recovery policy is missing')
        class EndLoop(Exception):pass
        for role,fail in ((role,fail) for role in ('gateway','rover') for fail in (False,True,'startup')):
            with self.subTest(role=role,failed_reinitialization=fail):
                clock=SimpleNamespace(now=0);transports=[];offered=[];feeds=[];attempts=[];endpoints=[];watchdog_ticks=[]
                class Transport:
                    options=dict(peer_mac=b'123456',auth_key=KEY,channel=6)
                    channel=6
                    sta=SimpleNamespace(isconnected=lambda:False)
                    def __init__(self,*args):self.closed=False;transports.append(self)
                    def close(self):self.closed=True
                    def recv(self):return None,None
                    def send(self,data):return True
                    def set_channel(self,c):self.channel=c;return True
                class Endpoint:
                    def __init__(self):endpoints.append(self)
                    def read(self):return b''
                    def offer(self,value):offered.append(value)
                    def flush(self):pass
                async def sleep(ms):
                    clock.now+=1000
                    if clock.now>=(11000 if fail is True else 5000):raise EndLoop()
                def make_radio(c):
                    attempts.append(clock.now)
                    if (fail is True and len(attempts)==2) or (fail=='startup' and len(attempts)==1):raise OSError('temporary driver failure')
                    return Transport(c)
                hardware=Sensors();hardware.c=rover_config()
                c=rover_config();c.update(role=role,motion_mode='manual_rc')
                if role=='gateway':c['pins']={}
                entry=remote_apps.gateway_main if role=='gateway' else remote_apps.rover_main
                with patch.dict(sys.modules,dict(machine=SimpleNamespace(WDT=lambda timeout:feeds.append(timeout) or SimpleNamespace(feed=lambda:watchdog_ticks.append(clock.now))))), \
                     patch.object(time,'ticks_ms',lambda:clock.now,create=True), \
                     patch.object(time,'ticks_diff',lambda a,b:a-b,create=True), \
                     patch.object(remote_apps.asyncio,'sleep_ms',sleep,create=True), \
                     patch.object(remote_apps,'EspNowTransport',make_radio), \
                     patch.object(remote_apps,'StdioUSB',Endpoint), \
                     patch.object(remote_apps,'RoverHardware',return_value=hardware):
                    try:
                        with self.assertRaises(EndLoop):asyncio.run(entry(c))
                    except OSError as error:self.fail('driver failure must leave the safe runtime alive: '+str(error))
                self.assertEqual(len(transports),1 if fail=='startup' else 2,'three seconds offline must restart the live runtime')
                self.assertEqual(attempts,[0,3000,9000] if fail is True else [0,3000])
                self.assertTrue(all(t.closed for t in transports))
                self.assertEqual(feeds,[2000])
                self.assertEqual(watchdog_ticks,list(range(0,11000 if fail is True else 5000,1000)))
                if role=='gateway':
                    self.assertEqual(len(endpoints),1,'radio recovery must keep the same USB endpoint')
                    sessions={m['gateway_session'] for m in offered if m['type']=='hello'}
                    self.assertEqual(len(sessions),3 if fail is True else 2,'browser must discard the previous control session')
                else:
                    self.assertTrue(hardware.applied)
                    self.assertTrue(all(not state['armed'] and state['throttle']==0 for state,fan in hardware.applied))


if __name__=='__main__':unittest.main()

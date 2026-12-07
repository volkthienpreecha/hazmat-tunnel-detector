import unittest
from firmware.shared.radio import EspNowTransport,IdleWifi,RadioRecovery
from test_rover_gateway import rover_config

class WLAN:
    IF_STA,IF_AP=0,1
    PM_NONE=0
    def __init__(self):self.connected=False;self.enabled=False;self.values={'channel':6};self.connects=0;self.calls=[]
    def active(self,value=None):
        if value is None:return self.enabled
        self.enabled=value;self.calls.append(('active',value))
    def config(self,key=None,**values):
        if key:return self.values[key]
        self.values.update(values);self.calls.append(('config',values))
    def connect(self,*args):self.connects+=1
    def disconnect(self):self.connected=False
    def isconnected(self):return self.connected

class RadioRuntimeTests(unittest.TestCase):
    def test_encrypted_unicast_and_nonblocking_send(self):
        sta,ap=WLAN(),WLAN()
        class Network:
            class WLAN:
                IF_STA=0;IF_AP=1
                def __new__(cls,kind):return sta if kind==0 else ap
        class Raw:
            rxbuf=528
            def active(self,v):
                if v:self.allocated_rxbuf=self.rxbuf
            def config(self,rxbuf):self.rxbuf=rxbuf
            def set_pmk(self,v):self.pmk=v
            def add_peer(self,mac,**kw):self.peer=(mac,kw)
            def send(self,mac,data,sync):self.sent=(mac,data,sync);return True
            def irecv(self,timeout):self.timeout=timeout;return None,None
        raw=Raw()
        class ESPN:
            MAX_DATA_LEN=250
            def ESPNow(self):return raw
        t=EspNowTransport(rover_config(),Network(),ESPN())
        self.assertEqual(raw.allocated_rxbuf,4096)
        self.assertTrue(raw.peer[1]['encrypt']);self.assertEqual(raw.peer[1]['channel'],0);self.assertEqual(len(raw.peer[1]['lmk']),16)
        t.send(b'x');self.assertFalse(raw.sent[2]);t.recv();self.assertEqual(raw.timeout,0)
        self.assertEqual(sta.values['reconnects'],0)

    def test_channel_driver_fault_stops_io_until_transport_is_rebuilt(self):
        for operation in ('read','change','receive','send'):
            with self.subTest(operation=operation):
                sta,ap=WLAN(),WLAN()
                class Network:
                    class WLAN:
                        IF_STA=0;IF_AP=1
                        def __new__(cls,kind):return sta if kind==0 else ap
                class Raw:
                    def active(self,v):pass
                    def config(self,**kw):pass
                    def set_pmk(self,v):pass
                    def add_peer(self,mac,**kw):pass
                    def send(self,*args):
                        if operation=='send':raise OSError('send driver failure')
                        raise AssertionError('faulted radio must not send')
                    def irecv(self,*args):
                        if operation=='receive':raise OSError('receive driver failure')
                        raise AssertionError('faulted radio must not access driver')
                class ESPN:
                    MAX_DATA_LEN=250
                    def ESPNow(self):return Raw()
                transport=EspNowTransport(rover_config(),Network(),ESPN())
                def broken_config(*args,**kwargs):raise OSError('channel driver failure')
                if operation not in ('receive','send'):sta.config=broken_config
                try:
                    if operation in ('receive','send'):
                        with self.assertRaises(OSError):
                            if operation=='receive':transport.recv()
                            else:transport.send(b'command')
                        result=None
                    else:result=transport.channel if operation=='read' else transport.set_channel(3)
                except OSError as error:self.fail('channel driver failure escaped safe adapter: '+str(error))
                if operation=='change':self.assertIs(result,False)
                else:self.assertIsNone(result)
                self.assertIsNone(transport.channel)
                self.assertFalse(transport.set_channel(6));self.assertFalse(transport.send(b'old movement'))
                with self.assertRaises(OSError):transport.recv()

    def test_receive_failure_after_new_session_cannot_resume_old_transport_authority(self):
        from firmware.shared.wireless import RadioPeer,encode_packet
        from test_wireless import KEY,A,B
        class Raw:
            queue=[(b'654321',encode_packet('hello',B,A,1,{},KEY))]
            def irecv(self,timeout):
                if self.queue:return self.queue.pop(0)
                raise OSError('failure after session announcement')
            def send(self,*args):raise AssertionError('failed transport must not send')
        # Exercise the real adapter and peer with only the external driver faked.
        transport=EspNowTransport.__new__(EspNowTransport)
        transport.options=dict(peer_mac=b'654321');transport.sta=WLAN();transport.raw=Raw();transport.faulted=False
        peer=RadioPeer(transport,b'654321',KEY,A)
        peer.receiver.accept(dict(v=1,kind='hello',session=b'oldpeer1'.hex(),seq=0,data={}))
        peer.last_rx=10
        self.assertEqual(peer.poll(20),[])
        self.assertIsNone(peer.last_rx);self.assertIsNone(peer.pending)
        self.assertEqual(peer.receiver.session,B.hex());self.assertEqual(peer.receiver.retired,[b'oldpeer1'.hex()])
        self.assertIsNone(transport.channel,'existing channel-change safety must revoke cached authority')
        self.assertFalse(transport.send(b'old intent'))
        self.assertEqual(peer.poll(30),[],'new-session traffic must wait for a rebuilt transport and nonce')

    def test_wifi_never_associates_or_retries_during_operator_control(self):
        sta=WLAN();w=IdleWifi(sta,dict(enabled=True,wifi_ssid='test',wifi_password='testpw'),6)
        for now in (0,1000,16000):w.step(now,operator_online=True)
        self.assertEqual(sta.connects,0)
        w.step(16010);self.assertEqual(sta.connects,1);self.assertTrue(w.scanning)
        w.step(16020,operator_online=True);self.assertFalse(w.scanning)
        w.step(99999,operator_online=True);self.assertEqual(sta.connects,1)

    def recovery(self,last_rx=None):
        calls=[]
        class Transport:
            def set_channel(self,c):calls.append(c);return True
        class Peer:
            invalidated=0;pending='pending';last_rx=None
            def invalidate(self):self.invalidated+=1;self.last_rx=None;self.pending=None
        peer=Peer();peer.last_rx=last_rx
        return RadioRecovery(Transport()),peer,calls

    def test_brief_loss_keeps_the_working_channel_and_pending_frame(self):
        recovery,peer,calls=self.recovery(0)
        for now in (100,250,500,1500,2999):
            self.assertFalse(recovery.step(now,peer))
        self.assertEqual(calls,[]);self.assertEqual(peer.invalidated,0)
        self.assertEqual(peer.last_rx,0);self.assertEqual(peer.pending,'pending')

    def test_cold_start_listens_before_searching_then_bounds_search_rate(self):
        recovery,peer,calls=self.recovery()
        for now in (100,400,1600,3099):self.assertFalse(recovery.step(now,peer))
        self.assertTrue(recovery.step(3100,peer));self.assertEqual(peer.invalidated,1)
        self.assertEqual(calls,[1]);self.assertIsNone(peer.pending)
        self.assertFalse(recovery.step(3399,peer));self.assertTrue(recovery.step(3400,peer))
        self.assertEqual(calls,[1,2])

    def test_fresh_receive_restarts_the_listening_window_and_armed_never_hops(self):
        recovery,peer,calls=self.recovery(0)
        self.assertFalse(recovery.step(4000,peer,armed=True));self.assertEqual(calls,[])
        peer.last_rx=4100
        for now in (4100,4500,7099):self.assertFalse(recovery.step(now,peer))
        self.assertTrue(recovery.step(7100,peer));self.assertEqual(calls,[1])

    def test_listening_window_respects_tick_wrap(self):
        from firmware.shared.control import PERIOD
        recovery,peer,calls=self.recovery(PERIOD-1000)
        self.assertFalse(recovery.step(1999,peer))
        self.assertTrue(recovery.step(2000,peer));self.assertEqual(calls,[1])

if __name__=='__main__':unittest.main()

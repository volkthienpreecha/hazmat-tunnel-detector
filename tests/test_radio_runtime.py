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
            def active(self,v):pass
            def config(self,**kw):pass
            def set_pmk(self,v):self.pmk=v
            def add_peer(self,mac,**kw):self.peer=(mac,kw)
            def send(self,mac,data,sync):self.sent=(mac,data,sync);return True
            def irecv(self,timeout):self.timeout=timeout;return None,None
        raw=Raw()
        class ESPN:
            MAX_DATA_LEN=250
            def ESPNow(self):return raw
        t=EspNowTransport(rover_config(),Network(),ESPN())
        self.assertTrue(raw.peer[1]['encrypt']);self.assertEqual(raw.peer[1]['channel'],0);self.assertEqual(len(raw.peer[1]['lmk']),16)
        t.send(b'x');self.assertFalse(raw.sent[2]);t.recv();self.assertEqual(raw.timeout,0)
        self.assertEqual(sta.values['reconnects'],0)

    def test_wifi_never_associates_or_retries_during_operator_control(self):
        sta=WLAN();w=IdleWifi(sta,dict(enabled=True,wifi_ssid='test',wifi_password='testpw'),6)
        for now in (0,1000,16000):w.step(now,operator_online=True)
        self.assertEqual(sta.connects,0)
        w.step(16010);self.assertEqual(sta.connects,1);self.assertTrue(w.scanning)
        w.step(16020,operator_online=True);self.assertFalse(w.scanning)
        w.step(99999,operator_online=True);self.assertEqual(sta.connects,1)

    def test_rover_hops_only_disarmed_after_loss_and_invalidates_queue(self):
        sta=WLAN()
        class Transport:
            def set_channel(self,c):sta.values['channel']=c;return True
        class Peer:
            last_rx=0;invalidated=0
            def invalidate(self):self.invalidated+=1
        p=Peer();r=RadioRecovery(Transport())
        self.assertFalse(r.step(500,p,armed=True));self.assertFalse(r.step(100,p))
        self.assertTrue(r.step(500,p));self.assertEqual(p.invalidated,1)
        self.assertFalse(r.step(600,p));self.assertTrue(r.step(800,p))

if __name__=='__main__':unittest.main()

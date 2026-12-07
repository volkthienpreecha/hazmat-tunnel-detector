import unittest
from firmware.shared.radio import EspNowTransport
from rover_fakes import rover_config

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


if __name__=='__main__':unittest.main()

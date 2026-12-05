import json
import unittest
from tools.operator_bridge import Bridge,cloud_values
from firmware.shared.usb import encode_usb

class Port:
    def __init__(self):self.writes=[]
    def write(self,data):self.writes.append(data);return len(data)

class BridgeTests(unittest.TestCase):
    def test_bridge_never_passes_repl_control_or_python_to_gateway(self):
        b=Bridge(Port())
        for line in (b'print(1)\n',b'\x03',b'@HZ1 []\n',b'@HZ1 {"action":"exec"}\n'):
            with self.assertRaises(ValueError):b.write(line)
        request=dict(v=1,session='a'*16,seq=1,gateway_session='b'*16,action='stop',payload={})
        b.write(encode_usb(request));self.assertEqual(len(b.serial.writes),1)

    def test_invalid_identifiers_sequences_and_terminal_delete_are_never_forwarded(self):
        b=Bridge(Port())
        base=dict(v=1,session='a'*16,seq=1,gateway_session='b'*16,action='stop',payload={})
        for patch in (dict(session='bad'),dict(seq=None),dict(seq=True),dict(v=True),dict(gateway_session='bad')):
            with self.subTest(patch=patch),self.assertRaises(ValueError):b.write(encode_usb(dict(base,**patch)))
        bad=b'@HZ1 '+json.dumps(dict(base,session='a'*15+'Z')).encode().replace(b'Z',b'\x7f')+b'\n'
        with self.assertRaises(ValueError):b.write(bad)
        self.assertEqual(b.serial.writes,[])

    def test_cloud_fallback_rejects_stale_link_and_ages_distance(self):
        bridge=Bridge(Port())
        state=dict(v=1,type='state',gateway_session='b'*16,radio_connected=True,peer_age_ms=0,
                   rover=dict(hazard='unavailable',fan_installed=False,fan=None,temperature_c=23,gas_raw=None,
                              sensors=dict(distance_cm=25,distance_valid=True,distance_age_ms=400)))
        bridge.ingest(b'boot noise\n'+encode_usb(state),100)
        self.assertEqual(cloud_values(bridge,150)['obstacle-distance'],25)
        self.assertNotIn('obstacle-distance',cloud_values(bridge,250))
        self.assertIsNone(cloud_values(bridge,601))
        state['radio_connected']=False;bridge.ingest(encode_usb(state),700)
        self.assertIsNone(cloud_values(bridge,700))

if __name__=='__main__':unittest.main()

"""The operator gateway has one current protocol, with no legacy opt-in."""
import json
import tempfile
import unittest
from pathlib import Path
from firmware.shared.stream import usb_control
from tools.operator_bridge import Bridge
from tools.package_firmware import package


class CurrentRuntimeTests(unittest.TestCase):
    def test_default_bridge_forwards_current_controls_and_disconnects_neutral(self):
        class Port:
            def __init__(self):self.writes=[]
            def write(self,data):self.writes.append(data);return len(data)
        port=Port();bridge=Bridge(port);connection=bridge.open_connection()
        control=dict(v=1,session='a'*16,seq=1,throttle=.5,steering=.4,fan=True,enabled=True,stop=False,reset=False)
        bridge.write(usb_control(control),connection)
        self.assertEqual(port.writes,[usb_control(control)])
        bridge.disconnect(connection)
        final=json.loads(port.writes[-1][5:])
        self.assertEqual((final[3],final[4],final[5]),(0,.4,0))

    def test_packages_use_current_runtime_without_the_retired_gateway(self):
        with tempfile.TemporaryDirectory() as folder:
            for role in ('rover','gateway'):
                dest=package(role,Path(folder)/role)
                self.assertFalse((dest/'shared/operator.py').exists(),'retired permit/ACK gateway must not ship')
                self.assertEqual(json.loads((dest/'config.example.json').read_text())['network_mode'],'control_stream_v1')

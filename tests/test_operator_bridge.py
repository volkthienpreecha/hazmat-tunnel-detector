import json
import unittest
from tools.operator_bridge import Bridge,cloud_values
from firmware.shared.usb import encode_usb
from firmware.shared.stream import usb_control

class Port:
    def __init__(self):self.writes=[]
    def write(self,data):self.writes.append(data);return len(data)

class BridgeTests(unittest.TestCase):
    def test_input_logging_is_separate_from_serial_control(self):
        events=[]
        class Logger:
            def info(self,message):events.append(json.loads(message))

        bridge=Bridge(Port(),input_logger=Logger())
        connection=bridge.open_connection()
        inputs=[dict(event='key_down',key='w',client_ms=1000),dict(event='key_up',key='w',client_ms=1050)]
        bridge.record_inputs(inputs,connection)
        self.assertEqual([event['event'] for event in events],['key_down','key_up'])
        self.assertEqual(bridge.serial.writes,[])
        with self.assertRaises(ValueError):
            bridge.record_inputs([dict(event='key_down',key='x',client_ms=1000)],connection)
        with self.assertRaises(ValueError):
            bridge.record_inputs(inputs,'wrong connection')
        self.assertEqual(len(events),2)

    def test_link_events_capture_radio_loss_and_rover_stop_context(self):
        entries=[]
        class Logger:
            def info(self,message):entries.append(json.loads(message))

        bridge=Bridge(Port(),link_logger=Logger())
        online=dict(v=1,type='state',channel=6,radio_connected=True,usb_connected=True,
                    peer_age_ms=80,control_peer_age_ms=40,
                    rover=dict(motion=dict(armed=True,phase='manual')))
        offline=dict(online,radio_connected=False,peer_age_ms=510,control_peer_age_ms=510,
                     rover=dict(permit=19,probe=27,motion=dict(armed=False,reason='peer timeout')))
        for at,state in [(100,online),(710,offline),(910,online)]:
            bridge.ingest(b'@HZ1 '+json.dumps(state).encode()+b'\n',at)

        by_kind={entry['kind']:entry for entry in entries}
        self.assertEqual(by_kind['gateway_state_gap']['gap_ms'],610)
        self.assertEqual(by_kind['radio_offline']['control_peer_age_ms'],510)
        self.assertEqual(by_kind['rover_disarmed']['reason'],'peer timeout')
        self.assertEqual((by_kind['rover_disarmed']['permit'],by_kind['rover_disarmed']['probe']),(19,27))
        self.assertEqual(sum(entry['kind']=='radio_online' for entry in entries),2)

    def test_bridge_never_passes_repl_control_or_python_to_gateway(self):
        b=Bridge(Port())
        for line in (b'print(1)\n',b'\x03',b'@HZ1 []\n',b'@HZ1 {"action":"exec"}\n'):
            with self.assertRaises(ValueError):b.write(line)
        request=dict(v=1,session='a'*16,seq=1,throttle=0,steering=0,fan=False,enabled=False,stop=True,reset=False)
        connection=b.open_connection()
        b.write(usb_control(request),connection);self.assertEqual(len(b.serial.writes),1)

    def test_invalid_identifiers_sequences_and_terminal_delete_are_never_forwarded(self):
        b=Bridge(Port())
        base=dict(v=1,session='a'*16,seq=1,throttle=0,steering=0,fan=False,enabled=False,stop=True,reset=False)
        for patch in (dict(session='bad'),dict(seq=None),dict(seq=True),dict(v=True),dict(steering=2)):
            with self.subTest(patch=patch),self.assertRaises(ValueError):b.write(b'@RC1 '+json.dumps(dict(base,**patch)).encode()+b'\n')
        bad=b'@RC1 '+json.dumps(dict(base,session='a'*15+'Z')).encode().replace(b'Z',b'\x7f')+b'\n'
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

class LocalSnapshotTests(unittest.TestCase):
    def bridge(self):
        bridge=Bridge(Port())
        state=dict(v=1,type='state',gateway_session='b'*16,radio_connected=True,usb_connected=False,peer_age_ms=100,bench=True,
                   rover=dict(hazard='unavailable',fan_installed=False,fan=None,temperature_c=21.4,gas_raw=176,gas_uv=8000,bench=True,
                              sensors=dict(distance_cm=37.8,distance_valid=True,distance_age_ms=120),
                              sensor_status=dict(temperature=dict(state='ok',age_ms=900),gas=dict(state='uncalibrated',age_ms=100),
                                                 distance=dict(state='ok',age_ms=120),fan=dict(state='not_installed',age_ms=None))))
        bridge.ingest(encode_usb(state),1000)
        return bridge

    def test_local_sensor_cards_use_actual_data_without_a_control_lease(self):
        from tools.operator_bridge import local_state
        bridge=self.bridge();value=local_state(bridge,1100,1700000000)
        self.assertEqual(value['mode'],'local');self.assertTrue(value['radio_connected'])
        for key,reading in (('gas-level',176),('temperature',21.4),('obstacle-distance',37.8),('hazard-status','unavailable'),('fan-status','NOT_INSTALLED')):
            self.assertEqual(value['feeds'][key]['value'],reading);self.assertEqual(value['feeds'][key]['status'],'fresh')
        self.assertEqual(value['feeds']['gas-level']['quality'],'uncalibrated')
        self.assertEqual(value['feeds']['temperature']['sampledAt'],'2023-11-14T22:13:19.000Z')
        self.assertEqual(value['feeds']['obstacle-distance']['expiresAt'],'2023-11-14T22:13:20.280Z')
        self.assertEqual(bridge.serial.writes,[]);self.assertIsNone(bridge.last_request)

    def test_polling_cannot_renew_old_data_and_distance_expires_independently(self):
        from tools.operator_bridge import local_state
        bridge=self.bridge()
        first=local_state(bridge,1100,1700000000)
        later=local_state(bridge,1390,1700000000.29)
        self.assertEqual(later['feeds']['obstacle-distance']['status'],'stale')
        self.assertIsNone(later['feeds']['obstacle-distance']['value'])
        self.assertEqual(later['feeds']['temperature']['status'],'fresh')
        self.assertEqual(first['feeds']['temperature']['sampledAt'],later['feeds']['temperature']['sampledAt'])
        expired=local_state(bridge,1400,1700000000.3)
        self.assertFalse(expired['radio_connected'])
        self.assertTrue(all(feed['status']=='stale' for feed in expired['feeds'].values()))

    def test_missing_or_invalid_sensor_age_does_not_invent_a_sample(self):
        from tools.operator_bridge import local_state
        bridge=self.bridge();bridge.latest['rover']['sensor_status']['temperature']['age_ms']=None
        value=local_state(bridge,1100,1700000000)
        self.assertEqual(value['feeds']['temperature']['status'],'invalid');self.assertIsNone(value['feeds']['temperature']['value'])
        bridge.latest['rover']['gas_raw']=None
        value=local_state(bridge,1100,1700000000)
        self.assertEqual(value['feeds']['gas-level']['status'],'empty')
        bridge.latest['peer_age_ms']=-1
        self.assertFalse(local_state(bridge,1100,1700000000)['radio_connected'])
        empty=local_state(Bridge(Port()),1000,1700000000)
        self.assertTrue(all(feed['status']=='empty' for feed in empty['feeds'].values()))

    def test_normal_hazard_cannot_outlive_the_environmental_measurements(self):
        from tools.operator_bridge import local_state
        bridge=self.bridge();bridge.latest['rover']['hazard']='normal'
        bridge.latest['rover']['sensor_status']['gas']['age_ms']=300
        first=local_state(bridge,1100,1700000000)
        self.assertEqual(first['feeds']['hazard-status']['expiresAt'],first['feeds']['gas-level']['expiresAt'])
        later=local_state(bridge,1200,1700000000.1)
        self.assertEqual(later['feeds']['gas-level']['status'],'stale')
        self.assertEqual(later['feeds']['hazard-status']['status'],'stale')
        self.assertIsNone(later['feeds']['hazard-status']['value'])

    def test_sensor_fault_remains_visible_when_measurement_is_missing(self):
        from tools.operator_bridge import local_state
        bridge=self.bridge();bridge.latest['rover'].update(hazard='fault',gas_raw=None)
        value=local_state(bridge,1100,1700000000)
        self.assertEqual(value['feeds']['hazard-status']['value'],'fault')
        self.assertEqual(value['feeds']['hazard-status']['status'],'fresh')

if __name__=='__main__':unittest.main()

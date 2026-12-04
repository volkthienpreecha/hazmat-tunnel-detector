import unittest
from firmware.shared.telemetry import Mailbox, feeds, options, Worker
from tools.package_firmware import public_example
import pathlib, tempfile, json, threading


class CloudTests(unittest.TestCase):
    def test_role_and_credentials(self):
        c = dict(enabled=True, username='user', key='fake', wifi_ssid='net', wifi_password='pw')
        self.assertIsNone(options(dict(role='motion', cloud=c)))
        self.assertIsNone(options(dict(role='hazard', cloud=dict(c, key='CHANGE-ME'))))
        self.assertEqual(options(dict(role='hazard', cloud=c)), c)

    def test_latest_and_cadence(self):
        box = Mailbox(lambda a,b:a-b)
        for t in (0, 100, 9999, 10000, 20000):
            if box.due(t): box.offer(t, dict(hazard=str(t),fan=False))
            if t == 9999: self.assertEqual(box.latest['hazard-status'], '0')
        self.assertEqual(box.latest, {'hazard-status':'20000','fan-status':'off'})

    def test_fault_and_limits(self):
        self.assertEqual(feeds(dict(gas_raw=None,temperature_c=None,hazard='warming',fan=True)),
                         {'hazard-status':'warming','fan-status':'on'})
        self.assertEqual(feeds(dict(gas_raw=1,temperature_c=0,hazard='fault',fan=False))['gas-level'],1)

    def test_stalled_worker_and_retry(self):
        box = Mailbox(lambda a,b:a-b)
        entered,release = threading.Event(),threading.Event()
        def stalled(values):
            entered.set()
            release.wait(2)
            raise OSError()
        worker = Worker(box, stalled)
        box.offer(0, dict(hazard='fault',fan=True))
        delays=[]
        t=threading.Thread(target=lambda: delays.append(worker.attempt()))
        t.start()
        try:
            self.assertTrue(entered.wait(1))
            box.offer(10000,dict(hazard='warming',fan=False))
        finally: release.set(); t.join(2)
        self.assertGreaterEqual(delays[0],10000)
        sent=[]
        worker.send=sent.append
        self.assertEqual(worker.attempt(),10000)
        self.assertEqual(sent[0]['hazard-status'],'warming')

    def test_public_config_rejects_unknown_cloud_fields(self):
        config=json.loads(pathlib.Path('firmware/config.example.json').read_text())
        config['cloud']={'enabled':False,'key':'fake-private'}
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'example.json'; path.write_text(json.dumps(config))
            with self.assertRaises(ValueError): public_example(path)

    def test_station_isolation_and_association_timeout(self):
        from unittest.mock import Mock
        from firmware.shared.telemetry import station
        network, clock = Mock(), Mock()
        wlan = network.WLAN.return_value
        wlan.isconnected.return_value = False
        box = Mailbox(lambda a,b:a-b)
        with self.assertRaises(OSError):
            station(dict(wifi_ssid='bench',wifi_password='test'),network,clock,box)
        network.WLAN.assert_called_once_with(network.WLAN.IF_STA)
        wlan.active.assert_called_once_with(True)
        self.assertEqual(clock.sleep_ms.call_count,80)
        wlan.disconnect.assert_called_once()

    def test_https_writes_group_request_only_on_verified_stream(self):
        import socket, ssl
        from unittest.mock import Mock, patch, mock_open
        from firmware.shared.telemetry import post, HOST
        clock, raw, ctx = Mock(), Mock(), Mock()
        clock.gmtime.return_value=(2026,)
        clock.ticks_diff.return_value=1
        tls=ctx.wrap_socket.return_value
        chunks=[]
        def write(data):
            chunks.append(data[:17])
            return len(chunks[-1])
        tls.write.side_effect=write
        tls.read.return_value=b'HTTP/1.1 201 Created\r\n'
        box=Mailbox(lambda a,b:a-b)
        box.offer(0,dict(hazard='fault',fan=True))
        with patch.object(socket,'getaddrinfo',return_value=[(0,0,0,0,('127.0.0.1',443))]), patch.object(socket,'socket',return_value=raw), patch.object(ssl,'SSLContext',return_value=ctx), patch('builtins.open',mock_open(read_data=b'root')):
            post(dict(username='fixture',key='fixture'),box,clock)
            self.assertEqual(ctx.verify_mode,ssl.CERT_REQUIRED)
            ctx.load_verify_locations.assert_called_with(cadata=b'root')
            ctx.wrap_socket.assert_called_with(raw,server_hostname=HOST,do_handshake_on_connect=False)
            raw.send.assert_not_called()
            data=b''.join(chunks)
            header,body=data.split(b'\r\n\r\n')
            self.assertIn(b'POST /api/v2/fixture/groups/default/data ',header)
            self.assertEqual(len(json.loads(body)['feeds']),2)
            tls.read.return_value=b'HTTP/1.1 401 Unauthorized\r\n'
            with self.assertRaises(OSError): post(dict(username='fixture',key='fixture'),box,clock)
            ctx.wrap_socket.side_effect=OSError('TLS failure')
            before=len(chunks)
            with self.assertRaises(OSError): post(dict(username='fixture',key='fixture'),box,clock)
            self.assertEqual(len(chunks),before)
            self.assertEqual(raw.close.call_count,3)

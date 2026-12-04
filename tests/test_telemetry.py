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
        self.assertEqual(box.latest, {'hazard-status':'20000','fan-status':'OFF'})

    def test_fault_and_limits(self):
        self.assertEqual(feeds(dict(gas_raw=None,temperature_c=None,hazard='warming',fan=True)),
                         {'hazard-status':'warming','fan-status':'ON'})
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
        clock.gmtime.return_value=(2026,12,4,0,0,0)
        clock.ticks_diff.return_value=1
        tls=ctx.wrap_socket.return_value
        chunks=[]
        def write(data):
            chunks.append(data[:17])
            return len(chunks[-1])
        import hashlib
        tls.getpeercert.return_value=b'fixture'
        pin=patch('firmware.shared.telemetry.LEAF_SHA256',hashlib.sha256(b'fixture').hexdigest())
        pin.start(); self.addCleanup(pin.stop)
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
            ctx.wrap_socket.side_effect=None
            for utc in ((2027,1,29,0,0,0),(2026,7,13,23,59,59)):
                clock.gmtime.return_value=utc
                chunks.clear()
                with self.assertRaises(ValueError): post(dict(username='fixture',key='fixture'),box,clock)
                self.assertEqual(chunks,[b'P'])

    def test_pinned_chain_dates_and_wrong_peer(self):
        from firmware.shared.telemetry import verify_peer
        from unittest.mock import patch
        import hashlib
        with patch('firmware.shared.telemetry.LEAF_SHA256',hashlib.sha256(b'leaf').hexdigest()):
            verify_peer(b'leaf',(2026,12,4,0,0,0))
            for clock in ((2026,7,13,23,59,59),(2027,1,29,0,0,0)):
                with self.assertRaises(ValueError): verify_peer(b'leaf',clock)
            with self.assertRaises(ValueError): verify_peer(b'other',(2026,12,4,0,0,0))

    def test_actual_worker_cadence_accounts_for_setup_and_stalls(self):
        from firmware.shared.telemetry import schedule
        box=Mailbox(lambda a,b:a-b)
        class Clock:
            now=0
            def ticks_ms(self): return self.now
            def ticks_diff(self,a,b): return a-b
            def sleep_ms(self,d):
                self.now+=d
                if box.due(self.now): box.offer(self.now,dict(hazard='normal',fan=False))
        clock=Clock()
        box.offer(0,dict(hazard='normal',fan=False))
        writes=[]
        def send(snapshot):
            clock.sleep_ms(26000 if len(writes)==2 else 1000)
            writes.append(clock.now)
            if len(writes)==5: box.running=False
            return box.latest
        schedule(box, clock, send)
        self.assertEqual(writes[:3],[1000,11000,46000])
        self.assertGreaterEqual(writes[3]-writes[2],10000)
        self.assertEqual(writes[4]-writes[3],10000)

    def test_cancelled_resolver_never_opens_socket(self):
        import socket, ssl
        from unittest.mock import Mock, patch, mock_open
        from firmware.shared.telemetry import post
        box=Mailbox(lambda a,b:a-b)
        def resolve(*_):
            box.running=False
            return [(0,0,0,0,('127.0.0.1',443))]
        clock=Mock()
        clock.gmtime.return_value=(2026,12,4,0,0,0)
        with patch.object(socket,'getaddrinfo',side_effect=resolve), patch.object(socket,'socket') as raw, patch.object(ssl,'SSLContext'), patch('builtins.open',mock_open(read_data=b'root')):
            with self.assertRaises(OSError): post({},box,clock)
            raw.assert_not_called()

    def test_successor_waits_for_cancelled_resolver_cleanup(self):
        import socket,ssl,time
        from unittest.mock import Mock,patch,mock_open
        from firmware.shared.telemetry import owned_run,post
        entered,released,waiting,finished=[threading.Event() for _ in range(4)]
        lock=threading.Lock()
        events=[]
        class Clock:
            def ticks_ms(self): return int(time.monotonic()*1000)
            def ticks_diff(self,a,b): return a-b
            def sleep_ms(self,ms):
                waiting.set()
                time.sleep(.001)
            def gmtime(self): return (2026,12,4,0,0,0)
        clock=Clock()
        def resolve(*_):
            entered.set()
            released.wait(2)
            return [(0,0,0,0,('127.0.0.1',443))]
        def worker(name,send):
            net=Mock()
            net.WLAN.return_value.active.side_effect=lambda state:events.append((name,state))
            box=Mailbox(clock.ticks_diff)
            box.offer(0,dict(hazard='fault',fan=True))
            thread=threading.Thread(target=lambda:owned_run(box,lock,clock,net,lambda _:send(box)))
            thread.start()
            return box,thread
        def successor(box):
            events.append(('new',True))
            box.running=False
            finished.set()
        with patch.object(socket,'getaddrinfo',side_effect=resolve),patch.object(socket,'socket') as raw,patch.object(ssl,'SSLContext'),patch('builtins.open',mock_open(read_data=b'root')):
            old,t1=worker('old',lambda box:post({},box,clock))
            self.assertTrue(entered.wait(1))
            old.running=False
            new,t2=worker('new',successor)
            try:
                self.assertTrue(waiting.wait(1))
                self.assertFalse(finished.is_set())
            finally:
                released.set()
                t1.join(2); t2.join(2)
            self.assertEqual(events,[('old',False),('new',True),('new',False)])
            raw.assert_not_called()

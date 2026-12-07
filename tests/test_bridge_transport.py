import threading
import unittest
from firmware.shared.usb import encode_usb
from firmware.shared.stream import usb_control
from tools.operator_bridge import Bridge


def request(seq=1):
    return usb_control(dict(v=1,session='a'*16,seq=seq,throttle=0,steering=0,
                            fan=False,enabled=False,stop=False,reset=False))


class BridgeTransportTests(unittest.TestCase):
    def test_serial_pump_failure_rejects_reads_instead_of_busy_polling(self):
        class Serial:
            def read(self, count): raise OSError('USB disconnected')
        bridge = Bridge(Serial())
        connection = bridge.open_connection()
        bridge.pump()
        self.assertFalse(bridge.running)
        with self.assertRaises(OSError):
            bridge.read(0, wait_ms=100, connection=connection)

    def test_complete_arriving_frame_does_not_wait_for_large_serial_read_timeout(self):
        now = [1.0]
        packet = encode_usb(dict(v=1, type='state', radio_connected=False))
        class BufferedSerial:
            def __init__(self): self.data = bytearray(packet)
            @property
            def in_waiting(self): return len(self.data)
            def read(self, count):
                # A real timeout-based serial read waits when count exceeds the
                # available bytes, even though a complete frame is already here.
                if count > len(self.data): now[0] += .05
                out = bytes(self.data[:count]); del self.data[:count]
                bridge.running = False
                return out
        bridge = Bridge(BufferedSerial())
        import unittest.mock
        with unittest.mock.patch('tools.operator_bridge.time.monotonic', side_effect=lambda: now[0]):
            bridge.pump()
        self.assertIsNotNone(bridge.latest)
        self.assertEqual(bridge.latest_at, 1000, 'complete frame must be published without a 50ms batching delay')

    def test_disconnect_revokes_a_browser_write_waiting_for_serial(self):
        class Serial:
            def __init__(self): self.writes = []
            def write(self, data): self.writes.append(data); return len(data)
        bridge = Bridge(Serial())
        connection = bridge.open_connection()
        errors = []
        entered = threading.Event()
        def send():
            entered.set()
            try: bridge.write(request(), connection=connection)
            except (ValueError, OSError) as error: errors.append(error)
        bridge.write_lock.acquire()
        worker = threading.Thread(target=send)
        try:
            worker.start(); self.assertTrue(entered.wait(1))
            bridge.disconnect(connection)
        finally:
            bridge.write_lock.release(); worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(bridge.serial.writes, [], 'a revoked queued request must never reach serial')
        self.assertEqual(len(errors), 1)
        with self.assertRaises((ValueError, OSError)):
            bridge.write(request(2), connection=connection)

    def test_connection_registry_is_bounded_without_evicting_an_active_controller(self):
        bridge = Bridge(object())
        controller = bridge.open_connection()
        for _ in range(31): bridge.open_connection()
        with self.assertRaises(OSError): bridge.open_connection()
        bridge.read(0, connection=controller)
        bridge.disconnect(controller)
        bridge.open_connection()
        with self.assertRaises((ValueError, OSError)): bridge.read(0, connection=controller)

    def test_idle_connections_expire_without_reviving_on_a_late_write(self):
        bridge = Bridge(object()); now = [1.0]; bridge.clock = lambda: now[0]
        connection = bridge.open_connection(); now[0] += 2.1
        with self.assertRaises((ValueError, OSError)): bridge.write(request(), connection=connection)
        self.assertEqual(len(bridge.connections), 0)

    def test_long_poll_returns_on_new_data_without_fixed_client_poll_delay(self):
        bridge = Bridge(object()); connection = bridge.open_connection()
        waiting = threading.Event(); results = []
        def read():
            waiting.set(); results.append(bridge.read(0, wait_ms=100, connection=connection))
        worker = threading.Thread(target=read); worker.start()
        self.assertTrue(waiting.wait(1))
        bridge.ingest(b'new frame\n', 1000)
        worker.join(1)
        self.assertFalse(worker.is_alive()); self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['data']); self.assertFalse(results[0]['lost'])

    def test_expired_transport_queue_deadline_cannot_forward_even_without_contention(self):
        class Serial:
            def write(self, data): raise AssertionError('expired request was forwarded')
        bridge = Bridge(Serial())
        with self.assertRaises(OSError): bridge.write(request(), expires_at=bridge.clock()-1)

if __name__ == '__main__': unittest.main()

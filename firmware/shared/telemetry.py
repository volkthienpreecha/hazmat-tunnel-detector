"""Optional, outbound-only Adafruit IO telemetry on the Hazard ESP32."""
import json

PERIOD = 10000
HOST = 'io.adafruit.com'


def options(config):
    c = config.get('cloud')
    if config.get('role') != 'hazard' or not isinstance(c, dict) or c.get('enabled') is not True:
        return None
    for name in ('wifi_ssid', 'wifi_password', 'username', 'key'):
        value = c.get(name)
        if not isinstance(value, str) or not value or value == 'CHANGE-ME':
            return None
    for value in (c['username'], c['key']):
        if len(value) > 128 or not all(ch in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for ch in value):
            return None
    return c


def feeds(state):
    result = {'hazard-status': state['hazard'], 'fan-status': 'on' if state['fan'] else 'off'}
    for name, key, low, high in (('gas_raw', 'gas-level', 1, 65534), ('temperature_c', 'temperature', -40, 125)):
        value = state.get(name)
        if type(value) in (int, float) and low <= value <= high:
            result[key] = value
    return result


class Mailbox:
    def __init__(self, diff):
        self.diff = diff
        self.last = self.latest = self.sent_at = None
        self.running = True

    def due(self, now):
        return self.last is None or self.diff(now, self.last) >= PERIOD

    def offer(self, now, state):
        self.latest = feeds(state)  # Replace a reference under the ESP32 VM GIL.
        self.last = now


class Worker:
    def __init__(self, box, send):
        self.box, self.send = box, send
        self.previous = None
        self.backoff = PERIOD

    def attempt(self):
        snapshot = self.box.latest
        if snapshot is None or snapshot is self.previous:
            return 100
        try:
            delivered = self.send(snapshot)
        except Exception:
            delay = self.backoff
            self.backoff = min(delay * 2, 120000)
            return delay
        self.previous = snapshot if delivered is None else delivered
        self.backoff = PERIOD
        return PERIOD


def station(c, network, time, box):
    wlan = network.WLAN(network.WLAN.IF_STA)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.config(reconnects=0)
        wlan.connect(c['wifi_ssid'], c['wifi_password'])
        for _ in range(80):
            if not box.running: raise OSError()
            if wlan.isconnected(): break
            time.sleep_ms(100)
        else:
            wlan.disconnect()
            raise OSError()


def post(c, box, time):
    import socket, ssl
    if time.gmtime()[0] < 2025: raise ValueError('set UTC RTC')
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.verify_mode = ssl.CERT_REQUIRED
    with open('aio-root.der', 'rb') as source:
        ctx.load_verify_locations(cadata=source.read())
    addr = socket.getaddrinfo(HOST, 443, socket.AF_INET, socket.SOCK_STREAM)[0][-1]
    raw = socket.socket()
    secured = None
    try:
        raw.settimeout(4)
        raw.connect(addr)
        raw.setblocking(False)
        secured = ctx.wrap_socket(raw, server_hostname=HOST, do_handshake_on_connect=False)
        snapshot = box.latest
        body = json.dumps({'feeds': [{'key': k, 'value': str(v)} for k,v in snapshot.items()]}).encode()
        header = ('POST /api/v2/%s/groups/default/data HTTP/1.1\r\nHost: %s\r\n'
                  'X-AIO-Key: %s\r\nContent-Type: application/json\r\nContent-Length: %d\r\n'
                  'Connection: close\r\n\r\n') % (c['username'], HOST, c['key'], len(body))
        packet = header.encode() + body
        pos = 0
        line = b''
        start = time.ticks_ms()
        while box.running and time.ticks_diff(time.ticks_ms(), start) < 6000:
            if pos < len(packet):
                n = secured.write(packet[pos:])
                if n:
                    pos += n
                    if pos == len(packet): box.sent_at = time.ticks_ms()
            else:
                chunk = secured.read(64)
                if chunk == b'': raise OSError()
                if chunk:
                    line += chunk
                    if b'\r\n' in line:
                        if line.split(b' ', 2)[1][:1] != b'2': raise OSError()
                        return snapshot
                    if len(line) >= 128: raise OSError()
            time.sleep_ms(20)
        raise OSError()
    finally:
        try:
            if secured is not None: secured.close()
        finally: raw.close()


def start(config, time):
    c = options(config)
    if c is None: return None
    import _thread
    box = Mailbox(time.ticks_diff)

    def run():
        import network
        def send(_):
            station(c, network, time, box)
            if box.running: return post(c, box, time)
        worker = Worker(box, send)
        try:
            while box.running:
                box.sent_at = None
                delay = worker.attempt()
                start_at = box.sent_at if box.sent_at is not None else time.ticks_ms()
                while box.running and time.ticks_diff(time.ticks_ms(), start_at) < delay:
                    time.sleep_ms(50)
        finally:
            network.WLAN(network.WLAN.IF_STA).active(False)

    previous_stack = _thread.stack_size(32768)
    try:
        _thread.start_new_thread(run, ())
    finally:
        _thread.stack_size(previous_stack)
    return box

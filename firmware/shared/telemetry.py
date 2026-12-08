"""Optional, outbound-only Adafruit IO telemetry on the Hazard ESP32."""
import json

PERIOD = 15000
HOST = 'io.adafruit.com'
# Generated with tools/refresh_aio_pin.py from a host-verified chain.
LEAF_SHA256 = '5d16c95f93dae7c62e5ef12110263111675b07d47bb7eee22de59f30001657e2'
VALID_FROM = (2026, 7, 14, 0, 0, 0)
VALID_UNTIL = (2027, 1, 28, 23, 59, 59)
_station_lock = None


def verify_peer(der, now):
    import hashlib, binascii
    if (not isinstance(der, bytes) or not VALID_FROM <= now[:6] <= VALID_UNTIL or
            binascii.hexlify(hashlib.sha256(der).digest()).decode() != LEAF_SHA256):
        raise ValueError('server certificate or UTC outside approved pin')


def check_running(box):
    if not box.running: raise OSError('cloud worker stopped')



def options(config):
    c = config.get('cloud')
    if config.get('role') not in ('hazard','gateway') or not isinstance(c, dict) or c.get('enabled') is not True:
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
    fan_test=state.get('bench') is True and type(state.get('fan')) is bool and state.get('sensor_status',{}).get('fan',{}).get('state')=='commanded_only'
    disabled=(state.get('diagnostic') is True or state.get('bench') is True) and not fan_test
    result = {'hazard-status': state['hazard'], 'fan-status': 'NOT_INSTALLED' if state.get('fan_installed') is False else 'OUTPUT_DISABLED' if disabled else 'ON' if state['fan'] else 'OFF'}
    digital=state.get('gas_output')=='digital'
    for name, key, low, high in (('gas_raw', 'gas-level', 0 if digital else 1, 65535 if digital else 65534), ('temperature_c', 'temperature', -40, 125)):
        value = state.get(name)
        if type(value) in (int, float) and low <= value <= high:
            result[key] = value
    distance=state.get('sensors',{})
    if distance.get('distance_valid') is True and type(distance.get('distance_age_ms')) is int and 0<=distance['distance_age_ms']<=500:
        value=distance.get('distance_cm')
        if type(value) in (int,float) and 2<=value<=450:result['obstacle-distance']=value
    return result


class Snapshot(dict):
    def __init__(self, values, now, distance_age, max_age=None):
        super().__init__(values)
        self.offered_at=now;self.distance_age=distance_age;self.max_age=max_age


def current_feeds(snapshot, now, diff):
    maximum=getattr(snapshot,'max_age',None)
    if type(maximum) is int and not 0<=diff(now,snapshot.offered_at)<=maximum:raise OSError('rover snapshot expired')
    result={k:v for k,v in snapshot.items()}
    if 'obstacle-distance' in result:
        age=getattr(snapshot,'distance_age',None);at=getattr(snapshot,'offered_at',None)
        if type(age) is not int or at is None or not 0<=age+diff(now,at)<=500:
            result.pop('obstacle-distance',None)
    return result


class Mailbox:
    def __init__(self, diff):
        self.diff = diff
        self.last = self.latest = None
        self.running = True

    def due(self, now):
        return self.last is None or self.diff(now, self.last) >= PERIOD

    def offer(self, now, state):
        self.latest = Snapshot(feeds(state),now,state.get('sensors',{}).get('distance_age_ms'),state.get('source_max_age_ms'))  # Replace a reference under the ESP32 VM GIL.
        self.last = now


class Worker:
    def __init__(self, box, send):
        self.box, self.send = box, send
        self.previous = None
        self.backoff = PERIOD
        self.success = False

    def attempt(self):
        self.success = False
        snapshot = self.box.latest
        if snapshot is None or snapshot is self.previous:
            return 100
        try:
            delivered = self.send(snapshot)
        except Exception:
            delay = self.backoff
            self.backoff = min(delay * 2, 120000)
            return delay
        self.success = True
        self.previous = snapshot if delivered is None else delivered
        self.backoff = PERIOD
        return PERIOD


def station(c, network, time, box):
    wlan = network.WLAN(network.WLAN.IF_STA)
    check_running(box)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.config(reconnects=0)
        check_running(box)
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
    check_running(box)
    raw = socket.socket()
    secured = None
    try:
        raw.settimeout(4)
        check_running(box)
        raw.connect(addr)
        check_running(box)
        raw.setblocking(False)
        secured = ctx.wrap_socket(raw, server_hostname=HOST, do_handshake_on_connect=False)
        start = time.ticks_ms()
        # One public HTTP method byte completes the TLS handshake before a
        # credential can enter the stream. Retry the same byte on WANT_READ.
        while box.running and time.ticks_diff(time.ticks_ms(), start) < 6000:
            if secured.write(b'P') == 1: break
            time.sleep_ms(20)
        else: raise OSError()
        verify_peer(secured.getpeercert(True), time.gmtime())
        check_running(box)
        snapshot = box.latest
        values=current_feeds(snapshot,time.ticks_ms(),box.diff)
        body = json.dumps({'feeds': [{'key': k, 'value': str(v)} for k,v in values.items()]}).encode()
        header = ('OST /api/v2/%s/groups/default/data HTTP/1.1\r\nHost: %s\r\n'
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


def schedule(box, time, send):
    worker = Worker(box, send)
    while box.running:
        started = time.ticks_ms()
        delay = worker.attempt()
        finished = time.ticks_ms()
        # Ordinary successful setup fits inside the period. Missed periods
        # after a stall are discarded. Failed attempts back off from finish.
        base = started if worker.success and time.ticks_diff(finished, started) < PERIOD else finished
        while box.running and time.ticks_diff(time.ticks_ms(), base) < delay:
            time.sleep_ms(50)


def owned_run(box, lock, time, network, send, deactivate_station=True):
    # Only workers touch this lock. A successor cannot enable STA until the
    # predecessor has completed its final deactivation and released ownership.
    while box.running:
        if lock.acquire(False): break
        time.sleep_ms(50)
    else: return
    try:
        schedule(box, time, send)
    finally:
        try:
            if deactivate_station:network.WLAN(network.WLAN.IF_STA).active(False)
        finally: lock.release()


def start(config, time):
    global _station_lock
    c = options(config)
    if c is None: return None
    import _thread
    if _station_lock is None: _station_lock = _thread.allocate_lock()
    box = Mailbox(time.ticks_diff)

    def run():
        import network
        def send(_):
            if config.get('role')=='gateway':
                if not network.WLAN(network.WLAN.IF_STA).isconnected():raise OSError('gateway internet unavailable')
            else:station(c, network, time, box)
            check_running(box)
            return post(c, box, time)
        owned_run(box, _station_lock, time, network, send,deactivate_station=config.get('role')!='gateway')

    previous_stack = _thread.stack_size(32768)
    try:
        _thread.start_new_thread(run, ())
    finally:
        _thread.stack_size(previous_stack)
    return box

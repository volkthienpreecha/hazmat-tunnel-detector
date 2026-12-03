"""Bounded offline AP startup for ESP32 MicroPython 1.28/1.29.

Both releases support ssid/key/security config aliases. No STA.connect calls.
"""


def validate_ap(c):
    ssid, password = c.get('ap_ssid', 'Hazmat-Rover'), c.get('ap_password')
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32: raise ValueError('AP SSID must be 1..32 bytes')
    if not isinstance(password, str) or not 12 <= len(password.encode()) <= 63 or password == 'CHANGE-ME':
        raise ValueError('set unique AP password (12..63 bytes)')
    return ssid, password


def start_ap(c, network_module=None, clock=None):
    ssid, password = validate_ap(c)
    if network_module is None: import network as network_module
    if clock is None: import time as clock
    WLAN = network_module.WLAN
    sta_id = getattr(WLAN, 'IF_STA', getattr(network_module, 'STA_IF', 0))
    ap_id = getattr(WLAN, 'IF_AP', getattr(network_module, 'AP_IF', 1))
    sta = None; ap = None
    error = None
    for attempt in range(2):
        try:
            if sta is None: sta = WLAN(sta_id)
            if ap is None: ap = WLAN(ap_id)
            # Explicitly clear old STA reconnect intent retained across soft reset.
            # ESP-IDF can report WIFI_NOT_STARTED for a cold/inactive STA.
            # MicroPython clears reconnect intent before raising that error.
            try: sta.disconnect()
            except OSError: pass
            sta.active(False); ap.active(False)
            clock.sleep_ms(100)
            try:
                ap.config(ssid=ssid, key=password, security=3, max_clients=4)
            except OSError:
                # Some ESP-IDF builds require an enabled AP interface to configure.
                # The HTTP listener is not opened until protected config succeeds.
                ap.active(True)
                ap.config(ssid=ssid, key=password, security=3, max_clients=4)
            if not ap.active(): ap.active(True)
            for _ in range(20):
                if ap.active() and ap.ifconfig()[0] not in ('0.0.0.0', ''): return ap
                clock.sleep_ms(100)
            raise OSError('AP startup timed out')
        except OSError as exc:
            error = exc
            for interface in (ap, sta):
                if interface is None: continue
                try: interface.active(False)
                except BaseException: pass
        except BaseException:
            for interface in (ap, sta):
                if interface is None: continue
                try: interface.active(False)
                except BaseException: pass
            raise
    raise OSError('AP failed after two bounded attempts: ' + str(error))

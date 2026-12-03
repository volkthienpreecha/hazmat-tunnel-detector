"""Explicitly start only the hazard AP; return its actual IP. No web app here."""
try:
    from shared.runtime import load_config
    from shared.wifi import start_ap
except ImportError:
    from firmware.shared.runtime import load_config
    from firmware.shared.wifi import start_ap


def start(c=None, network_module=None, clock=None):
    if c is None: c = load_config()
    if c.get('role') != 'hazard': raise ValueError('Wi-Fi test belongs to hazard board only')
    ap = start_ap(c, network_module, clock)
    print('AP address:', ap.ifconfig()[0], '(dashboard is served by production firmware)')
    return ap

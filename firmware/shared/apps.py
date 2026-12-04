"""Entrypoints whose cleanup covers failures before the control loops begin."""
import asyncio
import os
from .hardware import Hardware
from .runtime import Peer, load_config, run_motion
from .wifi import start_ap, validate_ap


async def motion_main(config=None):
    import machine
    c = load_config() if config is None else config
    if c.get('role') != 'motion': raise ValueError('wrong board configuration')
    hardware = None
    try:
        hardware = Hardware(c)
        uart = machine.UART(1, baudrate=115200, tx=c['pins']['uart_tx'], rx=c['pins']['uart_rx'],
                            timeout=0, timeout_char=0, txbuf=2048, rxbuf=2048)
        peer = Peer(uart, os.urandom(8).hex()); peer.send('hello', {}); peer.flush()
        await run_motion(c, hardware, peer)
    finally:
        if hardware is not None: hardware.safe()


async def hazard_main(config=None):
    import machine, time
    from .http import Server
    # Packaged gateway lives at the device root; host tests import its package.
    try: from gateway import Gateway
    except ImportError: from firmware.hazard.gateway import Gateway
    c = load_config() if config is None else config
    if c.get('role') != 'hazard': raise ValueError('wrong board configuration')
    validate_ap(c)
    token = c.get('operator_token')
    if not isinstance(token, str) or len(token) < 24 or token == 'CHANGE-ME': raise ValueError('set unique operator token')
    hardware = None; listener = None; ap = None; cloud = None
    try:
        hardware = Hardware(c)
        peer=None
        if c.get('hazard_mode')!='diagnostic' or c.get('bench_mode')=='communication_only':
            uart = machine.UART(1, baudrate=115200, tx=c['pins']['uart_tx'], rx=c['pins']['uart_rx'],
                                timeout=0, timeout_char=0, txbuf=2048, rxbuf=2048)
            peer = Peer(uart, os.urandom(8).hex()); peer.send('hello', {}); peer.flush()
        gateway = Gateway(c, hardware, peer); display = None
        if c.get('display', {}).get('enabled'):
            from .display import Display
            display = Display(c['display'])
        ap = start_ap(c); print('Dashboard address:', ap.ifconfig()[0])
        server = Server(gateway)
        listener = await asyncio.start_server(server.handle, ap.ifconfig()[0], 80)
        if isinstance(c.get('cloud'), dict) and c['cloud'].get('enabled') is True:
            try:
                from .telemetry import start
                cloud = start(c, time)
            except Exception:
                print('Cloud telemetry unavailable')
        watchdog = machine.WDT(timeout=2000); last_display = None; last_cloud_offer=None
        while True:
            now = time.ticks_ms(); gateway.step(now)
            if cloud is not None and (last_cloud_offer is None or time.ticks_diff(now,last_cloud_offer)>=100):
                cloud.offer(now,gateway.state());last_cloud_offer=now
            if display and (last_display is None or time.ticks_diff(now, last_display) >= 500):
                display.show(gateway.state()); last_display = now
            watchdog.feed(); await asyncio.sleep_ms(20)
    finally:
        if hardware is not None: hardware.safe()
        if cloud is not None: cloud.running = False
        if listener is not None: listener.close()
        if ap is not None: ap.active(False)

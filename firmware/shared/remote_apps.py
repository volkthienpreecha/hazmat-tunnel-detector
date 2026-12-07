"""New external-gateway entrypoints. Legacy Hazard/Motion startup is preserved."""
import asyncio
import os
from .radio import EspNowTransport,RadioRecovery,LinkRecovery,OfflineRadio,IdleWifi,radio_options
from .wireless import RadioPeer
from .runtime import load_config
from .rover import RoverHardware,RoverNode
from .operator import OperatorGateway
from .usb import USBSession,StdioUSB
from .boards import profile


def open_radio(c):
    try:return EspNowTransport(c)
    except OSError:return OfflineRadio(c)


def restart_peer(c,radio):
    # A fresh nonce is required before clearing the receiver's replay history.
    radio.close()
    replacement=open_radio(c)
    try:
        peer=RadioPeer(replacement,replacement.options['peer_mac'],replacement.options['auth_key'],os.urandom(8))
    except BaseException:
        replacement.close();raise
    return replacement,peer


async def rover_main(config=None):
    import machine,time
    c=load_config() if config is None else config
    if c.get('network_mode')=='control_stream_v1':
        from .stream_apps import rover_main as run
        return await run(c)
    hardware=None;radio=None
    try:
        hardware=RoverHardware(c);hardware.safe();radio=open_radio(c)
        peer=RadioPeer(radio,radio.options['peer_mac'],radio.options['auth_key'],os.urandom(8))
        node=RoverNode(c,hardware,peer,time.ticks_ms);recovery=RadioRecovery(radio);lost=LinkRecovery();watchdog=machine.WDT(timeout=2000)
        while True:
            now=time.ticks_ms();node.step(now);now=time.ticks_ms()
            if lost.due(now,peer.last_rx):
                hardware.safe()
                radio,peer=restart_peer(c,radio)
                # A new node starts disarmed with no permits, drive or fan intent.
                node=RoverNode(c,hardware,peer,time.ticks_ms);recovery=RadioRecovery(radio)
            else:recovery.step(now,peer,node.motion.armed)
            watchdog.feed();await asyncio.sleep_ms(10)
    finally:
        if hardware is not None:hardware.safe()
        if radio is not None:radio.close()


def validate_gateway(c):
    if c.get('role')!='gateway' or c.get('pins')!={}:raise ValueError('gateway has no sensor/actuator GPIOs')
    if c.get('hardware_confirmed') is not False or c.get('bench_confirmed') is not False:raise ValueError('gateway hardware flags remain false')
    profile(c);radio_options(c)


async def gateway_main(config=None):
    import machine,time
    c=load_config() if config is None else config;validate_gateway(c)
    if c.get('network_mode')=='control_stream_v1':
        from .stream_apps import gateway_main as run
        return await run(c)
    radio=None;cloud=None
    try:
        radio=open_radio(c)
        peer=RadioPeer(radio,radio.options['peer_mac'],radio.options['auth_key'],os.urandom(8))
        session=USBSession(os.urandom(8).hex(),lambda:os.urandom(8).hex())
        endpoint=StdioUSB();gateway=OperatorGateway(peer,session)
        wifi=IdleWifi(radio.sta,c.get('cloud'),radio.options['channel'])
        if isinstance(c.get('cloud'),dict) and c['cloud'].get('enabled') is True:
            from .telemetry import start
            cloud=start(c,time)
        watchdog=machine.WDT(timeout=2000);last_state=last_hello=last_cloud=None;lost=LinkRecovery()
        while True:
            data=endpoint.read()
            now=time.ticks_ms()
            gateway.feed_usb(data,now)
            armed=gateway.remote is not None and gateway.remote['motion'].get('armed') is True
            try:
                if radio.sta is not None:wifi.step(now,session.live(now),armed)
            except OSError:
                gateway._disarm();wifi.started=None;radio.sta.disconnect();radio.set_channel(radio.options['channel'])
            gateway.scanning=wifi.scanning;gateway.step(now)
            if lost.due(now,peer.last_rx,wifi.scanning):
                gateway._disarm();peer.flush(now)
                radio,peer=restart_peer(c,radio)
                session=USBSession(os.urandom(8).hex(),lambda:os.urandom(8).hex())
                gateway=OperatorGateway(peer,session)
                wifi=IdleWifi(radio.sta,c.get('cloud'),radio.options['channel'])
                # Preserve a partial USB line's framing, discard unsent old ACKs.
                endpoint.queue=[];endpoint.state=None
                last_state=last_hello=last_cloud=None
                if cloud is not None:cloud.latest=None
            while session.responses:endpoint.offer(session.responses.pop(0))
            if last_hello is None or time.ticks_diff(now,last_hello)>=500:
                endpoint.offer(session.hello());last_hello=now
            if last_state is None or time.ticks_diff(now,last_state)>=200:
                endpoint.offer(gateway.state(now));last_state=now
            if cloud is not None and (last_cloud is None or time.ticks_diff(now,last_cloud)>=100):
                state=gateway.cloud_state(now)
                if state is None:cloud.latest=None
                else:cloud.offer(now,state)
                last_cloud=now
            endpoint.flush();watchdog.feed();await asyncio.sleep_ms(10)
    finally:
        if cloud is not None:cloud.running=False
        if radio is not None:radio.close()

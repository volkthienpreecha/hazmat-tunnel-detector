"""Fixed-channel continuous controls; sensors never gate the radio/control loop."""
import asyncio
import os
from .control import elapsed
from .radio import EspNowTransport
from .rover import RoverHardware
from .stream import StreamPeer,StreamRover,StreamGateway,read_usb_batch
from .stream_sensors import StreamSensorReader
from .usb import StdioUSB


async def rover_main(c):
    import machine,time
    from .stream_trace import record_boot,record_fault
    session=os.urandom(8)
    record_boot(machine.reset_cause(),session.hex())
    hardware=None;radio=None;sampler=None
    try:
        hardware=RoverHardware(c);hardware.safe()
        if hardware.reader is not None:hardware.reader.reader=StreamSensorReader(c,machine,time)
        radio=EspNowTransport(c);peer=StreamPeer(radio,session)
        rover=StreamRover(c,hardware);watchdog=machine.WDT(timeout=2000)
        async def sample():
            while True:
                rover.sample(time.ticks_ms(),time.ticks_ms)
                await asyncio.sleep_ms(100)
        sampler=asyncio.create_task(sample());last_status=None
        while True:
            now=time.ticks_ms()
            for frame in peer.poll(now):
                if frame['kind']=='control':rover.receive(frame['data'],time.ticks_ms())
            if peer.backlogged:rover.fail()
            now=time.ticks_ms();rover.step(now)
            if last_status is None or elapsed(now,last_status)>=200:
                peer.send('status',rover.state(now));last_status=now
            watchdog.feed();await asyncio.sleep_ms(10)
    except Exception as error:
        if hardware is not None:hardware.safe()
        record_fault(error,session.hex())
        raise
    finally:
        if sampler is not None:sampler.cancel()
        if hardware is not None:hardware.safe()
        if radio is not None:radio.close()


async def gateway_main(c):
    import machine,time
    radio=None
    try:
        radio=EspNowTransport(c);peer=StreamPeer(radio,os.urandom(8))
        gateway=StreamGateway(peer);endpoint=StdioUSB();watchdog=machine.WDT(timeout=2000)
        last_status=None
        while True:
            gateway.feed_usb(read_usb_batch(endpoint),time.ticks_ms())
            gateway.step(time.ticks_ms())
            now=time.ticks_ms()
            if last_status is None or elapsed(now,last_status)>=200:
                endpoint.offer(gateway.state(now));last_status=now
            endpoint.flush(1);watchdog.feed();await asyncio.sleep_ms(10)
    finally:
        if radio is not None:radio.close()

import asyncio
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from hardware_fakes import Clock
import test_rover_gateway as fixtures
from firmware.shared.wireless import decode_packet


class RoverClockTests(unittest.TestCase):
    setup_nodes=fixtures.NodeTests.setup_nodes
    command=fixtures.NodeTests.command
    run_ticks=fixtures.NodeTests.run_ticks

    def delayed_read(self,now,delay,fail=False):
        clock=Clock(now);read=self.hardware.read;calls=[]
        def sample():
            calls.append(clock.now);clock.now+=delay
            if fail:raise OSError('sensor read failed after waiting')
            return read()
        self.hardware.read=sample;self.r.clock=clock.ticks_ms
        return clock,calls

    def test_permit_and_sample_times_use_completed_read_and_do_not_immediately_resample(self):
        for delay,fail in ((100,False),(300,False),(100,True)):
            with self.subTest(delay=delay,fail=fail):
                r,g=self.setup_nodes(motion_mode='manual_rc')
                clock,calls=self.delayed_read(1000,delay,fail)
                r.step(1000)
                self.assertEqual(r.last_sample,1000+delay)
                self.assertEqual(r.motion.now,1000+delay)
                newest=r.next_permit-1
                self.assertEqual(r.permits[newest],1000+delay)
                frames=[decode_packet(packet,fixtures.KEY,g.peer.session) for mac,packet in g.peer.transport.queue]
                self.assertTrue(any(frame['kind']=='telemetry' and frame['data']['permit']==newest for frame in frames),
                                'freshly generated telemetry must not expire against the pre-read queue clock')
                clock.now+=10;r.step(clock.now)
                self.assertEqual(len(calls),1)

    def test_read_delay_cannot_extend_a_250ms_operator_or_command_permit(self):
        r,g=self.setup_nodes(motion_mode='manual_rc')
        self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.assertTrue(r.motion.armed)
        permit=g.remote['permit']
        self.assertIsNotNone(r._permit(permit,1450))
        self.delayed_read(1450,100)
        g.peer.flush(1450)
        seq=g.peer.send('drive',dict(throttle=.2,steering=1,permit=permit))
        self.assertIsNotNone(seq);g.peer.flush(1450);r.step(1450)
        self.assertFalse(r.motion.armed)
        self.assertEqual((r.motion.throttle,r.motion.steering),(0,0))
        self.assertIsNone(r._permit(permit,1550))
        frames=[decode_packet(packet,fixtures.KEY,g.peer.session) for mac,packet in g.peer.transport.queue]
        self.assertTrue(any(frame['kind']=='ack' and frame['data']['seq']==seq and frame['data']['accepted'] is False
                            for frame in frames))

    def test_renewal_received_during_sensor_read_is_checked_before_disarming(self):
        r,g=self.setup_nodes(motion_mode='manual_rc')
        self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.assertTrue(r.motion.armed)
        previous=r.operator_at
        permit=g.remote['permit']
        expires=previous+250
        self.assertIsNotNone(r._permit(permit,expires))
        clock=Clock(expires-40)
        read=self.hardware.read
        def sample():
            clock.now+=20
            g.peer.flush(clock.now)
            self.assertIsNotNone(g.peer.send('heartbeat',dict(operator_online=True,permit=permit,probe=900)))
            g.peer.flush(clock.now)
            clock.now+=20
            return read()
        self.hardware.read=sample;r.clock=clock.ticks_ms
        r.step(clock.now)
        self.assertEqual(clock.now,expires)
        self.assertTrue(r.motion.armed)
        self.assertEqual(r.operator_at,r.permits[permit])

    def test_read_delay_checks_the_450ms_drive_deadline_against_actual_time(self):
        r,g=self.setup_nodes(motion_mode='manual_rc')
        self.command(1000,'hello');self.run_ticks(1000,1200)
        self.command(1200,'arm');self.run_ticks(1200,1300)
        self.command(1300,'drive',dict(throttle=.2,steering=1));self.run_ticks(1300,1600)
        self.assertEqual(r.motion.throttle,.2)
        self.delayed_read(1650,100);r.step(1650)
        self.assertEqual(r.motion.reason,'command expired')
        self.assertFalse(r.motion.armed)
        self.assertEqual(r.motion.throttle,0)

    def test_production_rover_supplies_a_real_clock_callback(self):
        import firmware.shared.remote_apps as apps
        class EndLoop(Exception):pass
        supplied=[]
        class Node:
            def __init__(self,c,hardware,peer,clock=None):
                supplied.append(clock);self.motion=SimpleNamespace(armed=False)
            def step(self,now):raise EndLoop()
        class Radio:
            options=dict(peer_mac=b'123456',auth_key=fixtures.KEY)
            def close(self):pass
        with patch.dict(sys.modules,dict(machine=SimpleNamespace(WDT=lambda **kwargs:object()))), \
             patch.object(time,'ticks_ms',return_value=123,create=True), \
             patch.object(apps,'RoverHardware',return_value=fixtures.Sensors()), \
             patch.object(apps,'EspNowTransport',return_value=Radio()), \
             patch.object(apps,'RoverNode',Node):
            with self.assertRaises(EndLoop):asyncio.run(apps.rover_main(fixtures.rover_config()))
            self.assertTrue(callable(supplied[0]))
            self.assertEqual(supplied[0](),123)


if __name__=='__main__':unittest.main()

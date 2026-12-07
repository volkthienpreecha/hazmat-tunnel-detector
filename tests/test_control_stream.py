import copy
import json
import unittest
from test_rover_gateway import rover_config


class Hardware:
    bench = False
    def __init__(self):self.applied=[];self.readings={};self.read_count=0
    def read(self):self.read_count+=1;return dict(self.readings)
    def apply(self,state,fan):self.applied.append((dict(state),fan))
    def safe(self):pass


def config():
    c=rover_config()
    c.update(rover_mode='production',motion_mode='manual_rc',hardware_confirmed=True,
             standby_hardwired_confirmed=True,manual_throttle_limit=.5)
    return c


def command(seq=0,**patch):
    c=dict(v=1,session='a'*16,seq=seq,throttle=0,steering=0,fan=False,enabled=False,stop=False,reset=False)
    c.update(patch);return c


class StreamTests(unittest.TestCase):
    def api(self):
        from firmware.shared import stream
        return stream

    def rover(self):
        hw=Hardware();return self.api().StreamRover(config(),hw),hw

    def connect(self,r):self.assertTrue(r.receive(command(),0))

    def test_distinct_authenticated_packet_roundtrip_and_tamper_rejected(self):
        api=self.api();key=b'k'*32
        packet=api.encode_packet('control',b'g'*8,1,command(),key)
        self.assertLessEqual(len(packet),250)
        self.assertEqual(api.decode_packet(packet,key)['data'],command())
        for bad in (packet[:-1]+bytes([packet[-1]^1]),packet[:-5],b'old radio packet'):
            with self.assertRaises(ValueError):api.decode_packet(bad,key)

    def test_invalid_control_values_fail_closed(self):
        api=self.api()
        for patch in (dict(throttle=.6),dict(throttle=True),dict(steering=2),dict(fan=1),dict(seq=True),dict(session='x'),dict(reset=True,throttle=.1),dict(enabled=False,throttle=.1),dict(throttle=float('nan'))):
            with self.subTest(patch=patch),self.assertRaises(ValueError):api.validate_control(command(**patch))

    def test_boot_and_neutral_stream_never_enable_actuators(self):
        r,hw=self.rover();r.step(0);self.connect(r);r.step(10)
        self.assertTrue(all(not s['armed'] and s['throttle']==0 for s,f in hw.applied))

    def test_first_valid_command_needs_no_arm_or_telemetry_ack(self):
        r,hw=self.rover()
        self.assertTrue(r.receive(command(1,enabled=True,throttle=.5,steering=.3),10))
        r.step(10);s,_=hw.applied[-1]
        self.assertEqual((s['armed'],s['throttle'],s['steering']),(True,.5,.3))

    def test_held_drive_survives_missing_telemetry_and_sensor_faults(self):
        r,hw=self.rover();self.connect(r)
        for i in range(1,81):
            self.assertTrue(r.receive(command(i,enabled=True,throttle=.5,steering=-.4),i*50))
            r.step(i*50)
            self.assertEqual(hw.applied[-1][0]['throttle'],.5)
        self.assertEqual(hw.read_count,0)

    def test_single_local_receipt_deadline_stops_at_500ms_and_retains_steering(self):
        r,hw=self.rover();self.connect(r);r.receive(command(1,enabled=True,throttle=.5,steering=.6,fan=True),100)
        r.step(599);self.assertEqual(hw.applied[-1][0]['throttle'],.5)
        r.step(600);s,fan=hw.applied[-1]
        self.assertFalse(s['armed']);self.assertEqual(s['throttle'],0);self.assertEqual(s['steering'],.6);self.assertFalse(fan)
        self.assertTrue(r.receive(command(2,enabled=True,throttle=.5,steering=.6),650))
        r.step(650);self.assertEqual(hw.applied[-1][0]['throttle'],.5)

    def test_duplicates_and_out_of_order_commands_do_not_extend_deadline(self):
        r,hw=self.rover();self.connect(r)
        r.receive(command(2,enabled=True,throttle=.5),100)
        self.assertFalse(r.receive(command(2,enabled=True,throttle=.5),400))
        self.assertFalse(r.receive(command(1,enabled=True,throttle=.5),550))
        r.step(600);self.assertEqual(hw.applied[-1][0]['throttle'],0)

    def test_release_stops_without_centring_and_fan_is_independent(self):
        r,hw=self.rover();self.connect(r)
        r.receive(command(1,enabled=True,throttle=.5,steering=.4),50);r.step(50)
        r.receive(command(2,enabled=True,steering=.4,fan=True),100);r.step(100)
        s,fan=hw.applied[-1];self.assertEqual((s['throttle'],s['steering'],fan),(0,.4,True))
        r.receive(command(3,enabled=True,steering=0,fan=True),150);r.step(150)
        self.assertEqual(hw.applied[-1][0]['steering'],0)

    def test_stop_latched_until_explicit_zero_throttle_reset(self):
        r,hw=self.rover();self.connect(r)
        r.receive(command(1,stop=True),50);r.step(50)
        r.receive(command(2,enabled=True,throttle=.5),100);r.step(100)
        self.assertTrue(hw.applied[-1][0]['latched']);self.assertEqual(hw.applied[-1][0]['throttle'],0)
        r.receive(command(3,reset=True),150);r.step(150)
        self.assertFalse(hw.applied[-1][0]['latched']);self.assertFalse(hw.applied[-1][0]['armed'])

    def test_new_browser_cannot_replay_retired_session(self):
        r,hw=self.rover();self.connect(r)
        r.receive(command(1,enabled=True,throttle=.5),50)
        self.assertTrue(r.receive(command(session='b'*16),100))
        self.assertFalse(r.receive(command(2,session='a'*16,enabled=True,throttle=.5),150))
        r.step(150);self.assertEqual(hw.applied[-1][0]['throttle'],0)

    def test_bench_hardware_stays_disabled(self):
        r,hw=self.rover();hw.bench=True;self.connect(r)
        r.receive(command(1,enabled=True,throttle=.5),50);r.step(50)
        self.assertFalse(hw.applied[-1][0]['armed']);self.assertFalse(hw.applied[-1][1])

    def test_telemetry_sampling_does_not_refresh_command_age(self):
        r,hw=self.rover();self.connect(r)
        r.receive(command(1,enabled=True,throttle=.5),50)
        r.sample(300);r.step(550)
        self.assertEqual(hw.read_count,1);self.assertEqual(hw.applied[-1][0]['throttle'],0)
        self.assertEqual(r.state(550)['last_control_seq'],1)
        self.assertEqual(r.state(550)['command_age_ms'],500)

    def test_timeout_works_across_clock_wrap(self):
        r,hw=self.rover();r.receive(command(),(1<<30)-100)
        r.receive(command(1,enabled=True,throttle=.5),(1<<30)-50)
        r.step(449);self.assertEqual(hw.applied[-1][0]['throttle'],.5)
        r.step(450);self.assertEqual(hw.applied[-1][0]['throttle'],0)

    def test_expiry_cannot_reactivate_when_clock_wraps_a_second_time(self):
        r,hw=self.rover();self.connect(r);r.receive(command(1,enabled=True,throttle=.5,fan=True),100)
        r.step(600);r.step(110)
        self.assertFalse(hw.applied[-1][0]['armed']);self.assertFalse(hw.applied[-1][1])

    def test_late_sensor_read_is_deferred_until_propulsion_has_stopped(self):
        r,hw=self.rover();self.connect(r);r.receive(command(1,enabled=True,throttle=.5),100)
        r.sample(590);self.assertEqual(hw.read_count,0)
        r.sample(600);self.assertEqual(hw.applied[-1][0]['throttle'],0);self.assertEqual(hw.read_count,1)

    def test_more_than_18_browser_reconnections_remain_usable(self):
        r,hw=self.rover()
        for i in range(40):
            self.assertTrue(r.receive(command(session=f'{i:016x}'),i*10))

    def test_old_boot_packet_cannot_actuate_new_rover(self):
        api=self.api();key=b'k'*32
        packet=api.encode_packet('control',b'g'*8,1,command(1,enabled=True,throttle=.5),key,target=b'oldrover')
        with self.assertRaises(ValueError):api.decode_packet(packet,key,own_session=b'newrover')

    def test_radio_backlog_is_coalesced_through_the_ninth_release(self):
        api=self.api();key=b'k'*32
        class Radio:
            options=dict(auth_key=key,peer_mac=b'gatewy',channel=6)
            def recv(self):return self.inbox.pop(0) if self.inbox else (None,None)
        radio=Radio();radio.inbox=[];peer=api.StreamPeer(radio,b'r'*8)
        for i in range(10):
            c=command(i,enabled=True,throttle=.5 if i<9 else 0)
            radio.inbox.append((b'gatewy',api.encode_packet('control',b'g'*8,i,c,key,target=b'r'*8)))
        frames=peer.poll(0)
        self.assertEqual(len(frames),10);self.assertEqual(frames[-1]['data']['throttle'],0)

    def test_usb_batch_drains_past_512_bytes_before_forwarding(self):
        api=self.api();blob=b''.join(api.usb_control(command(i,enabled=True,throttle=.5 if i<9 else 0)) for i in range(10))
        class USB:
            def read(self):
                result=self.data[:512];self.data=self.data[512:];return result
        usb=USB();usb.data=blob
        self.assertEqual(api.read_usb_batch(usb),blob)

    def test_stream_temperature_read_uses_bounded_read_rom_not_bus_scan(self):
        from firmware.shared.stream_sensors import BoundedTemperature
        class Bus:
            def __init__(self):self.pin=self;self.commands=[];self.rom=bytearray([0x28,1,2,3,4,5,6,0])
            def value(self,*args):return 1
            def reset(self):pass
            def writebyte(self,value):self.commands.append(value)
            def readinto(self,buffer):buffer[:]=self.rom
            def crc8(self,buffer):return 0
            def scan(self):raise AssertionError('unbounded scan forbidden')
        class Clock:
            def sleep_us(self,value):pass
            def ticks_ms(self):return 10
        class Driver:
            def convert_temp(self):pass
        sensor=object.__new__(BoundedTemperature);sensor.bus=Bus();sensor.clock=Clock();sensor.driver=Driver()
        sensor.start();self.assertEqual(sensor.bus.commands,[0x33]);self.assertEqual(sensor.rom[0],0x28)

    def test_telemetry_fits_radio_limit_and_reports_applied_command(self):
        api=self.api();r,hw=self.rover();self.connect(r)
        hw.readings=dict(temperature_c=23.875,gas_raw=65534,gas_uv=3300000,distance_cm=449.123456789,
                         distance_valid=True,distance_age_ms=499,fan_installed=True,
                         sensor_status={k:dict(state='uncalibrated',age_ms=1999) for k in ('temperature','gas','distance','fan')})
        r.receive(command(2147483646,enabled=True,throttle=.5,steering=-1,fan=True),10)
        r.sample(20);r.step(20)
        packet=api.encode_packet('status',b'r'*8,3,r.state(20),b'k'*32)
        self.assertLessEqual(len(packet),250)
        decoded=api.decode_packet(packet,b'k'*32)['data']
        self.assertEqual(decoded['last_control_seq'],2147483646)
        self.assertEqual(decoded['motion']['steering'],-1)

    def test_gateway_usb_status_is_compact_and_expands_for_existing_sensor_api(self):
        api=self.api()
        from firmware.shared.usb import encode_usb,expand_usb
        r,hw=self.rover();self.connect(r);r.step(0)
        class Peer:
            session=b'b'*8
            receiver=type('Receiver',(),dict(session='c'*16))()
            transport=type('Transport',(),dict(options=dict(channel=6)))()
        gateway=api.StreamGateway(Peer());gateway.remote=r.state(0);gateway.remote_at=0
        state=gateway.state(20)
        line=encode_usb(state)
        self.assertLess(len(line),400,'native USB must not carry repeated long status keys')
        expanded=expand_usb(json.loads(line[5:]))
        self.assertEqual(expanded['protocol'],api.PROTOCOL)
        self.assertEqual(expanded['last_control_seq'],0)
        self.assertEqual(expanded['rover']['motion']['steering'],0)

    def test_stream_usb_flush_returns_after_one_native_packet(self):
        from firmware.shared.usb import StdioUSB
        class Writer:
            def __init__(self):self.writes=[]
            def write(self,data):self.writes.append(data);return len(data)
        writer=Writer();usb=StdioUSB(object(),writer,object())
        usb.offer(dict(type='state',padding='x'*800));usb.flush(1)
        self.assertEqual(len(writer.writes),1);self.assertLessEqual(len(writer.writes[0]),64)

    def test_gateway_forwards_latest_state_and_never_synthesizes_renewals(self):
        api=self.api()
        class Peer:
            def __init__(self):self.sent=[]
            def send(self,kind,data):self.sent.append((kind,data));return True
            def poll(self,now):return []
        peer=Peer();g=api.StreamGateway(peer)
        g.feed_usb(api.usb_control(command()),0)
        g.feed_usb(api.usb_control(command(1,enabled=True,throttle=.5))+api.usb_control(command(2,enabled=True,steering=.3)),50)
        self.assertEqual(peer.sent[-1][1]['throttle'],0)
        self.assertEqual(peer.sent[-1][1]['steering'],.3)
        for now in (100,200,500,1000):g.step(now)
        self.assertEqual(len(peer.sent),2)

    def test_usb_control_fits_native_packet_and_preserves_all_controls(self):
        api=self.api();c=command(2147483646,enabled=True,throttle=-.5,steering=-.9876,fan=True)
        wire=api.usb_control(c)
        self.assertLessEqual(len(wire),64)
        self.assertEqual(api.expand_control(json.loads(wire[len(api.USB_PREFIX):])),c)

    def test_gateway_preserves_stop_priority_within_usb_batch(self):
        api=self.api()
        class Peer:
            def __init__(self):self.sent=[]
            def send(self,kind,data):self.sent.append(data);return True
        peer=Peer();g=api.StreamGateway(peer)
        g.feed_usb(api.usb_control(command())+api.usb_control(command(1,stop=True))+api.usb_control(command(2,enabled=True,throttle=.5)),0)
        self.assertTrue(peer.sent[-1]['stop'])

    def test_bridge_accepts_stream_without_legacy_usb_handshake(self):
        from tools.operator_bridge import Bridge
        class Port:
            def __init__(self):self.writes=[]
            def write(self,data):self.writes.append(data);return len(data)
        b=Bridge(Port(),stream_mode=True);connection=b.open_connection()
        data=self.api().usb_control(command())
        b.write(data,connection)
        self.assertEqual(b.serial.writes,[data])
        with self.assertRaises(ValueError):b.write(self.api().usb_control(command(1))+b'print(1)\n',connection)
        b.disconnect(connection)
        final=self.api().expand_control(json.loads(b.serial.writes[-1][len(self.api().USB_PREFIX):]))
        self.assertFalse(final['enabled']);self.assertEqual(final['throttle'],0)

    def test_real_stream_pair_survives_packet_loss_without_session_restarts(self):
        api=self.api();key=b'k'*32
        class Radio:
            def __init__(self,mac,peer_mac):
                self.mac=mac;self.options=dict(peer_mac=peer_mac,auth_key=key,channel=6);self.inbox=[];self.sent=0;self.drop=False
            def send(self,data):
                self.sent+=1
                if not self.drop and self.sent%7:self.other.inbox.append((self.mac,data))
                return True
            def recv(self):return self.inbox.pop(0) if self.inbox else (None,None)
        rr=Radio(b'rover!',b'gatewy');gr=Radio(b'gatewy',b'rover!');rr.other=gr;gr.other=rr
        rp=api.StreamPeer(rr,b'r'*8);gp=api.StreamPeer(gr,b'g'*8)
        gateway=api.StreamGateway(gp);rover,hw=self.rover()
        for now in range(0,2200,10):
            if now%50==0:
                seq=now//50
                gateway.feed_usb(api.usb_control(command(seq,enabled=now>=200,throttle=.5 if now>=200 else 0,steering=.4)),now)
            for f in rp.poll(now):rover.receive(f['data'],now)
            rover.step(now)
            # All return telemetry disappears for1second. Controls still flow.
            rr.drop=600<=now<1600
            if now%200==0:rp.send('status',rover.state(now))
            gateway.step(now)
            if 250<=now<2200:self.assertEqual(hw.applied[-1][0]['throttle'],.5)
        self.assertEqual(rp.receiver.session,(b'g'*8).hex())
        self.assertEqual(gp.receiver.session,(b'r'*8).hex())
        self.assertEqual(gateway.state(2200)['last_control_seq'],40)
        for now in range(2200,2800,10):rover.step(now)
        self.assertEqual(hw.applied[-1][0]['throttle'],0)


if __name__=='__main__':unittest.main()

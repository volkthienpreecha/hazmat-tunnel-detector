import unittest
from firmware.shared.protocol import Receiver

KEY=b'0123456789abcdef0123456789abcdef'
A=b'abcdefgh';B=b'ijklmnop'

class WirelessTests(unittest.TestCase):
    def test_authenticated_compact_commands_and_receiver_boot_binding(self):
        from firmware.shared.wireless import encode_packet,decode_packet
        packet=encode_packet('drive',A,B,7,dict(throttle=.2,steering=-.7,permit=9),KEY)
        frame=decode_packet(packet,KEY,B)
        self.assertEqual(frame['data'],dict(throttle=.2,steering=-.7,permit=9))
        self.assertEqual(frame['session'],A.hex());self.assertEqual(frame['seq'],7)
        for bad,key,target in ((packet[:-1]+bytes([packet[-1]^1]),KEY,B),(packet,b'x'*32,B),(packet,KEY,A)):
            with self.assertRaises(ValueError):decode_packet(bad,key,target)

    def test_telemetry_ack_and_payloads_fit_common_250byte_limit(self):
        from firmware.shared.wireless import encode_packet,decode_packet
        state=dict(hazard='normal',temperature_c=23.3125,gas_raw=65534,gas_uv=3299999,fan_installed=True,
                   fan=True,fan_requested=True,fan_override=False,sensors=dict(distance_cm=449.99,distance_valid=True,distance_age_ms=499),
                   sensor_status=dict(temperature=dict(state='ok',age_ms=1999),gas=dict(state='ok',age_ms=0),distance=dict(state='ok',age_ms=499),fan=dict(state='commanded_only',age_ms=None)),
                   motion=dict(armed=True,latched=False,throttle=.5,steering=-1,manual_throttle_limit=.5,phase='manual',reason='manual',retreat_enabled=False,
                     phase_remaining_ms=99999,demo_timing=dict(forward_ms=8000,dwell_ms=5000,max_forward_ms=10000,max_dwell_ms=30000),
                     demo_run=dict(forward_ms=8000,dwell_ms=5000,return_enabled=False),outputs_enabled=True))
        for kind,data in (('telemetry',state),('ack',dict(seq=2147483646,accepted=True,motion=state['motion'])),('inspect',dict(forward_ms=8000,dwell_ms=5000,return_enabled=False,permit=9))):
            packet=encode_packet(kind,A,B,2147483646,data,KEY)
            self.assertLessEqual(len(packet),250)
            result=decode_packet(packet,KEY,B)['data']
            if kind=='telemetry':
                self.assertEqual(result['gas_raw'],65534);self.assertAlmostEqual(result['temperature_c'],23.3125,places=3)
                self.assertEqual(result['motion']['manual_throttle_limit'],.5);self.assertEqual(result['motion']['throttle'],.5)
            if kind=='ack':
                self.assertTrue(result['accepted']);self.assertEqual(result['seq'],2147483646)
                self.assertEqual(result['motion']['manual_throttle_limit'],.5)

    def test_no_raw_strings_nan_or_malformed_packet_can_be_command(self):
        from firmware.shared.wireless import encode_packet,decode_packet
        for data in (dict(throttle=float('nan'),steering=0),dict(throttle='0.2',steering=0),dict(throttle=.2,steering=float('inf'))):
            with self.assertRaises(ValueError):encode_packet('drive',A,B,1,data,KEY)
        for packet in (b'',b'a'*251,b'not a frame'):
            with self.assertRaises(ValueError):decode_packet(packet,KEY,B)

    def test_queued_estop_cannot_be_replaced_by_disarm(self):
        from firmware.shared.wireless import RadioPeer
        class Transport:
            def send(self,data):return False
            def recv(self):return None,None
        p=RadioPeer(Transport(),b'654321',KEY,A)
        p.receiver.accept(dict(v=1,kind='hello',session=B.hex(),seq=0,data={}))
        p.send('stop',{});p.send('disarm',{})
        self.assertEqual(p.pending[0],'stop')

    def test_receive_error_discards_batch_and_freshness_without_resetting_replay_history(self):
        from firmware.shared.wireless import RadioPeer,encode_packet
        from firmware.shared.radio import LinkRecovery
        packet=encode_packet('heartbeat',B,A,1,dict(operator_online=True,permit=4,probe=3),KEY)
        class Transport:
            queue=[(b'654321',packet)]
            def send(self,data):return False
            def recv(self):
                if self.queue:return self.queue.pop(0)
                raise OSError('driver receive failed')
        p=RadioPeer(Transport(),b'654321',KEY,A)
        for nonce in ('oldpeer1',B.decode()):
            p.receiver.accept(dict(v=1,kind='hello',session=nonce.encode().hex(),seq=0,data={}))
        p.last_rx=10;p.now=10;p.send('drive',dict(throttle=.2,steering=0,permit=4))
        try:frames=p.poll(20)
        except OSError as error:self.fail('radio driver error escaped safe polling: '+str(error))
        self.assertEqual(frames,[],'a partial batch cannot grant authority after receive failure')
        self.assertIsNone(p.pending);self.assertIsNone(p.last_rx);self.assertEqual(p.errors,1)
        self.assertEqual(p.receiver.session,B.hex());self.assertEqual(p.receiver.seq,1)
        self.assertEqual(p.receiver.retired,[b'oldpeer1'.hex()])
        self.assertFalse(p.receiver.accept(dict(v=1,kind='heartbeat',session=B.hex(),seq=1,data={})))
        recovery=LinkRecovery()
        self.assertFalse(recovery.due(20,p.last_rx))
        for now in (1020,2020):
            self.assertEqual(p.poll(now),[])
            self.assertFalse(recovery.due(now,p.last_rx))
        self.assertEqual(p.poll(3020),[])
        self.assertTrue(recovery.due(3020,p.last_rx),'repeated faults must not postpone the three-second retry')

    def test_radio_peer_handshake_replay_partial_send_expiry_and_wrong_mac(self):
        from firmware.shared.wireless import RadioPeer
        class Medium:
            def __init__(self,mac):self.mac=mac;self.other=None;self.queue=[];self.block=False;self.channel=6
            def send(self,data):
                if self.block:return False
                self.other.queue.append((self.mac,data));return True
            def recv(self):return self.queue.pop(0) if self.queue else (None,None)
        left,right=Medium(b'123456'),Medium(b'654321');left.other=right;right.other=left
        a=RadioPeer(left,b'654321',KEY,A);b=RadioPeer(right,b'123456',KEY,B)
        frames=[]
        for now in range(0,500,20):frames+=a.poll(now);frames+=b.poll(now)
        self.assertEqual(a.receiver.session,B.hex());self.assertEqual(b.receiver.session,A.hex())
        seq=a.send('drive',dict(throttle=.2,steering=0,permit=9));self.assertIsNotNone(seq)
        a.poll(500);got=b.poll(500);self.assertEqual(got[0][0]['kind'],'drive')
        replay=left.other.queue[:]
        left.block=True;a.send('arm',dict(permit=9));a.poll(600);a.poll(820);left.block=False
        self.assertFalse(any(f['kind']=='arm' for f,c in b.poll(840)))
        before=b.receiver.seq;right.queue.append((b'badmac',b'x'*40));b.poll(860);self.assertEqual(b.receiver.seq,before)
        self.assertGreater(b.errors,0)

if __name__=='__main__':unittest.main()

import base64
import json
import unittest
from types import SimpleNamespace

from tools import operator_bridge as module


class Port:
    def __init__(self,data=b'',failed=False):self.data=data;self.failed=failed;self.closed=False;self.writes=[]
    def read(self,n):
        if self.failed:raise OSError('USB device disappeared')
        out,self.data=self.data[:n],self.data[n:];return out
    @property
    def in_waiting(self):return len(self.data)
    def write(self,data):self.writes.append(data);return len(data)
    def close(self):self.closed=True


class ReconnectTests(unittest.TestCase):
    def test_lost_usb_clears_cached_authority_then_recovers_same_reader(self):
        old=Port(failed=True);replacement=Port(b'@HZ1 {"v":1,"type":"hello"}\n');opens=[];now=[0.0]
        try:bridge=module.Bridge(old,reconnect=lambda:opens.append(now[0]) or replacement)
        except TypeError:self.fail('bridge needs automatic identified-USB reconnection')
        bridge.clock=lambda:now[0];connection=bridge.open_connection()
        bridge.latest={'radio_connected':True};bridge.latest_at=0;bridge.last_request={'action':'drive'}
        bridge.pump_once()
        self.assertTrue(bridge.running);self.assertFalse(bridge.connected)
        self.assertIsNone(bridge.latest);self.assertIsNone(bridge.last_request)
        down=bridge.read(0,connection=connection)
        self.assertFalse(down['connected']);self.assertEqual(down['generation'],1)
        bridge.pump_once();self.assertEqual(opens,[],'retry must back off rather than busy-spin')
        now[0]=.5;bridge.pump_once();self.assertEqual(opens,[.5]);self.assertTrue(old.closed)
        self.assertTrue(bridge.connected);self.assertEqual(replacement.writes,[],'reconnect must never replay a command')
        bridge.pump_once();up=bridge.read(down['cursor'],connection=connection)
        self.assertTrue(up['connected']);self.assertEqual(up['generation'],1)
        self.assertIn(b'hello',base64.b64decode(up['data']))

    def test_failed_reopen_retries_with_bounded_backoff(self):
        attempts=[];now=[0.0]
        def reopen():attempts.append(now[0]);raise OSError('not plugged in')
        try:bridge=module.Bridge(Port(failed=True),reconnect=reopen)
        except TypeError:self.fail('bridge needs bounded reconnect retries')
        bridge.clock=lambda:now[0];bridge.pump_once()
        for at in (.5,1.5,3.5,7.5,12.5):now[0]=at;bridge.pump_once()
        self.assertEqual(attempts,[.5,1.5,3.5,7.5,12.5]);self.assertTrue(bridge.running)
        self.assertFalse(bridge.connected)

    def test_failed_old_handle_close_does_not_block_reopening(self):
        class BrokenClose(Port):
            def close(self):raise OSError('old device gone')
        now=[0.0];replacement=Port()
        bridge=module.Bridge(BrokenClose(failed=True),reconnect=lambda:replacement);bridge.clock=lambda:now[0]
        bridge.pump_once();now[0]=.5;bridge.pump_once()
        self.assertTrue(bridge.connected);self.assertIs(bridge.serial,replacement)

    def test_reopen_selects_original_identity_even_when_port_name_changes(self):
        make=getattr(module,'identified_opener',None)
        self.assertIsNotNone(make,'reconnection must match identity rather than choose another board')
        devices=[SimpleNamespace(device='/dev/rover',serial_number='rover',vid=1,pid=2),
                 SimpleNamespace(device='/dev/new-gateway',serial_number='gateway',vid=1,pid=2)]
        opened=[];reopen=make('gateway',1,2,lambda:devices,lambda port:opened.append(port) or Port())
        reopen();self.assertEqual(opened,['/dev/new-gateway'])
        devices.pop()
        with self.assertRaises(OSError):reopen()
        self.assertEqual(opened,['/dev/new-gateway'],'never fall back to the rover')

    def test_usb_control_lines_are_set_before_open(self):
        opener=getattr(module,'open_usb_port',None)
        self.assertIsNotNone(opener,'reopening should not toggle reset lines during open')
        events=[]
        class Serial:
            def __init__(self,**kwargs):self.dtr=True;self.rts=True;events.append(kwargs)
            def open(self):events.append((self.port,self.dtr,self.rts))
        opener(SimpleNamespace(Serial=Serial),'/dev/gateway')
        self.assertIsNone(events[0]['port']);self.assertEqual(events[1],('/dev/gateway',False,False))

    def test_offline_writes_are_rejected_before_entering_the_serial_queue(self):
        from firmware.shared.usb import encode_usb
        from firmware.shared.stream import usb_control
        bridge=module.Bridge(Port(),reconnect=lambda:Port());bridge.serial_lost()
        class NoQueue:
            def acquire(self,**kwargs):raise AssertionError('offline write entered the queue')
        bridge.write_lock=NoQueue()
        command=usb_control(dict(v=1,session='a'*16,seq=1,throttle=.5,steering=1,fan=False,enabled=True,stop=False,reset=False))
        with self.assertRaises(OSError):bridge.write(command)

    def test_old_reader_bytes_cannot_restore_freshness_after_reconnect(self):
        from firmware.shared.usb import encode_usb
        from firmware.shared.stream import usb_control
        now=[0.0];bridge=module.Bridge(Port(),reconnect=lambda:Port());bridge.clock=lambda:now[0]
        bridge.serial_lost();now[0]=.5;bridge.pump_once()
        stale=encode_usb(dict(v=1,type='state',radio_connected=True))
        bridge.ingest(stale,500,generation=0)
        self.assertIsNone(bridge.latest);self.assertEqual(bridge.read(0)['data'],'')

    def test_diagnostics_distinguish_usb_error_from_radio_session_rotation(self):
        from firmware.shared.usb import encode_usb
        from firmware.shared.stream import usb_control
        bridge=module.Bridge(Port(failed=True),reconnect=lambda:Port())
        status=getattr(bridge,'status',None)
        self.assertIsNotNone(status,'persistent connection diagnostics must identify the failed layer')
        for gateway,rover,live in [('a'*16,'b'*16,True),('a'*16,'b'*16,False),('c'*16,'d'*16,True)]:
            bridge.ingest(encode_usb(dict(v=1,type='state',gateway_session=gateway,rover_session=rover,radio_connected=live)),100)
        before=status()
        self.assertTrue(before['connected']);self.assertEqual(before['generation'],0)
        self.assertEqual(before['counts']['radio_offline'],1)
        self.assertEqual(before['counts']['radio_session_changes'],1)
        bridge.pump_once();after=status()
        self.assertFalse(after['connected']);self.assertEqual(after['counts']['serial_errors'],1)
        self.assertEqual(after['events'][-1]['kind'],'serial_error')
        self.assertEqual(after['events'][-1]['operation'],'read')
        self.assertEqual(after['events'][-1]['error_type'],'OSError')
        self.assertNotIn('token',after)

    def test_a_write_deadline_is_reported_without_claiming_usb_was_lost(self):
        from firmware.shared.usb import encode_usb
        from firmware.shared.stream import usb_control
        bridge=module.Bridge(Port())
        request=usb_control(dict(v=1,session='a'*16,seq=1,throttle=0,steering=0,fan=False,enabled=False,stop=False,reset=False))
        with self.assertRaises(OSError):bridge.write(request,expires_at=0)
        status=getattr(bridge,'status',None)
        self.assertIsNotNone(status)
        self.assertTrue(status()['connected']);self.assertEqual(status()['generation'],0)
        self.assertEqual(status()['counts']['write_timeouts'],1)


if __name__=='__main__':unittest.main()

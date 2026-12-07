"""Native USB output remains bounded and preserves complete telemetry lines."""
import json
import unittest
from firmware.shared.usb import StdioUSB,encode_usb,expand_usb


class OutputTests(unittest.TestCase):
    def endpoint(self,writer):
        class Poll:
            def poll(self,*args):return []
        return StdioUSB(object(),writer,Poll())

    def test_latest_state_coalesces_without_exceeding_native_fifo(self):
        class Writer:
            def __init__(self):self.parts=[]
            def write(self,text):self.parts.append(text);return len(text)
        writer=Writer();endpoint=self.endpoint(writer)
        endpoint.offer(dict(v=1,type='state',value=1))
        endpoint.offer(dict(v=1,type='state',value=2))
        endpoint.flush(1)
        self.assertTrue(all(len(p)<=64 for p in writer.parts))
        self.assertEqual(''.join(writer.parts).encode(),encode_usb(dict(v=1,type='state',value=2)))

    def test_partial_writes_finish_the_current_line_before_the_latest_state(self):
        class Writer:
            def __init__(self):self.data=''
            def write(self,text):self.data+=text[:7];return min(7,len(text))
        writer=Writer();endpoint=self.endpoint(writer)
        first=dict(v=1,type='state',value='x'*120)
        endpoint.offer(first);endpoint.flush(1)
        endpoint.offer(dict(v=1,type='state',value='superseded'))
        last=dict(v=1,type='state',value='latest');endpoint.offer(last)
        for _ in range(40):endpoint.flush(1)
        self.assertEqual(writer.data.encode(),encode_usb(first)+encode_usb(last))

    def test_zero_progress_does_not_skip_or_duplicate_bytes(self):
        class Writer:
            def __init__(self):self.blocked=True;self.data=''
            def write(self,text):
                if self.blocked:return 0
                self.data+=text;return len(text)
        writer=Writer();endpoint=self.endpoint(writer);state=dict(v=1,type='state',value=7)
        endpoint.offer(state);endpoint.flush();self.assertEqual(writer.data,'')
        writer.blocked=False;endpoint.flush()
        self.assertEqual(writer.data.encode(),encode_usb(state))

    def test_old_action_arrays_and_acknowledgments_are_rejected(self):
        for old in ([1,'a','b',1,True,0],dict(type='ack'),dict(action='drive')):
            with self.subTest(old=old),self.assertRaises((ValueError,TypeError)):expand_usb(old)

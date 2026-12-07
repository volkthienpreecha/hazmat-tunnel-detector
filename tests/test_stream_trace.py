import json
import tempfile
import unittest
from pathlib import Path


class TraceTests(unittest.TestCase):
    def api(self):
        from firmware.shared import stream_trace
        return stream_trace

    def test_records_reset_reason_and_matching_radio_boot_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/'trace.json')
            self.assertTrue(self.api().record_boot(3,'a'*16,path))
            self.assertEqual(json.loads(Path(path).read_text()),[dict(kind='boot',reset_cause=3,session='a'*16)])

    def test_keeps_eight_recent_events_without_unbounded_growth(self):
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/'trace.json')
            for i in range(30):self.api().record_boot(i,'a'*16,path)
            events=json.loads(Path(path).read_text())
            self.assertEqual(len(events),8);self.assertEqual(events[0]['reset_cause'],22)

    def test_fault_contains_exception_and_source_line_without_replacing_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/'trace.json')
            try:raise ValueError('driver failure')
            except ValueError as error:self.assertTrue(self.api().record_fault(error,'b'*16,path))
            event=json.loads(Path(path).read_text())[-1]
            self.assertEqual(event['session'],'b'*16);self.assertEqual(event['kind'],'exception')
            self.assertIn('ValueError: driver failure',event['trace']);self.assertLessEqual(len(event['trace']),2000)

    def test_corrupt_trace_is_replaced_and_io_failure_never_crashes_firmware(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'trace.json';path.write_text('not json')
            self.assertTrue(self.api().record_boot(1,'c'*16,str(path)))
            self.assertEqual(len(json.loads(path.read_text())),1)
            self.assertFalse(self.api().record_boot(1,'c'*16,str(Path(folder)/'missing'/'trace.json')))


if __name__=='__main__':unittest.main()

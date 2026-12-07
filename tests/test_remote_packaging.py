import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from tools.package_firmware import package

ROOT=pathlib.Path(__file__).resolve().parents[1]
class RemotePackagingTests(unittest.TestCase):
    def test_new_role_packages_include_only_role_startup_and_radio_dependencies(self):
        with tempfile.TemporaryDirectory() as temp:
            for role in ('rover','gateway'):
                dest=package(role,pathlib.Path(temp)/role)
                c=json.loads((dest/'config.example.json').read_text());self.assertEqual(c['role'],role)
                self.assertFalse(c['hardware_confirmed']);self.assertFalse(c['bench_confirmed'])
                if role=='rover':
                    self.assertEqual(c['pins']['servo'],37);self.assertEqual(c['pins']['fan'],9)
                    self.assertIs(c['display']['enabled'],False)
                    self.assertEqual(c['motor_layout'],'dual_channel');self.assertEqual(c['motor_standby_mode'],'hardwired_high')
                    self.assertEqual([c['pins'][k] for k in ('motor_left_pwm','motor_left_a','motor_left_b','motor_right_pwm','motor_right_a','motor_right_b')],[16,17,18,8,14,15])
                    self.assertFalse(c['fan_test_confirmed']);self.assertFalse(c['fan_powered'])
                for name in ('wireless','radio','rover','usb','remote_apps','stream','stream_apps','stream_trace','demo'):
                    self.assertTrue((dest/'shared'/(name+'.py')).exists())
                self.assertEqual((dest/'shared/telemetry.py').exists(),role=='gateway')
                self.assertFalse((dest/'config.local.json').exists())

    def test_individual_rover_bringup_package_is_inert_and_uses_dual_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            dest=package('bringup',pathlib.Path(temp)/'single',test='rover_test')
            c=json.loads((dest/'config.example.json').read_text())
            self.assertEqual(c['role'],'rover');self.assertEqual(c['motor_layout'],'dual_channel')
            self.assertIn('no actuators started',(dest/'main.py').read_text())
            self.assertTrue((dest/'bringup/rover_test.py').exists());self.assertFalse(c['bench_confirmed'])

    def test_paired_private_filenames_are_ignored_outside_artifacts(self):
        for name in ('pairing/rover.config.local.json','pairing/gateway.config.local.json'):
            result=subprocess.run(['git','check-ignore','--no-index',name],cwd=ROOT,capture_output=True)
            self.assertEqual(result.returncode,0,name)

    def test_pairing_creates_private_keys_without_hardware_or_reverse_confirmation(self):
        with tempfile.TemporaryDirectory() as temp:
            dest=pathlib.Path(temp)/'pair'
            r=subprocess.run([sys.executable,'tools/pair_boards.py','020000000001','020000000002',str(dest)],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            rover=json.loads((dest/'rover.config.local.json').read_text());gateway=json.loads((dest/'gateway.config.local.json').read_text())
            self.assertEqual(rover['radio']['peer_mac'],'020000000002');self.assertEqual(gateway['radio']['peer_mac'],'020000000001')
            self.assertEqual(rover['radio']['auth_key'],gateway['radio']['auth_key']);self.assertEqual(len(rover['radio']['auth_key']),64)
            self.assertFalse(rover['hardware_confirmed']);self.assertFalse(rover['allow_clear_path_retreat']);self.assertEqual(rover['rover_mode'],'bench')
            self.assertEqual(gateway['pins'],{})
            self.assertEqual((dest/'rover.config.local.json').stat().st_mode&0o777,0o600)
            repeat=subprocess.run([sys.executable,'tools/pair_boards.py','020000000001','020000000002',str(dest)],cwd=ROOT,capture_output=True)
            self.assertNotEqual(repeat.returncode,0)

if __name__=='__main__':unittest.main()

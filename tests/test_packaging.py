import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def command(self, *args):
        return subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, text=True, capture_output=True)

    def test_production_packages_include_boot_and_correct_roles_without_credentials(self):
        with tempfile.TemporaryDirectory() as temp:
            for role in ('motion', 'hazard'):
                dest = pathlib.Path(temp) / role
                result = self.command('tools/package_firmware.py', role, dest)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((dest / 'boot.py').is_file())
                self.assertTrue((dest / 'shared/apps.py').is_file())
                self.assertFalse((dest / 'config.local.json').exists())
                self.assertEqual(json.loads((dest / 'config.example.json').read_text())['role'], role)
                self.assertEqual((dest / 'gateway.py').exists(), role == 'hazard')
                self.assertNotEqual(self.command('tools/package_firmware.py', role, dest).returncode, 0)

    def test_individual_bringup_packages_have_no_production_main(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ('blink','motor_test','servo_test','fan_test','sensor_test','uart_test','wifi_test'):
                dest = pathlib.Path(temp) / name
                result = self.command('tools/package_firmware.py', 'bringup', dest, '--test', name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((dest / 'bringup' / (name + '.py')).is_file())
                self.assertTrue((dest / 'boot.py').is_file())
                self.assertNotIn('asyncio.run', (dest / 'main.py').read_text())
                self.assertFalse((dest / 'gateway.py').exists())
                self.assertFalse((dest / 'config.local.json').exists())
                selected = [p.stem for p in (dest / 'bringup').glob('*.py') if p.stem not in ('common','__init__')]
                self.assertEqual(selected, [name])

    def test_local_config_generation_sets_role_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as temp:
            for role in ('motion', 'hazard'):
                for suffix in ('tft', 'reverse_tft'):
                    board = 'adafruit_feather_esp32s3_' + suffix
                    path = pathlib.Path(temp) / (role + suffix + '.json')
                    result = self.command('tools/configure_board.py', role, board, path)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    c = json.loads(path.read_text())
                    self.assertEqual(c['role'], role); self.assertEqual(c['board'], board)
                    self.assertIs(c['hardware_confirmed'], False)
                    self.assertIs(c['bench_confirmed'], False)
                    if role == 'hazard':
                        self.assertGreaterEqual(len(c['operator_token']), 24)
                        self.assertNotEqual(c['ap_password'], 'CHANGE-ME')
                        self.assertIsNone(c['fan_active_high'])
                    original = path.read_bytes()
                    self.assertNotEqual(self.command('tools/configure_board.py', role, board, path).returncode, 0)
                    self.assertEqual(path.read_bytes(), original)

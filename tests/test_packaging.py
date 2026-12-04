import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def fixture_checkout(self, folder):
        mirror = pathlib.Path(folder) / 'checkout'; mirror.mkdir()
        shutil.copytree(ROOT / 'firmware', mirror / 'firmware', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'dashboard', mirror / 'dashboard')
        (mirror / 'tools').mkdir()
        shutil.copy(ROOT / 'tools/package_firmware.py', mirror / 'tools/package_firmware.py')
        return mirror

    def test_packages_exclude_ignored_private_and_backup_files(self):
        with tempfile.TemporaryDirectory() as temp:
            mirror = self.fixture_checkout(temp)
            for folder in ('firmware/configs','firmware/shared','dashboard'):
                (mirror / folder / 'config.local.json').write_text('{"operator_token":"PRIVATE-TEST-MARKER"}')
                (mirror / folder / 'backup.py').write_text('PRIVATE-TEST-MARKER')
            dest = pathlib.Path(temp) / 'package'
            result = self.command(mirror / 'tools/package_firmware.py', 'hazard', dest)
            self.assertEqual(result.returncode, 0, result.stderr)
            for path in dest.rglob('*'):
                if path.is_file(): self.assertNotIn(b'PRIVATE-TEST-MARKER', path.read_bytes())

    def test_packager_rejects_credentials_in_public_example(self):
        with tempfile.TemporaryDirectory() as temp:
            mirror = self.fixture_checkout(temp)
            path = mirror / 'firmware/config.example.json'
            c = json.loads(path.read_text()); c['ap_password'] = 'PRIVATE-TEST-MARKER'
            path.write_text(json.dumps(c))
            result = self.command(mirror / 'tools/package_firmware.py', 'motion', pathlib.Path(temp) / 'package')
            self.assertNotEqual(result.returncode, 0)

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
                        self.assertIs(c['fan_active_high'], True)
                        self.assertIsNone(c['gas_warmup_ms'])
                        self.assertEqual(c['gas_adc_scale'],2.0)
                        self.assertFalse(c['gas_powered']);self.assertFalse(c['fan_installed'])
                    original = path.read_bytes()
                    self.assertNotEqual(self.command('tools/configure_board.py', role, board, path).returncode, 0)
                    self.assertEqual(path.read_bytes(), original)

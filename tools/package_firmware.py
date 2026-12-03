"""Build credential-free production or independent bench-test filesystems."""
import argparse
import json
import pathlib
import shutil

TESTS = ('blink','motor_test','servo_test','fan_test','sensor_test','uart_test','wifi_test')


def package(role, output, test=None):
    if role not in ('motion','hazard','bringup'): raise ValueError('invalid package role')
    if role == 'bringup' and test not in TESTS: raise ValueError('choose one standalone --test')
    if role != 'bringup' and test is not None: raise ValueError('--test is only for bringup')
    root = pathlib.Path(__file__).resolve().parents[1]; dest = pathlib.Path(output).resolve()
    if dest.exists(): raise ValueError('Choose a new output directory, refusing overwrite')
    dest.mkdir(parents=True)
    shutil.copytree(root/'firmware/shared', dest/'shared', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(root/'firmware/boot.py', dest/'boot.py')
    config = json.loads((root/'firmware/config.example.json').read_text())
    config['role'] = 'hazard' if role == 'hazard' or test in ('fan_test','wifi_test') else 'motion'
    (dest/'config.example.json').write_text(json.dumps(config, indent=2)+'\n')
    shutil.copytree(root/'firmware/configs', dest/'configs')
    if role == 'bringup':
        (dest/'bringup').mkdir()
        for name in ('__init__','common',test):
            shutil.copy(root/'firmware/bringup'/(name+'.py'), dest/'bringup'/(name+'.py'))
        (dest/'main.py').write_text('"""Bench package: import a test and issue explicit REPL commands."""\n'
                                  'print("Ready for explicit bringup.'+test+' commands; no actuators started")\n')
    else:
        shutil.copy(root/'firmware'/role/'main.py', dest/'main.py')
    if role == 'hazard':
        shutil.copytree(root/'dashboard', dest/'dashboard')
        shutil.copy(root/'firmware/hazard/gateway.py', dest/'gateway.py')
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['motion','hazard','bringup'])
    parser.add_argument('output'); parser.add_argument('--test', choices=TESTS)
    args = parser.parse_args()
    try: dest = package(args.role, args.output, args.test)
    except ValueError as exc: parser.error(str(exc))
    print('Packaged', args.role, 'to', dest, '; add your ignored config.local.json before uploading')


if __name__ == '__main__': main()

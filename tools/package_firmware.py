"""Build credential-free production or independent bench-test filesystems."""
import argparse
import json
import pathlib
import shutil

TESTS = ('rover_test','signal_test','blink','motor_test','servo_test','fan_test','sensor_test','uart_test','wifi_test','temperature_test','ultrasonic_test','gas_test')
SHARED = ('__init__','protocol','demo','control','boards','actuators','sensors','temperature','diagnostics','hardware',
          'runtime','bench','wireless','radio','usb','rover','operator','remote_apps','stream','stream_apps','stream_sensors','stream_trace','http','display','wifi','apps')
BOARDS = ('adafruit_feather_esp32s3_tft','adafruit_feather_esp32s3_reverse_tft')


def public_example(path):
    config = json.loads(path.read_text())
    if config.get('hardware_confirmed') is not False or config.get('bench_confirmed') is not False:
        raise ValueError('shipped examples must remain hardware/bench unconfirmed')
    for key in ('diagnostic_confirmed','range_guard_confirmed','standby_pulldown_confirmed','standby_hardwired_confirmed','fan_test_confirmed'):
        if key in config and config[key] is not False:raise ValueError('public confirmation must remain false: '+key)
    if 'radio' in config:
        for key in ('peer_mac','pmk','lmk','auth_key'):
            if config['radio'].get(key)!='CHANGE-ME':raise ValueError('private radio pairing in public template')
    for key in ('ap_password','operator_token'):
        if config.get(key) != 'CHANGE-ME':
            raise ValueError('public example contains non-placeholder credentials: ' + path.name)
    if "cloud" in config:
        expected = dict.fromkeys(("wifi_ssid","wifi_password","username","key"), "CHANGE-ME")
        expected["enabled"] = False
        if config["cloud"] != expected or config["cloud"]["enabled"] is not False:
            raise ValueError("invalid public cloud template")
    return config


def package(role, output, test=None):
    if role not in ('motion','hazard','rover','gateway','bringup'): raise ValueError('invalid package role')
    if role == 'bringup' and test not in TESTS: raise ValueError('choose one standalone --test')
    if role != 'bringup' and test is not None: raise ValueError('--test is only for bringup')
    root = pathlib.Path(__file__).resolve().parents[1]; dest = pathlib.Path(output).resolve()
    if dest.exists(): raise ValueError('Choose a new output directory, refusing overwrite')
    config = public_example(root/'firmware/config.example.json')
    examples = {}
    for board in BOARDS:
        for board_role in ('motion','hazard'):
            name = board+'.'+board_role+'.json'
            examples[name] = public_example(root/'firmware/configs'/name)
    for board_role in ('rover','gateway'):
        name='adafruit_feather_esp32s3_tft.'+board_role+'.json'
        examples[name]=public_example(root/'firmware/configs'/name)
    if role in ('rover','gateway'):config=dict(examples['adafruit_feather_esp32s3_tft.'+role+'.json'])
    elif test=='rover_test':config=dict(examples['adafruit_feather_esp32s3_tft.rover.json'])
    dest.mkdir(parents=True)
    (dest/'shared').mkdir()
    for name in SHARED:
        shutil.copy(root/'firmware/shared'/(name+'.py'), dest/'shared'/(name+'.py'))
    shutil.copy(root/'firmware/boot.py', dest/'boot.py')
    config['role'] = 'rover' if test=='rover_test' else role if role in ('rover','gateway') else 'hazard' if role == 'hazard' or test in ('fan_test','wifi_test','temperature_test','ultrasonic_test','gas_test') else 'motion'
    (dest/'config.example.json').write_text(json.dumps(config, indent=2)+'\n')
    (dest/'configs').mkdir()
    for name, example in examples.items():
        (dest/'configs'/name).write_text(json.dumps(example, indent=2)+'\n')
    if role == 'bringup':
        (dest/'bringup').mkdir()
        for name in ('__init__','common',test):
            shutil.copy(root/'firmware/bringup'/(name+'.py'), dest/'bringup'/(name+'.py'))
        (dest/'main.py').write_text('"""Bench package: import a test and issue explicit REPL commands."""\n'
                                  'print("Ready for explicit bringup.'+test+' commands; no actuators started")\n')
    else:
        shutil.copy(root/'firmware'/role/'main.py', dest/'main.py')
    if role in ('hazard','gateway'):
        shutil.copy(root/'firmware/shared/telemetry.py', dest/'shared/telemetry.py')
        shutil.copy(root/'firmware/hazard/aio-root.der', dest/'aio-root.der')
    if role == 'hazard':
        (dest/'dashboard').mkdir()
        for name in ('index.html','style.css','app.js'):
            shutil.copy(root/'dashboard'/name, dest/'dashboard'/name)
        shutil.copy(root/'firmware/hazard/gateway.py', dest/'gateway.py')
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['motion','hazard','rover','gateway','bringup'])
    parser.add_argument('output'); parser.add_argument('--test', choices=TESTS)
    args = parser.parse_args()
    try: dest = package(args.role, args.output, args.test)
    except ValueError as exc: parser.error(str(exc))
    print('Packaged', args.role, 'to', dest, '; add your ignored config.local.json before uploading')


if __name__ == '__main__': main()

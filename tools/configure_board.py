"""Create a private local config from a proposed Feather wiring template."""
import argparse
import json
import os
from pathlib import Path
import secrets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=('motion','hazard'))
    parser.add_argument('board', choices=('adafruit_feather_esp32s3_tft','adafruit_feather_esp32s3_reverse_tft'))
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]/'firmware/configs'/(args.board+'.'+args.role+'.json')
    config = json.loads(source.read_text())
    if args.role == 'hazard':
        config['ap_password'] = secrets.token_urlsafe(18)
        config['operator_token'] = secrets.token_urlsafe(24)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try: fd = os.open(str(args.output), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError: parser.error('Refusing to overwrite existing local configuration')
    with os.fdopen(fd, 'w') as stream: stream.write(json.dumps(config, indent=2)+'\n')
    print('Created local', args.role, 'config at', args.output, '; verify physical wiring before enabling hardware')


if __name__ == '__main__': main()

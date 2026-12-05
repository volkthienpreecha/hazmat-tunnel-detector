"""Generate private ESP-NOW pairing; never enables physical hardware."""
import argparse
import json
import os
from pathlib import Path
import secrets


def mac(value):
    value=value.lower().replace(':','').replace('-','')
    try:data=bytes.fromhex(value)
    except ValueError:raise argparse.ArgumentTypeError('invalid MAC')
    if len(data)!=6 or data==b'\0'*6 or data[0]&1:raise argparse.ArgumentTypeError('unicast station MAC required')
    return value


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('rover_mac',type=mac);p.add_argument('gateway_mac',type=mac);p.add_argument('output',type=Path)
    p.add_argument('--sensor-config',type=Path,help='Existing private Hazard config: retain sensor settings only')
    p.add_argument('--cloud-config',type=Path,help='Existing private cloud config: copy only cloud settings to gateway')
    p.add_argument('--channel',type=int,choices=range(1,12),default=6)
    args=p.parse_args()
    if args.rover_mac==args.gateway_mac:p.error('two distinct station MAC addresses required')
    if args.output.exists():p.error('refusing to overwrite private pairing folder')
    root=Path(__file__).resolve().parents[1]
    configs={role:json.loads((root/'firmware/configs'/('adafruit_feather_esp32s3_tft.'+role+'.json')).read_text()) for role in ('rover','gateway')}
    if args.sensor_config:
        previous=json.loads(args.sensor_config.read_text())
        if previous.get('board')!=configs['rover']['board']:p.error('confirm the actual board variant before reuse')
        for key in ('diagnostic_confirmed','gas_powered','fan_installed','gas_adc_scale','gas_warmup_ms','gas_warning_raw','gas_danger_raw','temperature_model','ultrasonic_model','ultrasonic_location','fan_active_high'):
            if key in previous:configs['rover'][key]=previous[key]
    if args.cloud_config:
        previous=json.loads(args.cloud_config.read_text())
        cloud=previous.get('cloud',previous)
        allowed=('enabled','wifi_ssid','wifi_password','username','key')
        if not isinstance(cloud,dict) or set(cloud)!=set(allowed):p.error('invalid existing cloud configuration')
        configs['gateway']['cloud']={key:cloud[key] for key in allowed}
    keys=dict(pmk=secrets.token_hex(16),lmk=secrets.token_hex(16),auth_key=secrets.token_hex(32))
    args.output.mkdir(parents=True,mode=0o700)
    for role,peer in (('rover',args.gateway_mac),('gateway',args.rover_mac)):
        c=configs[role];c['radio']=dict(keys,peer_mac=peer,channel=args.channel)
        assert c['hardware_confirmed'] is False and c['bench_confirmed'] is False
        fd=os.open(args.output/(role+'.config.local.json'),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:json.dump(c,stream,indent=2);stream.write('\n')
    print('Created private paired configs in',args.output,'; hardware remains disabled. Do not publish this folder.')

if __name__=='__main__':main()

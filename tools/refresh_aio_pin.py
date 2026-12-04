"""Print a public Adafruit IO pin after verifying the live chain. Python 3.13+."""
from datetime import datetime, timezone
import hashlib
import pathlib
import socket
import ssl
import subprocess

HOST = 'io.adafruit.com'


def main():
    root = (pathlib.Path(__file__).resolve().parents[1] / 'firmware/hazard/aio-root.der').read_bytes()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=root)
    with socket.create_connection((HOST, 443), timeout=8) as raw:
        with context.wrap_socket(raw, server_hostname=HOST) as tls:
            chain = tls.get_verified_chain()
    if not chain or chain[-1] != root:
        raise ValueError('unexpected trust anchor')
    lower, upper = [], []
    for der in chain:
        dates = subprocess.check_output(['openssl','x509','-inform','DER','-noout','-dates'], input=der)
        a,b = [ssl.cert_time_to_seconds(line.decode().split('=',1)[1]) for line in dates.splitlines()]
        lower.append(a)
        upper.append(b)
    def utc(epoch):
        return datetime.fromtimestamp(epoch, timezone.utc).timetuple()[:6]
    print('LEAF_SHA256 =', repr(hashlib.sha256(chain[0]).hexdigest()))
    print('VALID_FROM =', utc(max(lower)))
    print('VALID_UNTIL =', utc(min(upper)))


if __name__ == '__main__':
    main()

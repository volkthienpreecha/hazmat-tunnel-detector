"""Isolated HTTP fixture: no hardware or serial ports are opened."""
import json
from pathlib import Path
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from firmware.shared.usb import encode_usb,expand_usb
from tools.operator_bridge import Bridge, handler

class ReplySerial:
    def __init__(self): self.writes = []
    def write(self, data):
        value = expand_usb(json.loads(data[5:])); self.writes.append(value)
        bridge.ingest(encode_usb(dict(v=1, type='ack', gateway_session=value['gateway_session'],
                                     session=value['session'], request_seq=value['seq'],
                                     accepted=True, stage='rover')), int(time.monotonic()*1000))
        return len(data)

serial = ReplySerial(); bridge = Bridge(serial)
server = ThreadingHTTPServer(('127.0.0.1', 0), BaseHTTPRequestHandler)
Base = handler(bridge, 'fixture-token', server.server_port)
class FixtureHandler(Base):
    def do_GET(self):
        if self.path == '/fixture/writes' and self.authorized_origin():
            return self.reply(200, serial.writes)
        return super().do_GET()
server.RequestHandlerClass = FixtureHandler
print(json.dumps(dict(port=server.server_port)), flush=True)
try: server.serve_forever()
finally: server.server_close()

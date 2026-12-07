"""Current USB telemetry framing, isolated from REPL noise."""
import json

PREFIX=b'@HZ1 '
MAX_LINE=2048


def encode_usb(message):
    if message.get('type')!='state':raise ValueError('USB telemetry state required')
    if message.get('protocol')=='control_stream_v1':
        from .stream import pack_usb_state
        message=pack_usb_state(message)
    packet=PREFIX+json.dumps(message,separators=(',',':')).encode()+b'\n'
    if len(packet)>MAX_LINE:raise ValueError('USB line too large')
    return packet


def expand_usb(message):
    if isinstance(message,list):
        from .stream import unpack_usb_state
        return unpack_usb_state(message)
    if not isinstance(message,dict) or message.get('type')!='state':raise ValueError('USB telemetry state required')
    return message


class StdioUSB:
    """Bounded poll/read/write work; independent rover leases cover USB stalls."""
    def __init__(self,stdin=None,stdout=None,poller=None):
        if stdin is None:
            import sys
            stdin,stdout=sys.stdin,sys.stdout
        if poller is None:
            import select
            poller=select.poll();poller.register(stdin,select.POLLIN)
        self.stdin,self.stdout,self.poller=stdin,stdout,poller
        self.pending=b'';self.offset=0;self.state=None

    def read(self):
        data=bytearray()
        for _ in range(512):
            if not self.poller.poll(0):break
            ch=self.stdin.read(1)
            if not ch:break
            data.extend(ch.encode() if isinstance(ch,str) else ch)
        return data

    def offer(self,message):
        self.state=encode_usb(message)

    def flush(self,chunks=4):
        # Native USB has a64-byte FIFO; keep each tick's output bounded.
        for _ in range(chunks):
            if not self.pending:
                if self.state is None:break
                self.pending=self.state;self.state=None;self.offset=0
            chunk=self.pending[self.offset:self.offset+64]
            n=self.stdout.write(chunk.decode())
            if n is None:n=len(chunk)
            if n<=0:break
            self.offset+=n
            if self.offset>=len(self.pending):self.pending=b'';self.offset=0

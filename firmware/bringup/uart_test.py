"""115200 baud framed peer probe; no arm/drive commands are sent."""
from .common import environment, validate_pins, duration, elapsed, Peer


class UARTTest:
    def __init__(self, c=None, machine=None, clock=None):
        import os
        c, machine, self.clock = environment(c, machine, clock)
        validate_pins(c, ('uart_tx', 'uart_rx'))
        uart = machine.UART(1, baudrate=115200, tx=c['pins']['uart_tx'], rx=c['pins']['uart_rx'],
                            timeout=0, timeout_char=0, txbuf=2048, rxbuf=2048)
        self.peer = Peer(uart, os.urandom(8).hex())

    def run(self, duration_ms=5000):
        duration(duration_ms, 30000); start = self.clock.ticks_ms(); last_send = None; received = 0
        while elapsed(self.clock.ticks_ms(), start) < duration_ms:
            now = self.clock.ticks_ms()
            for frame, changed in self.peer.poll(now):
                print('RX', frame['kind'], frame['session'], 'new boot' if changed else '', frame['data'])
                received += 1
            if last_send is None or elapsed(now, last_send) >= 200:
                self.peer.send('telemetry', {'probe': 'bench', 'ms': now}); last_send = now
            self.clock.sleep_ms(20)
        self.peer.flush(); print('Received frames:', received); return received

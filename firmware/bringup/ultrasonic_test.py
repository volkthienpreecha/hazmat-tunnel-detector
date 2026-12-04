"""Standalone RCWL-1601 pulse-interface test; no fan, gas or UART access.

Run on Hazard2101 with3.3V supply, TRIG11 and ECHO12. Stops after20 samples.
"""
def run(samples=20, machine=None, clock=None):
    if type(samples) is not int or not 1 <= samples <= 120: raise ValueError('samples must be1..120')
    if machine is None: import machine
    if clock is None: import time as clock
    trig=machine.Pin(11,machine.Pin.OUT,value=0)
    echo=machine.Pin(12,machine.Pin.IN)
    valid=0
    print('RCWL1601 TEST Hazard2101 TRIG11 ECHO12 3.3V;20cm..50cm flat target')
    try:
        for n in range(samples):
            if echo.value():
                pulse=-3
            else:
                trig.value(0);clock.sleep_us(2);trig.value(1);clock.sleep_us(10);trig.value(0)
                pulse=machine.time_pulse_us(echo,1,50000)
            distance=pulse/58 if pulse>0 and 2 <= pulse/58 <= 450 else None
            if distance is not None: valid += 1
            print('ULTRASONIC',n+1,'distance_cm',distance,'echo_us',pulse,'status','ok' if distance is not None else 'no_echo_or_invalid')
            clock.sleep_ms(250)
    finally:
        trig.value(0)
    print('ULTRASONIC_RESULT valid',valid,'of',samples)
    return valid

if __name__=='__main__': run()

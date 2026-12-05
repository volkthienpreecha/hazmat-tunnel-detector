"""USB-only logic measurements. Disconnect driver and servo signal leads first."""
from .common import environment, validate_pins, duration, number, elapsed


class SignalTest:
    def __init__(self,c=None,machine=None,clock=None,loads_disconnected=False):
        self.c,self.machine,self.clock=environment(c,machine,clock)
        if loads_disconnected is not True:
            raise ValueError('physically disconnect motor driver and servo signal leads first')
        if self.c.get('role') not in ('motion','rover') or self.c.get('hardware_confirmed') is not False or self.c.get('bench_confirmed') is not False:
            raise ValueError('signal-only tests require unconfirmed Motion or bench rover configuration')
        if self.c.get('role')=='rover' and self.c.get('rover_mode')!='bench':raise ValueError('bench rover required')
        expected=dict(motor_pwm=5,motor_a=9,motor_b=10,servo=18)
        if self.c['role']=='rover':expected=dict(motor_left_pwm=16,motor_left_a=17,motor_left_b=18,motor_right_pwm=8,motor_right_a=14,motor_right_b=15,servo=35)
        validate_pins(self.c,tuple(expected))
        if any(type(self.c['pins'].get(key)) is not int or self.c['pins'][key]!=gpio for key,gpio in expected.items()):
            raise ValueError('signal test requires the exact pin map for the selected role')
        self.c=dict(self.c);self.c['pins']=dict(self.c['pins'])
        self.pwms=[];self.gpios=[];self.failed=False

    def stop(self):
        pending_pwms=[];pending_gpios=[]
        for pwm in self.pwms:
            try:pwm.duty_u16(0)
            except BaseException:self.failed=True
            try:pwm.deinit()
            except BaseException:self.failed=True;pending_pwms.append(pwm)
        for gpio in self.gpios:
            try:self.machine.Pin(gpio,self.machine.Pin.OUT,value=0)
            except BaseException:self.failed=True;pending_gpios.append(gpio)
        self.pwms=pending_pwms;self.gpios=pending_gpios
        if self.failed:raise OSError('signal cleanup fault: disconnect USB and inspect before retry')

    def _pin(self,name):
        gpio=self.c['pins'][name];self.gpios.append(gpio)
        return self.machine.Pin(gpio,self.machine.Pin.OUT,value=0)

    def _wait(self,ms):
        started=self.clock.ticks_ms()
        while elapsed(self.clock.ticks_ms(),started)<ms:self.clock.sleep_ms(10)

    def _motor(self,duty,sign,ms,channel=None):
        duration(ms)
        if self.c['role']=='rover':
            if channel not in ('left','right'):raise ValueError('select left/channelA or right/channelB')
            prefix='motor_'+channel+'_'
        else:
            if channel is not None:raise ValueError('legacy parallel test has one shared channel')
            prefix='motor_'
        if self.failed:raise OSError('signal fault latched')
        try:
            if self.c['role']=='rover':
                other='motor_'+('right' if channel=='left' else 'left')+'_'
                for suffix in ('pwm','a','b'):self._pin(other+suffix)
            pin=self._pin(prefix+'pwm');a=self._pin(prefix+'a');b=self._pin(prefix+'b')
            if sign:a.value(sign>0);b.value(sign<0)
            else:
                pwm=self.machine.PWM(pin,freq=1000,duty_u16=0);self.pwms.append(pwm)
                pwm.duty_u16(int(duty*65535))
            self._wait(ms)
        finally:self.stop()

    def motor_pwm(self,duty=.25,duration_ms=1000,channel=None):
        if not number(duty,.01,.5):raise ValueError('signal duty must be .01..0.5')
        self._motor(duty,0,duration_ms,channel)

    def direction(self,sign,duration_ms=1000,channel=None):
        if type(sign) is not int or sign not in (-1,1):raise ValueError('direction must be -1 or 1')
        self._motor(0,sign,duration_ms,channel)

    def servo(self,pulse_us=1500,duration_ms=1000):
        duration(duration_ms)
        if type(pulse_us) is not int or pulse_us not in (1400,1500,1600):
            raise ValueError('signal test accepts 1400/1500/1600us only')
        if self.failed:raise OSError('signal fault latched')
        try:
            pin=self._pin('servo')
            pwm=self.machine.PWM(pin,freq=50,duty_u16=0);self.pwms.append(pwm)
            pwm.duty_u16(int(pulse_us/20000*65535));self._wait(duration_ms)
        finally:self.stop()

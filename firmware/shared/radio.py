"""Encrypted fixed-channel ESP-NOW adapter."""


def radio_options(c):
    r=c.get('radio')
    if not isinstance(r,dict):raise ValueError('private radio pairing required')
    def key(name,size):
        value=r.get(name)
        if not isinstance(value,str) or len(value)!=size*2:raise ValueError('configure private '+name)
        try:data=bytes.fromhex(value)
        except ValueError:raise ValueError('invalid '+name)
        if data==b'\0'*size:raise ValueError('zero radio key/MAC rejected')
        return data
    mac=key('peer_mac',6)
    if mac[0]&1:raise ValueError('encrypted unicast MAC required')
    channel=r.get('channel',6)
    if type(channel) is not int or not 1<=channel<=11:raise ValueError('radio channel must be1..11')
    return dict(peer_mac=mac,pmk=key('pmk',16),lmk=key('lmk',16),auth_key=key('auth_key',32),channel=channel)


class EspNowTransport:
    def __init__(self,c,network=None,espnow=None):
        self.options=radio_options(c);self.sta=None;self.raw=None;self.faulted=False
        if network is None:import network
        if espnow is None:import espnow
        if getattr(espnow,'MAX_DATA_LEN',0)<250:raise ValueError('ESP-NOW250byte support required')
        try:
            sta=network.WLAN(network.WLAN.IF_STA);self.sta=sta
            sta.active(False);network.WLAN(network.WLAN.IF_AP).active(False)
            sta.active(True);sta.config(reconnects=0);sta.config(pm=sta.PM_NONE);sta.config(channel=self.options['channel'])
            raw=espnow.ESPNow();self.raw=raw
            # MicroPython allocates the receive buffer when ESP-NOW activates.
            raw.config(rxbuf=4096)
            raw.active(True)
            raw.set_pmk(self.options['pmk'])
            raw.add_peer(self.options['peer_mac'],lmk=self.options['lmk'],channel=0,ifidx=network.WLAN.IF_STA,encrypt=True)
        except BaseException:
            self.close();raise

    @property
    def channel(self):
        if self.faulted:return None
        try:return self.sta.config('channel')
        except OSError:self.faulted=True;return None

    def set_channel(self,channel):
        if self.faulted:return False
        try:
            if self.sta.isconnected():return False
            self.sta.config(channel=channel);return True
        except OSError:self.faulted=True;return False

    def send(self,data):
        if self.faulted:return False
        try:return self.raw.send(self.options['peer_mac'],data,False)
        except OSError:self.faulted=True;raise

    def recv(self):
        if self.faulted:raise OSError('radio channel unavailable')
        try:return self.raw.irecv(0)
        except OSError:self.faulted=True;raise

    def close(self):
        if self.raw is not None:
            try:self.raw.active(False)
            except Exception:pass
        if self.sta is not None:
            try:self.sta.active(False)
            except Exception:pass

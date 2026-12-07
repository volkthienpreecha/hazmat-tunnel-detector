"""Encrypted fixed-peer ESP-NOW adapter and bounded idle-only Wi-Fi handling."""
from .control import elapsed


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


class RadioRecovery:
    """Listen through brief loss before searching; stopping leases are separate."""
    def __init__(self,transport):self.transport=transport;self.last=None;self.next_channel=1;self.reference=None
    def step(self,now,peer,armed=False):
        if peer.last_rx is not None:self.reference=peer.last_rx
        elif self.reference is None:self.reference=now
        if armed or elapsed(now,self.reference)<3000:return False
        if self.last is not None and elapsed(now,self.last)<300:return False
        peer.invalidate()
        changed=self.transport.set_channel(self.next_channel)
        self.next_channel=self.next_channel%11+1;self.last=now
        return changed


class LinkRecovery:
    """Restart a lost link after3s; failed attempts back off to30s.

    This never extends an operator/drive lease or treats a HELLO as live traffic.
    The caller must discard control authority and choose new boot nonces.
    """
    def __init__(self):self.reference=None;self.delay=3000

    def due(self,now,last_rx,scanning=False):
        if scanning:
            self.reference=now;return False
        if last_rx is not None and elapsed(now,last_rx)<500:
            self.reference=last_rx;self.delay=3000;return False
        if self.reference is None:self.reference=now
        if elapsed(now,self.reference)<self.delay:return False
        self.reference=now;self.delay=min(self.delay*2,30000)
        return True


class OfflineRadio:
    """Inert transport while a failed driver initialization waits for retry."""
    def __init__(self,c):
        self.options=radio_options(c);self.channel=self.options['channel'];self.sta=None
    def send(self,data):return False
    def recv(self):return None,None
    def set_channel(self,channel):return False
    def close(self):pass


class IdleWifi:
    """No association/reassociation scan while an operator is connected."""
    def __init__(self,sta,cloud,fallback_channel):
        self.sta,self.cloud,self.fallback=sta,cloud,fallback_channel
        self.started=None;self.last_attempt=None;self.backoff=15000

    def step(self,now,operator_online=False,rover_armed=False):
        c=self.cloud
        if not isinstance(c,dict) or c.get('enabled') is not True:return
        if self.sta.isconnected():self.started=None;self.backoff=15000;return
        if self.started is not None:
            if operator_online or rover_armed or elapsed(now,self.started)>=8000:
                self.sta.disconnect();self.sta.config(channel=self.fallback);self.started=None
                self.backoff=min(self.backoff*2,120000)
            return
        if operator_online or rover_armed:return
        if self.last_attempt is not None and elapsed(now,self.last_attempt)<self.backoff:return
        for key in ('wifi_ssid','wifi_password'):
            if not isinstance(c.get(key),str) or c[key] in ('','CHANGE-ME'):return
        self.last_attempt=now;self.started=now
        self.sta.config(reconnects=0);self.sta.connect(c['wifi_ssid'],c['wifi_password'])

    @property
    def scanning(self):return self.started is not None

'use strict';
(() => {
  const prefix = '@HZ1 ';
  const maxLine = 2048;
  const maxQueue = 8;
  const freshMs = 500;
  const renewMs = 100;
  const ackMs = 1000;
  const encoder = new TextEncoder();
  const decoder = new TextDecoder('utf-8', {fatal:true});
  const bootId = value => typeof value === 'string' && /^[a-f0-9]{16}$/.test(value);
  const integer = (value, min, max) => Number.isSafeInteger(value) && value >= min && value <= max;
  const number = (value, min, max) => Number.isFinite(value) && value >= min && value <= max;
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);

  function withinDeadline(promise, ms) {
    let timer;
    const timeout = new Promise((_,reject)=>{
      timer = setTimeout(()=>reject(new Error('USB operation timed out')),ms);
    });
    return Promise.race([promise,timeout]).finally(()=>clearTimeout(timer));
  }

  class SerialConnection {
    constructor(port, receive, fail) {
      this.port = port;
      this.reader = port.readable.getReader();
      try {
        this.writer = port.writable.getWriter();
      } catch (error) {
        this.reader.releaseLock();
        throw error;
      }
      this.receive = receive;
      this.fail = fail;
      this.seq = 0;
      this.queue = [];
      this.session = Array.from(crypto.getRandomValues(new Uint8Array(8)), byte=>byte.toString(16).padStart(2,'0')).join('');
    }

    async read() {
      const line = new Uint8Array(maxLine-1); // The newline also counts toward the wire limit.
      const prefixBytes = encoder.encode(prefix);
      let length = 0;
      try {
        while (!this.closed) {
          const {value,done} = await this.reader.read();
          if (done) break;
          for (const byte of value) {
            if (this.closed) break;
            if (byte === 10) {
              if (length >= prefixBytes.length && length <= line.length &&
                  prefixBytes.every((match,index)=>line[index]===match)) {
                let item;
                try { item = JSON.parse(decoder.decode(line.subarray(prefixBytes.length,length))); }
                catch { /* Ignore malformed UTF-8 and JSON. */ }
                if (object(item)) this.receive(item);
              }
              length = 0;
            } else if (length < line.length) {
              line[length++] = byte;
            } else {
              length = maxLine;
            }
          }
        }
      } catch { /* Port unplug and read errors share the same cleanup. */ }
      if (!this.closed) this.fail('USB connection lost.',true);
    }

    dropQueue(keepSafety=false) {
      this.queue = this.queue.filter(item=>{
        if (keepSafety && (item.action==='stop' || item.action==='disarm')) return true;
        item.resolve(false);
        return false;
      });
    }

    send(gateway, action, payload, sent, urgent=false, allowed) {
      if (this.closed || !gateway) return Promise.resolve(false);
      if (urgent) {
        const stop = this.queue.find(item=>item.action==='stop');
        if (stop && action!=='stop') return stop.result;
        this.dropQueue();
      } else {
        if (this.queue.some(item=>item.action==='stop')) return Promise.resolve(false);
        if (action==='drive' || action==='heartbeat') {
          const replaced = this.queue.findIndex(item=>item.action===action);
          if (replaced !== -1) this.queue.splice(replaced,1)[0].resolve(false);
        }
        if (this.queue.length >= maxQueue) return Promise.resolve(false);
      }
      let resolve;
      const result = new Promise(done=>{ resolve=done; });
      const item = {gateway,action,payload,sent,result,resolve,allowed};
      if (urgent) this.queue.unshift(item);
      else this.queue.push(item);
      void this.write();
      return result;
    }

    async write() {
      if (this.writing) return;
      this.writing = true;
      try {
        while (!this.closed && this.queue.length) {
          const item = this.queue.shift();
          if (item.allowed && !item.allowed()) {
            item.resolve(false);
            continue;
          }
          try {
            const seq = ++this.seq;
            const frame = {v:1,session:this.session,seq,gateway_session:item.gateway,action:item.action,payload:item.payload};
            item.sent?.(seq);
            await withinDeadline(this.writer.write(encoder.encode(prefix+JSON.stringify(frame)+'\n')),300);
            item.resolve(true);
          } catch {
            item.resolve(false);
            if (!this.closed) this.fail('USB write failed. Reconnect the gateway.',false);
            break;
          }
        }
      } finally {
        this.writing = false;
      }
    }

    close() {
      this.closed = true;
      this.dropQueue();
      // Initiate cancellation and release both locks even if a stream is stuck.
      void this.reader.cancel().catch(()=>{});
      void this.writer.abort().catch(()=>{});
      this.reader.releaseLock();
      this.writer.releaseLock();
      return withinDeadline(this.port.close(),300).catch(()=>{});
    }
  }

  const $ = id => document.getElementById('usb-'+id);
  const setText = (node,value) => { if (node.textContent!==value) node.textContent=value; };
  const title = value => value ? value[0].toUpperCase()+value.slice(1).replaceAll('_',' ') : '—';
  const nativeSerial = window.isSecureContext && typeof navigator.serial?.requestPort==='function' ? navigator.serial : null;
  const localBridge = window.HazmatSerialBridge;
  const serial = typeof localBridge?.requestPort==='function' ? localBridge : nativeSerial;
  const supported = typeof serial?.requestPort==='function';
  const buttons = [...document.querySelectorAll('#operator [data-direction]')];
  const clock = () => performance.now();
  let connection;
  let portState = 'closed';
  let portMessage = '';
  let gateway;
  let challenge;
  let retiredGateways = [];
  let helloSeq;
  let helloAt = 0;
  let authenticated = false;
  let heartbeat;
  let focused = document.hasFocus();
  let state;
  let stateAt = 0;
  const pending = new Map();
  let arm;
  let stopRequested = false;
  let resetAccepted = false;
  let held;
  let driveTimer;
  let draft;
  const demoStorage = 'hazmat-usb-demo-times-v1';

  const report = message => setText($('result'),message);
  const active = () => focused && !document.hidden;
  const usbFresh = () => authenticated && state?.usb_connected && clock()-stateAt <= freshMs;
  const wirelessAge = () => state && Number.isSafeInteger(state.peer_age_ms) ? state.peer_age_ms + clock()-stateAt : Infinity;
  const radioFresh = () => usbFresh() && state.radio_connected && wirelessAge() <= freshMs &&
    bootId(state.rover_session) && integer(state.channel,1,11) && state.rover !== null;
  const motion = () => state?.rover?.motion;
  const fanTest = () => state?.bench===true && state.rover?.fan_installed===true &&
    typeof state.rover.fan==='boolean' && state.rover.sensor_status?.fan?.state==='commanded_only';
  const fanLabel = payload => fanTest() ? (payload.on?'Fan test on':'Fan test off') : (payload.on?'Force fan on':'Automatic fan mode');
  const rangeReady = () => {
    const sensor = state?.rover?.sensors;
    return sensor?.distance_valid === true && number(sensor.distance_cm,2,450) &&
      integer(sensor.distance_age_ms,0,freshMs) && sensor.distance_age_ms+clock()-stateAt <= freshMs;
  };
  const healthyLink = () => portState==='open' && active() && radioFresh() && state.bench===false && rangeReady() &&
    ['sensor_guarded','timed_demo','hazard_range_guarded'].includes(motion()?.motion_mode);
  const healthy = () => healthyLink() && state.rover.hazard==='normal';
  const driveReady = () => healthy() && arm?.accepted && arm.observed && !stopRequested &&
    motion().armed===true && motion().latched===false && motion().phase==='manual' &&
    number(motion().manual_throttle_limit,.001,1);
  const demoPhases = {inspect:'Forward',turnaround:'Sampling',ventilate:'Ventilating',retreat:'Returning'};
  const demoActive = () => radioFresh() && motion()?.armed===true && Object.hasOwn(demoPhases,motion().phase);
  const pendingAction = action => [...pending.values()].some(record=>record.action===action);

  function driveReason() {
    if (portState!=='open') return 'Connect the USB gateway to use local controls.';
    if (!active()) return 'Focus this tab to use local controls.';
    if (!authenticated) return 'Waiting for the USB gateway handshake.';
    if (!usbFresh()) return 'USB telemetry is stale. Driving is disabled.';
    if (!radioFresh()) return 'Waiting for fresh rover radio telemetry. Driving is disabled.';
    if (state.bench===true) return fanTest()
      ? 'Driving locked by rover: fan-only mode. Propulsion is disabled.'
      : 'Driving locked by rover: stationary bench mode. Propulsion is disabled.';
    if (!rangeReady()) return 'Driving requires a fresh, valid distance reading.';
    if (!['sensor_guarded','timed_demo','hazard_range_guarded'].includes(motion()?.motion_mode))
      return 'Driving is unavailable in the rover’s current control mode.';
    if (stopRequested || motion().latched===true) return 'Emergency stop latched. Reset when clear, then arm again.';
    if (state.rover.hazard!=='normal') return 'Driving blocked by hazard status: '+title(state.rover.hazard)+'.';
    if (demoActive() || pendingAction('inspect')) return 'Inspection in progress. Manual driving is unavailable.';
    if (arm && (!arm.accepted || !arm.observed)) return 'Waiting for rover arm confirmation and armed telemetry.';
    if (driveReady()) return 'Ready · W/S drive; A/D steer in place. Release to stop and centre. Maximum '+Math.round(Math.min(.5,motion().manual_throttle_limit)*100)+'% throttle.';
    if (canArm()) return 'Arm the rover, then hold WASD, arrow keys, or a direction button. Release to stop.';
    return 'Waiting for the rover to disarm before granting new driving authority.';
  }

  function clearHeld() {
    const prior = held;
    held = null;
    clearInterval(driveTimer);
    prior?.button.classList.remove('active');
    return prior;
  }

  function resetReady() {
    clearHeld();
    connection?.dropQueue(true);
    arm = undefined;
    pending.clear();
    resetAccepted = false;
  }

  function resetHandshake() {
    resetReady();
    clearInterval(heartbeat);
    heartbeat = undefined;
    authenticated = false;
    helloSeq = undefined;
    state = undefined;
  }

  function send(action,payload={},sent,urgent=false,allowed) {
    return connection?.send(gateway,action,payload,sent,urgent,allowed) ?? Promise.resolve(false);
  }

  const actionLabels = {arm:'Arm',inspect:'Inspection',disarm:'Disarm',reset:'Latch reset',stop:'Emergency stop'};

  function command(action,payload={},urgent=false) {
    const record = {action,payload};
    if (pending.size>=maxQueue*2 && !urgent) {
      report('Waiting for the rover to confirm earlier commands.');
      return Promise.resolve(false);
    }
    if (action==='arm') arm = record;
    if (action==='reset') resetAccepted = false;
    const label = actionLabels[action] || fanLabel(payload);
    report(label+' requested.');
    const guards = {arm:armConditions,inspect:canInspect,reset:canReset,fan:canFan};
    const dispatched = send(action,payload,seq=>{
      record.at = clock();
      pending.set(seq,record);
    },urgent,guards[action]);
    void dispatched.then(ok=>{
      if (!ok) {
        for (const [seq,item] of pending) if (item===record) pending.delete(seq);
        if (arm===record) arm = undefined;
        if (portState==='open' && authenticated) {
          report(label+' could not be written to USB.');
          render();
        }
      }
    });
    render();
    return dispatched;
  }

  function stop(action='disarm') {
    if (!connection || portState!=='open' || !gateway) return Promise.resolve(false);
    resetReady();
    if (action==='stop') stopRequested = true;
    return command(action,{},true);
  }

  async function disconnect(message,flush) {
    if (portState!=='open') return;
    const link = connection;
    const stopped = flush && gateway ? stop() : Promise.resolve(false);
    portState = 'closing';
    resetHandshake();
    portMessage = message;
    render();
    await withinDeadline(stopped,120).catch(()=>{});
    await link.close();
    connection = undefined;
    gateway = undefined;
    challenge = undefined;
    retiredGateways = [];
    stopRequested = false;
    portState = 'closed';
    render();
  }

  async function connect() {
    if (!supported || portState!=='closed') return;
    portState = 'opening';
    render();
    let port;
    let opened = false;
    try {
      port = await serial.requestPort();
      await port.open({baudRate:115200});
      opened = true;
      connection = new SerialConnection(port,receive,disconnect);
      report('Waiting for the gateway handshake.');
      portState = 'open';
      focused = document.hasFocus();
      void connection.read();
    } catch (error) {
      portState = 'closed';
      portMessage = error.name==='NotFoundError' ? 'No USB gateway selected.' : 'Could not open the USB gateway.';
      if (opened) await withinDeadline(port.close(),300).catch(()=>{});
    }
    render();
  }

  function startHandshake() {
    if (!active() || portState!=='open' || authenticated || helloSeq!==undefined) return;
    void send('hello',{challenge},seq=>{
      helloAt = clock();
      helloSeq = seq;
    });
  }

  function selectGateway(next, nextChallenge) {
    if (gateway && next!==gateway) {
      retiredGateways = [...retiredGateways.slice(-3),gateway];
      stopRequested = false;
      if (draft) draft.return_enabled = false;
    }
    connection.dropQueue();
    resetHandshake();
    gateway = next;
    challenge = nextChallenge;
    report('Waiting for the gateway handshake.');
  }

  function receiveHello(item) {
    if (!bootId(item.challenge) || retiredGateways.includes(item.gateway_session)) return;
    if (item.gateway_session!==gateway || item.challenge!==challenge) selectGateway(item.gateway_session,item.challenge);
    startHandshake();
  }

  function stateFrame(item) {
    const rover = item.rover;
    const nullable = (value,valid) => value===null || valid(value);
    return typeof item.usb_connected==='boolean' && typeof item.radio_connected==='boolean' &&
      typeof item.bench==='boolean' && nullable(item.rover_session,bootId) &&
      nullable(item.channel,value=>integer(value,0,11)) &&
      nullable(item.peer_age_ms,value=>integer(value,0,Number.MAX_SAFE_INTEGER)) &&
      (rover===null || (object(rover) && typeof rover.hazard==='string' && object(rover.sensors) &&
        object(rover.motion) && typeof rover.motion.armed==='boolean' && typeof rover.motion.latched==='boolean' &&
        typeof rover.motion.phase==='string'));
  }

  function receiveState(item) {
    if (!authenticated || !stateFrame(item)) return;
    const linkChanged = state && (state.channel!==item.channel || state.rover_session!==item.rover_session);
    state = item;
    stateAt = clock();
    if (linkChanged) {
      const hadAuthority = arm || held || pendingAction('inspect');
      if (hadAuthority) void stop();
      else resetReady();
      if (draft) draft.return_enabled = false;
    }
    if (state.usb_connected===false) {
      connection.dropQueue();
      resetHandshake();
      report('USB lease expired. Waiting for the gateway handshake.');
      return;
    }
    if (arm && motion()?.armed===true) arm.observed = true;
    if (resetAccepted && motion()?.latched===false && motion().armed===false) {
      stopRequested = false;
      resetAccepted = false;
    }
    checkSafety();
  }

  const ackReason = item => typeof item.reason==='string' ? ' '+item.reason.slice(0,140) : '';

  function receiveAck(item) {
    if (item.session!==connection.session || !integer(item.request_seq,1,Number.MAX_SAFE_INTEGER) ||
        typeof item.accepted!=='boolean' || !['queued','rover','rejected'].includes(item.stage)) return;
    if (item.request_seq===helloSeq) {
      helloSeq = undefined;
      if (item.stage==='queued' && item.accepted && active()) {
        authenticated = true;
        if (heartbeat===undefined) {
          heartbeat = setInterval(()=>{
            if (active() && authenticated && portState==='open') void send('heartbeat');
          },renewMs);
        }
        report('USB session established. Waiting for rover telemetry.');
      } else if (item.stage==='rejected' || !item.accepted) {
        report('USB handshake rejected.'+ackReason(item));
      }
      return;
    }
    const record = pending.get(item.request_seq);
    if (!record || clock()-record.at>ackMs) return;
    const {action,payload} = record;
    const label = actionLabels[action] || fanLabel(payload);
    if (item.stage==='queued' && item.accepted) {
      report(label+' queued by gateway. Waiting for the rover.');
      return;
    }
    pending.delete(item.request_seq);
    if (item.stage==='rover' && item.accepted) {
      if (action==='arm' && arm===record && healthy()) {
        arm.accepted = true;
        arm.observed ||= motion().armed===true;
      }
      if (action==='reset') resetAccepted = true;
      report(label+' accepted by rover.');
    } else {
      if (arm===record) arm = undefined;
      report(label+' rejected.'+ackReason(item));
    }
    checkSafety();
  }

  function expandState(item) {
    if (!Object.hasOwn(item,'rover_compact')) return item;
    const a=item.rover_compact;
    if (!Array.isArray(a) || a.length!==16 || !Array.isArray(a[11]) || a[11].length!==8 || !Array.isArray(a[12]) || ![16,17].includes(a[12].length)) return null;
    const m=a[12];
    const manualLimit=m.length===17?m[16]:.2;
    if (!number(manualLimit,.01,.5)) return null;
    const bit=value=>Number.isInteger(value) && (value===0 || value===1);
    if (![a[6],a[7],a[8],a[9],a[10]===null?0:a[10],a[15],m[0],m[1],m[6],m[14],m[15]].every(bit) ||
        typeof item.bench!=='boolean' || (a[15]===1)!==item.bench ||
        !integer(a[0],0,5) || !integer(m[4],0,6) || !integer(m[5],0,29) ||
        [0,2,4,6].some(i=>!integer(a[11][i],0,8))) return null;
    const statuses=['not_installed','ok','converting','fault','unpowered','warming','uncalibrated','output_disabled','commanded_only'];
    const phases=['idle','manual','inspect','turnaround','ventilate','retreat','finished'];
    const hazard=['fault','unavailable','warming','normal','warning','danger'][a[0]];
    const sensor_status={};
    ['temperature','gas','distance','fan'].forEach((key,i)=>{sensor_status[key]={state:statuses[a[11][i*2]],age_ms:a[11][i*2+1]};});
    return {...item,rover:{hazard,temperature_c:a[1],gas_raw:a[2],gas_uv:a[3],
      sensors:{distance_cm:a[4],distance_age_ms:a[5],distance_valid:a[6]===1},
      fan_installed:a[7]===1,fan_requested:a[8]===1,fan_override:a[9]===1,fan:a[10]===null?null:a[10]===1,
      sensor_status,permit:a[13],probe:a[14],bench:a[15]===1,
      motion:{armed:m[0]===1,latched:m[1]===1,throttle:m[2],steering:m[3],phase:phases[m[4]],reason:'',
        retreat_enabled:m[6]===1,phase_remaining_ms:m[7],motion_mode:'hazard_range_guarded',manual_throttle_limit:manualLimit,
        demo_timing:{forward_ms:m[8],dwell_ms:m[9],max_forward_ms:m[10],max_dwell_ms:m[11]},
        demo_run:{forward_ms:m[12],dwell_ms:m[13],return_enabled:m[14]===1},outputs_enabled:m[15]===1}}};
  }

  function receive(item) {
    if (item.type==='state') item=expandState(item);
    if (!item) return;
    if (portState!=='open' || item.v!==1 || !bootId(item.gateway_session)) return;
    if (item.type==='hello') receiveHello(item);
    else if (item.gateway_session===gateway) {
      if (item.type==='state') receiveState(item);
      if (item.type==='ack') receiveAck(item);
    } else if (item.type==='state' && stateFrame(item) && !retiredGateways.includes(item.gateway_session)) {
      // A reboot can publish state before its hello. Drop authority immediately.
      selectGateway(item.gateway_session);
    }
    render();
  }

  function checkSafety() {
    const telemetryArmed = motion()?.armed===true;
    const lostAuthority = arm && (!healthyLink() || (arm.observed && !telemetryArmed) ||
      motion()?.latched===true || (!demoActive() && !healthy()) ||
      ((!arm.accepted || !arm.observed) && arm.at!==undefined && clock()-arm.at>ackMs));
    if (lostAuthority) {
      if (held || telemetryArmed || arm.accepted) void stop();
      else resetReady();
    }
    if (held && !driveReady()) release();
  }

  function pause() {
    if (!connection || portState!=='open') return;
    if (authenticated || helloSeq!==undefined) void stop();
    resetHandshake();
    report('Controls paused when this tab lost focus.');
    render();
  }

  function release() {
    if (!clearHeld()) return;
    if (driveReady()) void send('drive',{throttle:0,steering:0},undefined,true);
    else if (authenticated) void stop();
    render();
  }

  function renew() {
    if (!held) return;
    if (!driveReady()) { release(); return; }
    const {direction} = held;
    const throttle = Math.min(.5,motion().manual_throttle_limit);
    void send('drive',{
      throttle:direction==='reverse' ? -throttle : direction==='forward' ? throttle : 0,
      steering:direction==='left' ? -1 : direction==='right' ? 1 : 0
    },undefined,false,()=>held?.direction===direction && driveReady());
  }

  function hold(button, source) {
    if (held || !driveReady() || pendingAction('inspect')) return;
    held = {button,direction:button.dataset.direction,source};
    button.classList.add('active');
    renew();
    driveTimer = setInterval(renew,renewMs);
    render();
  }

  for (const button of buttons) {
    button.addEventListener('pointerdown',event=>{
      if (event.button!==0 || button.disabled) return;
      event.preventDefault();
      button.setPointerCapture(event.pointerId);
      hold(button,event.pointerId);
    });
    for (const eventName of ['pointerup','pointercancel','lostpointercapture']) {
      button.addEventListener(eventName,event=>{ if (held?.source===event.pointerId) release(); });
    }
  }

  const keys = {arrowup:'forward',w:'forward',arrowdown:'reverse',s:'reverse',arrowleft:'left',a:'left',arrowright:'right',d:'right'};
  window.addEventListener('keydown',event=>{
    if (portState!=='open') return;
    if ((event.key===' ' || event.key==='Escape') && gateway) {
      event.preventDefault();
      if (!event.repeat) void stop('stop');
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest?.('input,select,textarea,[contenteditable],[data-trend-chart]')) return;
    const key = event.key.toLowerCase();
    const direction = Object.hasOwn(keys,key) && keys[key];
    if (direction && driveReady()) {
      event.preventDefault();
      if (!event.repeat) hold(buttons.find(button=>button.dataset.direction===direction),key);
    } else if (key==='enter' && buttons.includes(event.target) && driveReady()) {
      event.preventDefault();
      if (!event.repeat) hold(event.target,key);
    }
  });
  window.addEventListener('keyup',event=>{ if (held?.source===event.key.toLowerCase()) release(); });
  window.addEventListener('blur',()=>{ focused=false; pause(); });
  window.addEventListener('focus',()=>{ focused=true; render(); });
  document.addEventListener('visibilitychange',()=>{ if (document.hidden) pause(); else render(); });
  window.addEventListener('pagehide',pause);

  $('connect').addEventListener('click',()=>{
    if (portState==='open') void disconnect('USB gateway disconnected.',true);
    else void connect();
  });
  if (nativeSerial && serial===nativeSerial) {
    nativeSerial.addEventListener?.('disconnect',event=>{
      if (event.port===connection?.port || event.target===connection?.port) void disconnect('USB gateway unplugged.',true);
    });
  }
  $('stop').addEventListener('click',()=>void stop('stop'));
  $('disarm').addEventListener('click',()=>void stop());
  $('arm').addEventListener('click',()=>{ if (canArm()) void command('arm'); });
  $('reset').addEventListener('click',()=>{ if (canReset()) void command('reset'); });
  $('fan-on').addEventListener('click',()=>{ if (canFan()) void command('fan',{on:true}); });
  $('fan-auto').addEventListener('click',()=>{ if (canFan()) void command('fan',{on:false}); });
  $('inspect').addEventListener('click',()=>{
    const proposed = validDraft(timing());
    if (canInspect() && proposed) void command('inspect',proposed);
  });

  const armConditions = () => healthy() && !stopRequested && !pendingAction('disarm') &&
    motion().latched===false && motion().armed===false;
  const canArm = () => armConditions() && !arm;
  const canReset = () => healthy() && motion().latched===true && !pendingAction('reset');
  const canFan = () => active() && radioFresh() && state.rover.fan_installed===true &&
    (state.bench===false || (fanTest() && motion()?.latched===false));
  const canInspect = () => driveReady() && !held && motion().throttle===0 && !pendingAction('inspect');

  function timing() {
    const profile = motion()?.demo_timing;
    if (!radioFresh() || !object(profile) || Object.keys(profile).length!==4 ||
        !integer(profile.max_forward_ms,100,120000) || !integer(profile.max_dwell_ms,100,30000) ||
        !integer(profile.forward_ms,100,profile.max_forward_ms) || !integer(profile.dwell_ms,100,profile.max_dwell_ms)) return null;
    return profile;
  }

  function millis(value) {
    if (!/^\d+(?:\.\d{1,3})?$/.test(value)) return null;
    return Math.round(Number(value)*1000);
  }

  function validDraft(profile) {
    if (!draft || !profile) return null;
    const forward_ms = millis(draft.forward);
    const dwell_ms = millis(draft.dwell);
    if (!integer(forward_ms,100,profile.max_forward_ms) || !integer(dwell_ms,100,profile.max_dwell_ms) ||
        (draft.return_enabled && motion().retreat_enabled!==true)) return null;
    return {forward_ms,dwell_ms,return_enabled:draft.return_enabled};
  }

  for (const name of ['forward','dwell','return']) {
    $(name).addEventListener('input',()=>{
      if (!draft || $(name).disabled) return;
      draft.forward = $('forward').value;
      draft.dwell = $('dwell').value;
      draft.return_enabled = $('return').checked;
      const valid = validDraft(timing());
      if (valid) {
        try { localStorage.setItem(demoStorage,JSON.stringify({forward_ms:valid.forward_ms,dwell_ms:valid.dwell_ms})); }
        catch { /* Local storage is optional. */ }
      }
      render();
    });
  }

  function renderDemo() {
    const profile = timing();
    if (profile && !draft) {
      let saved;
      try { saved = JSON.parse(localStorage.getItem(demoStorage)); } catch {}
      const initial = (name,max) => integer(saved?.[name],100,max) ? saved[name] : profile[name];
      draft = {forward:String(initial('forward_ms',profile.max_forward_ms)/1000),
        dwell:String(initial('dwell_ms',profile.max_dwell_ms)/1000),return_enabled:false};
    }
    const returning = profile && motion().retreat_enabled===true;
    if (draft && profile && !returning) draft.return_enabled = false;
    const running = demoActive();
    const run = running && motion().demo_run;
    const accepted = object(run) && integer(run.forward_ms,100,120000) && integer(run.dwell_ms,100,30000) &&
      typeof run.return_enabled==='boolean';
    const value = accepted ? {forward:String(run.forward_ms/1000),dwell:String(run.dwell_ms/1000),return_enabled:run.return_enabled} : draft;
    if ($('forward').value!==(value?.forward ?? '')) $('forward').value = value?.forward ?? '';
    if ($('dwell').value!==(value?.dwell ?? '')) $('dwell').value = value?.dwell ?? '';
    $('return').checked = value?.return_enabled===true;
    if (profile) {
      $('forward').max = String(profile.max_forward_ms/1000);
      $('dwell').max = String(profile.max_dwell_ms/1000);
    }
    const locked = !profile || running || !!held || motion().throttle!==0 || pendingAction('inspect');
    $('forward').disabled = locked;
    $('dwell').disabled = locked;
    $('return').disabled = locked || !returning;
    const proposed = validDraft(profile);
    $('inspect').disabled = !canInspect() || !proposed;
    setText($('demo-limits'),profile
      ? 'Board limits '+profile.max_forward_ms/1000+' s forward · '+profile.max_dwell_ms/1000+' s sampling. '+
        (returning ? 'Keep the return path clear.' : 'Timed return is locked on the rover.')
      : 'Waiting for fresh rover timing limits.');
    if (running) {
      const remaining = integer(motion().phase_remaining_ms,0,120000)
        ? ' · '+(Math.max(0,motion().phase_remaining_ms-wirelessAge())/1000).toFixed(1)+' s left' : '';
      setText($('demo-info'),demoPhases[motion().phase]+remaining+(accepted?' · Board settings active':''));
    } else {
      setText($('demo-info'),profile && !proposed ? 'Enter times within the board limits to start.'
        : proposed ? (proposed.return_enabled ? 'The rover returns for up to the time spent driving forward.' : 'The rover finishes stopped after sampling.')
          : 'Set the times before starting an inspection.');
    }
  }

  function render() {
    const open = portState==='open';
    const local = usbFresh();
    const radio = radioFresh();
    const rover = radio ? state.rover : null;
    const linkLabel = !supported ? 'Use desktop Chrome on a secure page or open the dashboard through the localhost serial bridge.' :
      portState==='opening' ? 'Opening USB gateway…' : portState==='closing' ? 'Closing USB gateway…' :
        !open ? portMessage || 'Connect the gateway to this computer by USB.' :
          !active() ? 'USB controls paused while this tab is inactive.' :
            !authenticated ? 'Waiting for USB gateway handshake.' :
              !local ? (state ? 'USB telemetry is stale.' : 'Waiting for USB telemetry.') :
                fanTest() ? 'USB live · Fan test only' : state.bench ? 'USB live · Stationary bench' : 'USB telemetry live.';
    setText($('status'),linkLabel);
    $('status').dataset.state = local ? 'live' : open ? 'warning' : '';
    setText($('connect'),open ? 'Disconnect USB gateway' : 'Connect USB gateway');
    $('connect').disabled = !supported || portState==='opening' || portState==='closing';
    $('console').hidden = !open;
    $('stop').hidden = !open;
    $('stop').disabled = !open || !gateway;
    $('stop').toggleAttribute('data-latched',stopRequested || rover?.motion.latched===true);
    setText($('radio'),radio ? 'Live · CH '+state.channel : local ? 'Waiting for fresh rover data' : '—');
    $('radio').dataset.state = radio ? 'live' : '';
    setText($('hazard'),title(rover?.hazard));
    $('hazard').dataset.state = rover?.hazard ?? '';
    setText($('distance'),radio && rangeReady() ? rover.sensors.distance_cm.toFixed(1)+' cm' : radio ? 'Unavailable' : '—');
    setText($('motion'),rover ? rover.motion.latched ? 'Stop latched' :
      rover.motion.armed ? 'Armed · '+title(rover.motion.phase) : 'Disarmed · '+title(rover.motion.phase) : '—');
    $('motion').dataset.state = rover?.motion.latched ? 'danger' : '';
    $('arm').disabled = !canArm();
    $('disarm').disabled = !open || !authenticated;
    $('reset').disabled = !canReset();
    for (const button of buttons) button.disabled = !driveReady() || pendingAction('inspect');
    if ($('throttle-limit')) setText($('throttle-limit'),rover && number(rover.motion.manual_throttle_limit,.01,.5)
      ? Math.round(rover.motion.manual_throttle_limit*100)+'% throttle cap' : 'Waiting for rover speed limit');
    if ($('drive-reason')) setText($('drive-reason'),driveReason());
    $('fan-on').disabled = $('fan-auto').disabled = !canFan();
    setText($('fan-on'),fanTest()?'Test fan on · 5 s':'Force fan on');
    setText($('fan-auto'),fanTest()?'Fan off':'Return fan to automatic');
    setText($('fan-status'),!rover ? 'Waiting for local fan telemetry.' : fanTest() ?
      'Fan-only bench · Output '+(rover.fan?'on':'off')+'. Stops within 5 s or on link loss. Propulsion disabled.' :
      !rover.fan_installed ? 'Fan unavailable.' : typeof rover.fan!=='boolean' ? 'Fan output unavailable.' : rover.fan ? 'Fan output on.' : 'Fan output off.');
    renderDemo();
  }

  setInterval(()=>{
    if (portState!=='open') return;
    if (helloSeq!==undefined && clock()-helloAt>ackMs) helloSeq = undefined;
    for (const [seq,record] of pending) {
      if (clock()-record.at<=ackMs) continue;
      pending.delete(seq);
      report((actionLabels[record.action] || 'Fan')+' received no rover confirmation.');
    }
    checkSafety();
    render();
  },50);
  render();
})();

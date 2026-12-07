'use strict';
(() => {
  const prefix = '@HZ1 ';
  const maxLine = 2048;
  const maxQueue = 8;
  const freshMs = 500;
  const renewMs = 100;
  const ackMs = 1000;
  const wireActions = ['hello','heartbeat','arm','drive','inspect','stop','disarm','reset','fan'];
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
                if (object(item) || Array.isArray(item)) this.receive(item);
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
            const index=wireActions.indexOf(item.action);
            if(index<0)throw Error('Unknown USB action');
            const payload=item.action==='hello'?item.payload.challenge:
              item.action==='drive'?[item.payload.throttle,item.payload.steering]:
              item.action==='fan'?item.payload.on:item.payload;
            const frame = [1,seq,this.session,item.gateway,index,payload];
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
  const controlRequests = new Map();
  let controlAck;
  let arm;
  let stopRequested = false;
  let resetAccepted = false;
  let held;
  let rcSteering = 0;
  const steeringKeys = new Map();
  const pressedDirections = new Map();
  const resumedDirections = new Set();
  // Compact reason codes are defined by REASONS in firmware/shared/wireless.py.
  const temporaryStopReasons = {5:'peer timeout',6:'gateway link lost',7:'USB lease expired',11:'sensors not ready',13:'command expired'};
  let interruptedKey;
  const steeringRate = .5; // Normalized travel per second: centre to limit in2s.
  let steeringAt;
  let driveTimer;

  const report = message => setText($('result'),message);
  const active = () => focused && !document.hidden;
  const usbFresh = () => authenticated && state?.usb_connected && clock()-stateAt <= freshMs;
  const wirelessAge = () => state && Number.isSafeInteger(state.peer_age_ms) ? state.peer_age_ms + clock()-stateAt : Infinity;
  const radioFresh = () => usbFresh() && state.radio_connected && wirelessAge() <= freshMs &&
    bootId(state.rover_session) && integer(state.channel,1,11) && state.rover !== null;
  const motion = () => state?.rover?.motion;
  const manualRc = () => motion()?.motion_mode==='manual_rc';
  // The rover linkage turns opposite to the UI's left/right coordinates.
  const steeringCommand = value => manualRc() && value!==0 ? -value : value;
  const controlAckFresh = () => authenticated && controlAck &&
    controlAck.rover===state?.rover_session && controlAck.channel===state?.channel &&
    clock()-controlAck.at<=freshMs;
  const localControlUsbFresh = () => usbFresh() || (manualRc() && controlAckFresh());
  const controlRadioFresh = () => {
    if (!state || !Object.hasOwn(state,'control_peer_age_ms')) return radioFresh();
    return usbFresh() && integer(state.control_peer_age_ms,0,freshMs) &&
      state.control_peer_age_ms+clock()-stateAt<=freshMs && bootId(state.rover_session) &&
      integer(state.channel,1,11) && state.rover!==null;
  };
  const localControlRadioFresh = () => manualRc()?(controlAckFresh() || controlRadioFresh()):radioFresh();
  const steeringAxis = () => Number([...steeringKeys.values()].includes(1))-Number([...steeringKeys.values()].includes(-1));
  const steeringIntent = () => manualRc() && (rcSteering!==0 || steeringKeys.size>0);
  const steeringValue = value => Math.round(Math.max(-1,Math.min(1,value))*1000)/1000;
  const controlIntent = () => !!held || steeringIntent();
  const controlModes = ['sensor_guarded','timed_demo','hazard_range_guarded','manual_rc'];
  const fanTest = () => state?.bench===true && state.rover?.fan_installed===true &&
    typeof state.rover.fan==='boolean' && state.rover.sensor_status?.fan?.state==='commanded_only';
  const fanLabel = payload => fanTest() ? (payload.on?'Fan test on':'Fan test off') : manualRc() ? (payload.on?'Fan on':'Fan off') : (payload.on?'Force fan on':'Automatic fan mode');
  const rangeReady = () => {
    const sensor = state?.rover?.sensors;
    return sensor?.distance_valid === true && number(sensor.distance_cm,2,450) &&
      integer(sensor.distance_age_ms,0,freshMs) && sensor.distance_age_ms+clock()-stateAt <= freshMs;
  };
  const healthyLink = () => portState==='open' && active() && localControlRadioFresh() && state.bench===false && (manualRc() || rangeReady()) &&
    controlModes.includes(motion()?.motion_mode);
  const healthy = () => healthyLink() && (manualRc() || state.rover.hazard==='normal');
  const driveReady = () => healthy() && arm?.accepted && arm.observed && !stopRequested &&
    motion().armed===true && motion().latched===false && motion().phase==='manual' &&
    number(motion().manual_throttle_limit,.001,1);
  const demoPhases = {inspect:'Forward',turnaround:'Sampling',ventilate:'Ventilating',retreat:'Returning'};
  const demoActive = () => radioFresh() && motion()?.armed===true && Object.hasOwn(demoPhases,motion().phase);
  const pendingAction = action => [...pending.values()].some(record=>record.action===action);
  const waitingForArm = () => controlIntent() && !!arm && healthy() && !stopRequested && motion().latched===false &&
    (!arm.accepted || !arm.observed);

  function driveReason() {
    if (portState!=='open') return 'Connect the USB gateway to use local controls.';
    if (!active()) return 'Focus this tab to use local controls.';
    if (!authenticated) return 'Waiting for the USB gateway handshake.';
    if (!localControlUsbFresh()) return 'USB telemetry is stale. Driving is disabled.';
    if (!localControlRadioFresh()) return 'Waiting for fresh rover radio telemetry. Driving is disabled.';
    if (state.bench===true) return fanTest()
      ? 'Driving locked by rover: fan-only mode. Propulsion is disabled.'
      : 'Driving locked by rover: stationary bench mode. Propulsion is disabled.';
    if (!manualRc() && !rangeReady()) return 'Driving requires a fresh, valid distance reading.';
    if (!controlModes.includes(motion()?.motion_mode))
      return 'Driving is unavailable in the rover’s current control mode.';
    if (stopRequested || motion().latched===true) return 'Stopped. Use Resume controls when clear.';
    if (!manualRc() && state.rover.hazard!=='normal') return 'Driving blocked by hazard status: '+title(state.rover.hazard)+'.';
    if (demoActive()) return 'Inspection in progress. Manual driving is unavailable.';
    if (arm && (!arm.accepted || !arm.observed)) return 'Preparing controls…';
    if (driveReady() || canArm()) return manualRc()
      ? 'Hold A/D to adjust steering; hold W/S to drive. Release W/S to stop.'
      : 'Click a direction, or hold WASD. Release keys to stop.';
    return 'Waiting for the rover to disarm before granting new driving authority.';
  }

  function clearHeld() {
    const prior = held;
    held = null;
    if (!steeringIntent()) {
      clearInterval(driveTimer);
      driveTimer = undefined;
    }
    prior?.button.classList.remove('active');
    return prior;
  }

  function resetReady() {
    interruptedKey = undefined;
    rcSteering = 0;
    steeringKeys.clear();
    steeringAt = undefined;
    clearHeld();
    controlRequests.clear();
    controlAck = undefined;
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
    report(action==='arm' || action==='disarm' ? '' : label+' requested.');
    const guards = {arm:armConditions,reset:canReset,fan:canFan};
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
      (!Object.hasOwn(item,'control_peer_age_ms') || nullable(item.control_peer_age_ms,value=>integer(value,0,Number.MAX_SAFE_INTEGER))) &&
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
      const hadAuthority = arm || held || rcSteering!==0;
      if (hadAuthority) void stop();
      else resetReady();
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
    if (motion()?.armed===true && !arm && !pendingAction('disarm')) {
      const retry=interruptedKey;
      void stop();
      if (!motion().latched && !stopRequested) interruptedKey=retry;
    }
    if (motion()?.latched===true) interruptedKey=undefined;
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
            // Every owned DRIVE request renews the same USB lease. While the
            //100ms drive timer is active, a second heartbeat only adds load.
            if (active() && authenticated && portState==='open' &&
                !(driveTimer!==undefined && controlIntent() && driveReady())) void send('heartbeat');
          },renewMs);
        }
        report('');
      } else if (item.stage==='rejected' || !item.accepted) {
        report('USB handshake rejected.'+ackReason(item));
      }
      return;
    }
    const control = controlRequests.get(item.request_seq);
    if (control) {
      if (item.stage==='queued' && item.accepted) return;
      controlRequests.delete(item.request_seq);
      if (item.stage==='rover' && item.accepted && manualRc() && clock()-control.at<=freshMs &&
          control.rover===state?.rover_session && control.channel===state?.channel &&
          (!controlAck || control.at>controlAck.at)) controlAck=control;
      checkSafety();
      return;
    }
    const record = pending.get(item.request_seq);
    if (!record || clock()-record.at>ackMs) return;
    const {action,payload} = record;
    const label = actionLabels[action] || fanLabel(payload);
    if (item.stage==='queued' && item.accepted) {
      report(action==='arm' || action==='disarm' ? '' : label+' queued by gateway. Waiting for the rover.');
      return;
    }
    pending.delete(item.request_seq);
    if (item.stage==='rover' && item.accepted) {
      if (action==='arm' && arm===record && healthy()) {
        arm.accepted = true;
        arm.observed ||= motion().armed===true;
      }
      if (action==='reset') resetAccepted = true;
      report(action==='arm' || action==='disarm' ? '' : label+' accepted by rover.');
    } else {
      if (arm===record) arm = undefined;
      report(label+' rejected.'+ackReason(item));
    }
    checkSafety();
  }

  function expandState(item) {
    if (!Object.hasOwn(item,'rover_compact')) return item;
    const a=item.rover_compact;
    if (!Array.isArray(a) || a.length!==16 || !Array.isArray(a[11]) || a[11].length!==8 || !Array.isArray(a[12]) || ![16,17,18].includes(a[12].length)) return null;
    const m=a[12];
    const manualLimit=m.length>=17?m[16]:.2;
    if (!number(manualLimit,.01,.5)) return null;
    const bit=value=>Number.isInteger(value) && (value===0 || value===1);
    if (m.length===18 && !bit(m[17])) return null;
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
      motion:{armed:m[0]===1,latched:m[1]===1,throttle:m[2],steering:m[3],phase:phases[m[4]],
        reason:temporaryStopReasons[m[5]]??'',
        retreat_enabled:m[6]===1,phase_remaining_ms:m[7],motion_mode:m.length===18 && m[17]===1?'manual_rc':'hazard_range_guarded',manual_throttle_limit:manualLimit,
        demo_timing:{forward_ms:m[8],dwell_ms:m[9],max_forward_ms:m[10],max_dwell_ms:m[11]},
        demo_run:{forward_ms:m[12],dwell_ms:m[13],return_enabled:m[14]===1},outputs_enabled:m[15]===1}}};
  }

  function expandAck(item) {
    if (![7,8].includes(item.length) || item[0]!==1 || item[1]!=='a' ||
        !bootId(item[2]) || !bootId(item[3]) || !integer(item[4],0,2147483646) ||
        !integer(item[5],0,1) || !integer(item[6],0,2) ||
        (item.length===8 && (typeof item[7]!=='string' || item[7].length>96))) return null;
    return {v:1,type:'ack',gateway_session:item[2],session:item[3],request_seq:item[4],
      accepted:item[5]===1,stage:['queued','rover','rejected'][item[6]],...(item.length===8?{reason:item[7]}:{})};
  }

  function receive(item) {
    if (localBridge && portState==='open' && object(item) && item.v===1 &&
        item.type==='transport' && item.connected===false) {
      connection.dropQueue();
      resetHandshake();
      const messages={http_read:'Local browser connection interrupted. Reconnecting to the gateway.',
        http_write:'Local command delivery interrupted. Waiting for a fresh gateway handshake.',
        buffer_overrun:'Local telemetry fell behind. Resuming with fresh data.'};
      report(messages[item.reason] || 'Local USB control interrupted. Waiting for the gateway to reconnect.');
      render();return;
    }
    if (Array.isArray(item)) item=expandAck(item);
    if (!item) return;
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
    if (held?.until!==undefined && clock()>=held.until) { release(); return; }
    const telemetryArmed = motion()?.armed===true;
    const lostAuthority = arm && (!healthyLink() || (arm.observed && !telemetryArmed) ||
      motion()?.latched===true || (!demoActive() && !healthy()) ||
      ((!arm.accepted || !arm.observed) && arm.at!==undefined && clock()-arm.at>ackMs));
    if (lostAuthority) {
      if (controlIntent() || telemetryArmed || arm.accepted) {
        const activeKeys = [...pressedDirections.keys()].filter(key=>held?.source===key || steeringKeys.has(key));
        const temporaryStop = manualRc() && !telemetryArmed &&
          Object.values(temporaryStopReasons).includes(motion()?.reason);
        const retry = activeKeys.length && (!localControlRadioFresh() || activeKeys.every(key=>!resumedDirections.has(key))) &&
          arm.accepted && arm.observed && active() && usbFresh() && (!localControlRadioFresh() || temporaryStop) &&
          state.bench===false && motion()?.latched===false && !stopRequested;
        void stop();
        if (retry) interruptedKey={keys:activeKeys,until:clock()+1000};
      }
      else resetReady();
    }
    if (controlIntent() && !driveReady() && !waitingForArm()) {
      if (steeringIntent()) void stop();
      else release();
    }
  }

  function pause() {
    connection?.port.logInput?.('controls_paused',null);
    pressedDirections.clear();
    resumedDirections.clear();
    if (!connection || portState!=='open') return;
    if (authenticated || helloSeq!==undefined) void stop();
    resetHandshake();
    report('Controls paused when this tab lost focus.');
    render();
  }

  function release() {
    if (!clearHeld()) return;
    if (driveReady()) void send('drive',{throttle:0,steering:steeringCommand(manualRc()?rcSteering:0)},undefined,true);
    else if (authenticated && !waitingForArm()) void stop();
    render();
  }

  function renew() {
    if (!controlIntent()) return;
    if (!driveReady()) { steeringAt=clock(); if (!waitingForArm()) checkSafety(); return; }
    const now=clock();
    if (manualRc() && steeringKeys.size) {
      // A stalled tab must not catch up with a sudden large steering jump.
      const dt=steeringAt===undefined?0:Math.max(0,Math.min(renewMs,now-steeringAt));
      rcSteering=steeringValue(rcSteering+steeringAxis()*steeringRate*dt/1000);
    }
    steeringAt=now;
    if (held?.pulseMs && held.until===undefined) held.until=clock()+held.pulseMs;
    if (held?.until!==undefined && clock()>=held.until) { release(); return; }
    const direction = held?.direction;
    const throttle = Math.min(.5,motion().manual_throttle_limit);
    const steering = manualRc() ? rcSteering : direction==='left' ? -1 : direction==='right' ? 1 : 0;
    void send('drive',{
      throttle:direction==='reverse' ? -throttle : direction==='forward' ? throttle : 0,
      steering:steeringCommand(steering)
    },seq=>{
      if (!manualRc()) return;
      for (const [key,value] of controlRequests) if (clock()-value.at>freshMs) controlRequests.delete(key);
      if (controlRequests.size>=maxQueue) controlRequests.delete(controlRequests.keys().next().value);
      controlRequests.set(seq,{at:clock(),rover:state.rover_session,channel:state.channel});
    },false,()=>held?.direction===direction && (!manualRc() || rcSteering===steering) && controlIntent() && driveReady());
  }

  function startRenewing() {
    if (driveTimer===undefined) driveTimer = setInterval(renew,renewMs);
  }

  function selectSteering(value) {
    if (!manualRc()) return;
    if (!driveReady() && !canArm() && !waitingForArm()) { report(driveReason()); render(); return; }
    if (value===0) {
      rcSteering = 0;
      steeringKeys.clear();
      steeringAt=undefined;
      if (held?.direction==='forward' || held?.direction==='reverse') renew();
      else {
        clearHeld();
        held = {button:$('centre'),direction:'centre',source:'centre',pulseMs:2000};
        if (driveReady()) renew();
        else if (!arm) void command('arm');
        startRenewing();
      }
    } else {
      rcSteering = steeringValue(rcSteering+value*steeringRate*renewMs/1000);
      steeringAt=clock();
      if (held?.direction==='centre') clearHeld();
      if (driveReady()) renew();
      else if (!arm) void command('arm');
      startRenewing();
    }
    render();
  }

  function beginSteering(key,value) {
    if (!driveReady() && !canArm() && !waitingForArm()) { report(driveReason()); render(); return; }
    steeringKeys.set(key,value);
    const axis=steeringAxis();
    if (axis) selectSteering(axis);
    startRenewing();
  }

  function endSteering(key) {
    if (!steeringKeys.delete(key)) return;
    steeringAt=clock();
    if (!controlIntent()) { clearInterval(driveTimer);driveTimer=undefined; }
    else renew();
    render();
  }

  function hold(button, source, pulseMs=0) {
    if (held) {
      if ((held.source==='click' || held.source==='centre') && source!=='click') {
        held.button.classList.remove('active');
        held={button,direction:button.dataset.direction,source,pulseMs:0};
        button.classList.add('active');
        renew();
      }
      return;
    }
    if (!driveReady() && !canArm() && !waitingForArm()) { report(driveReason()); render(); return; }
    held = {button,direction:button.dataset.direction,source,pulseMs};
    button.classList.add('active');
    if (driveReady()) renew();
    else if (!arm) void command('arm');
    startRenewing();
    render();
  }

  for (const button of buttons) {
    button.addEventListener('click',event=>{
      if (event.button!==0 || button.disabled) return;
      focused=document.hasFocus();
      event.preventDefault();
      const steering=button.dataset.direction==='left' || button.dataset.direction==='right';
      if (manualRc() && steering) { selectSteering(button.dataset.direction==='left'?-1:1); return; }
      if (held) release();
      hold(button,'click',steering?2000:500);
    });
  }

  const keys = {arrowup:'forward',w:'forward',arrowdown:'reverse',s:'reverse',arrowleft:'left',a:'left',arrowright:'right',d:'right'};
  window.addEventListener('keydown',event=>{
    if (portState!=='open') return;
    if ((event.key===' ' || event.key==='Escape') && gateway) {
      event.preventDefault();
      if (!event.repeat) {
        if (event.isTrusted) connection?.port.logInput?.('key_down',event.key.toLowerCase());
        void stop('stop');
      }
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest?.('input,select,textarea,[contenteditable],[data-trend-chart]')) return;
    const key = event.key.toLowerCase();
    const direction = Object.hasOwn(keys,key) && keys[key];
    if (event.isTrusted && !event.repeat && (direction || key==='c' || key==='f')) {
      connection?.port.logInput?.('key_down',key);
    }
    if (key==='f' && canFan() && !fanTest()) {
      event.preventDefault();
      if (!event.repeat) {
        const requested=[...pending.values()].findLast(record=>record.action==='fan');
        const on=requested?.payload.on ?? state.rover.fan_override ?? state.rover.fan;
        void command('fan',{on:!on});
      }
      return;
    }
    if (direction && !event.repeat) {
      interruptedKey=undefined;
      pressedDirections.set(key,direction);
    }
    // Only a new key repeat can confirm the key is still held after radio recovery.
    // The regular arm handshake still has to complete before sending movement.
    const resume=event.isTrusted && event.repeat && interruptedKey?.keys.includes(key) &&
      clock()<interruptedKey.until && radioFresh() && canArm();
    if (resume) {
      connection?.port.logInput?.('held_retry',key);
      const activeKeys=interruptedKey.keys;
      interruptedKey=undefined;
      event.preventDefault();
      for (const activeKey of activeKeys) {
        const direction=pressedDirections.get(activeKey);
        resumedDirections.add(activeKey);
        if (manualRc() && (direction==='left' || direction==='right')) {
          beginSteering(activeKey,direction==='left'?-1:1);
        } else {
          hold(buttons.find(button=>button.dataset.direction===direction),activeKey);
        }
      }
      render();
      return;
    }
    if (manualRc() && (key==='c' || direction==='left' || direction==='right')) {
      event.preventDefault();
      if (!event.repeat) {
        if (key==='c') selectSteering(0);
        else beginSteering(key,direction==='left'?-1:1);
      }
    } else if (direction) {
      event.preventDefault();
      if (!event.repeat) hold(buttons.find(button=>button.dataset.direction===direction),key);
    } else if (key==='enter' && buttons.includes(event.target)) {
      event.preventDefault();
      if (!event.repeat) {
        const steering=event.target.dataset.direction;
        if (manualRc() && (steering==='left' || steering==='right')) selectSteering(steering==='left'?-1:1);
        else hold(event.target,key);
      }
    }
    if (direction) render();
  });
  window.addEventListener('keyup',event=>{
    const key=event.key.toLowerCase();
    if (interruptedKey) {
      interruptedKey.keys=interruptedKey.keys.filter(heldKey=>heldKey!==key);
      if (!interruptedKey.keys.length) interruptedKey=undefined;
    }
    const wasPressed=pressedDirections.delete(key);
    if (wasPressed && event.isTrusted)connection?.port.logInput?.('key_up',key);
    resumedDirections.delete(key);
    endSteering(key);
    if (held?.source===key) release();
    if (wasPressed) render();
  });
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
  $('stop').addEventListener('click',()=>{
    if (stopRequested || motion()?.latched===true) { if (canReset()) void command('reset'); }
    else void stop('stop');
  });
  $('fan-on').addEventListener('click',()=>{ if (canFan()) void command('fan',{on:true}); });
  $('fan-auto').addEventListener('click',()=>{ if (canFan()) void command('fan',{on:false}); });
  $('centre').addEventListener('click',()=>selectSteering(0));

  const armConditions = () => healthy() && !stopRequested && !pendingAction('disarm') &&
    motion().latched===false && motion().armed===false;
  const canArm = () => armConditions() && !arm;
  const canReset = () => healthy() && motion().latched===true && !pendingAction('reset');
  const canFan = () => active() && localControlRadioFresh() && state.rover.fan_installed===true &&
    (state.bench===false || (fanTest() && motion()?.latched===false));
  function render() {
    const open = portState==='open';
    const local = localControlUsbFresh();
    const radio = localControlRadioFresh();
    const rover = radio ? state.rover : null;
    const linkLabel = !supported ? 'Use desktop Chrome on a secure page or open the dashboard through the localhost serial bridge.' :
      portState==='opening' ? 'Opening USB gateway…' : portState==='closing' ? 'Closing USB gateway…' :
        !open ? portMessage || 'Connect the gateway to this computer by USB.' :
          !active() ? 'USB controls paused while this tab is inactive.' :
            !authenticated ? 'Waiting for USB gateway handshake.' :
              !local ? (state ? 'USB telemetry is stale.' : 'Waiting for USB telemetry.') :
                fanTest() ? 'USB live · Fan test only' : state.bench ? 'USB live · Stationary bench' :
                  !usbFresh() && controlAckFresh() ? 'USB control link live.' : 'USB telemetry live.';
    setText($('status'),linkLabel);
    $('status').dataset.state = local ? 'live' : open ? 'warning' : '';
    setText($('connect'),open ? 'Disconnect USB gateway' : 'Connect USB gateway');
    $('connect').disabled = !supported || portState==='opening' || portState==='closing';
    $('console').hidden = !open;
    $('stop').hidden = !open;
    const latched=stopRequested || rover?.motion.latched===true;
    $('stop').disabled = !open || !gateway || (latched && !canReset());
    $('stop').toggleAttribute('data-latched',latched);
    setText($('stop-label'),latched?'Resume controls':'Emergency stop');
    $('stop-shortcut').hidden=latched;
    // Keep the pad clickable for focus and clear lockout feedback. hold() is
    // authoritative: unavailable/stale/latched state never queues movement.
    const pressed = new Set(pressedDirections.values());
    for (const button of buttons) {
      button.disabled = !open;
      button.classList.toggle('active',button===held?.button || (manualRc() &&
        ((button.dataset.direction==='left' && rcSteering<0) || (button.dataset.direction==='right' && rcSteering>0))));
      button.classList.toggle('key-held',pressed.has(button.dataset.direction));
    }
    $('centre').hidden = !manualRc();
    $('centre').disabled = !open;
    $('key-label').hidden = manualRc();
    setText($('drive-help'),manualRc()
      ? 'Hold A/D or ←/→ to adjust steering; release to keep the angle. Click a steering arrow to nudge. C or Centre straightens. Hold W/S or ↑/↓ to drive. Steering: '+(rcSteering===0?'centre':(rcSteering<0?'left ':'right ')+Math.round(Math.abs(rcSteering)*100)+'%')+'.'
      : 'Click ↑/↓ for ½ second or ←/→ for 2 seconds. Hold keys to run; release to stop.');
    if ($('throttle-limit')) setText($('throttle-limit'),rover && number(rover.motion.manual_throttle_limit,.01,.5)
      ? Math.round(rover.motion.manual_throttle_limit*100)+'% throttle cap' : 'Waiting for rover speed limit');
    if ($('drive-reason')) {
      const pausedKey=buttons.some(button=>button.classList.contains('key-held')&&!button.classList.contains('active'));
      setText($('drive-reason'),driveReason()+(pausedKey?' · Direction key still held.':''));
    }
    $('fan-on').disabled = $('fan-auto').disabled = !canFan();
    $('fan-shortcut').hidden = !canFan() || fanTest();
    setText($('fan-on'),fanTest()?'Test fan on · 5 s':manualRc()?'Fan on':'Force fan on');
    setText($('fan-auto'),fanTest() || manualRc()?'Fan off':'Return fan to automatic');
    setText($('fan-status'),!rover ? 'Waiting for local fan telemetry.' : fanTest() ?
      'Fan-only bench · Output '+(rover.fan?'on':'off')+'. Stops within 5 s or on link loss. Propulsion disabled.' :
      !rover.fan_installed ? 'Fan unavailable.' : typeof rover.fan!=='boolean' ? 'Fan output unavailable.' : rover.fan ? 'Fan output on.' : 'Fan output off.');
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

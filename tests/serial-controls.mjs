import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const boot = '0123456789abcdef';
const roverBoot = '1123456789abcdef';
const challenge = 'abcdef0123456789';
const limit = {forward_ms:5000,dwell_ms:500,max_forward_ms:5000,max_dwell_ms:30000};
const fixture = {
  type:'state', v:1, gateway_session:boot, rover_session:roverBoot,
  usb_connected:true, radio_connected:true, peer_age_ms:10, channel:6, bench:false,
  rover:{
    hazard:'normal', fan:false, fan_installed:true, gas_raw:700, temperature_c:21,
    sensors:{distance_cm:70,distance_valid:true,distance_age_ms:20}, sensor_status:{},
    motion:{
      armed:false, latched:false, phase:'idle', throttle:0, steering:0, reason:'',
      retreat_enabled:false, motion_mode:'hazard_range_guarded', manual_throttle_limit:.2,
      demo_timing:limit, demo_run:null, phase_remaining_ms:0
    }
  }
};

async function openConsole(browser, width=1440, transport='native') {
  const page = await browser.newPage({viewport:{width,height:900}});
  const errors = [];
  const requests = [];
  page.on('pageerror',error=>errors.push(error.message));
  const started = new Date('2026-12-04T12:00:00Z');
  await page.clock.install({time:started});
  await page.clock.pauseAt(new Date(+started+100));
  await page.addInitScript(transport=>{
    const encoder = new TextEncoder();
    const decoder = new TextDecoder();
    const serial = new EventTarget();
    let source;
    let sink;
    const port = {
      async open(options) {
        serialFixture.options = options;
        this.readable = new ReadableStream({start(controller){ source=controller; }});
        this.writable = new WritableStream({
          start(controller){ sink=controller; },
          write(data){
            const line=decoder.decode(data);
            if (!line.startsWith('@HZ1 ') || !line.endsWith('\n')) throw Error('Invalid outbound framing');
            if (serialFixture.blockWrites) return new Promise(()=>{});
            let item=JSON.parse(line.slice(5));
            serialFixture.wireRequests.push(item);
            serialFixture.wireSizes.push(data.length);
            if(Array.isArray(item)) {
              if(item.length!==6)throw Error('Invalid compact USB request');
              const [v,seq,session,gateway_session,index,compact]=item;
              const action=['hello','heartbeat','arm','drive','inspect','stop','disarm','reset','fan'][index];
              const payload=action==='hello'?{challenge:compact}:action==='drive'?{throttle:compact[0],steering:compact[1]}:action==='fan'?{on:compact}:compact;
              item={v,seq,session,gateway_session,action,payload};
            }
            serialFixture.requests.push(item);
          },
        });
      },
      async close() {
        serialFixture.closes++;
        serialFixture.lockedOnClose = this.readable.locked || this.writable.locked;
      }
    };
    const choose = async name=>{
      serialFixture.choosers++;
      serialFixture.chosenBy = name;
      serialFixture.userActivated = navigator.userActivation.isActive;
      return port;
    };
    serial.requestPort = ()=>choose('native');
    Object.defineProperty(navigator,'serial',{value:transport==='bridge' ? undefined : serial});
    if (transport!=='native') window.HazmatSerialBridge = {requestPort:()=>choose('bridge')};
    window.serialFixture = {
      blockWrites:false, choosers:0, closes:0, requests:[], wireRequests:[], wireSizes:[],
      receive(text) { source.enqueue(encoder.encode(text)); },
      unplug() { serial.dispatchEvent(Object.assign(new Event('disconnect'),{port})); },
      readFailure() { source.error(new Error('read failed')); },
      writeFailure() { sink.error(new Error('write failed')); }
    };
  },transport);
  await page.route('https://fixture.test/**',async route=>{
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith('/api/')) {
      requests.push([path, route.request().method()]);
      return route.fulfill({status:502,json:{}});
    }
    const asset = path==='/'?'index.html':path.slice(1);
    const types = {'index.html':'text/html','style.css':'text/css','app.js':'application/javascript','operator.js':'application/javascript'};
    return route.fulfill({body:await readFile('dist/'+asset),contentType:types[asset]});
  });
  await page.goto('https://fixture.test/');
  await page.getByText('Cloud connection unavailable',{exact:true}).waitFor();
  return {page,errors,requests};
}

const frame = data=>'@HZ1 '+JSON.stringify(data)+'\n';
const announce = (gateway=boot,nextChallenge=challenge)=>({type:'hello',v:1,gateway_session:gateway,challenge:nextChallenge});
async function receive(page, input) {
  await page.evaluate(async text=>{
    window.serialFixture.receive(text);
    await new Promise(resolve=>queueMicrotask(resolve));
  }, typeof input==='string'?input:frame(input));
}
const frames = page=>page.evaluate(()=>window.serialFixture.requests);
async function request(page, action) {
  const last = (await frames(page)).findLast(item=>item.action===action);
  assert.ok(last,'expected a USB '+action+' command');
  return last;
}
async function ack(page,seq,stage='rover',accepted=true,gateway=boot,session) {
  const outgoing = (await frames(page)).findLast(item=>item.seq===seq&&item.gateway_session===gateway);
  assert.ok(outgoing,'expected an outbound request to acknowledge');
  return receive(page,[1,'a',gateway,session??outgoing.session,seq,accepted?1:0,
    ['queued','rover','rejected'].indexOf(stage),...(accepted?[]:['blocked by rover'])]);
}
function snapshot(change={}, roverChange={}, motionChange={}) {
  return {...fixture,...change,rover:{
    ...fixture.rover,...roverChange,motion:{...fixture.rover.motion,...motionChange}
  }};
}
const forwardButton=page=>page.getByRole('button',{name:'Drive forward',exact:true});
const armedSnapshot=(change={},rover={},motion={})=>snapshot(change,rover,{armed:true,phase:'manual',...motion});
async function handshake(page,transport='native',initial=snapshot()) {
  assert.equal(await page.evaluate(()=>window.serialFixture.choosers),0);
  await page.getByRole('button',{name:'Connect USB gateway',exact:true}).click();
  assert.deepEqual(await page.evaluate(()=>[window.serialFixture.chosenBy,window.serialFixture.userActivated]),[transport,true]);
  await receive(page,'MicroPython banner\r\n'+frame(announce()).slice(0,12));
  await receive(page,frame(announce()).slice(12));
  const hello=await request(page,'hello');
  assert.equal(await page.evaluate(()=>window.serialFixture.options.baudRate),115200);
  await page.clock.runFor(100);
  assert.equal((await frames(page)).some(item=>item.action==='heartbeat'),false,'correlated handshake required');
  await ack(page,hello.seq,'queued');await receive(page,initial);
  assert.equal(await forwardButton(page).isEnabled(),true,'arrows remain clickable for lockout feedback');
  assert.equal((await frames(page)).some(item=>['arm','drive'].includes(item.action)),false,'connecting cannot authorize motion');
}
async function arm(page,limit=.2) {
  await forwardButton(page).focus();await page.keyboard.down('w');
  const proposed=await request(page,'arm');await ack(page,proposed.seq);
  await receive(page,armedSnapshot({}, {}, {manual_throttle_limit:limit}));await page.clock.runFor(100);
  await page.keyboard.up('w');
  assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
}

async function testHeldGestureArmsOnlyAfterBothConfirmations(browser) {
  const {page,errors,requests}=await openConsole(browser,1440,'both');
  try {
    await handshake(page,'bridge');
    for(const name of ['Arm rover','Disarm','Reset stop latch','Start inspection'])
      assert.equal(await page.getByRole('button',{name,exact:true}).count(),0,'only arrow driving controls are presented');
    await page.keyboard.down('w');const proposed=await request(page,'arm');
    assert.equal((await frames(page)).some(item=>item.action==='drive'),false);
    await ack(page,proposed.seq,'queued');await receive(page,armedSnapshot());await page.clock.runFor(100);
    assert.equal((await frames(page)).some(item=>item.action==='drive'),false,'queued arm plus telemetry is insufficient');
    await ack(page,proposed.seq);await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    const offset=(await frames(page)).length;await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(offset).filter(item=>item.action==='drive').length,1);
    await page.keyboard.up('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    const sent=await frames(page);assert.ok(sent.every((item,i)=>item.seq===i+1&&item.session===sent[0].session));
    assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'));assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testReleaseDuringArmingNeverStartsLater(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    await handshake(page);await page.keyboard.down('a');const proposed=await request(page,'arm');
    await page.keyboard.up('a');assert.ok(await request(page,'disarm'));
    await ack(page,proposed.seq);await receive(page,armedSnapshot());await page.clock.runFor(100);
    assert.equal((await frames(page)).some(item=>item.action==='drive'),false,'released intent cannot survive a late arm ACK');
    await ack(page,(await request(page,'disarm')).seq);await receive(page,snapshot());
    await page.keyboard.down('d');const next=await request(page,'arm');assert.notEqual(next.seq,proposed.seq);
    await ack(page,next.seq);await receive(page,armedSnapshot());await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:1});
    await page.keyboard.up('d');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testIndependentDriveSteeringAndPointer(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    await handshake(page);await arm(page,.5);
    await receive(page,{...fixture,rover_compact:[3,21,700,null,70,20,1,1,0,0,0,[1,10,1,10,1,20,8,null],
      [1,0,0,0,1,0,0,0,8000,5000,10000,30000,8000,5000,0,1,.5],0,0,0]});
    for(const [key,payload] of [['a',{throttle:0,steering:-1}],['d',{throttle:0,steering:1}],['w',{throttle:.5,steering:0}],['s',{throttle:-.5,steering:0}]]) {
      await page.keyboard.down(key);assert.deepEqual((await request(page,'drive')).payload,payload);
      await page.keyboard.up(key);assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    }
    const left=page.getByRole('button',{name:'Steer left',exact:true});await left.click();
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-1});
    for(let n=0;n<5;n++){await page.clock.runFor(300);await receive(page,armedSnapshot({}, {}, {manual_throttle_limit:.5}));}
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-1},'steering click holds the working position for two seconds');
    await page.clock.runFor(300);await receive(page,armedSnapshot({}, {}, {manual_throttle_limit:.5}));await page.clock.runFor(300);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    assert.match(await page.locator('#usb-throttle-limit').textContent(),/50%/);
    await receive(page,armedSnapshot());await page.keyboard.down('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    await page.keyboard.up('w');assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testSingleClickArmsPulsesAndStops(browser) {
  const {page}=await openConsole(browser);
  try {
    await handshake(page);await forwardButton(page).click();const proposed=await request(page,'arm');
    assert.equal((await frames(page)).some(item=>item.action==='drive'),false);
    await ack(page,proposed.seq);await receive(page,armedSnapshot());await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0},'single click survives its mouse-up to execute the explicit bounded action');
    await page.clock.runFor(300);await receive(page,armedSnapshot());await page.clock.runFor(300);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0},'click action automatically stops after half a second');
    const before=(await frames(page)).length;await receive(page,armedSnapshot());await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(before).some(item=>item.action==='drive'),false,'a completed click never resumes');
  }finally{await page.close();}
}

async function testSafetyInputsAndLateAcknowledgments(browser) {
  const {page,errors}=await openConsole(browser,390);
  try {
    await handshake(page);
    for(const bad of [snapshot({bench:true}),snapshot({}, {hazard:'warning'}),snapshot({}, {sensors:{distance_cm:70,distance_valid:true,distance_age_ms:501}}),snapshot({peer_age_ms:501})]) {
      await receive(page,bad);assert.equal(await forwardButton(page).isEnabled(),true);
      const before=(await frames(page)).length;await forwardButton(page).click();await page.keyboard.press('w');
      assert.equal((await frames(page)).slice(before).some(item=>['arm','drive'].includes(item.action)),false);
    }
    await receive(page,snapshot());await page.keyboard.down('w');const proposed=await request(page,'arm');
    await ack(page,proposed.seq,'rover',true,boot,'f'.repeat(16));await receive(page,armedSnapshot());await page.clock.runFor(100);
    assert.equal((await frames(page)).some(item=>item.action==='drive'),false,'wrong owner ACK cannot start held movement');
    await ack(page,proposed.seq);await page.clock.runFor(100);assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    await receive(page,armedSnapshot({rover_session:'3123456789abcdef'}));assert.ok(await request(page,'disarm'));
    const from=(await frames(page)).length;await receive(page,snapshot({rover_session:'3123456789abcdef'}));await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(from).some(item=>['arm','drive'].includes(item.action)),false,'rover restart cannot resume a held key');
    await page.keyboard.up('w');assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testStopAndExplicitResume(browser) {
  const {page}=await openConsole(browser);
  try {
    await handshake(page);await arm(page);await page.keyboard.down('w');await page.keyboard.press('Space');assert.ok(await request(page,'stop'));
    await receive(page,snapshot({}, {}, {latched:true}));assert.equal(await forwardButton(page).isEnabled(),true);
    const resume=page.getByRole('button',{name:'Resume controls',exact:true});assert.equal(await resume.isEnabled(),true);
    await receive(page,snapshot({}, {hazard:'warning'}, {latched:true}));assert.equal(await resume.isDisabled(),true);
    await receive(page,snapshot({}, {}, {latched:true}));const from=(await frames(page)).length;
    await page.keyboard.press('ArrowRight');assert.equal((await frames(page)).slice(from).some(item=>item.action==='reset'),false,'direction keys never clear emergency stop');
    await resume.click();const reset=await request(page,'reset');await ack(page,reset.seq);await receive(page,snapshot());
    assert.equal(await forwardButton(page).isEnabled(),true);
    assert.equal((await frames(page)).slice(from).some(item=>['arm','drive'].includes(item.action)),false,'resume clears latch but never starts movement');
    await page.keyboard.up('w');await page.keyboard.down('s');assert.ok(await request(page,'arm'));await page.keyboard.up('s');
  }finally{await page.close();}
}

async function testFocusVisibilityAndChartSafety(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    await handshake(page);
    const chart=page.locator('[data-trend-chart] svg').first();await chart.focus();const from=(await frames(page)).length;
    await page.keyboard.press('w');await page.keyboard.press('ArrowRight');
    assert.equal((await frames(page)).slice(from).some(item=>['arm','drive'].includes(item.action)),false);
    await forwardButton(page).focus();await arm(page);await page.keyboard.down('ArrowUp');await chart.focus();await page.keyboard.up('ArrowUp');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    await forwardButton(page).focus();await page.keyboard.down('w');await page.evaluate(()=>window.dispatchEvent(new Event('blur')));
    assert.ok(await request(page,'disarm'));const offset=(await frames(page)).length;await page.clock.runFor(200);
    assert.equal((await frames(page)).length,offset,'inactive tab renews neither drive nor USB lease');
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await receive(page,announce(boot,'fedcba9876543210'));
    await ack(page,(await request(page,'hello')).seq,'queued');await receive(page,snapshot());await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(offset).some(item=>['arm','drive'].includes(item.action)),false,'returning focus does not replay intent');
    await page.keyboard.up('w');await arm(page);await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));});
    assert.ok(await request(page,'disarm'));assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testReadWriteFailuresAndLineLimits(browser) {
  for(const failure of ['unplug','readFailure','blockedWrite']) {
    const {page,errors}=await openConsole(browser);
    try {
      await handshake(page);await arm(page);
      if(failure==='blockedWrite') {await page.evaluate(()=>window.serialFixture.blockWrites=true);await page.keyboard.down('w');await page.clock.runFor(450);}
      else await page.evaluate(kind=>window.serialFixture[kind](),failure);
      await page.getByRole('button',{name:'Connect USB gateway',exact:true}).waitFor();
      assert.equal(await page.evaluate(()=>window.serialFixture.lockedOnClose),false);assert.deepEqual(errors,[]);
    }finally{await page.close();}
  }
  const {page}=await openConsole(browser);
  try {
    await handshake(page);await page.clock.runFor(600);assert.match(await page.locator('#usb-drive-reason').textContent(),/stale/i);
    await receive(page,'x'.repeat(2049)+frame(snapshot()));assert.match(await page.locator('#usb-drive-reason').textContent(),/stale/i);
    await receive(page,snapshot());assert.equal(await forwardButton(page).isEnabled(),true);
    const compact={...fixture,rover_compact:[3,21,700,null,70,20,1,1,0,0,0,[1,10,1,10,1,20,1,null],
      [0,0,0,0,0,0,0,0,8000,5000,10000,30000,8000,5000,0,0],0,0,0]};delete compact.rover;
    await receive(page,compact);assert.match(await page.locator('#usb-throttle-limit').textContent(),/20%/);
    compact.rover_compact[12].push(true);await page.clock.runFor(600);await receive(page,compact);
    assert.match(await page.locator('#usb-drive-reason').textContent(),/stale/i,'malformed compact limit cannot refresh readiness');
  }finally{await page.close();}
}

async function testFanBenchRemainsIsolated(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    const local=snapshot({bench:true},{sensor_status:{fan:{state:'commanded_only',age_ms:null}}});
    await handshake(page,'native',local);assert.match(await page.locator('#usb-drive-reason').textContent(),/fan-only/i);
    await page.getByRole('button',{name:'Test fan on · 5 s',exact:true}).click();assert.deepEqual((await request(page,'fan')).payload,{on:true});
    await page.getByRole('button',{name:'Fan off',exact:true}).click();assert.deepEqual((await request(page,'fan')).payload,{on:false});
    await page.keyboard.press('w');assert.equal((await frames(page)).some(item=>['arm','drive'].includes(item.action)),false);
    await page.clock.runFor(600);assert.equal(await page.locator('#usb-fan-on').isDisabled(),true);assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testManualRcIgnoresSensorsButRequiresLiveControl(browser) {
  const {page,errors}=await openConsole(browser);
  const rc = (armed=false,latched=false)=>snapshot({}, {
    hazard:'danger',temperature_c:null,gas_raw:null,
    sensors:{distance_cm:null,distance_valid:false,distance_age_ms:null}
  },{motion_mode:'manual_rc',manual_throttle_limit:.5,armed,latched,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'native',rc());
    const fanStart=(await frames(page)).length;
    await page.keyboard.down('f');
    const fanOn=await request(page,'fan');
    assert.deepEqual(fanOn.payload,{on:true});
    await page.keyboard.down('f');
    await page.keyboard.up('f');
    assert.equal((await frames(page)).slice(fanStart).filter(item=>item.action==='fan').length,1,'key repeat and release do not toggle the fan');
    await ack(page,fanOn.seq);
    const fanRunning=rc();Object.assign(fanRunning.rover,{fan:true,fan_override:true});
    await receive(page,fanRunning);
    await page.keyboard.press('f');
    assert.deepEqual((await request(page,'fan')).payload,{on:false});
    assert.ok(await page.evaluate(()=>serialFixture.wireRequests.every(x=>Array.isArray(x)&&x.length===6)),'native requests use the compact six-field format');
    await page.getByRole('button',{name:'Steer right',exact:true}).click();
    const proposed=await request(page,'arm');await ack(page,proposed.seq);
    await receive(page,rc(true));await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-.05});
    const compact={...fixture,rover_compact:[5,null,null,null,null,null,0,1,0,0,0,[3,null,3,null,3,null,8,null],
      [1,0,0,1,1,0,0,0,8000,5000,10000,30000,8000,5000,0,1,.5,1],0,0,0]};delete compact.rover;
    for(let i=0;i<20;i++){await receive(page,compact);await page.clock.runFor(100);}
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-.05},'RC steering selection persists after two seconds');
    await page.keyboard.down('w');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:-.05});
    await page.keyboard.up('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-.05});
    assert.ok(await page.evaluate(()=>Math.max(...serialFixture.wireSizes)<100),'heartbeat and drive requests fit within100bytes');
    await page.getByRole('button',{name:'Fan off',exact:true}).click();
    assert.deepEqual((await request(page,'fan')).payload,{on:false});
    await receive(page,rc(true,true));const offset=(await frames(page)).length;
    await page.keyboard.press('a');assert.equal((await frames(page)).slice(offset).some(x=>x.action==='arm'||x.action==='drive'),false,'estop remains latched');
    await receive(page,rc());await page.clock.runFor(600);const stale=(await frames(page)).length;
    await page.keyboard.press('w');assert.equal((await frames(page)).slice(stale).some(x=>x.action==='arm'||x.action==='drive'),false,'link loss still blocks driving');
    compact.rover_compact[12][17]=2;await receive(page,compact);
    assert.match(await page.locator('#usb-drive-reason').textContent(),/stale/i,'invalid mode flag cannot refresh authority');
    assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testHeldWAndSContinueWithoutRepeatedKeypresses(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    await handshake(page);
    await forwardButton(page).click();const proposed=await request(page,'arm');
    await page.keyboard.down('w');
    await ack(page,proposed.seq);await receive(page,armedSnapshot({}, {}, {manual_throttle_limit:.5}));
    for(const [key,throttle] of [['w',.5],['s',-.5]]) {
      if(key==='s')await page.keyboard.down(key);
      const before=(await frames(page)).filter(x=>x.action==='drive').length;
      for(let i=0;i<30;i++) {
        await receive(page,armedSnapshot({}, {}, {manual_throttle_limit:.5}));
        await page.clock.runFor(100);
        assert.deepEqual((await request(page,'drive')).payload,{throttle,steering:0},'one keydown must sustain driving past the click duration');
      }
      assert.ok((await frames(page)).filter(x=>x.action==='drive').length-before>=29);
      await page.keyboard.up(key);
      assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0},'keyup stops immediately');
    }
    assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testRcSteeringPersistsAndCombinesWithHeldDrive(browser) {
  const {page,errors}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({}, {}, {motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'native',rc());
    await page.keyboard.down('a');const proposed=await request(page,'arm');await page.keyboard.up('a');
    assert.equal((await frames(page)).some(x=>x.action==='disarm'),false,'steering selection survives key release while arming');
    await ack(page,proposed.seq);await receive(page,rc(true));await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05});
    await page.keyboard.down('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:.05},'W preserves selected steering');
    await page.keyboard.down('d');await receive(page,rc(true));await page.clock.runFor(200);assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:-.1},'D changes steering without interrupting propulsion');
    await page.keyboard.up('d');await page.keyboard.up('w');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-.1},'releasing W stops propulsion while retaining steering');
    for(let i=0;i<30;i++){await receive(page,rc(true));await page.clock.runFor(100);}
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-.1},'steering persists beyond the old two-second click timeout');
    await page.keyboard.down('s');assert.deepEqual((await request(page,'drive')).payload,{throttle:-.5,steering:-.1});
    await page.keyboard.press('c');assert.deepEqual((await request(page,'drive')).payload,{throttle:-.5,steering:0},'C centres without stopping held reverse');
    await page.keyboard.up('s');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    await page.getByRole('button',{name:'Steer left',exact:true}).click();
    await forwardButton(page).click();assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:.05},'forward button preserves selected angle');
    for(let i=0;i<6;i++){await receive(page,rc(true));await page.clock.runFor(100);}
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05});
    await page.getByRole('button',{name:'Centre steering',exact:true}).click();
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    await page.keyboard.press('d');await page.evaluate(()=>window.dispatchEvent(new Event('blur')));
    const disarm=await request(page,'disarm');await ack(page,disarm.seq);
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await receive(page,announce(boot,'fedcba9876543210'));await ack(page,(await request(page,'hello')).seq,'queued');await receive(page,rc());
    const offset=(await frames(page)).length;await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(offset).some(x=>['arm','drive'].includes(x.action)),false,'focus recovery never replays steering');
    await page.keyboard.down('w');await ack(page,(await request(page,'arm')).seq);await receive(page,rc(true));await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:0},'new drive after focus recovery starts straight');
    await page.keyboard.up('w');assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

export async function runSerialControlTests(browser) {
  await testLocalUsbRecoveryClearsHeldControlsWithoutChangingGatewayNonce(browser);
  await testManualRcSteeringDirectionIsReversedAtTheUi(browser);
  await testGradualHeldSteeringAndRetainedAngle(browser);
  await testDriveRenewalsReplaceRedundantUsbHeartbeats(browser);
  await testGatewayRecoveryRequiresFreshGesture(browser);
  await testBriefRadioRecoveryWithHeldKey(browser);
  await testManualRcRecoveryWhileRadioIsLive(browser);
  await testRcCentreActivelyRunsFromIdleAndJoinsPendingSteering(browser);
  await testRcOlderReplyCannotMoveControlFreshnessBackwards(browser);
  await testRcOnlyFreshAcceptedControlRepliesSustainAuthority(browser);
  await testRcAcceptedControlRepliesKeepSteeringThroughDelayedState(browser);
  await testRcSteeringUsesControlLinkAgeInsteadOfSensorRoundtrip(browser);
  await testRcCanCombineInputsWhileArming(browser);
  await testRcSteeringPersistsAndCombinesWithHeldDrive(browser);
  await testHeldWAndSContinueWithoutRepeatedKeypresses(browser);
  await testManualRcIgnoresSensorsButRequiresLiveControl(browser);
  await testSingleClickArmsPulsesAndStops(browser);
  await testHeldGestureArmsOnlyAfterBothConfirmations(browser);
  await testReleaseDuringArmingNeverStartsLater(browser);
  await testIndependentDriveSteeringAndPointer(browser);
  await testSafetyInputsAndLateAcknowledgments(browser);
  await testStopAndExplicitResume(browser);
  await testFocusVisibilityAndChartSafety(browser);
  await testReadWriteFailuresAndLineLimits(browser);
  await testFanBenchRemainsIsolated(browser);
}

async function testLocalUsbRecoveryClearsHeldControlsWithoutChangingGatewayNonce(browser) {
  const {page}=await openConsole(browser,1440,'bridge');
  const rc=(armed=false)=>snapshot({control_peer_age_ms:0},{},{motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'bridge',rc());await page.keyboard.press('a');
    await ack(page,(await request(page,'arm')).seq);await receive(page,rc(true));await page.clock.runFor(100);
    await page.keyboard.down('w');assert.equal((await request(page,'drive')).payload.throttle,.5);
    const from=(await frames(page)).length;
    await receive(page,{v:1,type:'transport',connected:false,reason:'http_read'});
    assert.match(await page.locator('#usb-result').innerText(),/Local browser connection interrupted/,
      'a browser HTTP failure must not be reported as a proven ESP-NOW or USB hardware failure');
    await receive(page,rc(true));await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(from).some(item=>['arm','drive'].includes(item.action)),false,
      'transport loss must revoke immediately, before old armed telemetry can renew held W');
    await receive(page,announce());await ack(page,(await request(page,'hello')).seq,'queued');
    await receive(page,rc());await page.clock.runFor(200);
    assert.equal((await frames(page)).slice(from).some(item=>['arm','drive'].includes(item.action)),false,
      'a USB interruption must clear held controls even if the radio/gateway nonce is unchanged');
    await page.keyboard.up('w');await page.keyboard.down('w');
    const renewed=await request(page,'arm');await ack(page,renewed.seq);await receive(page,rc(true));await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:0},'only a fresh gesture resumes, with old steering cleared');
    await page.keyboard.up('w');
  }finally{await page.close();}
}

async function testManualRcSteeringDirectionIsReversedAtTheUi(browser) {
  for(const [key,direction,sign] of [['a','left',1],['ArrowLeft','left',1],['d','right',-1],['ArrowRight','right',-1]]) {
    const {page}=await openConsole(browser);
    const rc=(armed=false)=>snapshot({control_peer_age_ms:0},{},{motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
    try {
      await handshake(page,'native',rc());await page.keyboard.press(key);
      await ack(page,(await request(page,'arm')).seq);await receive(page,rc(true));await page.clock.runFor(100);
      assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:sign*.05},'keyboard steering reverses only its outgoing servo command');
      assert.match(await page.locator('#usb-drive-help').innerText(),new RegExp('Steering: '+direction+' 5%'));
      await page.keyboard.press('c');assert.equal((await request(page,'drive')).payload.steering,0);
      await page.getByRole('button',{name:'Steer '+direction,exact:true}).click();
      assert.equal((await request(page,'drive')).payload.steering,sign*.05,'mouse nudges use the same reversed mapping');
      await page.keyboard.down('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:sign*.05});
      await page.keyboard.up('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:sign*.05},'drive release must retain the reversed angle');
    }finally{await page.close();}
  }
}

async function testGradualHeldSteeringAndRetainedAngle(browser) {
  const {page,errors}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({control_peer_age_ms:0},{},{motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  const tick=async(n=1)=>{for(let i=0;i<n;i++){await receive(page,rc(true));await page.clock.runFor(100);}};
  try {
    await handshake(page,'native',rc());await page.keyboard.down('d');
    await ack(page,(await request(page,'arm')).seq);await tick();
    let value=(await request(page,'drive')).payload.steering;
    assert.ok(value<0 && value>-.2,'D starts with a small adjustment, never a jump to full lock');
    for(let i=0;i<5;i++) {
      await tick();const next=(await request(page,'drive')).payload.steering;
      assert.ok(next<value && value-next<=.051,'held D advances gradually at the bounded rate');value=next;
    }
    await page.keyboard.up('d');await tick(3);
    assert.equal((await request(page,'drive')).payload.steering,value,'release holds the selected angle');
    await page.keyboard.down('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:value});
    await page.keyboard.down('a');await tick(4);
    const leftward=(await request(page,'drive')).payload;
    assert.equal(leftward.throttle,.5);assert.ok(leftward.steering>value,'A adjusts steering while W keeps driving');
    await page.keyboard.up('w');assert.equal((await request(page,'drive')).payload.throttle,0);
    await tick(35);assert.equal((await request(page,'drive')).payload.steering,1,'steering clamps at the configured left limit');
    await page.keyboard.down('d');await tick(3);
    assert.equal((await request(page,'drive')).payload.steering,1,'opposite held keys cancel rotation');
    await page.keyboard.up('a');await tick(45);
    assert.equal((await request(page,'drive')).payload.steering,-1,'D can traverse the whole range and clamps at the right limit');
    await page.keyboard.press('c');await tick(3);
    assert.equal((await request(page,'drive')).payload.steering,0,'Centre remains explicit');
    await page.keyboard.down('d');await tick();
    assert.equal((await request(page,'drive')).payload.steering,0,'Centre cancels an already held steering key until a fresh press');
    await page.keyboard.up('d');
    await page.keyboard.down('a');await tick(2);await page.evaluate(()=>window.dispatchEvent(new Event('blur')));
    assert.ok(await request(page,'disarm'),'focus loss clears held steering');
    assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testDriveRenewalsReplaceRedundantUsbHeartbeats(browser) {
  const {page}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({control_peer_age_ms:0},{},{motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'native',rc());await page.keyboard.down('w');
    const armRequest=await request(page,'arm');await ack(page,armRequest.seq);await receive(page,rc(true));
    const from=(await frames(page)).length;
    for(let n=0;n<12;n++){await receive(page,rc(true));await page.clock.runFor(100);}
    const active=(await frames(page)).slice(from);
    assert.ok(active.filter(item=>item.action==='drive').length>=12,'held movement must keep its100ms renewal');
    assert.equal(active.filter(item=>item.action==='heartbeat').length,0,
      'owned DRIVE frames already renew USB authority; duplicate heartbeats overload the gateway');
    await page.keyboard.up('w');const stopped=(await frames(page)).length;
    await receive(page,rc(true));await page.clock.runFor(200);
    assert.ok((await frames(page)).slice(stopped).some(item=>item.action==='heartbeat'),
      'idle controls must resume heartbeat renewal');
  }finally{await page.close();}
}

async function testGatewayRecoveryRequiresFreshGesture(browser) {
  const {page,errors}=await openConsole(browser);
  const next='7123456789abcdef';
  try {
    await handshake(page);await arm(page);await page.keyboard.down('w');
    assert.equal((await request(page,'drive')).payload.throttle,.2);
    const forward=page.getByRole('button',{name:'Drive forward',exact:true});
    assert.equal(await forward.evaluate(button=>button.matches('.active.key-held')),true);
    await receive(page,{v:1,type:'hello',gateway_session:next,challenge:'8123456789abcdef'});
    const hello=await request(page,'hello');await ack(page,hello.seq,'queued',true,next);
    const from=(await frames(page)).length;
    await receive(page,snapshot({gateway_session:next}));await page.clock.runFor(200);
    assert.equal((await frames(page)).slice(from).some(item=>['arm','drive'].includes(item.action)),false,
      'automatic radio recovery must not replay a held movement');
    assert.equal(await forward.evaluate(button=>button.matches('.key-held:not(.active)')),true,'a held key stays visible while drive authority is cleared');
    await page.keyboard.up('w');
    assert.equal(await forward.evaluate(button=>button.matches('.key-held')),false);
    await page.keyboard.down('w');
    const renewed=await request(page,'arm');assert.equal(renewed.gateway_session,next);
    await ack(page,renewed.seq,'rover',true,next);await receive(page,armedSnapshot({gateway_session:next}));
    await page.clock.runFor(100);assert.equal((await request(page,'drive')).payload.throttle,.2);
    await page.keyboard.up('w');assert.deepEqual(errors,[]);
  }finally{await page.close();}
}

async function testBriefRadioRecoveryWithHeldKey(browser) {
  for (const outcome of ['held','released','expired','stopped']) {
    const {page}=await openConsole(browser);
    try {
      await handshake(page);await arm(page);await page.keyboard.down('w');
      await receive(page,armedSnapshot({radio_connected:false,peer_age_ms:550}));
      const disarm=await request(page,'disarm');
      if(outcome==='released')await page.keyboard.up('w');
      if(outcome==='expired')await page.clock.runFor(1050);
      if(outcome==='stopped')await page.keyboard.press('Escape');
      await receive(page,snapshot());
      await ack(page,disarm.seq);
      const from=(await frames(page)).length;
      if(outcome==='released'){
        await page.evaluate(()=>window.dispatchEvent(new KeyboardEvent('keydown',{key:'w',repeat:true})));
      }else{
        await page.keyboard.down('w');
      }
      const recovery=(await frames(page)).slice(from);
      if(outcome!=='held'){
        assert.equal(recovery.some(item=>['arm','drive'].includes(item.action)),false,outcome);
        continue;
      }
      assert.deepEqual(recovery.filter(item=>['arm','drive'].includes(item.action)).map(item=>item.action),['arm']);
      await ack(page,recovery.find(item=>item.action==='arm').seq);
      await receive(page,armedSnapshot());await page.clock.runFor(100);
      assert.equal((await request(page,'drive')).payload.throttle,.2);
      await page.keyboard.up('w');
    }finally{await page.close();}
  }
}

async function testManualRcRecoveryWhileRadioIsLive(browser) {
  for (const releaseThrottle of [false,true]) {
    const {page}=await openConsole(browser);
    const rc=(armed=false,link={})=>snapshot({control_peer_age_ms:0,...link}, {}, {motion_mode:'manual_rc',armed,phase:armed?'manual':'idle'});
    try {
      await handshake(page,'native',rc());
      await page.keyboard.down('w');await page.keyboard.down('a');
      await ack(page,(await request(page,'arm')).seq);await receive(page,rc(true));
      for (let interruption=0;interruption<2;interruption++) {
        await receive(page,rc(true,{radio_connected:false,peer_age_ms:550,control_peer_age_ms:550}));
        await ack(page,(await request(page,'disarm')).seq);
        if (releaseThrottle && interruption===0) await page.keyboard.up('w');
        const from=(await frames(page)).length;
        await receive(page,rc());await page.keyboard.down('a');
        const requests=(await frames(page)).slice(from).filter(item=>['drive','arm'].includes(item.action));
        assert.deepEqual(requests.map(item=>item.action),['arm']);
        await ack(page,requests[0].seq);await receive(page,rc(true));await page.clock.runFor(100);
        const drive=(await request(page,'drive')).payload;
        assert.equal(drive.throttle,releaseThrottle?0:.2);
        assert.ok(drive.steering>0);
      }
    } finally {await page.close();}
  }
  const {page}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({control_peer_age_ms:0}, {}, {motion_mode:'manual_rc',armed,phase:armed?'manual':'idle'});
  // Match a real gateway frame: radio and USB stay live, but the rover loses its permit.
  const stopped={...rc(),rover_compact:[3,21,700,null,70,20,1,1,0,0,0,[1,0,6,0,1,0,8,null],
    [0,0,0,0,0,11,0,0,5000,5000,10000,10000,5000,5000,0,0,.2,1],0,0,0]};
  delete stopped.rover;
  try {
    await handshake(page,'native',rc());await page.keyboard.down('w');
    await ack(page,(await request(page,'arm')).seq);await receive(page,rc(true));await page.clock.runFor(100);
    for (const mayResume of [true,false]) {
      await receive(page,stopped);
      await ack(page,(await request(page,'disarm')).seq);
      const before=(await frames(page)).length;
      await page.keyboard.down('w');
      const retry=(await frames(page)).slice(before).find(frame=>frame.action==='arm');
      assert.equal(!!retry,mayResume,'only one retry per physical key hold');
      if (retry) {
        await ack(page,retry.seq);await receive(page,rc(true));await page.clock.runFor(100);
        assert.equal((await request(page,'drive')).payload.throttle,.2);
      }
    }
    await page.keyboard.up('w');
  } finally {await page.close();}
}

async function testRcCentreActivelyRunsFromIdleAndJoinsPendingSteering(browser) {
  for(const preparingSteer of [false,true]) {
    const {page}=await openConsole(browser);
    const rc=(armed=false)=>snapshot({control_peer_age_ms:5}, {}, {motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
    try {
      await handshake(page,'native',rc());
      if(preparingSteer)await page.keyboard.press('a');
      await page.getByRole('button',{name:'Centre steering',exact:true}).click();
      const proposed=await request(page,'arm');
      assert.equal((await frames(page)).filter(x=>x.action==='arm').length,1,'Centre uses one zero-throttle arming gesture');
      assert.equal((await frames(page)).some(x=>x.action==='disarm'),false,'Centre can replace a pending steering target');
      await ack(page,proposed.seq);await receive(page,rc(true));await page.clock.runFor(100);
      const before=(await frames(page)).filter(x=>x.action==='drive').length;
      for(let i=0;i<12;i++) {
        await receive(page,rc(true));await page.clock.runFor(100);
        assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
      }
      assert.ok((await frames(page)).filter(x=>x.action==='drive').length-before>=12,'Centre must hold a real neutral signal beyond the450ms firmware deadline');
      if(preparingSteer) {
        await page.keyboard.down('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:0},'held W can take over a centring gesture');
        await page.keyboard.up('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
      } else {
        for(let i=0;i<10;i++){await receive(page,rc(true));await page.clock.runFor(100);}
        const completed=(await frames(page)).filter(x=>x.action==='drive').length;
        await receive(page,rc(true));await page.clock.runFor(100);
        assert.equal((await frames(page)).filter(x=>x.action==='drive').length,completed,'Centre stops renewing after its two-second action');
      }
      await receive(page,rc(false));await page.clock.runFor(600);const offset=(await frames(page)).length;
      await page.getByRole('button',{name:'Centre steering',exact:true}).click();
      assert.equal((await frames(page)).slice(offset).some(x=>['arm','drive'].includes(x.action)),false,'stale Centre must not queue movement');
    }finally{await page.close();}
  }
}

async function testRcOlderReplyCannotMoveControlFreshnessBackwards(browser) {
  const {page}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({control_peer_age_ms:5}, {}, {motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'native',rc());await page.keyboard.press('a');await ack(page,(await request(page,'arm')).seq);
    await receive(page,rc(true));await page.clock.runFor(100);const older=await request(page,'drive');
    await page.clock.runFor(100);await ack(page,(await request(page,'drive')).seq);
    await page.clock.runFor(100);await ack(page,older.seq);await page.clock.runFor(350);
    assert.equal((await frames(page)).some(x=>x.action==='disarm'),false,'late older ACK cannot replace the newer control timestamp');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05});
  }finally{await page.close();}
}

async function testRcOnlyFreshAcceptedControlRepliesSustainAuthority(browser) {
  for(const kind of ['queued','rejected','wrong-owner','replay']) {
    const {page}=await openConsole(browser);
    const rc=(armed=false)=>snapshot({control_peer_age_ms:5}, {}, {motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
    try {
      await handshake(page,'native',rc());await page.keyboard.press('d');await ack(page,(await request(page,'arm')).seq);
      await receive(page,rc(true));await page.clock.runFor(100);
      const first=await request(page,'drive');
      if(kind==='replay')await ack(page,first.seq);
      for(let i=0;i<7;i++) {
        const seq=kind==='replay'?first.seq:(await request(page,'drive')).seq;
        await ack(page,seq,kind==='queued'?'queued':'rover',kind!=='rejected',boot,kind==='wrong-owner'?'f'.repeat(16):undefined);
        await page.clock.runFor(100);
      }
      assert.ok(await request(page,'disarm'),kind+' cannot renew control authority');
      assert.match(await page.locator('#usb-drive-help').innerText(),/Steering: centre/);
    }finally{await page.close();}
  }
}

async function testRcAcceptedControlRepliesKeepSteeringThroughDelayedState(browser) {
  const {page}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({control_peer_age_ms:5}, {}, {motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'native',rc());await page.keyboard.press('a');
    await ack(page,(await request(page,'arm')).seq);await receive(page,rc(true));await page.clock.runFor(100);
    for(let i=0;i<10;i++) {
      await ack(page,(await request(page,'drive')).seq);
      await page.clock.runFor(100);
      assert.equal((await frames(page)).some(x=>x.action==='disarm'),false,'confirmed control replies keep RC alive even when sensor-state delivery pauses');
      assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05});
    }
    await page.keyboard.down('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:.05});
    await page.keyboard.up('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05});
    const stale=await request(page,'drive');await page.clock.runFor(600);
    assert.ok(await request(page,'disarm'),'actual control silence still removes authority');
    const offset=(await frames(page)).length;await ack(page,stale.seq);await receive(page,rc());await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(offset).some(x=>['arm','drive'].includes(x.action)),false,'late acknowledgement cannot restore old steering or propulsion');
  }finally{await page.close();}
}

async function testRcSteeringUsesControlLinkAgeInsteadOfSensorRoundtrip(browser) {
  const {page}=await openConsole(browser);
  const rc=(armed=false,age=10)=>snapshot({peer_age_ms:165,control_peer_age_ms:age}, {}, {
    motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'
  });
  try {
    await handshake(page,'native',rc());
    await page.keyboard.press('a');await ack(page,(await request(page,'arm')).seq);
    await receive(page,rc(true));await page.clock.runFor(100);
    for(let i=0;i<3;i++) {
      await receive(page,rc(true));await page.clock.runFor(350);
      assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05},'165ms sensor roundtrip plus350ms delivery age must not cancel fresh control traffic');
      assert.equal((await frames(page)).some(x=>x.action==='disarm'),false);
    }
    await receive(page,rc(true,null));
    assert.ok(await request(page,'disarm'),'missing authenticated control receipt revokes authority');
    assert.match(await page.locator('#usb-drive-help').innerText(),/Steering: centre/);
    const offset=(await frames(page)).length;
    await receive(page,rc());await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(offset).some(x=>['arm','drive'].includes(x.action)),false,'radio recovery cannot replay the old angle');
  }finally{await page.close();}
}

async function testRcCanCombineInputsWhileArming(browser) {
  const {page}=await openConsole(browser);
  const rc=(armed=false)=>snapshot({}, {}, {motion_mode:'manual_rc',manual_throttle_limit:.5,armed,phase:armed?'manual':'idle'});
  try {
    await handshake(page,'native',rc());
    await page.keyboard.down('a');const proposed=await request(page,'arm');
    await page.keyboard.down('w');await page.keyboard.up('a');
    assert.equal((await frames(page)).filter(x=>x.action==='arm').length,1,'combined input shares one arm request');
    await ack(page,proposed.seq);await receive(page,rc(true));await page.clock.runFor(100);
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.5,steering:.05},'W joins selected steering during arming');
    await page.keyboard.up('w');assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:.05});
  }finally{await page.close();}
}

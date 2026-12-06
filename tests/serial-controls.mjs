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
            serialFixture.requests.push(JSON.parse(line.slice(5)));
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
      blockWrites:false, choosers:0, closes:0, requests:[],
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
  return receive(page,{
    type:'ack',v:1,gateway_session:gateway,session:session??outgoing.session,request_seq:seq,accepted,stage,
    ...(accepted?{}:{reason:'blocked by rover'})
  });
}
function snapshot(change={}, roverChange={}, motionChange={}) {
  return {...fixture,...change,rover:{
    ...fixture.rover,...roverChange,motion:{...fixture.rover.motion,...motionChange}
  }};
}
async function handshake(page,transport='native',initial=snapshot()) {
  assert.equal(await page.evaluate(()=>window.serialFixture.choosers),0,'only a user action opens the port chooser');
  await page.getByRole('button',{name:'Connect USB gateway',exact:true}).click({timeout:3000});
  assert.deepEqual(await page.evaluate(()=>[window.serialFixture.chosenBy,window.serialFixture.userActivated]),[transport,true]);
  await receive(page, 'MicroPython banner\r\n' + frame(announce()).slice(0,12));
  await receive(page, frame(announce()).slice(12));
  const hello = await request(page,'hello');
  assert.match(hello.session,/^[a-f\d]{16}$/);
  assert.equal(hello.gateway_session,boot);
  assert.deepEqual(hello.payload,{challenge});
  assert.equal(await page.evaluate(()=>window.serialFixture.options.baudRate),115200);
  await page.clock.runFor(100);
  assert.equal((await frames(page)).filter(item=>item.action==='heartbeat').length,0,'heartbeat needs correlated handshake');
  await ack(page,hello.seq,'queued');
  await page.clock.runFor(100);
  assert.equal((await frames(page)).filter(item=>item.action==='heartbeat').length,1);
  await receive(page,initial);
  await page.getByRole('button',{name:'Arm rover',exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Arm rover',exact:true}).isEnabled(),initial.bench!==true);
}
const armButton = page=>page.getByRole('button',{name:'Arm rover',exact:true});
const forwardButton = page=>page.getByRole('button',{name:'Drive forward',exact:true});
const armedSnapshot = (change={},rover={},motion={})=>snapshot(change,rover,{armed:true,phase:'manual',...motion});

async function arm(page) {
  await armButton(page).click();
  const arm = await request(page,'arm');
  await ack(page,arm.seq);
  assert.equal(await forwardButton(page).isDisabled(),true,'accepted arm requires live armed telemetry');
  await receive(page,armedSnapshot());
  assert.equal(await forwardButton(page).isEnabled(),true);
}

async function testDriveLockReasons(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    await handshake(page,'native',snapshot({bench:true},{sensor_status:{fan:{state:'commanded_only',age_ms:null}}}));
    const reason=page.locator('#usb-drive-reason');
    assert.equal(await reason.count(),1,'disabled driving has an inline explanation');
    assert.match(await reason.textContent(),/fan-only.*propulsion.*disabled/i);
    await page.keyboard.press('w');
    assert.equal((await frames(page)).some(item=>['arm','drive'].includes(item.action)),false,'fan-only mode never sends movement');
    await receive(page,snapshot());
    assert.match(await reason.textContent(),/arm.*hold/i);
    await arm(page);
    assert.match(await reason.textContent(),/ready.*20%/i);
    const chart=page.locator('[data-trend-chart]').first();
    await forwardButton(page).focus();
    await page.keyboard.down('ArrowUp');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    await chart.locator('svg').focus();
    await page.keyboard.up('ArrowUp');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0},'release still stops after focus enters a chart');
    await chart.locator('svg').focus();
    const before=(await frames(page)).length;
    await page.keyboard.press('w');
    await page.keyboard.press('ArrowRight');
    assert.equal((await frames(page)).slice(before).some(item=>item.action==='drive'),false,'chart keyboard navigation cannot drive');
    await page.keyboard.press(' ');
    assert.ok(await request(page,'stop'),'emergency stop remains available from a focused chart');
    await receive(page,snapshot({}, {}, {latched:true}));
    assert.match(await reason.textContent(),/stop.*latched/i);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
  const other=await openConsole(browser);
  try {
    await handshake(other.page);
    await receive(other.page,snapshot({}, {hazard:'warning'}));
    assert.match(await other.page.locator('#usb-drive-reason').textContent(),/hazard.*warning/i);
    await receive(other.page,snapshot({}, {sensors:{distance_cm:null,distance_valid:false,distance_age_ms:0}}));
    assert.match(await other.page.locator('#usb-drive-reason').textContent(),/fresh.*distance/i);
    await receive(other.page,snapshot());
    await other.page.clock.runFor(600);
    assert.match(await other.page.locator('#usb-drive-reason').textContent(),/telemetry.*stale/i);
  } finally { await other.page.close(); }
}

async function testDriveAndFocus(browser) {
  const {page,requests,errors} = await openConsole(browser,1440,'both');
  try {
    await handshake(page,'bridge');
    await armButton(page).click();
    const arm = await request(page,'arm');
    await ack(page,arm.seq,'queued');
    await receive(page,armedSnapshot());
    assert.equal(await forwardButton(page).isDisabled(),true,'queued acknowledgement grants no arm authority');
    await page.keyboard.press('ArrowUp');
    assert.equal((await frames(page)).some(item=>item.action==='drive'),false);
    await ack(page,arm.seq);
    assert.equal(await forwardButton(page).isEnabled(),true);
    await receive(page,announce());
    assert.equal(await forwardButton(page).isEnabled(),true,'unchanged gateway announces preserve current arm authority');
    await page.keyboard.down('w');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    const from = (await frames(page)).length;
    await page.clock.runFor(205);
    const renewed = (await frames(page)).slice(from);
    assert.equal(renewed.filter(item=>item.action==='drive').length,2);
    assert.equal(renewed.filter(item=>item.action==='heartbeat').length,2);
    await page.keyboard.up('w');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    await page.keyboard.down('ArrowUp');
    await page.evaluate(()=>window.dispatchEvent(new Event('blur')));
    assert.ok(await request(page,'disarm'));
    const afterBlur = (await frames(page)).length;
    await page.clock.runFor(200);
    assert.equal((await frames(page)).length,afterBlur,'blur suspends the lease and cancels renewal');
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await receive(page,armedSnapshot());
    assert.equal(await forwardButton(page).isDisabled(),true);
    const nextChallenge = 'fedcba9876543210';
    await receive(page,announce(boot,nextChallenge));
    const resumedHello = await request(page,'hello');
    assert.deepEqual(resumedHello.payload,{challenge:nextChallenge});
    await ack(page,resumedHello.seq,'queued');
    await receive(page,armedSnapshot());
    await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(afterBlur).filter(item=>item.action==='heartbeat').length,1);
    await page.keyboard.up('ArrowUp');
    assert.equal((await frames(page)).slice(afterBlur).some(item=>item.action==='drive'),false);
    assert.equal(await forwardButton(page).isDisabled(),true);
    const sent = await frames(page);
    assert.ok(sent.every((item,index)=>item.v===1&&item.gateway_session===boot&&item.session===sent[0].session&&item.seq===index+1));
    assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'));
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}

async function testIndependentDriveAndSteering(browser) {
  const {page,errors}=await openConsole(browser);
  try {
    await handshake(page);
    await armButton(page).click();await ack(page,(await request(page,'arm')).seq);
    await receive(page,{...fixture,rover_compact:[3,21,700,null,70,20,1,1,0,0,0,[1,10,1,10,1,20,8,null],
      [1,0,0,0,1,0,0,0,8000,5000,10000,30000,8000,5000,0,1,.5],0,0,0]});
    for(const [key,payload] of [['a',{throttle:0,steering:-1}],['d',{throttle:0,steering:1}],['w',{throttle:.5,steering:0}],['s',{throttle:-.5,steering:0}]]) {
      await page.keyboard.down(key);
      assert.deepEqual((await request(page,'drive')).payload,payload,'each key controls only its requested actuator');
      await page.keyboard.up(key);
      assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0},'release stops and centres');
    }
    const left=page.locator('[data-direction="left"]');
    await left.hover();await page.mouse.down();
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:-1},'pointer steering does not propel');
    await page.mouse.up();
    assert.deepEqual((await request(page,'drive')).payload,{throttle:0,steering:0});
    assert.match(await page.locator('#usb-throttle-limit').textContent(),/50%/);
    await receive(page,armedSnapshot());
    await page.keyboard.down('w');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0},'default profile remains at20%');
    await page.keyboard.up('w');assert.deepEqual(errors,[]);
  } finally {await page.close();}
}

async function testSafetyAndFrames(browser) {
  const {page,errors} = await openConsole(browser,390);
  try {
    await handshake(page);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await receive(page,snapshot({bench:true}));
    assert.equal(await armButton(page).isDisabled(),true);
    await receive(page,snapshot({}, {hazard:'warning'}));
    assert.equal(await armButton(page).isDisabled(),true);
    await receive(page,snapshot({}, {sensors:{distance_cm:50,distance_valid:true,distance_age_ms:501}}));
    assert.equal(await armButton(page).isDisabled(),true);
    await receive(page,snapshot({peer_age_ms:501}));
    assert.equal(await armButton(page).isDisabled(),true);
    await receive(page,'prefix @HZ1 '+JSON.stringify(snapshot())+'\n@HZ1 {\n');
    await receive(page,'@HZ1 '+'0'.repeat(2096)+frame(snapshot()));
    assert.equal(await armButton(page).isDisabled(),true,'oversized and embedded frames cannot refresh readiness');
    await receive(page,snapshot());
    await arm(page);
    await page.keyboard.down('ArrowUp');
    const gateway2 = '2123456789abcdef';
    const oldHello = await request(page,'hello');
    await receive(page,snapshot({gateway_session:gateway2}));
    assert.equal(await forwardButton(page).isDisabled(),true);
    await receive(page,announce());
    assert.equal((await request(page,'hello')).seq,oldHello.seq,'old boot hello is ignored after a new boot publishes state');
    await receive(page,announce(gateway2));
    const hello = await request(page,'hello');
    assert.equal(hello.gateway_session,gateway2);
    await ack(page,hello.seq,'queued',true,gateway2);
    await receive(page,armedSnapshot({gateway_session:gateway2}));
    await page.clock.runFor(100);
    await page.keyboard.up('ArrowUp');
    const afterBoot = (await frames(page)).filter(item=>item.gateway_session===gateway2);
    assert.equal(afterBoot.some(item=>item.action==='drive'||item.action==='arm'),false);
    assert.equal(await forwardButton(page).isDisabled(),true);
    await receive(page,snapshot({gateway_session:gateway2}));
    await armButton(page).click();
    const rearm = await request(page,'arm');
    await ack(page,rearm.seq,'rover',true,gateway2);
    await receive(page,armedSnapshot({gateway_session:gateway2}));
    assert.equal(await forwardButton(page).isEnabled(),true);
    await receive(page,armedSnapshot({gateway_session:gateway2,rover_session:'3123456789abcdef'}));
    assert.equal(await forwardButton(page).isDisabled(),true,'rover restart invalidates the accepted arm');
    await receive(page,snapshot({gateway_session:gateway2,rover_session:'3123456789abcdef'}));
    await page.clock.runFor(600);
    assert.equal(await armButton(page).isDisabled(),true,'stale USB state cannot authorize arm');
    await page.evaluate(()=>window.serialFixture.unplug());
    await page.getByRole('button',{name:'Connect USB gateway',exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>window.serialFixture.lockedOnClose),false);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}

async function testInspectionAndStop(browser) {
  const {page} = await openConsole(browser);
  try {
    await handshake(page);
    assert.equal(await page.getByRole('checkbox',{name:'Enable timed return',exact:true}).isDisabled(),true);
    await armButton(page).click();
    const rejected = await request(page,'arm');
    await ack(page,rejected.seq,'rejected',false);
    assert.equal(await armButton(page).isEnabled(),true);
    assert.equal(await forwardButton(page).isDisabled(),true);
    await arm(page);
    const forward = page.getByRole('spinbutton',{name:'Forward (s)',exact:true});
    const sampling = page.getByRole('spinbutton',{name:'Sampling (s)',exact:true});
    const inspect = page.getByRole('button',{name:'Start inspection',exact:true});
    await forward.fill('5.001');
    assert.equal(await inspect.isDisabled(),true);
    await forward.fill('1.125');
    await sampling.fill('0.333');
    await inspect.click();
    const start = await request(page,'inspect');
    assert.deepEqual(start.payload,{forward_ms:1125,dwell_ms:333,return_enabled:false});
    await ack(page,start.seq,'queued');
    assert.equal(await forward.inputValue(),'1.125');
    await ack(page,start.seq);
    await receive(page,armedSnapshot({},{},{
      phase:'inspect',throttle:.2,phase_remaining_ms:700,
      demo_run:{forward_ms:1200,dwell_ms:400,return_enabled:false}
    }));
    assert.equal(await forward.inputValue(),'1.2');
    assert.equal(await sampling.inputValue(),'0.4');
    assert.equal(await inspect.isDisabled(),true);
    await page.screenshot({path:'output/playwright/cloud-usb-inspection.png',fullPage:true});
    await page.keyboard.press('Space');
    assert.ok(await request(page,'stop'));
    await receive(page,snapshot({},{},{latched:true,phase:'stopped'}));
    assert.equal(await forward.inputValue(),'1.125');
    assert.equal(await sampling.inputValue(),'0.333');
    assert.equal(await armButton(page).isDisabled(),true);
    await page.getByRole('button',{name:'Reset stop latch',exact:true}).click();
    assert.ok(await request(page,'reset'));
    await page.getByRole('button',{name:'Force fan on',exact:true}).click();
    assert.deepEqual((await request(page,'fan')).payload,{on:true});
    await page.getByRole('button',{name:'Return fan to automatic',exact:true}).click();
    assert.deepEqual((await request(page,'fan')).payload,{on:false});
  } finally { await page.close(); }
}

async function testBlockedWrite(browser) {
  const {page,errors} = await openConsole(browser);
  try {
    await handshake(page);
    await arm(page);
    await page.evaluate(()=>{ window.serialFixture.blockWrites=true; });
    await page.keyboard.down('ArrowUp');
    await page.clock.runFor(450);
    await page.getByRole('button',{name:'Connect USB gateway',exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>window.serialFixture.closes),1);
    assert.equal(await page.evaluate(()=>window.serialFixture.lockedOnClose),false);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}

async function testVisibilityAndReadFailure(browser) {
  const {page,errors} = await openConsole(browser,390);
  try {
    await handshake(page);
    await arm(page);
    await page.screenshot({path:'output/playwright/cloud-usb-mobile.png',fullPage:true});
    const forward = forwardButton(page);
    await forward.scrollIntoViewIfNeeded();
    const rect = await forward.boundingBox();
    await page.mouse.move(rect.x+rect.width/2,rect.y+rect.height/2);
    await page.mouse.down();
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    await page.evaluate(()=>{
      Object.defineProperty(document,'hidden',{configurable:true,value:true});
      document.dispatchEvent(new Event('visibilitychange'));
    });
    assert.ok(await request(page,'disarm'));
    const commands = (await frames(page)).length;
    await page.clock.runFor(250);
    assert.equal((await frames(page)).length,commands);
    await page.evaluate(()=>window.serialFixture.readFailure());
    await page.getByRole('button',{name:'Connect USB gateway',exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>window.serialFixture.lockedOnClose),false);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}

async function testLocalBridgeFallback(browser) {
  const {page,errors} = await openConsole(browser,1440,'bridge');
  try {
    await handshake(page,'bridge');
    await armButton(page).click();
    const requestedArm = await request(page,'arm');
    await ack(page,requestedArm.seq,'queued');
    await receive(page,armedSnapshot());
    assert.equal(await forwardButton(page).isDisabled(),true);
    await ack(page,requestedArm.seq);
    await page.keyboard.down('ArrowUp');
    assert.deepEqual((await request(page,'drive')).payload,{throttle:.2,steering:0});
    await page.keyboard.press('Escape');
    assert.ok(await request(page,'stop'));
    assert.equal(await forwardButton(page).isDisabled(),true);
    await page.getByRole('button',{name:'Disconnect USB gateway',exact:true}).click();
    await page.getByRole('button',{name:'Connect USB gateway',exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>window.serialFixture.lockedOnClose),false);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}

async function testFrameLineLimit(browser) {
  const {page} = await openConsole(browser);
  try {
    await handshake(page);
    await receive(page,snapshot({bench:true}));
    const atSize = size=>{
      const state = {...snapshot(),padding:''};
      state.padding = '0'.repeat(size-frame(state).length);
      return frame(state);
    };
    await receive(page,atSize(2049));
    assert.equal(await armButton(page).isDisabled(),true,'2048-byte line limit includes the newline');
    await receive(page,atSize(2048));
    assert.equal(await armButton(page).isEnabled(),true,'an exact-limit frame is accepted');
  } finally { await page.close(); }
}

async function testRejectedHello(browser) {
  const {page} = await openConsole(browser);
  try {
    await page.getByRole('button',{name:'Connect USB gateway',exact:true}).click();
    await receive(page,announce());
    const hello = await request(page,'hello');
    const reason = 'USB session limit; restart gateway disarmed';
    await receive(page,{type:'ack',v:1,gateway_session:boot,session:hello.session,request_seq:hello.seq,stage:'rejected',accepted:false,reason});
    assert.match(await page.locator('#usb-result').innerText(),/USB session limit/);
    await receive(page,snapshot());
    await page.clock.runFor(150);
    assert.equal((await frames(page)).some(item=>item.action==='heartbeat'),false);
    assert.equal(await armButton(page).isDisabled(),true);
  } finally { await page.close(); }
}

async function reconnect(page) {
  await page.getByRole('button',{name:'Disconnect USB gateway',exact:true}).click();
  await page.getByRole('button',{name:'Connect USB gateway',exact:true}).click();
  await receive(page,announce());
  return request(page,'hello');
}

async function testHelloAckSession(browser) {
  const {page} = await openConsole(browser);
  try {
    await handshake(page);
    const retired = await request(page,'hello');
    const current = await reconnect(page);
    assert.notEqual(current.session,retired.session);
    assert.equal(current.seq,retired.seq);
    const before = (await frames(page)).length;
    await ack(page,current.seq,'queued',true,boot,retired.session);
    await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(before).some(item=>item.action==='heartbeat'),false,
      'an old session ACK cannot establish the new USB lease');
    await ack(page,current.seq,'queued');
    await page.clock.runFor(100);
    assert.equal((await frames(page)).slice(before).some(item=>item.action==='heartbeat'),true);
  } finally { await page.close(); }
}

async function testArmAckSession(browser) {
  const {page} = await openConsole(browser);
  try {
    await handshake(page);
    await arm(page);
    const retired = await request(page,'arm');
    const hello = await reconnect(page);
    await ack(page,hello.seq,'queued');
    await page.clock.runFor(100);
    await receive(page,snapshot());
    await armButton(page).click();
    const current = await request(page,'arm');
    assert.notEqual(current.session,retired.session);
    assert.equal(current.seq,retired.seq);
    await ack(page,current.seq,'queued');
    await receive(page,armedSnapshot());
    await ack(page,current.seq,'rover',true,boot,retired.session);
    assert.equal(await forwardButton(page).isDisabled(),true,'an old session ACK cannot authorize current driving');
    await ack(page,current.seq);
    assert.equal(await forwardButton(page).isEnabled(),true);
  } finally { await page.close(); }
}

async function testBenchTimingDraft(browser) {
  const {page} = await openConsole(browser);
  try {
    await handshake(page,'native',snapshot({bench:true}));
    assert.equal(await page.locator('#usb-forward').inputValue(),'5');
    assert.equal(await page.locator('#usb-dwell').inputValue(),'0.5');
    await page.locator('#usb-forward').fill('4');
    assert.equal(await page.locator('#usb-inspect').isDisabled(),true);
    assert.equal(await armButton(page).isDisabled(),true);
  } finally { await page.close(); }
}

async function testCompactDeviceState(browser) {
  const {page,errors} = await openConsole(browser);
  try {
    await handshake(page);
    const compact={...fixture,rover_compact:[3,21,700,null,70,20,1,1,0,0,0,[1,10,1,10,1,20,1,null],
      [0,0,0,0,0,0,0,0,5000,500,5000,30000,5000,500,0,1],1,1,0]};
    delete compact.rover;
    await receive(page,compact);
    assert.equal(await armButton(page).isEnabled(),true);
    await receive(page,{...compact,rover_compact:[]});
    assert.deepEqual(errors,[]);
    const bench=structuredClone(compact);bench.bench=true;bench.rover_compact[15]=1;
    await receive(page,bench);
    assert.equal(await armButton(page).isDisabled(),true);
    const badLatch=structuredClone(compact);badLatch.rover_compact[12][1]=null;
    await receive(page,badLatch);
    assert.equal(await armButton(page).isDisabled(),true,'invalid latch must not normalize to safe');
    const badBench=structuredClone(compact);badBench.rover_compact[15]=1;
    await receive(page,badBench);
    assert.equal(await armButton(page).isDisabled(),true,'conflicting inner bench must not grant permission');
  } finally { await page.close(); }
}

async function testIsolatedFanBench(browser) {
  const {page,errors}=await openConsole(browser);
  try{
    await handshake(page,'native',snapshot({bench:true}));
    const local=snapshot({bench:true},{hazard:'unavailable',fan_installed:true,fan:false,
      sensor_status:{fan:{state:'commanded_only',age_ms:null}}});
    await receive(page,local);
    const on=page.getByRole('button',{name:'Test fan on · 5 s',exact:true});
    assert.equal(await on.isEnabled(),true);
    assert.equal(await armButton(page).isDisabled(),true);
    assert.equal(await page.locator('#usb-inspect').isDisabled(),true);
    await on.click();assert.deepEqual((await request(page,'fan')).payload,{on:true});
    await ack(page,(await request(page,'fan')).seq);
    await page.getByRole('button',{name:'Fan off',exact:true}).click();
    assert.deepEqual((await request(page,'fan')).payload,{on:false});
    await receive(page,snapshot({bench:true},{sensor_status:{fan:{state:'output_disabled',age_ms:null}}}));
    assert.equal(await page.locator('#usb-fan-on').isDisabled(),true,'ordinary sensor bench cannot run fan');
    await receive(page,local);await page.clock.runFor(600);
    assert.equal(await page.locator('#usb-fan-on').isDisabled(),true,'stale fan capability cannot energize fan');
    assert.deepEqual(errors,[]);
  }finally{await page.close()}
}

export async function runSerialControlTests(browser) {
  await testIndependentDriveAndSteering(browser);
  await testDriveLockReasons(browser);
  await testIsolatedFanBench(browser);
  await testBenchTimingDraft(browser);
  await testCompactDeviceState(browser);
  await testDriveAndFocus(browser);
  await testSafetyAndFrames(browser);
  await testInspectionAndStop(browser);
  await testBlockedWrite(browser);
  await testVisibilityAndReadFailure(browser);
  await testLocalBridgeFallback(browser);
  await testFrameLineLimit(browser);
  await testRejectedHello(browser);
  await testHelloAckSession(browser);
  await testArmAckSession(browser);
}

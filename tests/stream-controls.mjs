import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {chromium} from 'playwright';
const root=new URL('../',import.meta.url);
const browser=await chromium.launch({headless:true});
try {
 const page=await browser.newPage();
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('http://stream.test/**',async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/'){
   const html=(await readFile(new URL('cloud/index.html',root),'utf8')).replace('data-mode="cloud"','data-mode="local"').replace('/operator.js','/stream-controls.js').replace('<script src="/app.js" defer></script>','');
   return route.fulfill({contentType:'text/html',body:html});
  }
  if(path==='/stream-controls.js')return route.fulfill({contentType:'text/javascript',body:await readFile(new URL('cloud/stream-controls.js',root),'utf8')});
  return route.fulfill({body:''});
 });
 await page.addInitScript(()=>{
  window.sent=[];let reader;
  const state={v:1,type:'state',protocol:'control_stream_v1',gateway_session:'b'.repeat(16),rover_session:'c'.repeat(16),manual_throttle_limit:.5,latched:false,last_control_seq:null,control_session:null,fan:false,radio_connected:true};
  window.emit=patch=>{Object.assign(state,patch);reader.enqueue(new TextEncoder().encode('@HZ1 '+JSON.stringify(state)+'\n'));};
  window.transportLost=()=>reader.enqueue(new TextEncoder().encode('@HZ1 '+JSON.stringify({type:'transport',connected:false})+'\n'));
  window.emitCompact=()=>{
   const remote=[3,22,3000,10000,40,0,1,1,0,0,0,[1,0,1,0,1,0,8,null],[0,0,0,0,0,14,0,0,8000,5000,10000,30000,8000,5000,0,0,.5,1],0,0,0];
   reader.enqueue(new TextEncoder().encode('@HZ1 '+JSON.stringify([1,'s',state.gateway_session,state.rover_session,6,10,remote,null,null,null])+'\n'));
  };
  window.HazmatSerialBridge={async requestPort(){return {
   async open(){},async close(){},
   readable:new ReadableStream({start(c){reader=c;},cancel(){}}),
   writable:new WritableStream({async write(bytes){const p=JSON.parse(new TextDecoder().decode(bytes).slice(5));const c=Array.isArray(p)?{v:p[0],session:p[1],seq:p[2],throttle:p[3],steering:p[4],enabled:Boolean(p[5]&1),fan:Boolean(p[5]&2),stop:Boolean(p[5]&4),reset:Boolean(p[5]&8)}:p;if(window.blockWrites)await new Promise(resolve=>window.releaseWrite=resolve);window.sent.push(c);}})
  };}};
 });
 await page.goto('http://stream.test/');
 await page.locator('#usb-connect').click();
 await page.evaluate(()=>window.emit({}));
 await page.waitForFunction(()=>window.sent.length>0);
 const session=await page.evaluate(()=>window.sent.at(-1).session);
 await page.evaluate(()=>window.emitCompact());
 // No correlated control ACK is emitted before driving; return telemetry is
 // informational once the gateway's protocol has been identified.
 await page.keyboard.down('a');await page.waitForTimeout(260);await page.keyboard.up('a');
 const angle=await page.evaluate(()=>window.sent.at(-1).steering);
 assert(angle>0 && angle<.3,'A gradually changes the inverted hardware coordinate');
 await page.keyboard.down('w');await page.waitForTimeout(1300);
 let commands=await page.evaluate(()=>window.sent.slice(-15));
 assert(commands.every(c=>c.throttle===.5 && Math.abs(c.steering-angle)<.001),'held W continues across absent telemetry with retained steering');
 await page.keyboard.up('w');await page.waitForTimeout(80);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).throttle),0);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).steering),angle);
 await page.keyboard.press('c');await page.waitForTimeout(80);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).steering),0);
 await page.keyboard.down('d');await page.waitForTimeout(160);await page.keyboard.up('d');
 assert((await page.evaluate(()=>window.sent.at(-1).steering))<0);
 await page.locator('#usb-fan-on').click();await page.waitForTimeout(70);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).fan),true);
 await page.keyboard.down('w');await page.waitForTimeout(100);
 await page.evaluate(()=>window.dispatchEvent(new Event('blur')));await page.waitForTimeout(100);
 let last=await page.evaluate(()=>window.sent.at(-1));assert.equal(last.throttle,0);assert.equal(last.enabled,false);
 await page.keyboard.up('w');await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
 await page.locator('#usb-stop').click();await page.waitForTimeout(80);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).stop),true);
 await page.evaluate(()=>window.emit({latched:true}));
 await page.locator('#usb-stop').click();await page.waitForTimeout(80);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).reset),true);
 const resetSeq=await page.evaluate(()=>window.sent.at(-1).seq);
 await page.evaluate(({seq,session})=>window.emit({latched:false,last_control_seq:seq,control_session:session}),{seq:resetSeq,session});
 await page.waitForTimeout(80);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).reset),false);
 await page.keyboard.down('w');await page.waitForTimeout(80);
 await page.evaluate(()=>window.blockWrites=true);await page.waitForTimeout(110);
 await page.evaluate(()=>window.transportLost());
 await page.evaluate(()=>{window.blockWrites=false;window.releaseWrite?.();});await page.waitForTimeout(100);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).throttle),0,'transport loss must replace a queued movement with neutral');
 await page.evaluate(()=>window.emit({gateway_session:'d'.repeat(16)}));
 await page.keyboard.down('w');await page.waitForTimeout(100);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).throttle),0,'autorepeat after revocation is not a fresh press');
 await page.keyboard.up('w');await page.keyboard.down('w');await page.waitForTimeout(100);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).throttle),.5);
 await page.evaluate(()=>window.blockWrites=true);await page.waitForTimeout(110);
 await page.evaluate(()=>setTimeout(()=>{window.blockWrites=false;window.releaseWrite?.();},60));
 await page.locator('#usb-connect').click();await page.waitForTimeout(240);
 assert.equal(await page.evaluate(()=>window.sent.at(-1).throttle),0,'disconnect flushes neutral behind an in-flight write');
 await page.keyboard.up('w');
 assert.deepEqual(errors,[]);
 console.log('Continuous controls: held W, telemetry gaps, gradual/retained steering, centre, fan, blur and stop/reset PASS');
} finally {await browser.close();}

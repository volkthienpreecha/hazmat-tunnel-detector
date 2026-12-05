import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

export async function runLocalStreamTests(browser) {
  const page=await browser.newPage();
  const base=Date.parse('2026-12-04T12:00:00Z');
  const requests=[];const errors=[];let offset=0;let gas=176;let delay=false;let release;
  const iso=ms=>new Date(base+ms).toISOString();
  const snapshot=()=>({mode:'local',checkedAt:iso(offset),freshnessMs:500,radio_connected:true,expiresAt:iso(offset+400),
    feeds:Object.fromEntries([['gas-level',gas],['temperature',21.4],['obstacle-distance',37.8],['hazard-status','unavailable'],['fan-status','NOT_INSTALLED']]
      .map(([key,value])=>[key,{status:'fresh',value,sampledAt:iso(offset),expiresAt:iso(offset+(key==='gas-level'?120:400)),quality:key==='gas-level'?'uncalibrated':null}]))});
  page.on('pageerror',e=>errors.push(e.message));
  await page.clock.install({time:new Date(base)});await page.clock.pauseAt(new Date(base+1));
  await page.addInitScript(()=>Object.defineProperty(navigator,'serial',{value:undefined}));
  await page.route('http://fixture.test/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/api/state'){
      requests.push([path,route.request().method()]);const body=snapshot();
      if(delay)await new Promise(resolve=>{release=resolve});
      return route.fulfill({json:body});
    }
    const name=path==='/'?'index.html':path.slice(1);let body=await readFile('dist/'+name);
    if(path==='/')body=Buffer.from(body.toString().replace('data-mode="cloud"','data-mode="local"'));
    return route.fulfill({body,contentType:{'index.html':'text/html','app.js':'text/javascript','operator.js':'text/javascript','style.css':'text/css'}[name]});
  });
  try{
    await page.goto('http://fixture.test/');
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='176');
    assert.match(await page.locator('#link-label').innerText(),/ESP-NOW live/);
    assert.match(await page.locator('#gas-level .sample').innerText(),/uncalibrated/);
    assert.match(await page.locator('#notice').innerText(),/Live/);
    await page.clock.runFor(150);
    assert.equal(await page.locator('#gas-level strong').innerText(),'—','stale cards expire between network polls');
    offset=200;gas=208;await page.clock.runFor(60);
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='208');
    assert.equal(requests.length,2,'local data refreshes after200ms');
    delay=true;offset=400;gas=240;await page.clock.runFor(200);
    assert.equal(typeof release,'function');
    await page.clock.runFor(600);
    assert.equal(requests.length,3,'a slow request cannot start overlapping polls');
    release();delay=false;
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='—');
    assert.equal(await page.locator('#temperature strong').innerText(),'—','response transit time counts toward expiry');
    await page.keyboard.press('ArrowUp');
    assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'));
    assert.equal(await page.locator('#usb-arm').isDisabled(),true);
    assert.deepEqual(errors,[]);
  }finally{await page.close()}
}

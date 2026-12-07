import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

export async function runLocalStreamTests(browser) {
  await runSteadyRenderingTest(browser);
  const page=await browser.newPage();
  const base=Date.parse('2026-12-04T12:00:00Z');
  const requests=[];const errors=[];let offset=0;let gas=176;let delay=false;let release;let delayStarted;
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
      if(delay)await new Promise(resolve=>{release=resolve;delayStarted?.();});
      return route.fulfill({json:body});
    }
    const name=path==='/'?'index.html':path.slice(1);let body=await readFile('dist/'+name);
    if(path==='/')body=Buffer.from(body.toString().replace('data-mode="cloud"','data-mode="local"'));
    return route.fulfill({body,contentType:{'index.html':'text/html','app.js':'text/javascript','stream-controls.js':'text/javascript','style.css':'text/css'}[name]});
  });
  try{
    await page.goto('http://fixture.test/');
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='176');
    assert.match(await page.locator('#link-label').innerText(),/ESP-NOW live/);
    assert.match(await page.locator('#gas-level .sample').innerText(),/uncalibrated/);
    assert.match(await page.locator('#notice').innerText(),/Live/);
    await page.clock.runFor(150);
    assert.equal(await page.locator('#gas-level strong').innerText(),'176','stale cards retain their last reading between network polls');
    assert.match(await page.locator('#gas-level .sample').innerText(),/^Last reading · 0s ago · uncalibrated$/);
    assert.equal(await page.locator('#gas-level').getAttribute('data-freshness'),'recent');
    offset=200;gas=208;await page.clock.runFor(60);
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='208');
    assert.equal(requests.length,2,'local data refreshes after200ms');
    const delayed=new Promise(resolve=>{delayStarted=resolve});
    delay=true;offset=400;gas=240;await page.clock.runFor(200);await delayed;
    assert.equal(typeof release,'function');
    await page.clock.runFor(600);
    assert.equal(requests.length,3,'a slow request cannot start overlapping polls');
    release();delay=false;
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='240');
    assert.equal(await page.locator('#gas-level strong').innerText(),'240','a later real sample may display as stale after response transit, without granting freshness');
    assert.equal(await page.locator('#temperature strong').innerText(),'21.4','response transit expiry retains the previous reading');
    assert.match(await page.locator('#temperature .sample').innerText(),/^Last reading · 0s ago$/);
    await page.keyboard.press('ArrowUp');
    assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'));
    assert.deepEqual(errors,[]);
  }finally{await page.close()}
}

async function runSteadyRenderingTest(browser) {
  const page=await browser.newPage({viewport:{width:390,height:850}});
  let navigations=0;
  page.on('framenavigated',frame=>{if(frame===page.mainFrame())navigations++;});
  const base=Date.parse('2026-12-05T12:00:00Z');
  let offset=0;let gas=176;let hazard='normal';
  const iso=ms=>new Date(base+ms).toISOString();
  await page.clock.install({time:new Date(base)});
  await page.clock.pauseAt(new Date(base+1));
  await page.addInitScript(()=>Object.defineProperty(navigator,'serial',{value:undefined}));
  await page.route('http://fixture.test/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/api/state')return route.fulfill({json:{mode:'local',checkedAt:iso(offset),freshnessMs:500,radio_connected:true,expiresAt:iso(offset+500),
      feeds:Object.fromEntries([['gas-level',gas],['temperature',21.4],['obstacle-distance',37.8],['hazard-status',hazard],['fan-status','OFF']]
        .map(([key,value])=>[key,{status:'fresh',value,sampledAt:iso(offset),expiresAt:iso(offset+500),quality:key==='gas-level'?'uncalibrated':null}]))}});
    const name=path==='/'?'index.html':path.slice(1);
    let body=await readFile('dist/'+name);
    if(path==='/')body=Buffer.from(body.toString().replace('data-mode="cloud"','data-mode="local"'));
    return route.fulfill({body,contentType:{'index.html':'text/html','app.js':'text/javascript','stream-controls.js':'text/javascript','style.css':'text/css'}[name]});
  });
  try {
    await page.goto('http://fixture.test/');
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='176');
    assert.equal(await page.locator('#hazard-status strong').innerText(),'Normal');
    assert.match(await page.locator('#hazard-status .sample').innerText(),/Gas uncalibrated/);
    await page.evaluate(()=>{
      window.readingMutations=[];
      const observer=new MutationObserver(rows=>window.readingMutations.push(...rows.map(row=>row.target.parentElement?.id||row.target.nodeName)));
      for(const node of document.querySelectorAll('#environment strong,#environment .sample,#link-label'))observer.observe(node,{childList:true,subtree:true,characterData:true});
    });
    await page.clock.runFor(100);
    const quiet=await page.evaluate(()=>window.readingMutations.length);
    assert.equal(quiet,0,'unchanged sensor values and timestamps must not be rewritten on every render tick');
    const layout=await page.evaluate(()=>({columns:getComputedStyle(document.querySelector('#environment')).gridTemplateColumns.split(' ').length,top:document.querySelector('#operator').getBoundingClientRect().top,overflow:document.documentElement.scrollWidth>innerWidth}));
    assert.equal(layout.columns,2,'local phone dashboard uses the responsive two-column reading layout');
    assert.equal(layout.overflow,false);
    offset=200;gas=65000;hazard='danger';
    await page.clock.runFor(110);
    await page.waitForFunction(()=>document.querySelector('#gas-level strong').textContent==='65000');
    assert.equal(await page.locator('#hazard-status strong').innerText(),'Danger');
    assert.equal(await page.locator('#hazard-status').getAttribute('data-severity'),'danger');
    assert.equal(await page.evaluate(()=>document.querySelector('#operator').getBoundingClientRect().top),layout.top,'changing a reading does not move the controls');
    assert.equal(navigations,1,'telemetry updates do not navigate or reload the page');
    await page.screenshot({path:'artifacts/local-dashboard-phone.png',fullPage:true});
    await page.setViewportSize({width:1440,height:1000});
    await page.screenshot({path:'artifacts/local-dashboard-desktop.png',fullPage:true});
  } finally {await page.close();}
}

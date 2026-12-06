import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

export async function runTrendTests(browser) {
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  const base=Date.parse('2026-12-04T12:00:00Z');
  const iso=ms=>new Date(base+ms).toISOString();
  let now=0;let sample=0;let temperature=23.5;let gas=176;let state='fresh';let connected=true;
  const requests=[];const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.clock.install({time:new Date(base)});await page.clock.pauseAt(new Date(base+1));
  await page.addInitScript(()=>Object.defineProperty(navigator,'serial',{value:undefined}));
  await page.route('http://fixture.test/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.startsWith('/api/')){
      requests.push([path,route.request().method()]);
      return route.fulfill({json:{mode:'local',checkedAt:iso(now),freshnessMs:500,radio_connected:connected,expiresAt:iso(now+500),
        feeds:Object.fromEntries([['gas-level',gas],['temperature',temperature],['hazard-status','normal'],['fan-status','OFF'],['obstacle-distance',30]]
          .map(([key,value])=>[key,{value,status:state,sampledAt:iso(sample),expiresAt:iso(now+500),quality:key==='gas-level'?'uncalibrated':null}]))}});
    }
    const name=path==='/'?'index.html':path.slice(1);let body=await readFile('dist/'+name);
    if(path==='/')body=Buffer.from(body.toString().replace('data-mode="cloud"','data-mode="local"'));
    return route.fulfill({body,contentType:{'index.html':'text/html','style.css':'text/css','app.js':'text/javascript','operator.js':'text/javascript'}[name]});
  });
  const chart=id=>page.locator(`#${id}-trend svg`);
  const count=id=>chart(id).getAttribute('data-count');
  const tick=async (advance=200)=>{now+=advance;await page.clock.runFor(advance);};
  try {
    await page.goto('http://fixture.test/');
    assert.equal(await page.locator('[data-trend-chart] svg').count(),2,'two real sensor trend plots exist');
    await page.waitForFunction(()=>document.querySelector('#temperature-trend svg').dataset.count==='1');
    assert.equal(await count('gas'),'1');
    assert.match(await page.locator('#gas-trend').innerText(),/MQ2.*uncalibrated/i);
    assert.equal(await chart('temperature').locator('[data-threshold="35"]').count(),1);
    assert.equal(await chart('temperature').locator('[data-threshold="40"]').count(),1);
    assert.equal(await chart('gas').locator('[data-threshold="30000"]').count(),1);
    assert.equal(await chart('gas').locator('[data-threshold="45000"]').count(),1);
    const controlsTop=await page.locator('#operator').evaluate(node=>node.getBoundingClientRect().top+scrollY);
    await page.evaluate(()=>{window.chartMutations=0;const observer=new MutationObserver(rows=>window.chartMutations+=rows.length);for(const svg of document.querySelectorAll('[data-trend-chart] svg'))observer.observe(svg,{attributes:true,childList:true,subtree:true,characterData:true});});
    await page.clock.runFor(100);
    assert.equal(await page.evaluate(()=>window.chartMutations),0,'charts remain quiet between real samples and axis ticks');
    await tick(100); // Duplicate timestamp, same sample.
    assert.equal(await count('temperature'),'1');
    sample=200;temperature=24;gas=200;await tick();
    assert.equal(await count('temperature'),'2');
    sample=100;temperature=99;await tick();
    assert.equal(await count('temperature'),'2','out-of-order samples are rejected');
    sample=200;temperature=24;
    for(let i=0;i<4;i++)await tick();
    sample=now+200;temperature=24.5;await tick();
    assert.equal(await count('temperature'),'3');
    assert.equal(await chart('temperature').getAttribute('data-segments'),'1','renewed radio freshness does not split an unchanged fresh temperature sample');
    const path=await chart('temperature').locator('.trend-line').getAttribute('d');
    state='stale';await tick();
    assert.match(await page.locator('#temperature-trend .trend-state').innerText(),/stale/i);
    await tick(600);
    assert.equal(await count('temperature'),'3','stale values do not become samples');
    assert.equal((await chart('temperature').locator('.trend-line').getAttribute('d')).split('L').length,path.split('L').length,'stale lines never extend to now');
    sample=now+200;temperature=25;state='fresh';await tick();
    assert.equal(await count('temperature'),'4');
    assert.equal(await chart('temperature').getAttribute('data-segments'),'2','recovery begins a new segment');
    await chart('temperature').focus();await page.keyboard.press('Home');
    assert.match(await page.locator('#temperature-trend .trend-readout').innerText(),/23.5 °C/);
    assert.equal(await page.locator('#temperature-trend .trend-readout time').getAttribute('datetime'),iso(0));
    await page.keyboard.press('ArrowRight');
    assert.match(await page.locator('#temperature-trend .trend-readout').innerText(),/24 °C/);
    assert.equal(await page.locator('#temperature-trend .trend-readout time').getAttribute('datetime'),iso(200));
    await page.keyboard.press('End');
    const plotBox=await chart('temperature').boundingBox();
    await page.mouse.move(plotBox.x+48,plotBox.y+60);
    assert.equal(await page.locator('#temperature-trend .trend-readout time').getAttribute('datetime'),iso(0),'hover reads an actual sample');
    assert.equal(await page.locator('#operator').evaluate(node=>node.getBoundingClientRect().top+scrollY),controlsTop,'graphs stay below the existing controls');
    state='empty';await tick();
    assert.match(await page.locator('#gas-trend .trend-state').innerText(),/waiting/i);
    state='fresh';temperature=null;gas='200';await tick();
    assert.equal(await count('temperature'),'4','null is not a numeric sample');
    assert.equal(await count('gas'),'4','numeric strings are not numeric samples');
    state='empty';now+=301000;await page.clock.fastForward(301000);
    await page.waitForFunction(()=>document.querySelector('#temperature-trend svg').dataset.count==='0');
    assert.equal(await count('temperature'),'0','samples outside five minutes are pruned');
    assert.equal(await chart('temperature').locator('.trend-line').getAttribute('d'),'');
    assert.equal(await page.locator('#temperature-trend .trend-empty').isVisible(),true);
    await page.setViewportSize({width:390,height:850});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'phone charts do not overflow');
    assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'),'chart interaction never sends controls');
    assert.deepEqual(errors,[]);
    console.log('Trend graphs: live samples, ordering, stale gaps, readouts, pruning and mobile layout passed.');
  }finally{await page.close();}
}

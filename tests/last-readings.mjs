import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';

// Removing the display cache, accepting malformed/older samples, or resetting its
// age on a failed request must break these real-renderer browser assertions.
export async function runLastReadingTests(browser,{assetRoot='dist'}={}) {
  for(const mode of ['local','cloud']) {
    const page=await browser.newPage({viewport:{width:390,height:850}});
    const base=Date.parse('2026-12-05T12:00:00Z');
    const iso=ms=>new Date(base+ms).toISOString();
    let now=0;let failed=false;let connected=true;const errors=[];const requests=[];
    const keys=['gas-level','temperature','obstacle-distance','hazard-status','fan-status'];
    let feeds=Object.fromEntries(keys.map(key=>[key,{status:'empty',value:null,sampledAt:null,expiresAt:iso(0),quality:null}]));
    const fresh=(value,at=now,quality=null)=>({status:'fresh',value,sampledAt:iso(at),expiresAt:iso(now+500),quality});
    const read=key=>page.locator(`#${key} strong`).innerText();
    const sample=key=>page.locator(`#${key} .sample`).innerText();
    const refresh=async()=>{await page.evaluate(()=>poll());};
    page.on('pageerror',error=>errors.push(error.message));
    await page.clock.install({time:new Date(base)});await page.clock.pauseAt(new Date(base+1));
    await page.addInitScript(()=>Object.defineProperty(navigator,'serial',{value:undefined}));
    await page.route('http://fixture.test/**',async route=>{
      const path=new URL(route.request().url()).pathname;
      if(path.startsWith('/api/')){
        requests.push([path,route.request().method()]);
        return route.fulfill({status:failed?503:200,json:{mode,checkedAt:iso(now),freshnessMs:30000,radio_connected:connected,expiresAt:iso(now+500),feeds}});
      }
      const asset=path==='/'?'index.html':path.slice(1);
      let body=await readFile(`${assetRoot}/${asset}`);
      if(asset==='index.html')body=Buffer.from(body.toString().replace('data-mode="cloud"',`data-mode="${mode}"`));
      if(asset==='style.css'&&assetRoot==='cloud')body=Buffer.concat([await readFile('dashboard/style.css'),body]);
      return route.fulfill({body,contentType:{'index.html':'text/html','app.js':'text/javascript','stream-controls.js':'text/javascript','style.css':'text/css'}[asset]});
    });
    try {
      await page.goto('http://fixture.test/');
      await page.waitForFunction(()=>document.querySelector('#gas-level .sample').textContent.includes('No samples'));
      assert.equal(await read('gas-level'),'—','a sensor never observed has no last value');
      feeds['gas-level']=fresh(null);await refresh();
      assert.equal(await read('gas-level'),'—','a fresh label cannot make a null value into a reading');
      feeds={
        'gas-level':fresh(0,0,'uncalibrated'),temperature:fresh(23.5),
        'obstacle-distance':fresh(30.5),'hazard-status':fresh('normal'),'fan-status':fresh('OFF')
      };
      await refresh();
      assert.equal(await read('gas-level'),'0','zero is a legitimate sample');
      assert.equal(await read('hazard-status'),'Normal');
      assert.equal(await page.locator('#temperature-trend svg').getAttribute('data-count'),'1');
      failed=true;await refresh();
      assert.equal(await read('temperature'),'23.5','whole-request failure keeps the last actual sample');
      assert.match(await sample('temperature'),/^Last reading · 0s ago$/);
      assert.equal(await page.locator('#hazard-status').getAttribute('data-freshness'),'recent');
      assert.equal(await page.locator('#hazard-status').getAttribute('data-severity'),'','retained Normal is not a current safety state');
      await page.clock.runFor(7100);
      assert.match(await sample('temperature'),/Last reading · 7s ago · stale/,'age advances while requests fail');
      assert.equal(await page.locator('#temperature').getAttribute('data-freshness'),'stale');
      assert.equal(await page.locator('#temperature-trend svg').getAttribute('data-count'),'1','retained values never become trend samples');
      await page.evaluate(()=>{
        window.sampleMutations=0;
        const observer=new MutationObserver(rows=>window.sampleMutations+=rows.length);
        for(const node of document.querySelectorAll('#environment strong,#environment .sample'))observer.observe(node,{childList:true,subtree:true,characterData:true});
      });
      await page.clock.runFor(100);
      assert.equal(await page.evaluate(()=>window.sampleMutations),0,'whole-second labels do not churn at local render frequency');
      failed=false;now=7200;
      for(const [key,status] of [['gas-level','stale'],['temperature','empty'],['obstacle-distance','invalid'],['hazard-status','error'],['fan-status',mode==='local'?'fresh':'stale']])feeds[key]={status,value:null,sampledAt:null,expiresAt:iso(now),quality:null};
      if(mode==='local')feeds['fan-status']=fresh('OFF',0);
      connected=false;await refresh();
      for(const [key,want] of [['gas-level','0'],['temperature','23.5'],['obstacle-distance','30.5'],['hazard-status','Normal'],['fan-status','OFF']]){
        assert.equal(await read(key),want,`${key} survives feed or link loss`);
        assert.match(await sample(key),/Last reading · 7s ago · stale/);
      }
      assert.match(await sample('gas-level'),/uncalibrated/,'retained value keeps its measurement quality');
      connected=true;now=7400;feeds['temperature']=fresh(24.5);feeds['gas-level']=fresh(180,now,'uncalibrated');
      feeds['hazard-status']=fresh('fault');feeds['fan-status']=fresh('ON');await refresh();
      assert.equal(await read('temperature'),'24.5','a newer actual sample replaces the retained value');
      assert.match(await sample('temperature'),/Live · 0s ago/,'new sample resets age to its sampledAt');
      assert.equal(await page.locator('#gas-level').getAttribute('data-freshness'),'fresh');
      assert.match(await sample('gas-level'),/Live · 0s ago.*uncalibrated/);
      assert.equal(await read('hazard-status'),'Checking sensors','a recent sensor reading delays the displayed fault');
      assert.equal(await page.locator('#hazard-status').getAttribute('data-severity'),'');
      assert.equal(await page.locator('#temperature-trend svg').getAttribute('data-count'),'2');
      assert.equal(await page.locator('#temperature-trend svg').getAttribute('data-segments'),'2','failed freshness leaves a real graph gap');
      now=7600;feeds['temperature']=fresh(99,100);feeds['gas-level']=fresh('999');feeds['hazard-status']=fresh('safe');
      feeds['fan-status']={...fresh('OFF'),sampledAt:'invalid'};await refresh();
      assert.equal(await read('temperature'),'24.5','an out-of-order sample never overwrites the latest reading');
      assert.equal(await read('gas-level'),'180','numeric strings do not overwrite legitimate numeric samples');
      assert.equal(await read('hazard-status'),'Checking sensors','unknown hazard strings do not overwrite a real state');
      assert.equal(await read('fan-status'),'ON','invalid sampledAt does not overwrite a real state');
      assert.match(await sample('temperature'),/^Last reading · 0s ago$/);
      now=7800;feeds['temperature']={...fresh(25),sampledAt:null};await refresh();
      assert.equal(await read('temperature'),'24.5','a missing source timestamp cannot replace the actual reading');
      assert.equal(await page.locator('#temperature').getAttribute('data-freshness'),'recent');
      assert.equal(await page.locator('#temperature-trend svg').getAttribute('data-count'),'2','a timestamp-less feed is not a trend sample');
      now=10200;feeds['hazard-status']=fresh('fault');await refresh();
      assert.equal(await read('hazard-status'),'Checking sensors');
      now=10600;feeds['hazard-status']=fresh('fault');await refresh();
      assert.equal(await read('hazard-status'),'Sensor fault','a reported fault displays after three seconds without a reading');
      assert.equal(await page.locator('#hazard-status').getAttribute('data-severity'),'fault');
      now=10800;feeds['hazard-status']=fresh('fault');feeds.temperature=fresh(24.5);feeds['gas-level']=fresh(180);await refresh();
      assert.equal(await read('hazard-status'),'Checking sensors','fresh readings remove the displayed fault');
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'phone readings do not overflow');
      await page.setViewportSize({width:1440,height:1000});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'desktop readings do not overflow');
      now=40000;feeds.temperature={...fresh(24.5,7400),status:'stale'};
      await page.reload();
      await page.waitForFunction(()=>document.querySelector('#temperature .sample').textContent.length>0);
      assert.equal(await read('temperature'),'24.5','valid last sample is shown even when the page first opens during an outage');
      assert.match(await sample('temperature'),/Last reading · 32s ago · stale/);
      assert.equal(await page.locator('#temperature-trend svg').getAttribute('data-count'),'0','initial stale sample is display-only');
      now=40200;feeds['gas-level']=fresh(5000,now,'digital_on');await refresh();
      assert.equal(await read('gas-level'),'TRIGGERED','DOUT shows its threshold state, not a gas concentration');
      assert.match(await page.locator('#gas-trend .trend-quality').innerText(),/DOUT.*input level/i);
      assert.equal(await page.locator('#gas-trend .trend-warning').getAttribute('visibility'),'hidden');
      now=40400;feeds['gas-level']=fresh(20000,now,'digital_off');await refresh();
      assert.equal(await read('gas-level'),'CLEAR');
      now=40600;feeds['gas-level']=fresh(0,now,'digital_on');await refresh();
      assert.equal(await read('gas-level'),'TRIGGERED','zero volts is valid for digital LOW');
      assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'),'reading retention sends no control requests');
      assert.deepEqual(errors,[]);
    } finally {await page.close();}
  }
  console.log('Last readings: empty, retention, age, failures, recovery, ordering, quality and graph gaps passed in local/cloud modes.');
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const {chromium}=await import('playwright');const browser=await chromium.launch();
  try{await runLastReadingTests(browser,{assetRoot:process.env.LAST_READING_ASSETS||'dist'});}finally{await browser.close();}
}

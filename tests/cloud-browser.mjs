import assert from 'node:assert/strict';
import {mkdir, readFile, readdir} from 'node:fs/promises';
import {chromium} from 'playwright';
import {runSerialControlTests} from './serial-controls.mjs';
import {runLocalStreamTests} from './local-stream.mjs';
import {runLastReadingTests} from './last-readings.mjs';
import {runTrendTests} from './trends.mjs';
const assets = await readdir('dist').catch(()=>[]);
assert.deepEqual(assets.sort(), ['app.js','index.html','operator.js','style.css'], 'hosted output includes only dashboard assets');
await mkdir('output/playwright',{recursive:true});
const browser = await chromium.launch();
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({viewport:{width,height:850}});
    const requests = [];
    const errors = [];
    page.on('pageerror',e=>errors.push(e.message));
    await page.clock.install({time:new Date('2026-12-03T12:00:00Z')});
    const keys = ['gas-level','temperature','hazard-status','fan-status','obstacle-distance'];
    let status = 200;
    const feeds = Object.fromEntries(keys.map(k=>[k,{value:null,status:'empty',sampledAt:null}]));
    let checkedAt='2026-12-03T12:00:00Z';
    await page.route('http://fixture.test/**',async route=>{
      const path = new URL(route.request().url()).pathname;
      if (path.startsWith('/api/')) {
        requests.push([path, route.request().method()]);
        return route.fulfill({status,json:{mode:'cloud',feeds,checkedAt,freshnessMs:30000}});
      }
      const asset = path==='/'?'index.html':path.slice(1);
      return route.fulfill({body:await readFile('dist/'+asset),contentType:{'index.html':'text/html','style.css':'text/css','app.js':'application/javascript','operator.js':'application/javascript'}[asset]});
    });
    await page.addInitScript(()=>Object.defineProperty(navigator,'serial',{value:undefined}));
    await page.goto('http://fixture.test/');
    await page.getByText('No samples received', {exact:false}).first().waitFor();
    await page.screenshot({path:'output/playwright/cloud-empty-'+width+'.png',fullPage:true});
    feeds.temperature={status:'fresh',value:23.5,sampledAt:'2026-12-03T12:00:09Z'};
    feeds['hazard-status']={status:'fresh',value:'normal',sampledAt:'2026-12-03T11:59:42Z'};
    feeds['obstacle-distance']={status:'fresh',value:30.5,sampledAt:'2026-12-03T12:00:09Z'};
    checkedAt='2026-12-03T12:00:10Z';
    await page.clock.runFor(10000);
    await page.locator('#hazard-status strong').getByText('Normal',{exact:true}).waitFor();
    assert.match(await page.locator('#notice').innerText(),/partial/i);
    assert.equal(await page.locator('#temperature strong').innerText(),'23.5');
    assert.equal(await page.locator('#obstacle-distance strong').innerText(),'30.5');
    await page.screenshot({path:'output/playwright/cloud-partial-'+width+'.png',fullPage:true});
    await page.clock.runFor(4000);
    assert.match(await page.locator('#hazard-status').innerText(),/stale/i);
    assert.equal(await page.locator('#hazard-status strong').innerText(),'Normal');
    assert.match(await page.locator('#hazard-status .sample').innerText(),/Last reading · 3[12]s ago · stale/,'one-second timer may be one render tick behind elapsed wall time');
    assert.equal(await page.locator('#hazard-status').getAttribute('data-freshness'),'stale');
    status=502;
    await page.clock.runFor(6500);
    await page.getByText('Cloud connection unavailable',{exact:true}).waitFor();
    assert.equal(await page.getByRole('button',{name:'Connect USB gateway',exact:true}).isDisabled(),true);
    assert.match(await page.locator('#usb-status').innerText(),/Chrome/);
    await page.keyboard.press('Escape');
    await page.keyboard.press('ArrowUp');
    assert.ok(requests.every(([path,method])=>path==='/api/state'&&method==='GET'));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    await page.close();
  }
  await runLastReadingTests(browser);
  await runLocalStreamTests(browser);
  await runSerialControlTests(browser);
  await runTrendTests(browser);
} finally { await browser.close(); }

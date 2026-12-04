import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir} from 'node:fs/promises';
const base=process.env.HAZMAT_TEST_URL||'http://127.0.0.1:18766';
const browser=await chromium.launch({headless:true});
await mkdir('output/playwright',{recursive:true});
async function resetForRun(page,url){
  // Independent tabs must respect the existing 2s operator lease.
  await page.waitForTimeout(2100);
  const before=await(await page.request.get(url+'/api/state')).json();
  const seq=before.last_ack?.seq??-1;
  await page.getByRole('button',{name:'Reset stop',exact:true}).click();
  await page.waitForFunction(async({url,seq})=>{
    const s=await(await fetch(url+'/api/state',{cache:'no-store'})).json();
    return s.last_ack?.seq>seq&&s.last_ack.accepted&&s.last_ack.motion?.reason==='reset'&&!s.motion.armed;
  },{url,seq});
}
try{
  for(const width of [1440,390]){
    const page=await browser.newPage({viewport:{width,height:1000},locale:'de-DE'});
    page.setDefaultTimeout(5000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(base);
    await page.getByLabel('Forward time (seconds)').waitFor();
    await page.waitForFunction(()=>!document.querySelector('#demo-forward').disabled);
    assert.equal(await page.getByLabel('Forward time (seconds)').inputValue(),'8');
    assert.equal(await page.getByLabel('Sampling time (seconds)').inputValue(),'5');
    assert(await page.getByLabel('Return after sampling').isDisabled());
    assert((await page.locator('#demo-summary').innerText()).includes('finish stopped'));
    await page.getByLabel('Operator token').fill('demo-token');
    await page.getByRole('button',{name:'Connect controls',exact:true}).click();
    await resetForRun(page,base);
    await page.getByRole('button',{name:'Arm rover',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Manual');
    await page.getByLabel('Sampling time (seconds)').fill('16.1');
    assert(await page.getByRole('button',{name:'Start inspection',exact:true}).isEnabled(),'16.1 seconds is a valid sampling duration');
    await page.getByLabel('Forward time (seconds)').fill('11');
    assert(await page.getByRole('button',{name:'Start inspection',exact:true}).isDisabled());
    await page.getByLabel('Forward time (seconds)').fill('0.8');
    await page.getByLabel('Sampling time (seconds)').fill('0.6');
    await page.getByRole('button',{name:'Start inspection',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Inspect');
    assert(await page.getByLabel('Forward time (seconds)').isDisabled());
    assert((await page.locator('#demo-progress').innerText()).includes('Forward'));
    const running=await (await page.request.get(base+'/api/state')).json();
    assert.deepEqual(running.motion.demo_run,{forward_ms:800,dwell_ms:600,return_enabled:false});
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Turnaround');
    assert((await page.locator('#demo-progress').innerText()).includes('Sampling'));
    assert.equal(Number(await page.locator('#throttle').getAttribute('data-value')),0);
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Finished');
    assert(await page.getByLabel('Forward time (seconds)').isEnabled());
    const storage=await page.evaluate(()=>JSON.parse(localStorage.getItem('hazmat-demo-times-v1')));
    assert.deepEqual(storage,{forward_ms:800,dwell_ms:600});
    await page.reload();await page.waitForFunction(()=>!document.querySelector('#demo-forward').disabled);
    assert.equal(await page.getByLabel('Forward time (seconds)').inputValue(),'0.8');
    assert(await page.getByRole('button',{name:'Start inspection',exact:true}).isDisabled()); // Token never persisted.
    const before=await (await page.request.get(base+'/api/state')).json();
    const unknown={...before,motion:{...before.motion,demo_timing:undefined}};
    await page.route('**/api/state',route=>route.fulfill({json:unknown}));
    await page.waitForFunction(()=>document.querySelector('#demo-forward').disabled);
    assert(await page.getByRole('button',{name:'Start inspection',exact:true}).isDisabled());
    await page.unroute('**/api/state');
    await page.waitForFunction(()=>!document.querySelector('#demo-forward').disabled);
    const diagnostic={...before,diagnostic:true};
    await page.route('**/api/state',route=>route.fulfill({json:diagnostic}));
    await page.waitForFunction(()=>document.querySelector('#demo-forward').disabled);
    assert(await page.getByRole('button',{name:'Start inspection',exact:true}).isDisabled());
    await page.unroute('**/api/state');
    await page.waitForFunction(()=>!document.querySelector('#demo-forward').disabled);
    await page.route('**/api/state',route=>route.abort());
    await page.waitForFunction(()=>document.querySelector('#demo-forward').disabled);
    await page.unroute('**/api/state');
    await page.waitForFunction(()=>!document.querySelector('#demo-forward').disabled);
    await page.evaluate(()=>scrollTo(0,0));
    await page.screenshot({path:`output/playwright/demo-${width}.png`,fullPage:true});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);await page.close();
  }
  if(process.env.HAZMAT_RETURN_TEST_URL){
    const page=await browser.newPage();page.setDefaultTimeout(5000);
    await page.goto(process.env.HAZMAT_RETURN_TEST_URL);
    await page.waitForFunction(()=>!document.querySelector('#demo-return').disabled);
    await page.getByLabel('Forward time (seconds)').fill('2');
    await page.getByLabel('Sampling time (seconds)').fill('2');
    await page.getByLabel('Return after sampling').check();
    await page.getByLabel('Operator token').fill('demo-token');
    await page.getByRole('button',{name:'Connect controls',exact:true}).click();
    await resetForRun(page,process.env.HAZMAT_RETURN_TEST_URL);
    await page.getByRole('button',{name:'Arm rover',exact:true}).click();
    await page.waitForFunction(()=>!document.querySelector('#inspect').disabled);
    await page.getByRole('button',{name:'Start inspection',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Inspect');
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#demo-progress').textContent.includes('Forward'));
    assert(await page.getByLabel('Return after sampling').isChecked(),'active run must show the accepted reverse choice after reload');
    assert((await page.locator('#demo-summary').innerText()).includes('return'),'active summary must describe the accepted return');
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Retreat');
    assert(Number(await page.locator('#throttle').getAttribute('data-value'))<0);
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Finished');
    await page.getByLabel('Operator token').fill('demo-token');
    await page.getByRole('button',{name:'Connect controls',exact:true}).click();
    await page.getByRole('button',{name:'Arm rover',exact:true}).click();
    await page.waitForFunction(()=>!document.querySelector('#inspect').disabled);
    await page.getByRole('button',{name:'Start inspection',exact:true}).click();
    await page.getByRole('button',{name:'Emergency stop',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Emergency stop');
    const final=await(await page.request.get(process.env.HAZMAT_RETURN_TEST_URL+'/api/state')).json();
    assert.equal(final.motion.armed,false);assert.equal(final.motion.throttle,0);
    await page.close();
  }
  console.log('PASS: editable timing reaches Motion, exact stop/dwell, field locking, local storage, stale/unknown/diagnostic blocks, desktop/mobile');
}finally{await browser.close()}

// Run with node tests/browser.mjs against python3 -m simulator.server.
import { createRequire } from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=require('playwright');
const {mkdir}=await import('node:fs/promises');
await mkdir('output/playwright',{recursive:true});
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const baseURL=process.env.HAZMAT_TEST_URL||'http://127.0.0.1:8080';
page.setDefaultTimeout(6000);
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const assert=(value,message)=>{if(!value)throw new Error(message)};
await page.goto(baseURL);
await page.waitForFunction(()=>document.querySelector('#scenario')&&!document.querySelector('#simulation').hidden);
const initialState=await (await page.request.get(baseURL+'/api/state')).json();
if(initialState.motion_mode==='timed_demo'){
  await page.waitForFunction(()=>document.querySelector('#motion-capabilities').textContent.includes('no obstacle'));
  for(const id of ['distance','tilt','voltage','current'])assert(await page.locator('#'+id).innerText()==='Not installed','absent '+id+' must be explicit');
  assert(initialState.sensors.distance_cm===null&&initialState.sensors.voltage===null,'no synthetic health readings in timed demo');
  assert(await page.locator('#scenario option[value="obstacle"]').isDisabled(),'unavailable obstacle protection must not be selectable');
}
// Reset simulator state so this test can be rerun on an existing server.
await page.request.post(baseURL+'/api/scenario',{headers:{'X-Operator-Token':'demo-token'},data:{scenario:'normal'}});
await page.waitForTimeout(5000);
await page.getByLabel('Operator token').fill('demo-token');
await page.getByRole('button',{name:'Connect controls',exact:true}).click();
// Unknown capabilities must keep all motion-producing controls locked.
const unknownMode={...initialState,motion_mode:null,connected:true,local_age_ms:0,peer_age_ms:0,hazard:'normal',motion:{...initialState.motion,motion_mode:null,armed:false}};
await page.route('**/api/state',route=>route.fulfill({json:unknownMode}));
await page.waitForFunction(()=>document.querySelector('#motion-capabilities').textContent.includes('unknown'));
assert(await page.locator('#arm').isDisabled(),'unknown motion mode must prevent arming');
assert(await page.locator('.forward').isDisabled(),'unknown motion mode must prevent drive');
assert(await page.locator('#stop').isEnabled(),'unknown mode must leave emergency stop available');
await page.unroute('**/api/state');
await page.waitForFunction(()=>!document.querySelector('#motion-capabilities').textContent.includes('unknown'));
await page.getByRole('button',{name:'Reset stop',exact:true}).click();
await page.waitForTimeout(250);
await page.getByRole('button',{name:'Arm rover',exact:true}).click();
await page.waitForFunction(()=>document.querySelector('#arm').disabled);
await page.getByRole('button',{name:'Start inspection',exact:true}).click();
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Inspect');
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Turnaround');
assert(Number(await page.locator('#throttle').getAttribute('data-value'))===0,'turnaround must stop');
const tripState=await (await page.request.get(baseURL+'/api/state')).json();
if(tripState.retreat_enabled){
  await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Retreat');
  assert(Number(await page.locator('#throttle').getAttribute('data-value'))<0,'exit must reverse');
}
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Finished');
assert(Number(await page.locator('#throttle').getAttribute('data-value'))===0,'finished trip must stop');
await page.getByRole('button',{name:'Arm rover',exact:true}).click();
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Manual');
await page.getByRole('button',{name:'Start inspection',exact:true}).click();
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Inspect');
await page.getByLabel('Simulation scenario').selectOption('gas');
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Ventilate');
assert((await page.locator('#fan').innerText())==='Running','fan must run on gas hazard');
await page.getByRole('button',{name:'Emergency stop',exact:true}).click();
await page.waitForFunction(()=>document.querySelector('#phase').textContent==='Emergency stop');
await page.getByLabel('Simulation scenario').selectOption('normal');
await page.waitForTimeout(5000);
await page.getByRole('button',{name:'Reset stop',exact:true}).click();
await page.waitForTimeout(500);
await page.getByRole('button',{name:'Arm rover',exact:true}).click();
await page.waitForFunction(()=>document.querySelector('#arm').disabled && document.querySelector('#phase').textContent==='Manual');
const forward=page.getByRole('button',{name:'Drive forward',exact:true});
await forward.hover();await page.mouse.down();
await page.waitForFunction(()=>Number(document.querySelector('#throttle').dataset.value)>0,{},{timeout:1200});
assert(Number(await page.locator('#throttle').getAttribute('data-value'))>0,'manual hold must drive');
if(tripState.motion_mode==='timed_demo')assert(Number(await page.locator('#throttle').getAttribute('data-value'))<=.2,'demo manual UI must clamp throttle');
await page.mouse.up();await page.waitForFunction(()=>Number(document.querySelector('#throttle').getAttribute('data-value'))===0,{},{timeout:1500});
assert(Number(await page.locator('#throttle').getAttribute('data-value'))===0,'release must stop');
await page.evaluate(()=>scrollTo(0,0));
await page.screenshot({path:'output/playwright/desktop.png',fullPage:true});
await page.setViewportSize({width:390,height:844});await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:'output/playwright/mobile.png',fullPage:true});
assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile horizontal overflow');
assert(errors.length===0,'browser errors: '+errors.join(','));
await browser.close();console.log('PASS: bounded normal trip, optional reverse exit, autonomous hazard, fan, emergency stop, manual hold/release, desktop/mobile, no browser errors');

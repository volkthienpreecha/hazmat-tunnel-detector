import test from 'node:test';
import assert from 'node:assert/strict';

const now = Date.parse('2026-12-03T12:00:00Z');
const keys = ['gas-level','temperature','hazard-status','fan-status','obstacle-distance'];
const row = (value, age = 0) => [{value, created_at:new Date(now-age).toISOString()}];
const api = await import('../api/state.mjs').catch(error => {
  if (error.code !== 'ERR_MODULE_NOT_FOUND') throw error;
  return {};
});

async function run(rows, method='GET', key='fixture-key', clock=()=>now) {
  assert.equal(typeof api.createHandler,'function','cloud HTTP handler exists');
  const calls = [];
  const fetcher = async (url, options) => {
    calls.push([String(url), options]);
    const feed = new URL(url).pathname.split('/').at(-2);
    if (rows[feed] === false) return new Response('fixture-key/private-upstream', {status:401});
    if (rows[feed] instanceof Error) throw rows[feed];
    const data = typeof rows[feed] === 'function' ? await rows[feed]() : rows[feed];
    return Response.json(data ?? []);
  };
  const res = {setHeader(){},status(code){this.code=code;return this},json(body){this.body=body}};
  await api.createHandler({username:'fixture',key,fetcher,now:clock})({method},res);
  return {...res,calls};
}
test('reads exactly five fixed feeds and keeps distinct sample times', async()=>{
  const r=await run(Object.fromEntries(keys.map((k,i)=>[k,row(['32','-2.5','warming','ON','30.5'][i],i*1000)])));
  assert.equal(r.code,200);
  assert.equal(r.body.mode,'cloud');
  assert.deepEqual(r.calls.map(([url])=>url),keys.map(k=>'https://io.adafruit.com/api/v2/fixture/feeds/'+k+'/data?limit=1'));
  for(const [,o] of r.calls) {assert.equal(o.headers['X-AIO-Key'],'fixture-key');assert.equal(o.redirect,'error')}
  assert.deepEqual(keys.map(k=>r.body.feeds[k].value),[32,-2.5,'warming','ON',30.5]);
  assert.equal(r.body.feeds.temperature.sampledAt,'2026-12-03T11:59:59.000Z');
});
test('separates stale, invalid, future and unavailable feeds',async()=>{
  const r=await run({'gas-level':row('200',31000),temperature:row(' '),'hazard-status':row('normal',-1000),'fan-status':false});
  assert.deepEqual(keys.map(k=>r.body.feeds[k].status),['stale','invalid','invalid','error','empty']);
  assert.equal(r.body.feeds['hazard-status'].value,null);
  assert.equal((await run({})).body.feeds.temperature.status,'empty');
});
test('upstream and configuration errors are sanitized and non-GET never fetches',async()=>{
  const r=await run(Object.fromEntries(keys.map(k=>[k,false])));
  assert.equal(r.code,502);
  assert.ok(!JSON.stringify(r.body).includes('fixture-key'));
  assert.ok(!JSON.stringify(r.body).includes('private-upstream'));
  const post=await run({},'POST');assert.equal(post.code,405);assert.equal(post.calls.length,0);
  const missing=await run({},'GET','');assert.equal(missing.code,503);assert.equal(missing.calls.length,0);
});

test('rejects invalid ADC and status payloads and keeps a failed transport isolated', async()=>{
  const r = await run({'gas-level':row('65535'),temperature:new Error('private-upstream'),'hazard-status':row('safe'),'fan-status':row(false)});
  assert.deepEqual(keys.map(k=>r.body.feeds[k].status),['invalid','error','invalid','invalid','empty']);
  assert.deepEqual(keys.map(k=>r.body.feeds[k].value),[null,null,null,null,null]);
  assert.ok(!JSON.stringify(r.body).includes('private-upstream'));
});

test('uses the completed snapshot time for stale and future samples', async()=>{
  let clock = now;
  const result = await run({
    'gas-level':row('100',29000),
    temperature:row('20',-3000),
    'hazard-status':row('normal',-5000),
    'fan-status':async()=>{
      await new Promise(resolve=>setImmediate(resolve));
      clock += 4000;
      return row('ON');
    }
  },'GET','fixture-key',()=>clock);
  assert.equal(result.body.checkedAt,'2026-12-03T12:00:04.000Z');
  assert.deepEqual(keys.map(k=>result.body.feeds[k].status),['stale','fresh','invalid','fresh','empty']);
});

test('accepts unavailable hardware statuses and rejects out-of-range distances',async()=>{
 const r=await run({'obstacle-distance':row('451'),'hazard-status':row('unavailable'),'fan-status':row('NOT_INSTALLED')});
 assert.equal(r.body.feeds['obstacle-distance'].status,'invalid');
 assert.equal(r.body.feeds['hazard-status'].value,'unavailable');
 assert.equal(r.body.feeds['fan-status'].value,'NOT_INSTALLED');
});

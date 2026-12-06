import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import vm from 'node:vm';
const source=await readFile('tools/bridge-client.js','utf8');
const nextTick=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(bodyPending=false) {
  const calls=[];const pending=[];const sandbox={
    location:{hostname:'127.0.0.1'},window:{},
    ReadableStream,WritableStream,AbortController,AbortSignal,DOMException,
    Uint8Array,atob,btoa,setTimeout,clearTimeout,
    fetch:async(path,options={})=>{
      calls.push({path,options});
      if(path==='/bridge/session') return {ok:true,json:async()=>({token:'test',cursor:0,connection:'c'.repeat(32)})};
      if(path==='/bridge/disconnect') return {ok:true,json:async()=>({ok:true})};
      const wait=()=>new Promise((resolve,reject)=>{
        pending.push({path,options,resolve,reject});
        options.signal?.addEventListener('abort',()=>reject(new DOMException('aborted','AbortError')),{once:true});
      });
      return bodyPending&&path.startsWith('/bridge/read') ? {ok:true,json:wait} : wait();
    }
  };
  vm.runInNewContext(source,sandbox);
  return {calls,pending,api:sandbox.window.HazmatSerialBridge,cleanup(){for(const p of pending)p.reject(new DOMException('cleanup','AbortError'));}};
}
test('reader cancellation aborts in-flight HTTP and still sends exactly one disconnect',async()=>{
  const f=fixture();
  try {
    const port=await f.api.requestPort();await port.open();
    const reader=port.readable.getReader();const writer=port.writable.getWriter();
    const writing=writer.write(new TextEncoder().encode('@HZ1 {}\n')).catch(()=>{});
    await nextTick();
    void reader.cancel().catch(()=>{});void writer.abort().catch(()=>{});
    reader.releaseLock();writer.releaseLock();
    await port.close();await nextTick();
    assert.equal(f.calls.filter(c=>c.path==='/bridge/disconnect').length,1,'closing after reader.cancel must still revoke the server connection');
    for(const p of f.pending) assert.equal(p.options.signal?.aborted,true,'GET and POST requests must abort on close');
    const disconnect=f.calls.find(c=>c.path==='/bridge/disconnect');
    assert.equal(disconnect.options.headers['X-Bridge-Connection'],'c'.repeat(32));
    await writing;
  } finally {f.cleanup();}
});
test('new bridge connections use server long polling instead of a fixed read sleep',async()=>{
  const f=fixture();
  try {
    const port=await f.api.requestPort();await port.open();
    assert.match(f.calls.find(c=>c.path.startsWith('/bridge/read')).path,/wait=100/);
    await port.close();
  } finally {f.cleanup();}
});

test('close also aborts an HTTP response whose headers arrived but JSON body stalled',async()=>{
  const f=fixture(true);
  try {
    const port=await f.api.requestPort();await port.open();await nextTick();
    assert.equal(f.pending.length,1);
    await port.close();
    assert.equal(f.pending[0].options.signal.aborted,true,'body consumption must stay covered by cancellation');
  } finally {f.cleanup();}
});

test('actual client and isolated HTTP bridge exchange frames then reject a closed connection',async t=>{
  const {spawn}=await import('node:child_process');
  const {createInterface}=await import('node:readline');
  const child=spawn(process.env.PYTHON||'python3',['tests/bridge_http_fixture.py'],{stdio:['ignore','pipe','pipe']});
  let stderr='';child.stderr.on('data',chunk=>{stderr+=chunk});
  let port,reader,writer;
  try {
    const address=await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('fixture startup timed out: '+stderr)),5000);
      const lines=createInterface({input:child.stdout});
      lines.once('line',line=>{clearTimeout(timer);lines.close();resolve(JSON.parse(line))});
      child.once('error',error=>{clearTimeout(timer);reject(error)});
      child.once('exit',code=>{clearTimeout(timer);reject(Error('fixture exited '+code+': '+stderr))});
    });
    const base='http://127.0.0.1:'+address.port;let setup;
    const context={location:{hostname:'127.0.0.1'},window:{},ReadableStream,WritableStream,AbortController,AbortSignal,Uint8Array,atob,btoa,setTimeout,clearTimeout,
      fetch:async(path,options)=>{
        const response=await fetch(base+path,options);
        if(path==='/bridge/session')setup=await response.clone().json();
        return response;
      }};
    vm.runInNewContext(source,context);
    port=await context.window.HazmatSerialBridge.requestPort();await port.open();
    reader=port.readable.getReader();writer=port.writable.getWriter();
    const encoder=new TextEncoder(),decoder=new TextDecoder();let buffer='';const latencies=[];
    const message=seq=>({v:1,session:'a'.repeat(16),gateway_session:'b'.repeat(16),seq,action:'heartbeat',payload:{}});
    for(let seq=1;seq<=5;seq++) {
      const start=performance.now();
      await writer.write(encoder.encode('@HZ1 '+JSON.stringify(message(seq))+'\n'));
      let response;
      while(!response) {
        if(!buffer.includes('\n')) {
          let timeout;
          const received=await Promise.race([reader.read(),new Promise((_,reject)=>{timeout=setTimeout(()=>reject(Error('fixture frame timed out')),500)})]).finally(()=>clearTimeout(timeout));
          assert.equal(received.done,false);buffer+=decoder.decode(received.value);
        }
        while(buffer.includes('\n')) {
          const end=buffer.indexOf('\n');const line=buffer.slice(0,end);buffer=buffer.slice(end+1);
          const wire=JSON.parse(line.slice(5));
          const item=Array.isArray(wire)?{request_seq:wire[4],accepted:wire[5]===1,stage:['queued','rover','rejected'][wire[6]]}:wire;
          if(item.request_seq===seq)response=item;
        }
      }
      assert.equal(response.stage,'rover');assert.equal(response.accepted,true);
      latencies.push(performance.now()-start);
    }
    assert.ok(latencies.every(ms=>ms<300),'fixture exchanges must fit the unchanged 300ms browser operation deadline');
    await reader.cancel();reader.releaseLock();reader=undefined;
    await writer.abort();writer.releaseLock();writer=undefined;
    await port.close();
    const late=await fetch(base+'/bridge/write',{method:'POST',headers:{'Content-Type':'application/json','X-Bridge-Token':setup.token,'X-Bridge-Connection':setup.connection},body:JSON.stringify({data:Buffer.from('@HZ1 '+JSON.stringify(message(99))+'\n').toString('base64')})});
    assert.equal(late.status,400,'closed browser connections cannot forward later requests');
    const forwarded=await(await fetch(base+'/fixture/writes')).json();
    assert.equal(forwarded.some(item=>item.seq===99),false);
    assert.equal(forwarded.at(-1).action,'disarm');
    t.diagnostic('Fake-serial HTTP roundtrip range: '+Math.min(...latencies).toFixed(1)+'–'+Math.max(...latencies).toFixed(1)+'ms (not hardware latency).');
  } finally {
    if(reader){void reader.cancel().catch(()=>{});reader.releaseLock()}
    if(writer){void writer.abort().catch(()=>{});writer.releaseLock()}
    await port?.close();child.kill('SIGTERM');
  }
});

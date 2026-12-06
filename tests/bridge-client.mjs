import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import vm from 'node:vm';
const source=await readFile('tools/bridge-client.js','utf8');
const nextTick=()=>new Promise(resolve=>setImmediate(resolve));
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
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

test('USB generation changes revoke controls without closing the read stream',async()=>{
  const f=fixture();let reader;
  try {
    const port=await f.api.requestPort();await port.open();reader=port.readable.getReader();
    // Initial generation is learned from the first read for compatibility.
    f.pending[0].resolve({ok:true,json:async()=>({cursor:1,lost:false,data:'',connected:true,generation:0})});
    await nextTick();
    f.pending[1].resolve({ok:true,json:async()=>({cursor:10,lost:true,data:'',connected:true,generation:1})});
    const down=await reader.read();
    assert.match(new TextDecoder().decode(down.value),/"type":"transport".*"connected":false/,
      'even a brief outage must revoke old held controls before new USB bytes');
    await nextTick();
    const hello='@HZ1 {"v":1,"type":"hello"}\n';
    f.pending[2].resolve({ok:true,json:async()=>({cursor:11,lost:false,data:btoa(hello),connected:true,generation:1})});
    assert.equal(new TextDecoder().decode((await reader.read()).value),hello);
    assert.equal(f.calls.filter(c=>c.path==='/bridge/disconnect').length,0);
    await reader.cancel();reader.releaseLock();reader=undefined;await port.close();
  }finally{if(reader){void reader.cancel();reader.releaseLock()}f.cleanup();}
});

test('temporary USB write failure revokes intent and does not replay the frame',async()=>{
  const f=fixture();let reader,writer;
  try {
    const port=await f.api.requestPort();await port.open();reader=port.readable.getReader();writer=port.writable.getWriter();
    const writing=writer.write(new TextEncoder().encode('@HZ1 old-drive\n'));
    await nextTick();f.pending.find(p=>p.path==='/bridge/write').resolve({ok:false,status:503});
    await writing;
    assert.match(new TextDecoder().decode((await reader.read()).value),/"connected":false/);
    await writer.write(new TextEncoder().encode('@HZ1 second-old-drive\n'));
    assert.equal(f.calls.filter(c=>c.path==='/bridge/write').length,1,'offline writes are discarded, never queued for reconnect');
    await reader.cancel();reader.releaseLock();reader=undefined;await writer.abort();writer.releaseLock();writer=undefined;await port.close();
  }finally{if(reader){void reader.cancel();reader.releaseLock()}if(writer){void writer.abort();writer.releaseLock()}f.cleanup();}
});

test('a failed local HTTP read revokes controls then obtains a fresh session automatically',async()=>{
  const f=fixture();let reader,writer;
  try {
    const port=await f.api.requestPort();await port.open();reader=port.readable.getReader();writer=port.writable.getWriter();
    f.pending[0].reject(new TypeError('local HTTP request interrupted'));
    const down=new TextDecoder().decode((await reader.read()).value);
    assert.match(down,/"reason":"http_read"/,'a local request failure must be attributed separately from USB or radio');
    await writer.write(new TextEncoder().encode('@HZ1 old-drive\n'));
    assert.equal(f.calls.filter(c=>c.path==='/bridge/write').length,0,'never replay intent while reconnecting HTTP');
    await delay(300);
    assert.equal(f.calls.filter(c=>c.path==='/bridge/session').length,2,'recover an expired HTTP reader without a Connect click');
    const hello='@HZ1 {"v":1,"type":"hello"}\n';
    f.pending.at(-1).resolve({ok:true,json:async()=>({cursor:5,lost:false,data:btoa(hello),connected:true,generation:0})});
    assert.equal(new TextDecoder().decode((await reader.read()).value),hello);
    assert.equal(f.calls.filter(c=>c.path==='/bridge/disconnect').length,0);
  }finally{if(reader){await reader.cancel();reader.releaseLock()}if(writer){await writer.abort();writer.releaseLock()}f.cleanup();}
});

test('read-buffer overrun drops old bytes and resumes at the new cursor with authority revoked',async()=>{
  const f=fixture();let reader;
  try {
    const port=await f.api.requestPort();await port.open();reader=port.readable.getReader();
    f.pending[0].resolve({ok:true,json:async()=>({cursor:99,lost:true,data:btoa('old partial'),connected:true,generation:0})});
    assert.match(new TextDecoder().decode((await reader.read()).value),/"reason":"buffer_overrun"/);
    await nextTick();assert.match(f.pending.at(-1).path,/after=99/);
    const hello='@HZ1 {"v":1,"type":"hello"}\n';
    f.pending.at(-1).resolve({ok:true,json:async()=>({cursor:100,lost:false,data:btoa(hello),connected:true,generation:0})});
    assert.equal(new TextDecoder().decode((await reader.read()).value),hello);
  }finally{if(reader){await reader.cancel();reader.releaseLock()}f.cleanup();}
});

test('a timed out write is discarded while telemetry and a fresh handshake can recover',async()=>{
  const f=fixture();let reader,writer;
  try {
    const port=await f.api.requestPort();await port.open();reader=port.readable.getReader();writer=port.writable.getWriter();
    const writing=writer.write(new TextEncoder().encode('@HZ1 old-drive\n'));
    await nextTick();f.pending.find(p=>p.path==='/bridge/write').reject(new DOMException('timed out','AbortError'));
    await writing;
    assert.match(new TextDecoder().decode((await reader.read()).value),/"reason":"http_write"/);
    await writer.write(new TextEncoder().encode('@HZ1 another-old-drive\n'));
    assert.equal(f.calls.filter(c=>c.path==='/bridge/write').length,1);
    const hello='@HZ1 {"v":1,"type":"hello"}\n';
    f.pending[0].resolve({ok:true,json:async()=>({cursor:1,lost:false,data:btoa(hello),connected:true,generation:0})});
    assert.equal(new TextDecoder().decode((await reader.read()).value),hello);
  }finally{if(reader){await reader.cancel();reader.releaseLock()}if(writer){await writer.abort();writer.releaseLock()}f.cleanup();}
});

test('closing during HTTP retry cancels recovery without opening another local session',async()=>{
  const f=fixture();let reader;
  try {
    const port=await f.api.requestPort();await port.open();reader=port.readable.getReader();
    f.pending[0].reject(new TypeError('interrupted'));
    await reader.read();await reader.cancel();reader.releaseLock();reader=undefined;
    await port.close();await delay(300);
    assert.equal(f.calls.filter(c=>c.path==='/bridge/session').length,1);
    assert.equal(f.calls.filter(c=>c.path==='/bridge/disconnect').length,1);
  }finally{if(reader){await reader.cancel();reader.releaseLock()}f.cleanup();}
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
    assert.equal((await fetch(base+'/bridge/status')).status,403,'diagnostic history requires the bridge token');
    const health=await(await fetch(base+'/bridge/status',{headers:{'X-Bridge-Token':setup.token}})).json();
    assert.equal(health.connected,true);assert.equal(health.generation,0);
    assert.equal(health.counts.serial_errors,0);assert.equal(Object.hasOwn(health,'token'),false);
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

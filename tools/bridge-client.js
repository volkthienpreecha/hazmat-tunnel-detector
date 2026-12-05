'use strict';
(() => {
  if(location.hostname!=='127.0.0.1')return;
  window.HazmatSerialBridge={async requestPort(){
    const setup=await(await fetch('/bridge/session',{cache:'no-store'})).json();
    let cursor=setup.cursor,closed=false,controller;
    const request=async(path,body)=>{
      const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Bridge-Token':setup.token},body:JSON.stringify(body)});
      if(!r.ok)throw Error('Local serial bridge write failed');
    };
    const port={async open(){
      port.readable=new ReadableStream({start(c){controller=c;void(async()=>{
        try{while(!closed){
          const r=await fetch('/bridge/read?after='+cursor,{headers:{'X-Bridge-Token':setup.token},cache:'no-store',signal:AbortSignal.timeout(500)});
          if(!r.ok)throw Error('Local serial bridge unavailable');
          const value=await r.json();if(value.lost)throw Error('Local serial data lost');cursor=value.cursor;
          if(value.data){const bytes=Uint8Array.from(atob(value.data),c=>c.charCodeAt(0));c.enqueue(bytes)}
          await new Promise(resolve=>setTimeout(resolve,30));
        }}catch(error){if(!closed)c.error(error)}
      })()},cancel(){closed=true}});
      port.writable=new WritableStream({async write(bytes){
        let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);
        await request('/bridge/write',{data:btoa(binary)});
      }});
    },async setSignals(){},async close(){
      if(closed)return;closed=true;try{controller?.close()}catch{}
      await request('/bridge/disconnect',{}).catch(()=>{});
    }};
    return port;
  }};
})();

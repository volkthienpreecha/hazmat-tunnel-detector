'use strict';
(() => {
  if(location.hostname!=='127.0.0.1')return;
  window.HazmatSerialBridge={async requestPort(){
    const session=await fetch('/bridge/session',{cache:'no-store',signal:AbortSignal.timeout(500)});
    if(!session.ok)throw Error('Local serial bridge unavailable');
    const setup=await session.json();
    const headers={'X-Bridge-Token':setup.token};
    if(setup.connection)headers['X-Bridge-Connection']=setup.connection;
    let cursor=setup.cursor,closed=false,controller,closing;
    const inflight=new Set();
    const fetchRequest=async(path,options={},timeout=500)=>{
      const abort=new AbortController();inflight.add(abort);
      const timer=setTimeout(()=>abort.abort(),timeout);
      try{
        const response=await fetch(path,{...options,signal:abort.signal});
        if(!response.ok)throw Error('Local serial bridge unavailable');
        return await response.json();
      }
      finally{clearTimeout(timer);inflight.delete(abort)}
    };
    const request=async(path,body)=>{
      if(closed)throw Error('Local serial bridge closed');
      await fetchRequest(path,{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify(body)},300);
    };
    const close=()=>{
      if(closing)return closing;
      closed=true;
      for(const abort of inflight)abort.abort();
      try{controller?.close()}catch{}
      // This revocation has its own bounded request: it must still be sent
      // after reader.cancel(), and must not share an aborted write's signal.
      closing=fetch('/bridge/disconnect',{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(250)})
        .then(()=>{}).catch(()=>{});
      return closing;
    };
    const port={async open(){
      if(closed)throw Error('Local serial bridge closed');
      port.readable=new ReadableStream({start(c){controller=c;void(async()=>{
        try{while(!closed){
          const path='/bridge/read?after='+cursor+(setup.connection?'&wait=100':'');
          const value=await fetchRequest(path,{headers,cache:'no-store'});if(closed)break;
          if(value.lost)throw Error('Local serial data lost');cursor=value.cursor;
          if(value.data){const bytes=Uint8Array.from(atob(value.data),c=>c.charCodeAt(0));c.enqueue(bytes)}
          // Older bridge processes do not support long polls. Avoid spinning
          // on empty responses while a user upgrades/restarts the server.
          if(!setup.connection)await new Promise(resolve=>setTimeout(resolve,30));
        }}catch(error){if(!closed)c.error(error)}
      })()},cancel:close});
      port.writable=new WritableStream({async write(bytes){
        let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);
        await request('/bridge/write',{data:btoa(binary)});
      },abort:close});
    },async setSignals(){},close};
    return port;
  }};
})();

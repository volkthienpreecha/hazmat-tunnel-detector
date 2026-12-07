'use strict';
(() => {
  if(location.hostname!=='127.0.0.1')return;
  window.HazmatSerialBridge={async requestPort(){
    const session=await fetch('/bridge/session',{cache:'no-store',signal:AbortSignal.timeout(500)});
    if(!session.ok)throw Error('Local serial bridge unavailable');
    let setup=await session.json();
    const headers={'X-Bridge-Token':setup.token};
    if(setup.connection)headers['X-Bridge-Connection']=setup.connection;
    let cursor=setup.cursor,closed=false,controller,closing,generation=setup.generation,usbDown=false;
    let retryTimer,retryResolve;
    const revoke=(reason='serial')=>{
      if(!usbDown && controller){
        // Leading newline also discards a partial line from the old USB handle.
        const line='\n@HZ1 '+JSON.stringify({v:1,type:'transport',connected:false,reason})+'\n';
        controller.enqueue(Uint8Array.from(line,c=>c.charCodeAt(0)));
      }
      usbDown=true;
    };
    const inflight=new Set();
    const fetchRequest=async(path,options={},timeout=500)=>{
      const abort=new AbortController();inflight.add(abort);
      const timer=setTimeout(()=>abort.abort(),timeout);
      try{
        const response=await fetch(path,{...options,signal:abort.signal});
        if(!response.ok){const error=Error('Local serial bridge unavailable');error.status=response.status;throw error;}
        return await response.json();
      }
      finally{clearTimeout(timer);inflight.delete(abort)}
    };
    const request=async(path,body)=>{
      if(closed)throw Error('Local serial bridge closed');
      await fetchRequest(path,{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify(body)},300);
    };
    const inputEvents=[];
    let inputTimer;
    const flushInputs=()=>{
      clearTimeout(inputTimer);
      inputTimer=undefined;
      if(inputEvents.length)void request('/bridge/input',inputEvents.splice(0,16)).catch(()=>{});
    };
    const close=()=>{
      if(closing)return closing;
      clearTimeout(inputTimer);
      closed=true;
      clearTimeout(retryTimer);retryResolve?.();
      for(const abort of inflight)abort.abort();
      try{controller?.close()}catch{}
      // This revocation has its own bounded request: it must still be sent
      // after reader.cancel(), and must not share an aborted write's signal.
      closing=fetch('/bridge/disconnect',{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(250)})
        .then(()=>{}).catch(()=>{});
      return closing;
    };
    const pause=ms=>new Promise(resolve=>{retryResolve=resolve;retryTimer=setTimeout(resolve,ms)});
    const refresh=async()=>{
      const next=await fetchRequest('/bridge/session',{cache:'no-store'});
      if(closed)return;
      setup=next;headers['X-Bridge-Token']=next.token;
      if(next.connection)headers['X-Bridge-Connection']=next.connection;
      else delete headers['X-Bridge-Connection'];
      cursor=next.cursor;generation=next.generation;
    };
    const port={logInput(event,key){
      if(closed)return;
      inputEvents.push({event,key,client_ms:Date.now()});
      if(inputEvents.length===16)flushInputs();
      else inputTimer??=setTimeout(flushInputs,200);
    },async open(){
      if(closed)throw Error('Local serial bridge closed');
      port.readable=new ReadableStream({start(c){controller=c;void(async()=>{
        let retry=250,refreshNeeded=false;
        try{while(!closed){
          try{
          if(refreshNeeded){await refresh();if(closed)break;refreshNeeded=false;}
          const path='/bridge/read?after='+cursor+(setup.connection?'&wait=100':'');
          const value=await fetchRequest(path,{headers,cache:'no-store'});if(closed)break;
          const nextGeneration=Number.isSafeInteger(value.generation)?value.generation:undefined;
          const changed=generation!==undefined && nextGeneration!==undefined && generation!==nextGeneration;
          if(changed || value.connected===false)revoke();
          if(value.lost && !changed && value.connected!==false)revoke('buffer_overrun');
          if(nextGeneration!==undefined)generation=nextGeneration;
          cursor=value.cursor;
          if(value.connected===true)usbDown=false;
          if(value.data && !value.lost){const bytes=Uint8Array.from(atob(value.data),c=>c.charCodeAt(0));c.enqueue(bytes)}
          retry=250;
          // Older bridge processes do not support long polls. Avoid spinning
          // on empty responses while a user upgrades/restarts the server.
          if(!setup.connection)await new Promise(resolve=>setTimeout(resolve,30));
          }catch(error){
            if(closed)break;
            // HTTP transport can fail while both ESP32s remain healthy. Revoke
            // intent, acquire a new reader and await a fresh gateway handshake.
            revoke('http_read');refreshNeeded=true;
            await pause(retry);retry=Math.min(retry*2,2000);
          }
        }}catch(error){if(!closed)c.error(error)}
      })()},cancel:close});
      port.writable=new WritableStream({async write(bytes){
        if(usbDown)return; // Discard old intent; only a fresh handshake may resume.
        let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);
        try{await request('/bridge/write',{data:btoa(binary)});}
        catch(error){
          if([400,403,503].includes(error.status) || error.name==='AbortError' || error instanceof TypeError)revoke('http_write');
          else throw error;
        }
      },abort:close});
    },async setSignals(){},close};
    return port;
  }};
})();

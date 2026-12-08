'use strict';
// Complete desired state at20Hz. Telemetry describes the rover; it never renews
// a drive lease or clears a held key during an ordinary radio interruption.
(() => {
  const $=name=>document.getElementById('usb-'+name);
  const buttons=[...document.querySelectorAll('[data-direction]')];
  const keys=new Set();
  const directions={w:'forward',arrowup:'forward',s:'reverse',arrowdown:'reverse',a:'left',arrowleft:'left',d:'right',arrowright:'right'};
  // Operator-verified straight command is +0.1504; encoding below inverts the UI coordinate.
  const steeringCentre=-.1504;
  const session=()=>Array.from(crypto.getRandomValues(new Uint8Array(8)),v=>v.toString(16).padStart(2,'0')).join('');
  const text=(node,value)=>{if(node && node.textContent!==value)node.textContent=value;};
  let port,reader,writer,timer,reading,writing=false,writingTask,pending,buffer='',generation=0;
  let client,seq=0,verified=false,primed=false,gateway,rover,latest,lastStatusAt=0;
  let steering=steeringCentre,enabled=false,fan=false,stopped=false,resetting=false,resetSeq;
  let pointer,clickUntil=0,lastTick=0,focused=document.hasFocus();
  const report=value=>text($('result'),value);
  const supported=()=>window.HazmatSerialBridge || navigator.serial;
  const held=direction=>[...keys].some(key=>directions[key]===direction);
  function clearIntent(){keys.clear();pointer=undefined;clickUntil=0;steering=steeringCentre;enabled=false;fan=false;}
  function throttle(){
    const forward=held('forward') || pointer==='forward';
    const reverse=held('reverse') || pointer==='reverse';
    return (Number(forward)-Number(reverse))*.5;
  }
  function render(){
    const connected=Boolean(port),controls=connected && verified;
    const offset=steering-steeringCentre;
    const steeringPercent=Math.round(offset/(offset<0?1+steeringCentre:1-steeringCentre)*100);
    $('console').hidden=!connected;
    $('connect').disabled=!supported();
    text($('connect'),connected?'Disconnect USB gateway':'Connect USB gateway');
    text($('status'),!supported()?'Use Chrome or Edge for USB controls.':!connected?'Connect the USB gateway.':!verified?'Checking gateway firmware…':'Continuous USB controls · 20 Hz');
    const age=performance.now()-lastStatusAt;
    text($('drive-reason'),stopped?'Emergency stop. Release controls, then click Resume controls.':
      !verified?'Waiting for control-stream firmware.':
      age>1000 || latest?.radio_connected===false?'Radio telemetry missing. Commands continue; rover stops after 500 ms without a new command.':
      `Rover received command ${latest?.last_control_seq ?? '—'} · steering ${steeringPercent}%`);
    for(const b of buttons){
      b.disabled=!controls || stopped;
      b.classList.toggle('active',held(b.dataset.direction) || pointer===b.dataset.direction);
    }
    $('key-label').hidden=true;$('centre').hidden=false;$('centre').disabled=!controls || stopped;
    $('stop').hidden=!connected;$('stop').disabled=!controls;
    text($('stop-label'),stopped?'Resume controls':'Emergency stop');
    text($('stop-shortcut'),stopped?'Click to reset':'Space / Esc');
    text($('throttle-limit'),`${Math.round((latest?.manual_throttle_limit ?? .5)*100)}% throttle cap`);
    text($('drive-help'),'Hold W/S or ↑/↓ to drive. Hold A/D or ←/→ to adjust steering; release to keep the angle. C or Centre straightens.');
    $('fan-on').disabled=!controls || stopped;$('fan-auto').disabled=!controls || stopped;
    text($('fan-on'),'Fan on');text($('fan-auto'),latest?.gas_digital?'Auto':'Fan off');
    text($('fan-status'),`${latest?.gas_digital?(fan?'Manual ON':'Automatic DOUT'):`Requested ${fan?'ON':'OFF'}`} · last reported ${latest?.fan?'ON':'OFF'}`);
    text($('fan-shortcut'),'F');$('fan-shortcut').hidden=false;
  }
  function frame(){
    const active=verified && focused && !document.hidden && !stopped && !resetting;
    const c={v:1,session:client,seq:seq++,throttle:active?throttle():0,
      // Hardware linkage is opposite the UI coordinate, as in the saved app.
      steering:active?-steering:0,fan:active?fan:false,enabled:active && enabled,
      stop:verified && stopped && !resetting,reset:verified && resetting};
    if(resetting && resetSeq===undefined)resetSeq=c.seq;
    return c;
  }
  async function drain(){
    if(writing || !writer)return;
    writing=true;const current=generation;
    try{
      while(pending && writer && current===generation){
        const c=pending;pending=undefined;
        const flags=Number(c.enabled)+2*Number(c.fan)+4*Number(c.stop)+8*Number(c.reset);
        const wire=[1,c.session,c.seq,c.throttle,c.steering,flags];
        await writer.write(new TextEncoder().encode('@RC1 '+JSON.stringify(wire)+'\n'));
      }
    }catch{
      if(current===generation){clearIntent();primed=false;verified=false;pending=undefined;report('USB delivery interrupted. Waiting for the gateway.');}
    }finally{writing=false;}
  }
  function queue(c){pending=c;if(!writing)writingTask=drain();}
  function send(){if(!port || !verified)return;queue(frame());}
  function revoke(message){
    clearIntent();verified=false;primed=false;pending=undefined;
    if(writer && client)queue(frame());
    report(message);render();
  }
  function tick(){
    const now=performance.now(),dt=Math.min(50,Math.max(0,now-lastTick));lastTick=now;
    if(clickUntil && now>=clickUntil){pointer=undefined;clickUntil=0;}
    if(!stopped && focused && !document.hidden){
      const axis=Number(held('right') || pointer==='right')-Number(held('left') || pointer==='left');
      steering=Math.round(Math.max(-1,Math.min(1,steering+axis*.75*dt/1000))*10000)/10000;
    }
    send();render();
  }
  function receive(item){
    if(Array.isArray(item) && item.length===10 && item[0]===1 && item[1]==='s'){
      const remote=item[6],m=remote?.[12];
      item={v:1,type:'state',protocol:'control_stream_v1',gateway_session:item[2],rover_session:item[3],
        channel:item[4],peer_age_ms:item[5],radio_connected:remote!==null && item[5]!==null && item[5]<1000,
        last_control_seq:item[7],command_age_ms:item[8],control_session:item[9],
        applied_throttle:m?.[2]??0,applied_steering:m?.[3]??0,latched:m?.[1]===1,
        manual_throttle_limit:m?.[16]??.2,fan:remote?.[10]===1,
        gas_digital:[9,10,11].includes(remote?.[11]?.[2])};
    }
    if(item?.type==='transport' && item.connected===false){
      gateway=rover=undefined;revoke('USB interrupted. Reconnecting with neutral controls.');return;
    }
    if(item?.type!=='state')return;
    if(item.protocol!=='control_stream_v1'){
      revoke('Gateway has legacy firmware. Upload the matching control-stream package.');return;
    }
    if((gateway && item.gateway_session!==gateway) || (rover && item.rover_session && item.rover_session!==rover)){
      revoke('Board restarted. Release and press the controls again.');
    }
    gateway=item.gateway_session;if(item.rover_session)rover=item.rover_session;
    latest={...item,gas_digital:item.gas_digital??item.rover?.gas_output==='digital'};lastStatusAt=performance.now();verified=true;
    if(resetting && item.latched===false && item.control_session===client && item.last_control_seq>=resetSeq){
      resetting=false;resetSeq=undefined;stopped=false;
    }else if(item.latched===true && !resetting){stopped=true;clearIntent();}
    render();
  }
  async function readLoop(current){
    try{
      while(current===generation && reader){
        const {value,done}=await reader.read();if(done)break;
        buffer+=new TextDecoder().decode(value);
        let end;
        while((end=buffer.indexOf('\n'))>=0){
          const line=buffer.slice(0,end);buffer=buffer.slice(end+1);
          if(line.startsWith('@HZ1 '))try{receive(JSON.parse(line.slice(5)));}catch{}
        }
        if(buffer.length>4096)buffer='';
      }
    }catch{}
    if(current===generation)revoke('USB stream closed. Reconnect the gateway.');
  }
  async function disconnect(){
    clearIntent();focused=false;send();
    clearInterval(timer);timer=undefined;
    // Let an in-flight write finish and then deliver the newest neutral before
    // closing. A stuck transport is bounded; the rover's500ms timeout remains.
    if(writingTask)await Promise.race([writingTask,new Promise(resolve=>setTimeout(resolve,150))]);
    const oldPort=port,oldReader=reader,oldWriter=writer;generation++;
    port=reader=writer=undefined;pending=undefined;verified=false;primed=false;
    try{await oldReader?.cancel();}catch{}
    try{oldReader?.releaseLock();}catch{}
    try{await oldWriter?.abort();}catch{}
    try{oldWriter?.releaseLock();}catch{}
    try{await oldPort?.close();}catch{}
    render();
  }
  async function connect(){
    $('connect').disabled=true;
    try{
      const chosen=await supported().requestPort();
      await chosen.open({baudRate:115200});
      port=chosen;reader=port.readable.getReader();writer=port.writable.getWriter();
      client=session();seq=0;clearIntent();gateway=rover=latest=undefined;
      stopped=resetting=verified=primed=false;resetSeq=undefined;focused=document.hasFocus();buffer='';
      lastTick=performance.now();reading=readLoop(++generation);timer=setInterval(tick,50);
      report('Connected. Checking control-stream firmware.');render();
    }catch(error){report('Could not connect USB gateway: '+error.message);render();}
  }
  function centre(){if(!verified || stopped)return;steering=steeringCentre;enabled=true;send();render();}
  function stop(){clearIntent();stopped=true;resetting=false;resetSeq=undefined;send();render();}
  function pause(){focused=false;clearIntent();send();render();}
  window.addEventListener('keydown',event=>{
    if(!port || event.altKey || event.ctrlKey || event.metaKey || event.target.closest?.('input,select,textarea,[contenteditable],[data-trend-chart]'))return;
    const key=event.key.toLowerCase();
    if(key==='escape' || key===' '){event.preventDefault();stop();return;}
    if(key==='c'){event.preventDefault();if(!event.repeat)centre();return;}
    if(key==='f'){event.preventDefault();if(!event.repeat && verified && !stopped){fan=!fan;send();render();}return;}
    const direction=directions[key];if(!direction)return;event.preventDefault();
    if(!verified || stopped)return;
    if(event.repeat && !keys.has(key))return;
    keys.add(key);enabled=true;send();render();
  });
  window.addEventListener('keyup',event=>{
    const direction=directions[event.key.toLowerCase()];if(!direction)return;
    keys.delete(event.key.toLowerCase());send();render();
  });
  window.addEventListener('blur',pause);
  window.addEventListener('focus',()=>{focused=true;render();});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();else focused=document.hasFocus();});
  window.addEventListener('pagehide',()=>{pause();void disconnect();});
  for(const b of buttons){
    b.addEventListener('pointerdown',event=>{
      if(b.disabled || event.button!==0)return;event.preventDefault();focused=document.hasFocus();
      pointer=b.dataset.direction;clickUntil=0;enabled=true;b.setPointerCapture?.(event.pointerId);send();render();
    });
    for(const name of ['pointerup','pointercancel','lostpointercapture'])b.addEventListener(name,()=>{pointer=undefined;clickUntil=0;send();render();});
    b.addEventListener('click',event=>{
      if(event.detail!==0 || b.disabled)return;
      enabled=true;
      if(b.dataset.direction==='left' || b.dataset.direction==='right')steering=Math.max(-1,Math.min(1,steering+(b.dataset.direction==='left'?-.1:.1)));
      else{pointer=b.dataset.direction;clickUntil=performance.now()+500;}
      send();render();
    });
  }
  $('centre').addEventListener('click',centre);
  $('stop').addEventListener('click',()=>{
    if(!stopped){stop();return;}
    clearIntent();resetting=true;resetSeq=undefined;send();render();
  });
  $('fan-on').addEventListener('click',()=>{fan=true;send();render();});
  $('fan-auto').addEventListener('click',()=>{fan=false;send();render();});
  $('connect').addEventListener('click',()=>{if(port)void disconnect();else void connect();});
  render();
})();

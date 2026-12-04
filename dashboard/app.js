'use strict';
const $=id=>document.getElementById(id);
const title=s=>String(s||'unknown').replace(/_/g,' ').replace(/^./,c=>c.toUpperCase());
let requestSeq=0;
let token='',state=null,received=0,pollBusy=false,driveBusy=false,held=null,holdTimer=null,history=[],lastSample=null;
const session=Array.from(crypto.getRandomValues(new Uint8Array(12)),b=>b.toString(16).padStart(2,'0')).join('');
const format=(v,suffix='',digits=1)=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(digits)+suffix:'—';
const localFresh=()=>state&&performance.now()-received<1000&&typeof state.local_age_ms==='number'&&state.local_age_ms+performance.now()-received<500;
const fresh=()=>localFresh()&&state.connected;
const sensorFresh=(name,limit)=>localFresh()&&state.sensor_status?.[name]?.state==='ok'&&typeof state.sensor_status[name].age_ms==='number'&&state.sensor_status[name].age_ms+state.local_age_ms+performance.now()-received<=limit;
const capabilitiesKnown=()=>state&&['sensor_guarded','timed_demo','hazard_range_guarded'].includes(state.motion_mode);
let demoProfileKey=null,demoBeforeRun=null;
function demoCapability(){
  const p=state?.motion?.demo_timing;
  if(!fresh()||state.diagnostic||!capabilitiesKnown()||!p||typeof p!=='object')return null;
  if(!Number.isInteger(state.peer_age_ms)||state.peer_age_ms<0||state.peer_age_ms+performance.now()-received>=1000)return null;
  const keys=['forward_ms','dwell_ms','max_forward_ms','max_dwell_ms'];
  if(Object.keys(p).length!==4||keys.some(k=>!Number.isInteger(p[k])))return null;
  if(p.max_forward_ms<100||p.max_forward_ms>120000||p.max_dwell_ms<100||p.max_dwell_ms>30000||
     p.forward_ms<100||p.forward_ms>p.max_forward_ms||p.dwell_ms<100||p.dwell_ms>p.max_dwell_ms)return null;
  return p;
}
function demoDraft(){
  const p=demoCapability();if(!p)return null;
  const milliseconds=id=>{const seconds=Number($(id).value),ms=Math.round(seconds*1000);return Number.isFinite(seconds)&&ms/1000===seconds?ms:null};
  const forward=milliseconds('demo-forward'),dwell=milliseconds('demo-dwell');
  if(!Number.isInteger(forward)||!Number.isInteger(dwell)||forward<100||forward>p.max_forward_ms||dwell<100||dwell>p.max_dwell_ms)return null;
  if($('demo-return').checked&&state.retreat_enabled!==true)return null;
  return {forward_ms:forward,dwell_ms:dwell,return_enabled:$('demo-return').checked};
}
function rememberDemoTimes(){
  const draft=demoDraft();if(!draft)return;
  try{localStorage.setItem('hazmat-demo-times-v1',JSON.stringify({forward_ms:draft.forward_ms,dwell_ms:draft.dwell_ms}))}catch{}
}
const seconds=ms=>(ms/1000).toLocaleString(undefined,{maximumFractionDigits:3});
function renderDemo(){
  const p=demoCapability(),motion=state.motion;
  const active=motion.armed&&['inspect','turnaround','ventilate','retreat'].includes(motion.phase);
  if(p){
    const key=JSON.stringify(p);
    if(key!==demoProfileKey){
      let saved;try{saved=JSON.parse(localStorage.getItem('hazmat-demo-times-v1'))}catch{}
      const within=(v,max)=>Number.isInteger(v)&&v>=100&&v<=max;
      $('demo-forward').value=String((within(saved?.forward_ms,p.max_forward_ms)?saved.forward_ms:p.forward_ms)/1000);
      $('demo-dwell').value=String((within(saved?.dwell_ms,p.max_dwell_ms)?saved.dwell_ms:p.dwell_ms)/1000);
      demoProfileKey=key;
    }
    $('demo-forward').max=String(p.max_forward_ms/1000);$('demo-dwell').max=String(p.max_dwell_ms/1000);
  }
  const accepted=active&&p&&motion.demo_run;
  const activeRun=accepted&&Number.isInteger(accepted.forward_ms)&&accepted.forward_ms>0&&Number.isInteger(accepted.dwell_ms)&&accepted.dwell_ms>=100&&typeof accepted.return_enabled==='boolean'?accepted:null;
  if(activeRun){
    if(!demoBeforeRun)demoBeforeRun={forward:$('demo-forward').value,dwell:$('demo-dwell').value,return_enabled:$('demo-return').checked};
    $('demo-forward').value=String(activeRun.forward_ms/1000);$('demo-dwell').value=String(activeRun.dwell_ms/1000);$('demo-return').checked=activeRun.return_enabled;
  }else if(!active&&p&&demoBeforeRun){
    $('demo-forward').value=demoBeforeRun.forward;$('demo-dwell').value=demoBeforeRun.dwell;$('demo-return').checked=demoBeforeRun.return_enabled;demoBeforeRun=null;
  }
  if(!active&&state.retreat_enabled!==true)$('demo-return').checked=false;
  const locked=!p||active||held!==null||motion.throttle!==0;
  $('demo-forward').disabled=locked;$('demo-dwell').disabled=locked;
  $('demo-return').disabled=locked||state.retreat_enabled!==true;
  $('demo-limits').textContent=p?'Motion limit: '+seconds(p.max_forward_ms)+'s forward · '+seconds(p.max_dwell_ms)+'s sampling':state.diagnostic?'Bench mode: movement is disabled':'Awaiting fresh Motion timing limits';
  const draft=demoDraft();
  const sequence=activeRun||draft;
  $('demo-summary').textContent=sequence?seconds(sequence.forward_ms)+'s forward → '+seconds(sequence.dwell_ms)+'s sampling → '+(sequence.return_enabled?'up to '+seconds(sequence.forward_ms)+'s return':'finish stopped'):p?'Enter times within the Motion limits':'Timing controls require current Motion firmware';
  if(active&&p){
    const label={inspect:'Forward',turnaround:'Sampling',ventilate:'Hazard pause',retreat:'Returning'}[motion.phase];
    const remaining=Number.isInteger(motion.phase_remaining_ms)?Math.max(0,motion.phase_remaining_ms-state.peer_age_ms-(performance.now()-received)):null;
    $('demo-progress').textContent=label+(remaining===null?'':' · '+(remaining/1000).toFixed(1)+'s remaining')+(accepted?' · running '+seconds(accepted.forward_ms)+'s / '+seconds(accepted.dwell_ms)+'s':'');
  }else $('demo-progress').textContent=!p?'Demo unavailable':motion.latched?'Emergency stop latched':motion.phase==='finished'?'Demo complete · stopped and disarmed':motion.armed?'Ready · press Start inspection':'Arm when ready to start';
  return !!draft;
}
const manualReady=()=>token&&!state?.diagnostic&&fresh()&&capabilitiesKnown()&&state.hazard==='normal'&&state.motion.armed&&state.motion.phase==='manual'&&!state.motion.latched;
async function post(path,obj){
  if(state?.diagnostic)throw new Error('Stationary diagnostics: commands disabled');
  const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),700);
  try{
    const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Operator-Token':token,'X-Operator-Session':session,'X-Command-Seq':String(requestSeq++)},body:JSON.stringify(obj),signal:controller.signal,cache:'no-store'});
    const result=await response.json();if(!response.ok||result.error)throw new Error(result.error||'Request failed');return result;
  }finally{clearTimeout(timer)}
}
async function command(action,payload={}){
  if(state?.diagnostic){$('command-result').textContent='Stationary diagnostics: commands disabled';return false}
  if(!token){$('command-result').textContent='Enter the operator token first';return false}
  try{await post('/api/command',{action,payload});if(action!=='drive')$('command-result').textContent=title(action)+' requested; awaiting board state';return true}
  catch(error){$('command-result').textContent=error.message;return false}
}
function release(){
  const wasHeld=held!==null;held=null;clearInterval(holdTimer);holdTimer=null;
  document.querySelectorAll('.drive').forEach(b=>b.classList.remove('active'));
  if(wasHeld)command('drive',{throttle:0,steering:0});
}
async function renew(){
  if(!held||driveBusy)return;
  if(!manualReady()){release();return}
  const intent=held;driveBusy=true;
  const cap=state.motion.manual_throttle_limit;
  const limit=typeof cap==='number'&&cap>0&&cap<=.5?cap:.2;
  try{const ok=await command('drive',{throttle:Math.max(-limit,Math.min(limit,intent.throttle)),steering:intent.steering});if(!ok)release()}
  finally{driveBusy=false}
}
function hold(button){
  if(!manualReady()||held)return;
  held={throttle:Number(button.dataset.throttle),steering:Number(button.dataset.steering)};
  button.classList.add('active');renew();holdTimer=setInterval(renew,150);
}
for(const button of document.querySelectorAll('.drive')){
  button.disabled=true;
  button.addEventListener('pointerdown',event=>{if(event.button!==0)return;event.preventDefault();button.setPointerCapture(event.pointerId);hold(button)});
  for(const event of ['pointerup','pointercancel','lostpointercapture'])button.addEventListener(event,release);
  button.addEventListener('keydown',event=>{if((event.key===' '||event.key==='Enter')&&!event.repeat){event.preventDefault();hold(button)}});
  button.addEventListener('keyup',event=>{if(event.key===' '||event.key==='Enter'){event.preventDefault();release()}});
}
const keys={ArrowUp:'.forward',w:'.forward',ArrowDown:'.reverse',s:'.reverse',ArrowLeft:'.left',a:'.left',ArrowRight:'.right',d:'.right'};
window.addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();release();command('stop');return}
  if(event.target.matches('input,select,textarea,button')||event.repeat)return;
  const target=keys[event.key];if(target){event.preventDefault();hold(document.querySelector(target))}
});
window.addEventListener('keyup',event=>{if(keys[event.key])release()});
window.addEventListener('blur',release);
document.addEventListener('visibilitychange',()=>{if(document.hidden)release()});
window.addEventListener('pagehide',release);
$('stop').addEventListener('click',()=>{release();command('stop')});
$('arm').addEventListener('click',()=>command('arm'));
$('inspect').addEventListener('click',()=>{release();const draft=demoDraft();if(draft){rememberDemoTimes();command('inspect',draft)}else $('command-result').textContent='Enter valid times within the Motion limits'});
for(const id of ['demo-forward','demo-dwell','demo-return'])$(id).addEventListener('input',()=>{rememberDemoTimes();render()});
$('reset').addEventListener('click',()=>{release();command('reset')});
$('connect-form').addEventListener('submit',event=>{event.preventDefault();release();token=$('token').value.trim();$('command-result').textContent=token?'Token set for this tab; arm to request control':'Enter an operator token';render()});
$('scenario').addEventListener('change',async()=>{release();try{await post('/api/scenario',{scenario:$('scenario').value})}catch(e){$('command-result').textContent=e.message}});
function render(){
  if(!state)return;
  const live=fresh(),local=localFresh(),motion=state.motion,sim=state.mode==='simulation',demo=state.motion_mode==='timed_demo',diagnostic=state.diagnostic===true,remoteRange=state.motion_mode==='hazard_range_guarded';
  const sensorLabel=name=>{const sample=state.sensor_status?.[name];if(!local)return 'Telemetry stale';if(!sample)return 'Awaiting sensor status';return title(sample.state)+(typeof sample.age_ms==='number'?' · '+Math.round(sample.age_ms+state.local_age_ms+performance.now()-received)+' ms':'')};
  $('mode').textContent=diagnostic?'Hardware / stationary diagnostics':(sim?'Simulation':'Hardware')+(remoteRange?' / Hazard range guarded':demo?' / timed demo':state.motion_mode==='sensor_guarded'?' / sensor guarded':' / awaiting motion mode');
  const timingReady=renderDemo();
  $('motion-capabilities').textContent=diagnostic?'Stationary Hazard diagnostics · Motion disconnected · all movement commands disabled':remoteRange?'Front distance from Hazard · no tilt or battery/current sensing · 20% throttle':demo?'Timed demo · no obstacle, tilt or battery/current sensing · 20% throttle':state.motion_mode==='sensor_guarded'?'Sensor guarded · front distance, tilt and power monitoring':'Motion capabilities unknown · awaiting fresh board telemetry';
  $('simulation').hidden=!sim;$('token-help').textContent=diagnostic?'Sensor testing only; controls are disabled':sim?'Simulator token: demo-token':'Use your configured operator token';
  for(const option of $('scenario').options)if(['obstacle','tilt','power'].includes(option.value))option.disabled=demo;
  $('link-label').textContent=diagnostic?(local?'Hazard live · Motion isolated':'Hazard telemetry stale'):(live?'Link active':'Link stale');
  $('link-dot').classList.toggle('live',diagnostic?local:live);$('motion-dot').classList.toggle('live',live&&!diagnostic);
  $('hazard-dot').classList.toggle('live',local);
  $('clock').textContent=new Date().toLocaleTimeString([],{hour12:false});
  const age=diagnostic?state.local_age_ms:state.peer_age_ms;
  $('age').textContent=typeof age!=='number'?'No samples':Math.round(age+performance.now()-received)+' ms';
  $('gas').textContent=local?format(state.gas_raw,'',0):'—';$('temp').textContent=local?format(state.temperature_c,'°'):'—';
  $('gas-status').textContent=state.sensor_status?sensorLabel('gas'):'raw ADC';
  $('temp-status').textContent=state.sensor_status?sensorLabel('temperature'):'degrees Celsius';
  if(diagnostic){if(!sensorFresh('gas',2000))$('gas').textContent='—';if(!sensorFresh('temperature',2000))$('temp').textContent='—'}
  const gasUnavailable=diagnostic&&state.sensor_status?.gas?.state==='unpowered';
  $('warning-line').style.display=diagnostic?'none':'';document.querySelector('.threshold-label').style.display=diagnostic?'none':'';
  $('chart-empty').textContent=gasUnavailable?'Gas sensor unpowered · no valid samples':'Waiting for samples';
  if(gasUnavailable){history=[];$('chart-empty').hidden=false;$('gas-line').setAttribute('d','');$('gas-area').setAttribute('d','')}
  $('hazard').textContent=diagnostic?'Unavailable':live?title(state.hazard):'Unknown';
  $('fan').textContent=local?(state.fan_installed===false?'Not installed':diagnostic?'Output disabled':state.fan?'Running':'Standby'):'Unknown';
  $('fan-caption').textContent=diagnostic?'Diagnostic readings only · no hazard decision':state.fan?'Ventilation requested':'No ventilation requested';
  $('phase').textContent=diagnostic?'Stationary':motion.latched?'Emergency stop':title(motion.phase);
  $('distance').textContent=format(state.sensors.distance_cm,' cm',0);$('tilt').textContent=format(state.sensors.tilt_deg,'°');
  $('voltage').textContent=format(state.sensors.voltage,' V',2);$('current').textContent=format(state.sensors.current_a,' A',2);
  $('distance-status').textContent=state.sensor_status?sensorLabel('distance'):'';
  if(diagnostic&&(!sensorFresh('distance',500)||state.sensors.distance_valid!==true))$('distance').textContent='—';
  if(diagnostic||remoteRange)for(const id of ['tilt','voltage','current'])$(id).textContent='Not installed';
  if(demo&&!diagnostic)for(const id of ['distance','tilt','voltage','current'])$(id).textContent='Not installed';
  $('throttle').textContent=live?format(motion.throttle*100,'%',0):'Unknown';$('throttle').dataset.value=live?motion.throttle:0;
  const normal=!diagnostic&&live&&capabilitiesKnown()&&state.hazard==='normal'&&!motion.latched;
  $('arm').disabled=!token||!normal||motion.armed;
  $('inspect').disabled=!token||!normal||!motion.armed||motion.phase!=='manual'||!timingReady;
  $('stop').disabled=diagnostic;
  $('token').disabled=diagnostic;$('connect').disabled=diagnostic;
  $('reset').disabled=diagnostic||!token||!live||!capabilitiesKnown()||state.hazard!=='normal';
  document.querySelectorAll('.drive').forEach(b=>b.disabled=!manualReady());
  $('control-status').textContent=diagnostic?'Disabled':!token?'Locked':motion.armed?'Armed':'Disarmed';
  $('retreat-note').textContent=diagnostic?'Movement is disabled during stationary sensor testing':state.retreat_enabled===true?'Timed reverse exit enabled · keep the rear path clear':state.retreat_enabled===false?'Reverse exit disabled · rover finishes stopped':'Reverse exit setting unknown · awaiting motion board';
  let notice=sim?'Simulation mode. Values and motion are generated; no hardware is connected.':'Hardware mode. Verify pin assignments and calibration before testing.';
  if(demo)notice=(sim?'Simulation. ':'')+'Timed demo: no obstacle, tilt or battery/current protection. Use a clear, supervised mock tunnel.';
  if(!live)notice='Telemetry stale or disconnected. Motion is inhibited; reconnecting never resumes driving.';
  else if(motion.latched)notice='Emergency stop latched. Clear the fault, reset, then arm again.';
  else if(state.hazard!=='normal')notice=title(state.hazard)+': '+motion.reason+'. Fan '+(state.fan?'requested on':'off')+'.';
  if(diagnostic)notice=local?'Stationary sensor test. Movement and fan outputs disabled. Temperature and distance are shown independently.':'Hazard telemetry stale. Sensor readings are unavailable; movement remains disabled.';
  $('notice').textContent=notice;$('notice').classList.toggle('alert',!live||motion.latched||state.hazard!=='normal');
  $('event-count').textContent=state.events.length+' events';
  const list=$('event-list');list.replaceChildren();
  for(const event of [...state.events].reverse()){
    const li=document.createElement('li'),time=document.createElement('time'),text=document.createElement('span');
    time.textContent=(event.ms/1000).toFixed(1)+'s';text.textContent=event.text;li.append(time,text);list.append(li);
  }
}
function draw(){
  const t=state.uptime_ms;if(lastSample===t)return;lastSample=t;
  if(typeof state.gas_raw==='number')history.push({t,gas:state.gas_raw});
  history=history.filter(s=>t-s.t<=60000&&t-s.t>=0).slice(-300);
  $('chart-empty').hidden=history.length>1;
  const points=history.map(s=>[52+692*(1-(t-s.t)/60000),180-156*s.gas/65535]);
  const d=points.map((p,i)=>(i?'L':'M')+p.map(v=>v.toFixed(1)).join(' ')).join(' ');
  $('gas-line').setAttribute('d',d);$('gas-area').setAttribute('d',points.length?d+' L744 180 L'+points[0][0].toFixed(1)+' 180 Z':'');
}
async function poll(){
  if(pollBusy)return;pollBusy=true;const abort=new AbortController();const timer=setTimeout(()=>abort.abort(),700);
  try{const r=await fetch('/api/state',{signal:abort.signal,cache:'no-store'});if(!r.ok)throw new Error('Telemetry unavailable');const value=await r.json();
    if(!value.motion||!value.sensors||!Array.isArray(value.events))throw new Error('Invalid telemetry');
    state=value;received=performance.now();draw();render();if(!manualReady()&&held)release();
  }catch(e){received=0;release();render();$('notice').textContent='Connection lost. Rover command leases expire locally; reconnect will not resume driving.';$('notice').classList.add('alert')}
  finally{clearTimeout(timer);pollBusy=false}
}
setInterval(poll,250);setInterval(()=>{if(!fresh()){release();render()}},200);poll();

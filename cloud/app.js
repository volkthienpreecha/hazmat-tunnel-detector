const cards = Array.from(document.querySelectorAll('#environment > div'));
const local = document.documentElement.dataset.mode === 'local';
const pollMs = local ? 200 : 10000;
const readings = cards.map(card=>({card,value:card.querySelector('strong'),sample:card.querySelector('.sample')}));
const hazardSensors = readings.filter(({card})=>card.id==='gas-level'||card.id==='temperature');
const sensorStaleMs = 3000;
const link = document.querySelector('#link-label');
const dot = document.querySelector('#link-dot');
const notice = document.querySelector('#notice');
const labels = {fresh:'Sampled',stale:'Stale sample',empty:'No samples received',invalid:'Invalid sample',error:'Feed unavailable'};
const values = {NOT_INSTALLED:'Not installed',OUTPUT_DISABLED:'Output disabled',unavailable:'Unavailable',normal:'Normal',warning:'Warning',danger:'Danger',fault:'Sensor fault',warming:'Warming up'};
const timeFormat = new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit',second:'2-digit'});
const decimals = new Intl.NumberFormat(undefined,{useGrouping:false,maximumFractionDigits:2});
const setText = (node,value) => {value=String(value);if(node.textContent!==value)node.textContent=value;};
let snapshot;
let receivedAt;
let responseAge = 0;
let unavailable = false;
let polling = false;
let readingNow = 0;

function render() {
  const estimatedNow = snapshot ? Date.parse(snapshot.checkedAt) + responseAge + performance.now() - receivedAt : 0;
  readingNow = Math.max(readingNow,estimatedNow);
  const live = local && !unavailable && snapshot?.radio_connected === true && estimatedNow < Date.parse(snapshot.expiresAt);
  const states = readings.map(view => {
    const {card,value,sample} = view;
    const feed = snapshot?.feeds[card.id];
    const when = Date.parse(feed?.sampledAt);
    let status = feed?.status;
    if (status === 'fresh' && (local
      ? !live || estimatedNow >= Date.parse(feed.expiresAt)
      : estimatedNow - when > snapshot.freshnessMs)) status = 'stale';
    const validValue = card.id === 'hazard-status'
      ? ['normal','warming','warning','danger','fault','unavailable'].includes(feed?.value)
      : card.id === 'fan-status' ? ['ON','OFF','NOT_INSTALLED','OUTPUT_DISABLED'].includes(feed?.value)
        : typeof feed?.value === 'number' && Number.isFinite(feed.value);
    if(status === 'fresh' && (!validValue || !Number.isFinite(when) || when > Date.parse(snapshot.checkedAt)))status='invalid';
    if(status === 'fresh' && view.last && when < view.last.when)status='stale';
    const current = !unavailable && status === 'fresh';
    // This display-only cache never changes the snapshot consumed by trends or controls.
    if(!unavailable && ['fresh','stale'].includes(status) && validValue && Number.isFinite(when) &&
        when <= Date.parse(snapshot.checkedAt) && (!view.last || when >= view.last.when))
      view.last={value:feed.value,when,quality:feed.quality,gasQuality:snapshot.feeds['gas-level']?.quality};
    const last=view.last;
    if(card.id==='hazard-status'){
      if(last?.value==='fault')view.faultSince??=readingNow;
      else view.faultSince=undefined;
    }
    const checkingSensors=card.id==='hazard-status'&&last?.value==='fault'&&
      hazardSensors.every(sensor=>readingNow-(sensor.last?.when??view.faultSince)<sensorStaleMs);
    const digitalGas=card.id==='gas-level'&&['digital_on','digital_off'].includes(last?.quality);
    if(card.id==='gas-level')setText(card.querySelector('small'),digitalGas?'Digital threshold':'Raw ADC');
    const display = digitalGas ? last.quality==='digital_on'?'TRIGGERED':'CLEAR' : checkingSensors ? 'Checking sensors' : last
      ? values[last.value] ?? (local && typeof last.value==='number' ? decimals.format(last.value) : last.value)
      : '—';
    setText(value,display);
    const ageMs=last?Math.max(0,readingNow-last.when):0;
    const stale=!!last&&ageMs>sensorStaleMs;
    const freshness=stale?'stale':current?'fresh':last?'recent':'empty';
    if(card.dataset.freshness!==freshness)card.dataset.freshness=freshness;
    const severity = current && card.id === 'hazard-status' && !checkingSensors ? feed.value : '';
    if(card.dataset.severity!==severity)card.dataset.severity=severity;
    const label = last ? `${current?'Live':'Last reading'} · ${Math.floor(ageMs/1000)}s ago${stale?' · stale':''}`
      : unavailable ? 'Connection unavailable' : labels[status] || 'Waiting for samples';
    const quality = digitalGas ? ' · DOUT threshold only' : card.id==='hazard-status' && last?.gasQuality==='uncalibrated' ? ' · Gas uncalibrated'
      : last?.quality === 'uncalibrated' ? ' · uncalibrated' : '';
    setText(sample,label+quality);
    return status;
  });
  const all = state => states.every(s=>s===state);
  setText(link,local ? live ? 'ESP-NOW live' : snapshot || unavailable ? 'Rover link unavailable' : 'Connecting to rover'
    : unavailable ? 'Cloud disconnected' : snapshot ? 'Adafruit IO connected' : 'Connecting to cloud');
  const connected=local ? live : !!snapshot && !unavailable;
  if(dot.classList.contains('live')!==connected)dot.classList.toggle('live',connected);
  let message;
  if (local) message = unavailable ? 'Local gateway connection unavailable'
    : !snapshot ? 'Waiting for local telemetry…'
      : !live ? 'Rover telemetry is stale or unavailable.'
        : all('fresh') ? 'Live readings from the rover.' : 'Partial live telemetry.';
  else if (unavailable) message = 'Cloud connection unavailable';
  else if (!snapshot) message = 'Connecting to Adafruit IO…';
  else if (all('empty')) message = 'No samples received from the rover.';
  else if (all('fresh')) message = 'All five feeds have recent samples.';
  else if (states.includes('stale')) message = 'Stale readings.';
  else message = 'Partial telemetry.';
  if (notice.textContent !== message) notice.textContent = message;
  renderTrends(estimatedNow,live);
}

// History is collected from received samples, never from the render timer.
// A lost/expired feed breaks the next segment while retaining its old samples.
const trendWindow = 5 * 60 * 1000;
const trendLimit = 1500;
const gasWindowMs = 250;
const temperatureBaselineMs = 30_000;
const temperatureDangerRise = 2;
const setAttr = (node,name,value) => {value=String(value);if(node.getAttribute(name)!==value)node.setAttribute(name,value);};
const svgNode = (name,attributes={}) => {
  const node=document.createElementNS('http://www.w3.org/2000/svg',name);
  for(const [key,value] of Object.entries(attributes))setAttr(node,key,value);
  return node;
};

function makeTrend(root) {
  const svg=root.querySelector('svg');
  const chart={root,svg,points:[],lastTime:-Infinity,broken:true,dirty:true,second:null,now:0,selected:null};
  if(root.dataset.feed==='gas-level')chart.gasWindow=null;
  if(root.dataset.feed==='temperature')chart.temperatureBaseline={end:null,sum:0,count:0};
  chart.grid=svgNode('g');svg.append(chart.grid);
  chart.ticks=Array.from({length:3},()=>{
    const line=svgNode('line',{class:'trend-gridline'}),label=svgNode('text',{class:'trend-axis','text-anchor':'end'});
    chart.grid.append(line,label);return {line,label};
  });
  chart.thresholds=['warning','danger'].map(level=>{
    const value=root.dataset[level]===undefined?null:Number(root.dataset[level]);
    const line=svgNode('line',{class:'trend-'+level,'visibility':'hidden'});
    const label=svgNode('text',{class:'trend-threshold-label','text-anchor':'end'});
    svg.append(line,label);return {line,label,value,level};
  });
  chart.times=Array.from({length:3},()=>{const node=svgNode('text',{class:'trend-axis'});svg.append(node);return node;});
  chart.line=svgNode('path',{class:'trend-line'});
  chart.dots=svgNode('path',{class:'trend-points'});
  chart.cursor=svgNode('line',{class:'trend-cursor'});
  chart.marker=svgNode('circle',{class:'trend-selected',r:4});
  const clip=svgNode('clipPath',{id:root.id+'-clip'});chart.clip=svgNode('rect');clip.append(chart.clip);
  const data=svgNode('g',{class:'trend-data','clip-path':`url(#${root.id}-clip)`});
  data.append(chart.line,chart.dots,chart.cursor,chart.marker);svg.append(clip,data);
  chart.readout=root.querySelector('.trend-readout');
  chart.value=document.createElement('span');chart.time=document.createElement('time');
  chart.readout.replaceChildren(chart.value,chart.time);
  chart.draw=()=>drawTrend(chart);
  const select=event=>{
    if(!chart.points.length)return;
    const box=svg.getBoundingClientRect();
    const at=chart.now-trendWindow+Math.max(0,Math.min(1,(event.clientX-box.left-48)/(box.width-60)))*trendWindow;
    chart.selected=chart.points.reduce((best,point)=>Math.abs(point.time-at)<Math.abs(best.time-at)?point:best).time;
    chart.draw();
  };
  svg.addEventListener('pointermove',select);
  svg.addEventListener('pointerleave',()=>{if(document.activeElement!==svg){chart.selected=null;chart.draw();}});
  svg.addEventListener('focus',()=>{chart.selected=chart.points.at(-1)?.time??null;chart.draw();});
  svg.addEventListener('blur',()=>{chart.selected=null;chart.draw();});
  svg.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key))return;
    event.preventDefault();event.stopPropagation();
    const points=chart.points;if(!points.length)return;
    let index=points.findIndex(point=>point.time===chart.selected);
    if(index<0)index=points.length-1;
    index=event.key==='Home'?0:event.key==='End'?points.length-1
      :Math.max(0,Math.min(points.length-1,index+(['ArrowLeft','ArrowDown'].includes(event.key)?-1:1)));
    chart.selected=points[index].time;chart.draw();
  });
  new ResizeObserver(()=>chart.draw()).observe(svg);
  return chart;
}

function drawTrend(chart) {
  const {root,svg,points,now}=chart;
  const cutoff=now-trendWindow;
  while(points.length && points[0].time<cutoff)points.shift();
  const width=Math.max(280,svg.clientWidth),height=210,left=48,right=width-12,top=18,bottom=180;
  const low=points.length?Math.min(...points.map(point=>point.value)):0;
  const high=points.length?Math.max(...points.map(point=>point.value)):0;
  // Scale to received data, with headroom and a useful range for steady readings.
  // Reference thresholds never widen the scale and hide small sensor changes.
  const span=Math.max(Number(root.dataset.minSpan), (high-low)*1.3);
  let min=(low+high-span)/2;
  if(root.dataset.feed==='gas-level'&&low>=0)min=Math.max(0,min);
  const fixed=root.dataset.max!==undefined;
  if(fixed)min=Number(root.dataset.min);
  const max=fixed?Number(root.dataset.max):min+span;
  const x=time=>left+(time-cutoff)/trendWindow*(right-left);
  const y=value=>bottom-(value-min)/(max-min)*(bottom-top);
  const n=value=>value.toFixed(2);
  setAttr(svg,'viewBox',`0 0 ${width} ${height}`);
  for(const [key,value] of Object.entries({x:left,y:top,width:right-left,height:bottom-top}))setAttr(chart.clip,key,value);
  chart.ticks.forEach(({line,label},i)=>{
    const value=min+(max-min)*i/2;const row=y(value);
    for(const [key,val] of Object.entries({x1:left,x2:right,y1:row,y2:row}))setAttr(line,key,val);
    setAttr(label,'x',left-7);setAttr(label,'y',row+3);setText(label,decimals.format(value));
  });
  const outside=[];
  chart.thresholds.forEach(({line,label,value,level})=>{
    if(value===null){setAttr(line,'visibility','hidden');setAttr(label,'visibility','hidden');return;}
    const name=level==='warning'?'Warning':'Danger';
    setAttr(line,'data-threshold',value);
    setText(label,`${name} ${decimals.format(value)}`);
    const visible=value>=min&&value<=max;
    setAttr(line,'visibility',visible?'visible':'hidden');
    setAttr(label,'visibility',visible?'visible':'hidden');
    if(!visible)outside.push(`${name} ${decimals.format(value)} (${value>max?'above':'below'} range)`);
    const row=y(value);
    for(const [key,val] of Object.entries({x1:left,x2:right,y1:row,y2:row}))setAttr(line,key,val);
    setAttr(label,'x',right-2);setAttr(label,'y',row-5);
  });
  if(fixed)for(const [name,count] of [['below',points.filter(point=>point.value<min).length],['above',points.filter(point=>point.value>max).length]])
    if(count)outside.push(`${count} sample${count===1?'':'s'} ${name} range`);
  setText(root.querySelector('.trend-scale'),`${fixed?'Fixed':'Auto'} scale · ${decimals.format(min)}–${decimals.format(max)} ${root.dataset.unit}${outside.length?' · '+outside.join(' · '):''}`);
  chart.times.forEach((label,i)=>{
    const time=cutoff+trendWindow*i/2;
    setAttr(label,'x',left+(right-left)*i/2);setAttr(label,'y',201);
    setAttr(label,'text-anchor',i===0?'start':i===2?'end':'middle');
    setAttr(label,'visibility',width<400&&i===1?'hidden':'visible');
    setText(label,now?timeFormat.format(new Date(time)):'—');
  });
  let segments=0;
  const path=points.map((point,i)=>{
    const start=i===0||point.start;if(start)segments++;
    return `${start?'M':'L'}${n(x(point.time))},${n(y(point.value))}`;
  }).join(' ');
  setAttr(chart.line,'d',path);
  setAttr(chart.dots,'d',points.map(point=>`M${n(x(point.time))},${n(y(point.value))}h.01`).join(' '));
  setAttr(svg,'data-count',points.length);setAttr(svg,'data-segments',segments);
  const empty=root.querySelector('.trend-empty');
  if(empty.hidden!==!!points.length)empty.hidden=!!points.length;
  const selected=points.find(point=>point.time===chart.selected);
  const point=selected||points.at(-1);
  setAttr(chart.cursor,'visibility',selected?'visible':'hidden');
  setAttr(chart.marker,'visibility',selected?'visible':'hidden');
  if(selected){
    for(const [key,val] of Object.entries({x1:x(point.time),x2:x(point.time),y1:top,y2:bottom}))setAttr(chart.cursor,key,val);
    setAttr(chart.marker,'cx',x(point.time));setAttr(chart.marker,'cy',y(point.value));
  }
  setText(chart.value,point?`${decimals.format(point.value)} ${root.dataset.unit} · `:'No sample selected');
  setText(chart.time,point?new Date(point.time).toISOString().replace('T',' ').replace('Z',' UTC'):'');
  if(point)setAttr(chart.time,'datetime',new Date(point.time).toISOString());
  else if(chart.time.hasAttribute('datetime'))chart.time.removeAttribute('datetime');
}

const trends=Array.from(document.querySelectorAll('[data-trend-chart]'),makeTrend);
function appendTrendPoint(chart,point) {
  chart.points.push(point);
  if(chart.points.length>trendLimit)chart.points.splice(0,chart.points.length-trendLimit);
  chart.dirty=true;
}

function finishGasWindow(chart) {
  const {end,sum,count,start}=chart.gasWindow;
  appendTrendPoint(chart,{time:end,value:sum/count,start});
  chart.gasWindow=null;
  chart.lastGasEnd=end;
}

function renderTrends(estimatedNow,live) {
  for(const chart of trends){
    const feed=snapshot?.feeds[chart.root.dataset.feed];
    if(chart.gasWindow!==undefined && feed?.quality){
      const digital=feed.quality.startsWith('digital_');
      if(chart.digital!==digital){
        chart.digital=digital;chart.points=[];chart.gasWindow=null;chart.lastGasEnd=undefined;
        chart.lastTime=-Infinity;chart.broken=true;chart.dirty=true;chart.selected=null;
        for(const threshold of chart.thresholds)threshold.value=digital?null:Number(chart.root.dataset[threshold.level]);
        setText(chart.root.querySelector('.trend-quality'),digital?'DOUT input level · 250 ms averages · not gas concentration':'250 ms averages · MQ2 uncalibrated');
      }
    }
    const when=Date.parse(feed?.sampledAt);
    const expiry=local?Math.min(Date.parse(snapshot?.expiresAt),Date.parse(feed?.expiresAt)):when+(snapshot?.freshnessMs||0);
    const fresh=!unavailable&&feed?.status==='fresh'&&Number.isFinite(when)&&typeof feed.value==='number'&&Number.isFinite(feed.value)
      &&(local?live&&estimatedNow<expiry:estimatedNow<=expiry);
    if(!fresh)chart.broken=true;
    // A temperature sample can remain fresh across several renewed radio leases.
    // Retain that observed continuity without turning duplicate polls into samples.
    if(fresh&&when===chart.lastTime)chart.lastExpiry=expiry;
    if(fresh&&when>chart.lastTime){
      const start=chart.broken||when>=chart.lastExpiry;
      if(chart.gasWindow!==undefined){
        const end=Math.floor(when/gasWindowMs)*gasWindowMs+gasWindowMs;
        if(chart.gasWindow&&chart.gasWindow.end<end)finishGasWindow(chart);
        if(chart.lastGasEnd===undefined||end>chart.lastGasEnd){
          chart.gasWindow??={end,sum:0,count:0,start:start||end-chart.lastGasEnd!==gasWindowMs};
          chart.gasWindow.sum+=feed.value;
          chart.gasWindow.count++;
        }
      }else{
        appendTrendPoint(chart,{time:when,value:feed.value,start});
        const baseline=chart.temperatureBaseline;
        if(baseline){
          baseline.end??=when+temperatureBaselineMs;
          if(when<baseline.end){
            baseline.sum+=feed.value;
            baseline.count++;
          }else if(chart.thresholds[1].value===null){
            chart.thresholds[1].value=baseline.sum/baseline.count+temperatureDangerRise;
          }
        }
      }
      chart.lastTime=when;chart.lastExpiry=expiry;chart.broken=false;
    }
    // Allow the next local poll to deliver readings taken just before the window closed.
    if(chart.gasWindow&&estimatedNow>=chart.gasWindow.end+(local?pollMs:0))finishGasWindow(chart);
    const temperature=chart.temperatureBaseline;
    const limit=chart.thresholds[1].value;
    const danger=fresh&&temperature&&limit!==null&&chart.points.at(-1)?.value>limit;
    const state=danger?'danger':fresh?'fresh':!snapshot||!feed||feed.status==='empty'?'waiting':'stale';
    const status=chart.root.querySelector('.trend-state');
    setText(status,danger?'Temperature danger':state==='fresh'?(temperature&&limit===null?'Collecting 30 s baseline':'Live samples'):state==='waiting'?'Waiting for samples':'Stale · history only');
    setAttr(status,'data-state',state);
    chart.now=Math.max(chart.now,estimatedNow||0);
    const second=Math.floor(chart.now/1000);
    if(chart.dirty||chart.second!==second){chart.draw();chart.dirty=false;chart.second=second;}
  }
}

async function poll() {
  if (polling) return;
  polling = true;
  const started = performance.now();
  try {
    const response = await fetch('/api/state', {cache:'no-store',signal:AbortSignal.timeout(local ? 1000 : 8000)});
    if (!response.ok) throw Error();
    const next = await response.json();
    if (next.mode !== (local ? 'local' : 'cloud') || !next.feeds || !Number.isFinite(Date.parse(next.checkedAt)) || !(next.freshnessMs > 0)) throw Error();
    if (local && (!Number.isFinite(Date.parse(next.expiresAt)) || typeof next.radio_connected !== 'boolean')) throw Error();
    snapshot = next;
    receivedAt = performance.now();
    responseAge = local ? receivedAt - started : 0;
    unavailable = false;
  } catch {
    unavailable = true;
  } finally {
    polling = false;
  }
  render();
}
poll();
setInterval(poll,pollMs);
setInterval(render,local ? 50 : 1000);

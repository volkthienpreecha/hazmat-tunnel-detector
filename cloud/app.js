const cards = Array.from(document.querySelectorAll('#environment > div'));
const local = document.documentElement.dataset.mode === 'local';
const pollMs = local ? 200 : 10000;
const readings = cards.map(card=>({card,value:card.querySelector('strong'),sample:card.querySelector('.sample')}));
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

function render() {
  const estimatedNow = snapshot ? Date.parse(snapshot.checkedAt) + responseAge + performance.now() - receivedAt : 0;
  const live = local && !unavailable && snapshot?.radio_connected === true && estimatedNow < Date.parse(snapshot.expiresAt);
  const states = readings.map(view => {
    const {card,value,sample} = view;
    const feed = snapshot?.feeds[card.id];
    const when = Date.parse(feed?.sampledAt);
    let status = feed?.status;
    if (status === 'fresh' && (local
      ? !live || estimatedNow >= Date.parse(feed.expiresAt)
      : estimatedNow - when > snapshot.freshnessMs)) status = 'stale';
    const current = !unavailable && status === 'fresh';
    const display = current ? values[feed.value] ?? (local && typeof feed.value==='number' ? decimals.format(feed.value) : feed.value) : '—';
    setText(value,display);
    const severity = current && card.id === 'hazard-status' ? feed.value : '';
    if(card.dataset.severity!==severity)card.dataset.severity=severity;
    const label = unavailable ? 'Connection unavailable' : local && status === 'fresh' ? 'Live' : labels[status] || 'Waiting for samples';
    const quality = local && card.id==='hazard-status' && snapshot?.feeds['gas-level']?.quality==='uncalibrated' ? ' · Gas uncalibrated'
      : local && feed?.quality === 'uncalibrated' ? ' · uncalibrated' : '';
    const second = Number.isFinite(when) ? Math.floor(when/1000) : null;
    if(view.second!==second){
      view.second=second;
      view.time=second===null ? '' : local ? timeFormat.format(new Date(when)) : new Date(when).toLocaleString();
    }
    setText(sample,label+quality+(view.time ? ' · '+view.time : ''));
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

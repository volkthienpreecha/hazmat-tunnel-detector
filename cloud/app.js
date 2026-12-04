const cards = Array.from(document.querySelectorAll('#environment > div'));
let snapshot;
let receivedAt;
let unavailable = false;

function render() {
  const estimatedNow = snapshot ? Date.parse(snapshot.checkedAt) + performance.now() - receivedAt : 0;
  const states = cards.map(card => {
    const feed = snapshot?.feeds[card.id];
    const when = Date.parse(feed?.sampledAt);
    let status = feed?.status;
    if (status === 'fresh' && estimatedNow - when > snapshot.freshnessMs) status = 'stale';
    const current = !unavailable && status === 'fresh';
    card.querySelector('strong').textContent = current ? feed.value : '—';
    card.dataset.severity = current && card.id === 'hazard-status' ? feed.value : '';
    const labels = {fresh:'Sampled',stale:'Stale sample',empty:'No samples received',invalid:'Invalid sample',error:'Feed unavailable'};
    const label = unavailable ? 'Connection unavailable' : labels[status] || 'Waiting for samples';
    card.querySelector('.sample').textContent = label + (Number.isFinite(when) ? ' · ' + new Date(when).toLocaleString() : '');
    return status;
  });
  const all = state => states.every(s=>s===state);
  const link = document.querySelector('#link-label');
  link.textContent = unavailable ? 'Disconnected' : snapshot ? 'Adafruit IO connected' : 'Connecting';
  document.querySelector('#link-dot').classList.toggle('live', !!snapshot && !unavailable);
  const notice = document.querySelector('#notice');
  let message;
  if (unavailable) message = 'Cloud connection unavailable';
  else if (!snapshot) message = 'Connecting to Adafruit IO…';
  else if (all('empty')) message = 'No samples received from the rover.';
  else if (all('fresh')) message = 'All four feeds have recent samples.';
  else if (states.includes('stale')) message = 'Telemetry includes stale readings. Check individual sample times.';
  else message = 'Partial telemetry. Check individual feed status.';
  if (notice.textContent !== message) notice.textContent = message;
}

async function poll() {
  try {
    const response = await fetch('/api/state', {cache:'no-store',signal:AbortSignal.timeout(8000)});
    if (!response.ok) throw Error();
    const next = await response.json();
    if (next.mode !== 'cloud' || !next.feeds || !Number.isFinite(Date.parse(next.checkedAt)) || !(next.freshnessMs > 0)) throw Error();
    snapshot = next;
    receivedAt = performance.now();
    unavailable = false;
  } catch {
    unavailable = true;
  }
  render();
}
poll();
setInterval(poll,10000);
setInterval(render,1000);

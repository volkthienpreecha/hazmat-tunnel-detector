const keys = ['gas-level', 'temperature', 'hazard-status', 'fan-status', 'obstacle-distance'];
const empty = status => ({status, value: null, sampledAt: null});
const freshnessMs = 30000;

function readValue(feed, raw) {
  if (feed === 'hazard-status') return ['normal','warming','warning','danger','fault','unavailable'].includes(raw) ? raw : null;
  if (feed === 'fan-status') return ['ON','OFF','NOT_INSTALLED','OUTPUT_DISABLED'].includes(raw) ? raw : null;
  if (typeof raw !== 'number' && (typeof raw !== 'string' || !/^-?\d+(?:\.\d+)?$/.test(raw))) return null;
  const value = Number(raw);
  if (feed === 'temperature') return value >= -40 && value <= 125 ? value : null;
  if (feed === 'obstacle-distance') return value >= 2 && value <= 450 ? value : null;
  return Number.isInteger(value) && value >= 1 && value <= 65534 ? value : null;
}

async function readFeed(feed, {username, key, fetcher}) {
  try {
    const url = 'https://io.adafruit.com/api/v2/' + encodeURIComponent(username) + '/feeds/' + feed + '/data?limit=1';
    const result = await fetcher(url, {headers: {'X-AIO-Key': key}, redirect: 'error', signal: AbortSignal.timeout(5000)});
    if (!result.ok) return empty('error');
    const rows = await result.json();
    if (!Array.isArray(rows)) return empty('error');
    if (!rows.length) return empty('empty');
    const date = rows[0]?.created_at;
    const timestamp = typeof date === 'string' && /T.*(?:Z|[+-]\d\d:\d\d)$/.test(date) ? Date.parse(date) : NaN;
    if (!Number.isFinite(timestamp)) return empty('invalid');
    return {timestamp, value: readValue(feed, rows[0].value)};
  } catch {
    return empty('error');
  }
}

function classify(sample, checkedAt) {
  if (sample.status) return sample;
  const age = checkedAt - sample.timestamp;
  if (age < 0) return empty('invalid');
  const status = sample.value === null ? 'invalid' : age > freshnessMs ? 'stale' : 'fresh';
  return {status, value: sample.value, sampledAt: new Date(sample.timestamp).toISOString()};
}

export function createHandler(options) {
  return async (req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    if (req.method !== 'GET') {
      res.setHeader('Allow', 'GET');
      return res.status(405).json({error: 'Method unavailable'});
    }
    if (!options.username || !options.key) return res.status(503).json({error: 'Cloud monitoring is unconfigured'});
    const results = await Promise.all(keys.map(feed => readFeed(feed, options)));
    if (results.every(result => result.status === 'error')) return res.status(502).json({error: 'Adafruit IO is unavailable'});
    const checkedAt = options.now();
    const feeds = Object.fromEntries(keys.map((feed, i) => [feed, classify(results[i], checkedAt)]));
    return res.status(200).json({mode: 'cloud', checkedAt: new Date(checkedAt).toISOString(), freshnessMs, feeds});
  };
}

export default createHandler({
  username: process.env.ADAFRUIT_IO_USERNAME, key: process.env.ADAFRUIT_IO_KEY,
  fetcher: fetch, now: Date.now
});

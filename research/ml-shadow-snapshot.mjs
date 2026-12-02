import fs from 'node:fs';
import assert from 'node:assert/strict';

const H = 3600000;
const avg = a => a.reduce((s, x) => s + x, 0) / a.length;
function features(ds,t){const a=Array.from({length:48},(_,i)=>ds.get(t-(48-i)*H));if(!a.every(Boolean))return null;const c=a.at(-1)[4],r=n=>c/a[47-n][4]-1,vol=avg(a.slice(-24).map(b=>b[4]*b[5])),base=avg(a.slice(-25,-1).map(b=>b[5]));return {r1:r(1),r6:r(6),r24:r(24),volume:base>0?a.at(-1)[5]/base:0,vol,range:avg(a.slice(-24).map(b=>(b[2]-b[3])/b[4]))};}
function extended(ds,t){const a=Array.from({length:721},(_,i)=>ds.get(t-(721-i)*H));if(!a.every(Boolean))return null;const c=a.at(-1)[4],r=n=>c/a[720-n][4]-1,win=a.slice(-168),hi=Math.max(...win.map(b=>b[2])),lo=Math.min(...win.map(b=>b[3]));const v=n=>avg(a.slice(-n).map(b=>(b[2]-b[3])/b[4]));return [r(168),r(720),c/hi-1,c/lo-1,v(24)/Math.max(v(168),1e-9),Math.log1p(avg(a.slice(-24).map(b=>b[4]*b[5]))/Math.max(1,avg(win.map(b=>b[4]*b[5]))))];}

const markets = fs.readdirSync('input', {withFileTypes: true})
  .filter(entry => /^long-history-[0-7]$/.test(entry.name) && entry.isDirectory())
  .flatMap(entry => fs.readdirSync('input/' + entry.name))
  .filter(file => file.endsWith('-EUR-1h.jsonl.gz'))
  .map(file => file.replace('-1h.jsonl.gz', ''))
  .filter(market => !['USDC-EUR','USDT-EUR','EURC-EUR','DAI-EUR'].includes(market))
  .sort();
assert(markets.includes('BTC-EUR') && new Set(markets).size === markets.length);
const base = 'https://api.bitvavo.com/v2';
const started = Date.now();
const hour = Math.floor(started / H) * H;
const slot = Math.floor(hour / (6 * H)) * 6 * H;
const aligned = hour === slot && started - slot <= 15 * 60_000;
const failures = {};

async function get(path) {
  const response = await fetch(base + path, {signal: AbortSignal.timeout(12000)});
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

async function batched(items, fn) {
  for (let i = 0; i < items.length; i += 5) {
    await Promise.all(items.slice(i, i + 5).map(fn));
  }
}

const candles = new Map();
await batched(markets, async market => {
  try {
    const rows = await get('/' + market + '/candles?interval=1h&limit=722&end=' + slot);
    candles.set(market, new Map(rows.map(row => row.map(Number))
      .filter(row => row[0] < slot && row.every(Number.isFinite))
      .map(row => [row[0], row])));
  } catch (error) {
    failures[market] = String(error);
  }
});
const rows = [];
const btc = candles.get('BTC-EUR') ?? new Map();
const b = features(btc, slot);
const be = extended(btc, slot);
assert(b && be, 'Missing full BTC history for scoring');
for (const [market, ds] of candles) {
  const f = features(ds, slot);
  const e = extended(ds, slot);
  if (!f || !e || f.vol < 10000) continue;
  rows.push([market, f.r1,f.r6,f.r24,Math.log1p(f.volume),Math.log1p(f.vol),f.range,
    b.r1,b.r6,b.r24,b.range,f.r24-b.r24,...e,...be,e[0]-be[0],e[1]-be[1]]);
}
const D = 86400000;
const day = Math.floor(started / D) * D;
const daily = await get('/BTC-EUR/candles?interval=1d&limit=201&end=' + day);
const closes = new Map(daily.map(([t, , , , c]) => [Number(t), Number(c)]));
const priorCloses = Array.from({length: 200}, (_, i) => closes.get(day - (i + 1) * D));
assert(priorCloses.every(close => Number.isFinite(close) && close > 0), 'Incomplete BTC daily history');
const coreTarget = [20, 50, 100, 200].filter(n => priorCloses[0] > avg(priorCloses.slice(0, n))).length / 8;
const books = {};
const requested = new Set(process.env.GHOST_ALL_BOOKS === '1' ? markets : ['BTC-EUR', ...rows.map(row => row[0])]);
await batched([...requested], async market => {
  try {
    const book = await get('/' + market + '/book?depth=20');
    books[market] = {observedAt: Date.now(), bids: book.bids, asks: book.asks};
  } catch (error) {
    failures[market + ':book'] = String(error);
  }
});
assert(rows.length > 0 && books['BTC-EUR']?.asks?.length, 'No usable market data');
fs.writeFileSync('ml-shadow-snapshot.json', JSON.stringify({started, slot, aligned, markets, rows, books, failures, day, coreTarget, btcUp7d: be[0] > 0, hourlyTurnover: Object.fromEntries(rows.map(row => [row[0], Math.expm1(row[5])]))}));

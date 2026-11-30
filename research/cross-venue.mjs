import assert from 'node:assert/strict';
import fs from 'node:fs';

const pairs = ['BTC', 'ETH', 'SOL', 'XRP', 'ADA', 'DOGE', 'LINK', 'LTC'];
const venues = {
  Bitvavo: {fee: .0025, url: asset => 'https://api.bitvavo.com/v2/' + asset + '-EUR/book?depth=20',
    unpack: body => body},
  Kraken: {fee: .004, url: asset => 'https://api.kraken.com/0/public/Depth?pair=' + asset + 'EUR&count=20',
    unpack: body => { if (body.error.length) throw Error(body.error.join(', ')); return Object.values(body.result)[0]; }},
};

function fill(levels, target, byValue) {
  let units = 0, euros = 0;
  for (const [rawPrice, rawDepth] of levels) {
    const price = Number(rawPrice), depth = Number(rawDepth);
    if (!(price > 0 && depth > 0)) throw Error('Invalid order book level');
    const quantity = Math.min(depth, byValue ? (target - euros) / price : target - units);
    euros += price * quantity;
    units += quantity;
    if ((byValue ? euros : units) >= target * (1 - 1e-10)) return {euros, units};
  }
  return null;
}
assert.equal(fill([[10, 1], [20, 2]], 30, true).units, 2);
assert.equal(fill([[10, 1]], 2, false), null);

async function book(venue, asset) {
  const start = Date.now();
  const response = await fetch(venue.url(asset), {signal: AbortSignal.timeout(8000)});
  if (!response.ok) throw Error('HTTP ' + response.status);
  const data = venue.unpack(await response.json());
  if (!(data?.asks?.length && data?.bids?.length)) throw Error('Empty book');
  return {...data, start, end: Date.now()};
}

const results = [], errors = [];
for (let sample = 1; sample <= 6; sample++) {
  for (const asset of pairs) {
    const requests = await Promise.allSettled(Object.values(venues).map(venue => book(venue, asset)));
    if (requests.some(request => request.status === 'rejected')) {
      errors.push({sample, asset, error: requests.map(request => String(request.reason ?? 'ok'))});
      continue;
    }
    const books = requests.map(request => request.value);
    const windowMs = Math.max(...books.map(b => b.end)) - Math.min(...books.map(b => b.start));
    for (const [from, to] of [[0, 1], [1, 0]]) {
      const names = Object.keys(venues);
      for (const budget of [250, 1500]) {
        const buyFee = venues[names[from]].fee, sellFee = venues[names[to]].fee;
        const buy = fill(books[from].asks, budget / (1 + buyFee), true);
        const sell = buy && fill(books[to].bids, buy.units, false);
        const net = sell ? sell.euros * (1 - sellFee) - budget : null;
        results.push({sample, asset, buy: names[from], sell: names[to], budget, windowMs,
          at: new Date(Math.max(...books.map(b => b.end))).toISOString(),
          rawBps: sell ? 10000 * (sell.euros / buy.euros - 1) : null,
          net, netBps: net === null ? null : net / budget * 10000});
      }
    }
    await new Promise(resolve => setTimeout(resolve, 300));
  }
  if (sample < 6) await new Promise(resolve => setTimeout(resolve, 3500));
}

const summary = {};
for (const budget of [250, 1500]) {
  const eligible = results.filter(r => r.budget === budget && r.windowMs <= 1500 && r.net !== null);
  summary[budget] = {count: eligible.length, profitable: eligible.filter(r => r.net > 0).length,
    profitableAfterTenBps: eligible.filter(r => r.netBps > 10).length,
    best: eligible.sort((a, b) => b.net - a.net)[0] ?? null};
}
fs.writeFileSync('cross-venue-report.json', JSON.stringify({summary, results, errors}, null, 2));
console.log('CROSS_VENUE', JSON.stringify({summary, errors, rows: results.length}));
assert(Object.values(summary).every(row => row.count > 0), 'No synchronized books to evaluate');

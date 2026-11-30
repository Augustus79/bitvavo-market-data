import fs from 'node:fs';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';

const fee = .0015;
const margin = (bid, ask) => 10000 * (ask * (1 - fee) / (bid * (1 + fee)) - 1);
assert(margin(100, 100.30) < 0 && margin(100, 100.31) > 0);
const assets = ['BTC','ETH','SOL','XRP','ADA','DOGE','LINK','LTC','AVAX','DOT','UNI','AAVE','NEAR','XLM','TAO','PUMP'];
const rows = [], failures = [];
async function observe(asset, sample) {
  try {
    const response = await fetch('https://api.bitvavo.com/v2/' + asset + '-EUR/book?depth=5',
      {signal: AbortSignal.timeout(6000)});
    if (!response.ok) throw Error('HTTP ' + response.status);
    const book = await response.json();
    const [bid, bidSize] = book.bids[0].map(Number);
    const [ask, askSize] = book.asks[0].map(Number);
    if (!(ask > bid && bid > 0 && bidSize > 0 && askSize > 0)) throw Error('Invalid book');
    rows.push({asset, sample, at: Date.now(), bid, ask, bidSize, askSize,
      makerRoundTripBps: margin(bid, ask)});
  } catch (error) {
    failures.push({asset, sample, error: String(error)});
  }
}
for (let sample = 1; sample <= 12; sample++) {
  for (let i = 0; i < assets.length; i += 4) {
    await Promise.all(assets.slice(i, i + 4).map(asset => observe(asset, sample)));
  }
  if (sample < 12) await delay(3500);
}
const groups = assets.map(asset => {
  const values = rows.filter(row => row.asset === asset).map(row => row.makerRoundTripBps);
  return {asset, count: values.length,
    positive: values.filter(value => value > 0).length,
    above10: values.filter(value => value > 10).length,
    bestBps: values.length ? Math.max(...values) : null};
});
const positives = rows.filter(row => row.makerRoundTripBps > 0);
const stats = {count: rows.length, positive: positives.length,
  above10: positives.filter(row => row.makerRoundTripBps > 10).length,
  groups, failures};
fs.writeFileSync('market-making-screen.json', JSON.stringify({stats, rows}, null, 2));
console.log('MAKER_SCREEN', JSON.stringify(stats));
assert(rows.length > 0);

import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const D=86400000,start=Date.UTC(2020,0,1),end=Date.UTC(2026,10,28);
const data=new Map();
for(let i=0;i<8;i++)for(const f of fs.readdirSync('input/long-history-'+i)){if(!['BTC-EUR-1d.jsonl.gz','ETH-EUR-1d.jsonl.gz'].includes(f))continue;const raw=gunzipSync(fs.readFileSync('input/long-history-'+i+'/'+f)).toString().trim();data.set(f.replace('-1d.jsonl.gz',''),new Map(raw.split('\n').filter(Boolean).map(l=>{const b=JSON.parse(l);return [b[0],b]})));}

const from = Date.UTC(2022,0,1);
const markets = ['BTC-EUR','ETH-EUR'];
const avg = values => values.reduce((a,b) => a+b,0)/values.length;

function desired(rule, held, series, t) {
  const close = series.map(ds => ds.get(t-D)[4]);
  const average = (market, n) => avg(Array.from({length:n}, (_,i) => series[market].get(t-(i+1)*D)[4]));
  if (rule === 'buy_hold') return 0;
  if (rule === 'btc_band') {
    const ratio = close[0]/average(0,200);
    return ratio > 1.03 ? 0 : ratio < .97 ? -1 : held;
  }
  const scores = close.map((price,i) => price/series[i].get(t-91*D)[4]-1);
  const candidates = [0,1].filter(i => close[i] > average(i,200) && scores[i] > 0)
    .sort((a,b) => scores[b]-scores[a]);
  return candidates[0] ?? -1;
}

function simulate(rule, fee) {
  const series = markets.map(m => data.get(m));
  let held = -1, cash = 3000, units = 0, equity = cash, peak = cash, maxDrawdown = 0;
  let fills = 0, investedDays = 0, days = 0, prior = cash;
  const years = {};
  for (let t=from; t<end; t+=D) {
    const bars = series.map(ds => ds.get(t));
    assert(bars.every(b => b && b[1] > 0 && b[4] > 0), 'Missing daily valuation');
    if (days % 7 === 0) {
      const target = desired(rule, held, series, t);
      if (target !== held) {
        if (held >= 0) {
          cash += units * bars[held][1] * (1-fee);
          units = 0;
          fills++;
        }
        if (target >= 0) {
          units = cash / (bars[target][1] * (1+fee));
          cash = 0;
          fills++;
        }
        held = target;
      }
    }
    equity = cash + (held < 0 ? 0 : units * bars[held][4] * (1-fee));
    assert(cash >= 0 && units >= 0 && equity > 0);
    peak = Math.max(peak,equity);
    maxDrawdown = Math.max(maxDrawdown,1-equity/peak);
    const y = new Date(t).getUTCFullYear();
    years[y] ??= {start:prior,end:equity};
    years[y].end = equity;
    prior = equity;
    days++;
    investedDays += Number(held >= 0);
  }
  return {rule, fee, final:equity, annualized:100*((equity/3000)**(365.25/days)-1),
    drawdown:100*maxDrawdown, fills, investedPct:100*investedDays/days,
    annual:Object.fromEntries(Object.entries(years).map(([y,v]) => [y,100*(v.end/v.start-1)]))};
}

const fake = Array.from({length:2}, () => new Map(Array.from({length:200}, (_,i) => [-(i+1)*D,[0,0,0,0,100]])));
fake[0].set(0,[0,0,0,0,1000]);
assert.equal(desired('btc_band',-1,fake,0),-1);
assert.equal(desired('btc_band',0,fake,0),0);
assert.equal(desired('btc_eth_rotation',0,fake,0),-1);
const rows = ['buy_hold','btc_band','btc_eth_rotation'].flatMap(rule => [.004,.0075].map(fee => simulate(rule,fee)));
fs.writeFileSync('low-turnover-report.json',JSON.stringify(rows,null,2));
console.log('LOW_TURNOVER',JSON.stringify(rows));

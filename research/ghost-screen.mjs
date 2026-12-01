import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const D=86400000,start=Date.UTC(2020,0,1),end=Date.UTC(2026,10,28);
const data=new Map();
for(let i=0;i<8;i++)for(const f of fs.readdirSync('input/long-history-'+i)){if(!['BTC-EUR-1d.jsonl.gz','ETH-EUR-1d.jsonl.gz'].includes(f))continue;const raw=gunzipSync(fs.readFileSync('input/long-history-'+i+'/'+f)).toString().trim();data.set(f.replace('-1d.jsonl.gz',''),new Map(raw.split('\n').filter(Boolean).map(l=>{const b=JSON.parse(l);return [b[0],b]})));}

const from = Date.UTC(2022,0,1);
const markets = ['BTC-EUR','ETH-EUR'];
const avg = values => values.reduce((a,b) => a+b,0)/values.length;


function simulate(market, rule, fee, offset) {
  const ds = data.get(market);
  let cash = 3000, units = 0, peak = 3000, equity = 3000, dd = 0, fills = 0;
  let previous = equity, monthStart = equity;
  const monthly = {}, annual = {};
  for (let t = from, i = 0; t < end; t += D, i++) {
    const [,open,,,close] = ds.get(t);
    const closes = Array.from({length: 200}, (_, j) => ds.get(t-(j+1)*D)[4]);
    const price = closes[0];
    const held = units > 0;
    let desired = held;
    if (i % 7 === offset) {
      if (rule === 'band') {
        const ratio = price / avg(closes);
        desired = held ? ratio >= .97 : ratio > 1.03;
      }
      if (rule === 'breakout') {
        desired = held ? price >= Math.min(...closes.slice(1, 21))
                       : price > Math.max(...closes.slice(1, 81));
      }
      if (rule === 'recovery') {
        const peak20 = Math.max(...closes.slice(1,21));
        const recentRebound = price > closes[3];
        desired = held ? price >= avg(closes.slice(0,30))
                       : price > avg(closes) && price < .94*peak20 && recentRebound;
      }
      if (rule === 'shock') {
        desired = held ? price < avg(closes.slice(0, 10))
                       : price / closes[7] - 1 < -.12 && price > closes[1];
      }
      if (rule === 'quiet_trend') {
        const vol = Math.sqrt(avg(closes.slice(0,20).map((c,j)=>Math.log(c/closes[j+1])**2))*365);
        desired = held ? price > avg(closes.slice(0,60)) && vol < .95
                       : price > avg(closes) && vol < .55;
      }
      if (rule === 'sma_cross') {
        const ratio = avg(closes.slice(0, 40)) / avg(closes);
        desired = held ? ratio >= .98 : ratio > 1.02;
      }
    }
    if (desired !== held) {
      if (desired) { units = cash/(open*(1+fee)); cash = 0; }
      else { cash = units*open*(1-fee); units = 0; }
      fills++;
    }
    equity = cash + units*close*(1-fee);
    assert(equity > 0 && cash >= 0 && units >= 0);
    peak = Math.max(peak,equity);
    dd = Math.max(dd,1-equity/peak);
    const date = new Date(t).toISOString();
    const year = date.slice(0,4), month = date.slice(0,7);
    annual[year] ??= {start:previous,end:equity};
    annual[year].end = equity;
    const nextMonth = new Date(t+D).toISOString().slice(0,7);
    if (month !== nextMonth || t+D === end) {
      monthly[month] = equity/monthStart-1;
      monthStart = equity;
    }
    previous = equity;
  }
  return {annualized: 100*((equity/3000)**(365.25*D/(end-from))-1), dd:100*dd, equity, fills,
    annual:Object.fromEntries(Object.entries(annual).map(([y,v]) => [y,100*(v.end/v.start-1)])), monthly};
}

const results = [];
const median = values => [...values].sort((a,b)=>a-b)[Math.floor(values.length/2)];
for (const market of markets) for (const rule of ['band','breakout','recovery','sma_cross','shock','quiet_trend']) {
  const base = Array.from({length:7},(_,i)=>simulate(market,rule,.004,i));
  const stress = Array.from({length:7},(_,i)=>simulate(market,rule,.0075,i));
  const summary = {market,rule,base:median(base.map(r=>r.annualized)),
    stress:median(stress.map(r=>r.annualized)), minStress:Math.min(...stress.map(r=>r.annualized)),
    maxDD:Math.max(...base.map(r=>r.dd)), fills:median(base.map(r=>r.fills)),
    annual:Array.from({length:5},(_,i)=>median(base.map(r=>r.annual[2022+i])))};
  summary.pass = summary.stress >= 5 && summary.minStress > 0 && summary.maxDD <= 45 &&
    summary.fills >= 10 && summary.annual.filter(r=>r>0).length >= 3;
  results.push({summary,base,stress});
}
assert(results.length === 12);
assert(Math.abs(results[0].base[0].equity-5202.374815662917)<1e-6);
fs.writeFileSync('ghost-screen.json',JSON.stringify(results,null,2));
console.log('GHOST_SCREEN',JSON.stringify(results.map(r=>r.summary)));

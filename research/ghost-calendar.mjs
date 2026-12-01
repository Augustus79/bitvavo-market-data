import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const D=86400000,start=Date.UTC(2020,0,1),end=Date.UTC(2026,10,28);
const data=new Map();
for(let i=0;i<8;i++)for(const f of fs.readdirSync('input/long-history-'+i)){if(!['BTC-EUR-1d.jsonl.gz','ETH-EUR-1d.jsonl.gz'].includes(f))continue;const raw=gunzipSync(fs.readFileSync('input/long-history-'+i+'/'+f)).toString().trim();data.set(f.replace('-1d.jsonl.gz',''),new Map(raw.split('\n').filter(Boolean).map(l=>{const b=JSON.parse(l);return [b[0],b]})));}

const from = Date.UTC(2022,0,1);
const markets = ['BTC-EUR','ETH-EUR'];

function simulate(market, mode, cost) {
  let cash=3000, units=0, equity=3000, peak=equity, dd=0, fills=0;
  const years={};
  const series=data.get(market);
  for(let t=from;t<end;t+=D) {
    const [,open,,,close]=series.get(t);
    const date=new Date(t), weekday=date.getUTCDay();
    const held=units>0, weekend=weekday===0||weekday===6;
    const eligible=mode==='weekend' ? weekend : !weekend;
    const year=date.getUTCFullYear();
    years[year]??={start:equity,end:equity};
    if(held!==eligible) {
      if(eligible) {units=cash/(open*(1+cost));cash=0;}
      else {cash=units*open*(1-cost);units=0;}
      fills++;
    }
    equity=cash+units*close*(1-cost);
    assert(equity>0);
    peak=Math.max(peak,equity);
    dd=Math.max(dd,1-equity/peak);
    years[year].end=equity;
  }
  return {market,mode,cost,fills,equity,annualized:100*((equity/3000)**(365.25*D/(end-from))-1),
    dd:100*dd,yearly:Object.fromEntries(Object.entries(years).map(([y,v])=>[y,100*(v.end/v.start-1)]))};
}
const results=markets.flatMap(m=>['weekend','weekday'].flatMap(mode=>[0,.004,.0075].map(cost=>simulate(m,mode,cost))));
assert(results.length===12);
fs.writeFileSync('ghost-calendar.json',JSON.stringify(results,null,2));
console.log('CALENDAR',JSON.stringify(results));

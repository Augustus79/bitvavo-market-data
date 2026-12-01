import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';

const day = 86400000, start = Date.UTC(2022,0,1), end = Date.UTC(2026,10,28);
const markets = new Map();
for (let i=0;i<8;i++) {
  const dir = 'input/long-history-'+i;
  for (const name of fs.readdirSync(dir)) {
    if (!name.endsWith('-EUR-1d.jsonl.gz') || /^(USDC|USDT|EURC|DAI|EURT)-/.test(name)) continue;
    const rows = gunzipSync(fs.readFileSync(dir+'/'+name)).toString().trim().split('\n').filter(Boolean).map(JSON.parse);
    markets.set(name.split('-')[0],new Map(rows.map(row=>[row[0],row])));
  }
}
const btc = markets.get('BTC');
const signals = new Map();
for (let t=start;t<end;t+=day) {
  let up=0,n=0;
  for (const ds of markets.values()) {
    if (ds===btc) continue;
    const prior = Array.from({length:31},(_,i)=>ds.get(t-(i+1)*day));
    if (!prior.every(b=>b && b[4]>0)) continue;
    const volume = prior.slice(0,7).reduce((sum,b)=>sum+b[4]*b[5],0)/7;
    if (volume<25000) continue;
    n++;
    up+=Number(prior[0][4]>prior[30][4]);
  }
  signals.set(t,{n, breadth:n>=20?up/n:null});
}
function simulate(rule, fee, offset) {
  let cash=3000, units=0, peak=3000, dd=0, trades=0, equity=3000;
  const years={};
  for(let t=start,i=0;t<end;t+=day,i++) {
    const [,open,,,close]=btc.get(t), b=signals.get(t).breadth;
    const prev=equity;
    if(i%7===offset && b!==null) {
      const held=units>0;
      const wanted=rule==='confirmation' ? (held ? b>=.40 : b>=.65)
            : (held ? b<.55 : b<=.20);
      if(wanted!==held) {
        if(wanted) {units=cash/(open*(1+fee));cash=0;}
        else {cash=units*open*(1-fee);units=0;}
        trades++;
      }
    }
    equity=cash+units*close*(1-fee);
    assert(equity>0);
    peak=Math.max(peak,equity);
    dd=Math.max(dd,1-equity/peak);
    const y=new Date(t).getUTCFullYear();
    years[y]??={start:prev};
    years[y].end=equity;
  }
  return {rule, fee,offset,trades,annualized:100*((equity/3000)**(365.25*day/(end-start))-1),
    dd:100*dd, years:Object.fromEntries(Object.entries(years).map(([y,v])=>[y,100*(v.end/v.start-1)]))};
}
const rows=['confirmation','extreme_pessimism'].flatMap(rule=>[.004,.0075].flatMap(fee=>
  Array.from({length:7},(_,offset)=>simulate(rule,fee,offset))));
const coverage=[...signals.values()].filter(s=>s.breadth!==null).length;
assert(coverage>1000);
fs.writeFileSync('ghost-breadth.json',JSON.stringify({coverage,rows},null,2));
console.log('BREADTH',JSON.stringify({coverage,rows}));

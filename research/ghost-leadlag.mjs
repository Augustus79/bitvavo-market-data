import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const H=3600000, start=Date.UTC(2022,0,1), end=Date.UTC(2026,10,28);
const data={};
for(let i=0;i<8;i++) for(const asset of ['BTC','ETH']) {
  const path='input/long-history-'+i+'/'+asset+'-EUR-1h.jsonl.gz';
  if(fs.existsSync(path)) data[asset]=new Map(gunzipSync(fs.readFileSync(path)).toString().trim()
    .split('\n').map(line=>{const b=JSON.parse(line); return [b[0],b]}));
}
const ret=(asset,t,n)=>{
  const book=data[asset];
  const a=book.get(t-H)?.[4], b=book.get(t-(n+1)*H)?.[4];
  return a>0 && b>0 ? a/b-1 : NaN;
};
function simulate(window, move, hold, cost, requireLag) {
  let cash=3000, units=0, peak=cash, equity=cash, dd=0, entry=0, last=0, n=0, gaps=0;
  const years={};
  for(let t=start;t<end;t+=H) {
    const candle=data.ETH.get(t), previous=equity;
    if(candle?.[1]>0 && candle[5]>0) {
      if(units && t-entry>=hold*H) {cash=units*candle[1]*(1-cost);units=0;}
      const btc=ret('BTC',t,window), eth=ret('ETH',t,window);
      if(!units && t+hold*H<end && btc>=move && Number.isFinite(eth) && (!requireLag || eth<=btc/2)) {
        units=cash/(candle[1]*(1+cost));cash=0;entry=t;n++;
      }
      last=candle[4];
    } else if(units) gaps++;
    equity=cash+units*last*(1-cost);
    assert(equity>0);
    peak=Math.max(peak,equity); dd=Math.max(dd,1-equity/peak);
    const y=new Date(t).getUTCFullYear();
    years[y]??={start:previous};years[y].end=equity;
  }
  return {window,move,hold,cost,requireLag,n,gaps,annualized:100*((equity/3000)**(365.25*24*H/(end-start))-1),
    dd:100*dd,years:Object.fromEntries(Object.entries(years).map(([y,v])=>[y,100*(v.end/v.start-1)]))};
}
assert(data.BTC?.size>10000 && data.ETH?.size>10000);
const rows=[];
for(const [window,move,hold] of [[4,.02,12],[12,.035,24],[24,.05,48]]) {
  for(const cost of [.004,.0075]) for(const lag of [true,false]) rows.push(simulate(window,move,hold,cost,lag));
}
fs.writeFileSync('ghost-leadlag.json',JSON.stringify(rows,null,2));
console.log('LEADLAG',JSON.stringify(rows));

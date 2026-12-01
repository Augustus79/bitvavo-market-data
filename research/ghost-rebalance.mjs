import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const D=86400000,start=Date.UTC(2020,0,1),end=Date.UTC(2026,10,28);
const data=new Map();
for(let i=0;i<8;i++)for(const f of fs.readdirSync('input/long-history-'+i)){if(!['BTC-EUR-1d.jsonl.gz','ETH-EUR-1d.jsonl.gz'].includes(f))continue;const raw=gunzipSync(fs.readFileSync('input/long-history-'+i+'/'+f)).toString().trim();data.set(f.replace('-1d.jsonl.gz',''),new Map(raw.split('\n').filter(Boolean).map(l=>{const b=JSON.parse(l);return [b[0],b]})));}

const from = Date.UTC(2022,0,1);
const markets = ['BTC-EUR','ETH-EUR'];

function simulate(mode,fee,offset) {
  let cash=3000, qty=[0,0], equity=cash, peak=cash, dd=0, orders=0;
  let turnover=0;
  const years={};
  const series=markets.map(m=>data.get(m));
  for(let t=from;t<end;t+=D) {
    const bars=series.map(m=>m.get(t));
    assert(bars.every(b=>b && b[1]>0 && b[4]>0));
    const date=new Date(t), y=date.getUTCFullYear(), d=date.getUTCDate();
    const open=bars.map(b=>b[1]);
    const old=equity;
    if(t===from || (d===offset && mode!=='hold' && (mode==='monthly' || date.getUTCMonth()%3===0))) {
      const values=qty.map((q,i)=>q*open[i]);
      const total=cash+values[0]+values[1];
      if(t===from || Math.abs(values[0]/total-.5)>=.05) {
        for(let i=0;i<2;i++) {
          const amount=values[i]-total/2;
          if(amount<=0) continue;
          qty[i]-=amount/open[i];cash+=amount*(1-fee);orders++;turnover+=amount;
        }
        for(let i=0;i<2;i++) {
          const amount=Math.max(0,total/2-qty[i]*open[i]);
          const spend=Math.min(amount*(1+fee),cash);
          if(spend<1e-8) continue;
          qty[i]+=spend/(open[i]*(1+fee));cash-=spend;orders++;turnover+=spend/(1+fee);
        }
      }
    }
    equity=cash+qty.reduce((v,q,i)=>v+q*bars[i][4]*(1-fee),0);
    assert(equity>0&&cash>=0&&qty.every(q=>q>=0));
    peak=Math.max(peak,equity);dd=Math.max(dd,1-equity/peak);
    years[y]??={start:old};years[y].end=equity;
  }
  return {mode,fee,offset,annualized:100*((equity/3000)**(365.25*D/(end-from))-1),
    dd:100*dd,orders,turnover,years:Object.fromEntries(Object.entries(years).map(([y,v])=>[y,100*(v.end/v.start-1)]))};
}
const rows=[.004,.0075].flatMap(fee=>['hold','monthly','quarterly'].flatMap(mode=>
  (mode==='hold'?[1]:[1,8,15,22]).map(offset=>simulate(mode,fee,offset))));
assert(rows.length===18);
fs.writeFileSync('ghost-rebalance.json',JSON.stringify(rows,null,2));
console.log('REBALANCE',JSON.stringify(rows));

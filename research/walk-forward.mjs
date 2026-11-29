import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const D=86400000, start=Date.UTC(2020,0,1), end=Date.UTC(2026,10,28), fee=.003;
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
function buy(cash,price){return cash/(price*(1+fee));}
function sell(q,price){return q*price*(1-fee);}
assert.ok(Math.abs(sell(buy(100,10),10)-100*(1-fee)/(1+fee))<1e-10);
const data=new Map();
for(let i=0;i<8;i++){const dir='input/long-history-'+i;for(const f of fs.readdirSync(dir).filter(f=>f.endsWith('-EUR-1d.jsonl.gz'))){const raw=gunzipSync(fs.readFileSync(dir+'/'+f)).toString().trim();if(!raw)continue;const m=f.replace('-1d.jsonl.gz','');assert(!data.has(m));data.set(m,new Map(raw.split('\n').map(l=>{const b=JSON.parse(l);return [b[0],b]})));}}
assert(data.has('BTC-EUR'));
const names=[...data.keys()].filter(m=>!['USDC-EUR','USDT-EUR','EURC-EUR','DAI-EUR'].includes(m)),features=new Map();
function feature(ds,t){const a=Array.from({length:101},(_,i)=>ds.get(t-(101-i)*D));const last=a.at(-1);if(!last)return null;const ma=n=>{const x=a.slice(-n);return x.every(Boolean)?mean(x.map(b=>b[4])):null};const mom=n=>a[100-n]?last[4]/a[100-n][4]-1:null;const v=a.slice(-30);const vol=v.every(Boolean)?mean(v.map(b=>b[4]*b[5])):0;const r=v.slice(1).map((b,i)=>b&&v[i]?Math.log(b[4]/v[i][4]):null);return {c:last[4],ma50:ma(50),ma100:ma(100),mom30:mom(30),mom90:mom(90),vol,risk:r.every(x=>x!==null)?Math.sqrt(mean(r.map(x=>x*x))):null};}
const fake=new Map(Array.from({length:101},(_,i)=>[start+i*D,[start+i*D,1,1,1,1,1]]));assert.equal(feature(fake,start+101*D).mom90,0);fake.set(start+101*D,[start+101*D,100,100,100,100,1]);assert.equal(feature(fake,start+101*D).c,1);
for(const m of names){const f=new Map();features.set(m,f);for(let t=start+101*D;t<end;t+=D){const x=feature(data.get(m),t);if(x)f.set(t,x);}}
function simulate(c,from,to){let cash=900,pos=new Map(),peak=900,last=900,dd=0,stale=0,entries=0,exits=0,exposure=0,days=0,returns=[];
for(let t=from;t<to;t+=D){const b=features.get('BTC-EUR').get(t),riskOn=!c.filter||Boolean(b?.['ma'+c.ma]&&b.c>b['ma'+c.ma]);let targets=[...pos.keys()];if(!riskOn)targets=[];else if(c.kind==='btc')targets=['BTC-EUR'];else if(c.kind==='cash')targets=[];else if(days%c.interval===0){targets=names.map(m=>({m,f:features.get(m).get(t)})).filter(({f})=>f&&f['ma'+c.ma]&&f.c>f['ma'+c.ma]&&f['mom'+c.mom]>0&&f.vol>=250000&&(!c.relative||(b?.['mom'+c.mom]!=null&&f['mom'+c.mom]>b['mom'+c.mom]))&&(!c.weighted||f.risk>0)).sort((a,b)=>(b.f['mom'+c.mom]-a.f['mom'+c.mom])||a.m.localeCompare(b.m)).slice(0,c.k).map(x=>x.m);}
for(const [m,p] of pos){const q=data.get(m).get(t);if(!targets.includes(m)&&q){cash+=sell(p.qty,q[1]);pos.delete(m);exits++;}}
const eq=cash+[...pos].reduce((s,[m,p])=>s+p.qty*(data.get(m).get(t)?.[1]??p.mark),0);
const weights=targets.map(m=>c.weighted?1/(features.get(m).get(t)?.risk||1):1),sum=weights.reduce((a,b)=>a+b,0);
for(let i=0;i<targets.length;i++){const m=targets[i],q=data.get(m).get(t);if(pos.has(m)||pos.size>=c.k||!q)continue;const amount=Math.min(cash,eq/c.k*(c.weighted?Math.min(2,weights[i]*targets.length/sum):1));if(amount<10)continue;cash-=amount;pos.set(m,{qty:buy(amount,q[1]),mark:q[1]});entries++;}
for(const [m,p] of pos){const q=data.get(m).get(t);if(q)p.mark=q[4];else stale++;}
const equity=cash+[...pos.values()].reduce((s,p)=>s+sell(p.qty,p.mark),0);assert(cash>=-1e-8&&pos.size<=c.k&&Number.isFinite(equity));peak=Math.max(peak,equity);dd=Math.max(dd,1-equity/peak);returns.push(equity/last-1);last=equity;exposure+=1-cash/equity;days++;}
const mu=mean(returns),sd=Math.sqrt(mean(returns.map(r=>(r-mu)**2)));return {returnPct:100*(last/900-1),drawdownPct:100*dd,sharpe:sd?mu/sd*Math.sqrt(365):null,entries,exits,stale,exposurePct:100*exposure/days};}
const cash={kind:'cash',k:1,filter:false},btc={kind:'btc',k:1,filter:false},timed={kind:'btc',k:1,filter:true,ma:50};const configs=[];
for(const ma of [50,100])for(const mom of [30,90])for(const interval of [7,14])for(const k of [3,5])for(const relative of [false,true])for(const weighted of [false,true])for(const filter of [false,true])configs.push({kind:'rotation',ma,mom,interval,k,relative,weighted,filter});
const folds=[];for(let year=2022;year<=2026;year++){const from=Date.UTC(year,0,1),to=Math.min(end,Date.UTC(year+1,0,1)),trainFrom=Math.max(start+101*D,Date.UTC(year-2,0,1));const ranked=configs.map(c=>({c,r:simulate(c,trainFrom,from)})).filter(x=>x.r.entries>=10&&x.r.stale===0&&x.r.returnPct>0).sort((a,b)=>(b.r.sharpe??-Infinity)-(a.r.sharpe??-Infinity));const chosen=ranked[0];folds.push({year,trainFrom,from,to,eligible:ranked.length,chosen:chosen??null,test:simulate(chosen?.c??cash,from,to),cash:simulate(cash,from,to),btc:simulate(btc,from,to),btcTimed:simulate(timed,from,to)});}
const report={markets:names.length,configs:configs.length,folds,note:'Retrospective walk-forward; current listed universe only; independent yearly resets, no full rebalance, stale marks flagged; daily EUR only; 0.3% each side; cash fallback if no eligible strategy.'};fs.writeFileSync('walk-forward-report.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));

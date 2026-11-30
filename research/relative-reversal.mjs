import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const H=3600000, split=Date.UTC(2025,0,1), end=Date.UTC(2026,10,28), cost=.006;
const data=new Map();
for(let i=0;i<8;i++)for(const f of fs.readdirSync('input/long-history-'+i)){if(!f.endsWith('-EUR-1h.jsonl.gz'))continue;const raw=gunzipSync(fs.readFileSync('input/long-history-'+i+'/'+f)).toString().trim();if(raw)data.set(f.replace('-1h.jsonl.gz',''),new Map(raw.split('\n').map(l=>{const b=JSON.parse(l);return [b[0],b]})));}
assert(data.has('BTC-EUR'));
const avg=a=>a.reduce((s,x)=>s+x,0)/a.length;
function features(ds,t){const a=Array.from({length:48},(_,i)=>ds.get(t-(48-i)*H));if(!a.every(Boolean))return null;const c=a.at(-1)[4],r=n=>c/a[47-n][4]-1,vol=avg(a.slice(-24).map(b=>b[4]*b[5])),base=avg(a.slice(-25,-1).map(b=>b[5]));return {r1:r(1),r6:r(6),r24:r(24),volume:base>0?a.at(-1)[5]/base:0,vol,range:avg(a.slice(-24).map(b=>(b[2]-b[3])/b[4]))};}
function outcome(ds,t,h){const a=Array.from({length:h},(_,i)=>ds.get(t+i*H));if(!a.every(Boolean))return null;const p=a[0][1];return {net:a.at(-1)[4]/p*(1-cost/2)/(1+cost/2)-1,up:Math.max(...a.map(b=>b[2]))/p-1,down:Math.min(...a.map(b=>b[3]))/p-1};}
const fake=new Map(Array.from({length:50},(_,i)=>[i*H,[i*H,10,10,10,10,1]]));assert.equal(features(fake,48*H).r24,0);fake.set(48*H,[48*H,10,20,9,11,1]);assert.equal(features(fake,48*H).r1,0);assert.equal(outcome(fake,48*H,1).up,1);assert.equal(outcome(fake,49*H,2),null);
const rules={all:f=>true,acceleration:f=>f.r6>.02&&f.volume>2,breakout:f=>f.r24>.05&&f.volume>2,rebound:f=>f.r24<-.05&&f.r1>.01,compression:f=>f.range<.015&&f.volume>2,relative:f=>f.r24-f.btc>.03,relativeVolume:f=>f.r24-f.btc>.03&&f.volume>2};

function barrier(ds,t,h,tp,sl){const a=Array.from({length:h},(_,i)=>ds.get(t+i*H));if(!a.every(Boolean))return null;const p=a[0][1],hi=p*(1+tp),lo=p*(1-sl);let exit=a.at(-1)[4],kind='timeout',ambiguous=false,exitTime=t+h*H;for(const b of a){if(b[1]<=lo){exit=b[1];kind='stop';exitTime=b[0]+H;break;}if(b[1]>=hi){exit=hi;kind='target';exitTime=b[0]+H;break;}if(b[3]<=lo){ambiguous=b[2]>=hi;exit=lo;kind='stop';exitTime=b[0]+H;break;}if(b[2]>=hi){exit=hi;kind='target';exitTime=b[0]+H;break;}}return {net:exit/p*(1-cost/2)/(1+cost/2)-1,kind,ambiguous,exitTime};}
assert.equal(barrier(fake,48*H,1,.05,.05).kind,'stop');assert.equal(barrier(fake,48*H,1,.05,.05).ambiguous,true);


function extended(ds,t){const a=Array.from({length:721},(_,i)=>ds.get(t-(721-i)*H));if(!a.every(Boolean))return null;const c=a.at(-1)[4],r=n=>c/a[720-n][4]-1,win=a.slice(-168),hi=Math.max(...win.map(b=>b[2])),lo=Math.min(...win.map(b=>b[3]));const v=n=>avg(a.slice(-n).map(b=>(b[2]-b[3])/b[4]));return [r(168),r(720),c/hi-1,c/lo-1,v(24)/Math.max(v(168),1e-9),Math.log1p(avg(a.slice(-24).map(b=>b[4]*b[5]))/Math.max(1,avg(win.map(b=>b[4]*b[5]))))];}

const results=[];const groups=new Map();
for(const [m,ds] of data){
 if(m==='BTC-EUR'||['USDC-EUR','USDT-EUR','EURC-EUR','DAI-EUR'].includes(m))continue;
 for(const ref of ['BTC-EUR','ETH-EUR']){
  if(m===ref||!data.has(ref))continue;
  const rs=data.get(ref);
  for(const t of ds.keys()){
   if(t%(24*H)!==0||t+72*H>end||t<Date.UTC(2022,0,1))continue;
   const f=features(ds,t);if(!f||f.vol<10000)continue;
   const a=[],b=[];for(let i=30;i>=0;i--){const x=ds.get(t-H-i*24*H),y=rs.get(t-H-i*24*H);if(!x||!y)break;a.push(Math.log(x[4]));b.push(Math.log(y[4]));}if(a.length!==31)continue;
   const x=a.slice(1).map((v,i)=>v-a[i]),y=b.slice(1).map((v,i)=>v-b[i]);const mx=avg(x.slice(0,-1)),my=avg(y.slice(0,-1));const cov=avg(x.slice(0,-1).map((v,i)=>(v-mx)*(y[i]-my))),vx=avg(x.slice(0,-1).map(v=>(v-mx)**2)),vy=avg(y.slice(0,-1).map(v=>(v-my)**2));if(vx<=0||vy<=0)continue;
   const corr=cov/Math.sqrt(vx*vy),beta=cov/vy;if(corr<.6)continue;
   const residual=x.map((v,i)=>v-beta*y[i]),mu=avg(residual.slice(0,-1)),sd=Math.sqrt(avg(residual.slice(0,-1).map(v=>(v-mu)**2)));if(sd<=0)continue;const z=(residual.at(-1)-mu)/sd;
   for(const threshold of [1.5,2,2.5])if(z<=-threshold)for(const h of [24,72]){const o=outcome(ds,t,h);const k=JSON.stringify([ref,threshold,h,new Date(t).getUTCFullYear()]);if(!groups.has(k))groups.set(k,{n:0,missing:0,sum:0,wins:0});const g=groups.get(k);if(!o){g.missing++;continue;}g.n++;g.sum+=o.net;g.wins+=o.net>0?1:0;}
  }
 }
}
for(const [k,g] of groups){const [ref,threshold,h,year]=JSON.parse(k);results.push({ref,threshold,h,year,n:g.n,missing:g.missing,meanPct:g.n?100*g.sum/g.n:null,winPct:g.n?100*g.wins/g.n:null});}
const report={results,note:'Long-only relative residual reversal; 30 daily returns, beta and correlation fitted excluding latest return, correlation >=0.6, 0.6% costs, fixed holding horizon, missing outcomes counted separately, overlapping observations and survivor universe; exploratory.'};fs.writeFileSync('relative-reversal-report.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));

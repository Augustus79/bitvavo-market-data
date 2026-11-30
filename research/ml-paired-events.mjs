import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
const H=3600000, split=Date.UTC(2025,0,1), end=Date.UTC(2026,10,28), cost=.006;
const data=new Map();
for(let i=0;i<8;i++)for(const f of fs.readdirSync('input/long-history-'+i)){if(!/-((EUR)|(USDC))-1h\.jsonl\.gz$/.test(f))continue;const raw=gunzipSync(fs.readFileSync('input/long-history-'+i+'/'+f)).toString().trim();if(raw)data.set(f.replace('-1h.jsonl.gz',''),new Map(raw.split('\n').map(l=>{const b=JSON.parse(l);return [b[0],b]})));}
assert(data.has('BTC-EUR'));
const avg=a=>a.reduce((s,x)=>s+x,0)/a.length;
function features(ds,t){const a=Array.from({length:48},(_,i)=>ds.get(t-(48-i)*H));if(!a.every(Boolean))return null;const c=a.at(-1)[4],r=n=>c/a[47-n][4]-1,vol=avg(a.slice(-24).map(b=>b[4]*b[5])),base=avg(a.slice(-25,-1).map(b=>b[5]));return {r1:r(1),r6:r(6),r24:r(24),volume:base>0?a.at(-1)[5]/base:0,vol,range:avg(a.slice(-24).map(b=>(b[2]-b[3])/b[4]))};}
function outcome(ds,t,h){const a=Array.from({length:h},(_,i)=>ds.get(t+i*H));if(!a.every(Boolean))return null;const p=a[0][1];return {net:a.at(-1)[4]/p*(1-cost/2)/(1+cost/2)-1,up:Math.max(...a.map(b=>b[2]))/p-1,down:Math.min(...a.map(b=>b[3]))/p-1};}
const fake=new Map(Array.from({length:50},(_,i)=>[i*H,[i*H,10,10,10,10,1]]));assert.equal(features(fake,48*H).r24,0);fake.set(48*H,[48*H,10,20,9,11,1]);assert.equal(features(fake,48*H).r1,0);assert.equal(outcome(fake,48*H,1).up,1);assert.equal(outcome(fake,49*H,2),null);
const rules={all:f=>true,acceleration:f=>f.r6>.02&&f.volume>2,breakout:f=>f.r24>.05&&f.volume>2,rebound:f=>f.r24<-.05&&f.r1>.01,compression:f=>f.range<.015&&f.volume>2,relative:f=>f.r24-f.btc>.03,relativeVolume:f=>f.r24-f.btc>.03&&f.volume>2};

function barrier(ds,t,h,tp,sl){const a=Array.from({length:h},(_,i)=>ds.get(t+i*H));if(!a.every(Boolean))return null;const p=a[0][1],hi=p*(1+tp),lo=p*(1-sl);let exit=a.at(-1)[4],kind='timeout',ambiguous=false,exitTime=t+h*H;for(const b of a){if(b[1]<=lo){exit=b[1];kind='stop';exitTime=b[0]+H;break;}if(b[1]>=hi){exit=hi;kind='target';exitTime=b[0]+H;break;}if(b[3]<=lo){ambiguous=b[2]>=hi;exit=lo;kind='stop';exitTime=b[0]+H;break;}if(b[2]>=hi){exit=hi;kind='target';exitTime=b[0]+H;break;}}return {net:exit/p*(1-cost/2)/(1+cost/2)-1,kind,ambiguous,exitTime};}
assert.equal(barrier(fake,48*H,1,.05,.05).kind,'stop');assert.equal(barrier(fake,48*H,1,.05,.05).ambiguous,true);


function extended(ds,t){const a=Array.from({length:721},(_,i)=>ds.get(t-(721-i)*H));if(!a.every(Boolean))return null;const c=a.at(-1)[4],r=n=>c/a[720-n][4]-1,win=a.slice(-168),hi=Math.max(...win.map(b=>b[2])),lo=Math.min(...win.map(b=>b[3]));const v=n=>avg(a.slice(-n).map(b=>(b[2]-b[3])/b[4]));return [r(168),r(720),c/hi-1,c/lo-1,v(24)/Math.max(v(168),1e-9),Math.log1p(avg(a.slice(-24).map(b=>b[4]*b[5]))/Math.max(1,avg(win.map(b=>b[4]*b[5]))))];}

const rows=[];const cache=new Map();const fx=data.get('USDC-EUR');assert(fx,'USDC-EUR hourly conversion required');
for(const [m,ds] of data){if(!m.endsWith('-EUR')||['USDC-EUR','USDT-EUR','EURC-EUR','DAI-EUR'].includes(m))continue;const us=data.get(m.replace(/-EUR$/,'-USDC'));if(!us)continue;for(const t of ds.keys()){if(t%(6*H)!==0||t+72*H>end)continue;const f=features(ds,t),b=features(data.get('BTC-EUR'),t);if(!f||!b||f.vol<10000)continue;const o=barrier(ds,t,72,.1,.05),u=barrier(us,t,72,.1,.05);if(!o||!u)continue;const e=extended(ds,t);if(!cache.has(t))cache.set(t,extended(data.get('BTC-EUR'),t));const be=cache.get(t);if(!e||!be)continue;const x=fx.get(t),z=fx.get(u.exitTime-H);if(!x||!z)continue;const ur=(1+u.net)*z[4]/x[1]-1;rows.push([t,m,f.r1,f.r6,f.r24,Math.log1p(f.volume),Math.log1p(f.vol),f.range,b.r1,b.r6,b.r24,b.range,f.r24-b.r24,...e,...be,e[0]-be[0],e[1]-be[1],o.net,ur]);}}
fs.writeFileSync('paired-events.json',JSON.stringify(rows));console.log('Paired rows',rows.length);

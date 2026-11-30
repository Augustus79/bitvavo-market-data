import json, heapq
import numpy as np
from datetime import datetime, timezone
from sklearn.ensemble import HistGradientBoostingRegressor
rows=json.load(open('ml-events.json'))
t=np.array([r[0] for r in rows],dtype=np.int64)
m=np.array([r[1] for r in rows])
X=np.array([r[2:-2] for r in rows],dtype=float)
y=np.array([r[-2] for r in rows],dtype=float)
exit_t=np.array([r[-1] for r in rows],dtype=np.int64)
H=3600000
assert np.isfinite(X).all() and np.isfinite(y).all() and np.all(exit_t>t) and np.all(exit_t<=t+72*H)
def date(year): return int(datetime(year,1,1,tzinfo=timezone.utc).timestamp()*1000)
end=int(datetime(2026,11,28,tzinfo=timezone.utc).timestamp()*1000)
signals={.01:[],.05:[]}
for year in range(2022,2027):
    train=t+72*H<=date(year-1)
    val=(t>=date(year-1))&(t+72*H<=date(year))
    test=(t>=date(year))&(t+72*H<=date(year+1))
    if min(train.sum(),val.sum(),test.sum())<500: continue
    model=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,min_samples_leaf=100,l2_regularization=1,random_state=42)
    model.fit(X[train],y[train])
    pv,pt=model.predict(X[val]),model.predict(X[test])
    idx=np.flatnonzero(test)
    for f in signals:
        threshold=np.quantile(pv,1-f)
        signals[f].extend((int(t[i]),str(m[i]),float(score),float(y[i]),int(exit_t[i])) for i,score in zip(idx,pt) if score>=threshold)
for f in signals: signals[f].sort(key=lambda r:(r[0],-r[2],r[1]))

import gzip,glob
prices={}
for path in glob.glob('input/long-history-*/*-EUR-1h.jsonl.gz'):
    market=path.split('/')[-1].replace('-1h.jsonl.gz','')
    with gzip.open(path,'rt') as f:
        prices[market]={int(b[0]):b for b in map(json.loads,f)}
def sim(events,capital,limit,allocation,cost,slippage):
    cash=capital; active={}; peak=capital; dd=0.; trades=0; missing=0; monthly={}; bytime={}; ledger=[]
    for event in events: bytime.setdefault(event[0],[]).append(event)
    for ts in range(date(2022),end,H):
        for market,(stake,ret,e,p) in list(active.items()):
            if e<=ts:
                pnl=stake*ret; cash+=stake+pnl; del active[market]
                ledger.append(dict(market=market,exit=e,pnl=pnl,stake=stake))
                month=datetime.fromtimestamp(e/1000,timezone.utc).strftime('%Y-%m')
                monthly[month]=monthly.get(month,0)+pnl
        eq=cash
        for market,(stake,ret,e,p) in active.items():
            b=prices[market].get(ts-H)
            if b is None: missing+=1; raise ValueError('missing mark')
            eq+=stake*b[4]/p*(1-cost/2)/(1+cost/2)*(1-slippage)**2
        peak=max(peak,eq); dd=max(dd,1-eq/peak)
        for _,market,score,ret,e in bytime.get(ts,[]):
            if market in active or len(active)>=limit: continue
            stake=min(cash,eq*allocation)
            if stake<10: continue
            p=prices[market][ts][1]
            adjusted=(1+ret)*(1-cost/2)/(1+cost/2)/(.997/1.003)*(1-slippage)**2-1
            cash-=stake; active[market]=(stake,adjusted,e,p); trades+=1
            assert cash>=-1e-8
    for market,(stake,ret,e,p) in active.items():
        assert e<=end
        pnl=stake*ret; cash+=stake+pnl
        ledger.append(dict(market=market,exit=e,pnl=pnl,stake=stake))
        month=datetime.fromtimestamp(e/1000,timezone.utc).strftime('%Y-%m')
        monthly[month]=monthly.get(month,0)+pnl
    peak=max(peak,cash); dd=max(dd,1-cash/peak)
    return dict(final=cash,cagrPct=100*((cash/capital)**(365.25*24*H/(end-date(2022)))-1),hourlyDrawdownPct=100*dd,trades=trades,missing=missing,monthly=monthly,ledger=ledger)

r=sim(signals[.01],3000,2,.5,.006,.001)
ledger=r.pop('ledger')
from collections import defaultdict
groups=defaultdict(list)
for z in ledger: groups[z['market']].append(z)
markets=sorted([dict(market=k,n=len(v),pnl=sum(z['pnl'] for z in v),meanReturnPct=100*np.mean([z['pnl']/z['stake'] for z in v])) for k,v in groups.items()],key=lambda x:-x['pnl'])
years={}
for z in ledger:
    yr=str(datetime.fromtimestamp(z['exit']/1000,timezone.utc).year)
    years[yr]=years.get(yr,0)+z['pnl']
assert abs(sum(z['pnl'] for z in ledger)-(r['final']-3000))<1e-6
sensitivity=[]
for k in [1,3,5]:
    excluded=[z['market'] for z in markets[:k]]
    v=sim([e for e in signals[.01] if e[1] not in excluded],3000,2,.5,.006,.001)
    v.pop('ledger')
    sensitivity.append(dict(excluded=excluded,**v))
report=dict(baseline=r,markets=markets,years=years,sensitivity=sensitivity,note='Exclusions chosen retrospectively as concentration stress, not new strategy; hourly marks; same fixed model.')
json.dump(report,open('ml-concentration-report.json','w'),indent=2)
print(json.dumps(report,indent=2))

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
def sim(events,capital,limit,allocation,cost,compound):
    cash=capital; active={}; heap=[]; booked=0.; peak=capital; dd=0.; trades=0; wins=0; skipped=0; monthly={}; seq=0
    def settle(now):
        nonlocal cash,booked,peak,dd,wins
        while heap and heap[0][0]<=now:
            e,_,market,stake,ret=heapq.heappop(heap)
            del active[market]
            pnl=stake*ret; cash+=stake+pnl; booked+=pnl; wins+=int(pnl>0)
            month=datetime.fromtimestamp(e/1000,timezone.utc).strftime('%Y-%m')
            monthly[month]=monthly.get(month,0)+pnl
            eq=cash+sum(active.values()); peak=max(peak,eq); dd=max(dd,1-eq/peak)
    for ts,market,score,ret,e in events:
        settle(ts)
        eq=cash+sum(active.values())
        stake=min(cash,(eq if compound else capital)*allocation)
        if market in active or len(active)>=limit or stake<10:
            skipped+=1; continue
        adjusted=(1+ret)*(1-cost/2)/(1+cost/2)/(.997/1.003)-1
        cash-=stake; active[market]=stake; seq+=1; trades+=1
        heapq.heappush(heap,(e,seq,market,stake,adjusted))
        assert cash>=-1e-8 and len(active)<=limit
    settle(end+72*H)
    assert not active and abs(cash-capital-booked)<1e-6*max(1,cash)
    months=[f'{yr}-{mo:02d}' for yr in range(2022,2027) for mo in range(1,13) if yr<2026 or mo<=11]
    vals=[monthly.get(k,0) for k in months]
    return dict(final=cash,returnPct=100*(cash/capital-1),cagrPct=100*((cash/capital)**(365.25*24*H/(end-date(2022)))-1),realizedDrawdownPct=100*dd,trades=trades,skipped=skipped,winPct=100*wins/trades if trades else None,meanMonthlyPnl=float(np.mean(vals)),medianMonthlyPnl=float(np.median(vals)),negativeMonths=sum(v<0 for v in vals),zeroMonths=sum(v==0 for v in vals),worstMonth=min(vals),monthly=monthly)
# Same market cannot be held twice, capital cannot be reused before settlement.
toy=[(date(2022),'A',1,.1,date(2022)+H),(date(2022),'A',.9,.1,date(2022)+H)]
assert sim(toy,900,2,.5,.006,True)['trades']==1
results=[]
for f,events in signals.items():
    for capital in [900,2000,3000,5000,10000]:
        for limit in [1,2,3,5]:
            for allocation in [.1,.2,.25,.5]:
                for cost in [.0025,.006,.01]:
                    for compound in [False,True]:
                        results.append(dict(fraction=f,capital=capital,limit=limit,allocation=allocation,cost=cost,compound=compound,**sim(events,capital,limit,allocation,cost,compound)))
report=dict(signalCounts={str(k):len(v) for k,v in signals.items()},results=results,note='Realized PnL accounting: open positions carried at cost, drawdown understates mark-to-market risk; fixed nominal allocation is not withdrawal; no intrabar liquidity model; no live orders.')
json.dump(report,open('ml-portfolio-report.json','w'),indent=2)
print(json.dumps(dict(signalCounts=report['signalCounts'],results=[{k:v for k,v in r.items() if k!='monthly'} for r in results if r['capital']==2000 and r['cost']==.006 and r['compound'] and r['allocation']==.25]),indent=2))

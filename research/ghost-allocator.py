import json
from itertools import product
from math import sqrt
from statistics import mean
from pathlib import Path

rows = json.loads(Path('reference/ghost-offsets-report.json').read_text())
modes = ('ml', 'progressive', 'band')
def series(fee):
    tracks = [next(r for r in rows if r['capital']==3000 and r['fee']==fee
                   and r['variant']==mode and r['offset']==0) for mode in modes]
    months = sorted(tracks[0]['monthly'])
    return months, [[r['monthly'][m]['returnPct']/100 for r in tracks] for m in months]

def weights(mode, past):
    if mode in modes:
        return [float(mode==m) for m in modes] + [0.]
    if mode=='fixed':
        return [1/3]*3 + [0.]
    if len(past)<6:
        return [0.,0.,0.,1.]
    scores=[]
    for track in zip(*past[-6:]):
        downside = sqrt(mean(min(v,0.)**2 for v in track))
        scores.append((mean(track)-downside) if mode=='downside' else mean(track))
    winners=sorted(range(3),key=lambda i:(-scores[i],i))[:2]
    selected = [.5 if i in winners and scores[i]>0 else 0. for i in range(3)]
    return selected + [1-sum(selected)]

def replay(months, returns, mode, switch_cost):
    equity=peak=3000.
    previous=[0.,0.,0.,1.]
    dd=turnover=0.
    ledger=[]
    for i,month in enumerate(months):
        target=weights(mode, returns[:i])
        # Drop identical weights adjustment only when no drift. No future inputs.
        traded=sum(abs(a-b) for a,b in zip(target[:3],previous[:3]))
        growth=[1+r for r in returns[i]]+[1.]
        change=sum(w*g for w,g in zip(target,growth))
        equity *= (1-switch_cost*traded)*change
        previous=[w*g/change for w,g in zip(target,growth)]
        turnover+=traded
        peak=max(peak,equity)
        dd=max(dd,1-equity/peak)
        ledger.append(dict(month=month,weights=target,equity=equity))
    assert abs(sum(previous)-1)<1e-10
    late=next(r['equity'] for r in ledger if r['month']=='2024-12')
    return dict(mode=mode, switchCost=switch_cost, cagr=100*((equity/3000)**(12/len(months))-1),
                monthlyDD=100*dd, final=equity, latePct=100*(equity/late-1),
                turnover=turnover, ledger=ledger)

assert weights('downside', [[.1,-.1,0.]]*6)==[.5,0.,0.,.5]
assert weights('downside', [[.1,-.1,0.]]*5)==[0.,0.,0.,1.]
results=[]
for fee,cost in ((.006,.004),(.01,.0075)):
    months,returns=series(fee)
    for mode in (*modes,'fixed','momentum','downside'):
        r=replay(months,returns,mode,cost)
        results.append(dict(fee=fee,**r))
        print('ALLOCATION',json.dumps({k:v for k,v in results[-1].items() if k!='ledger'}))
Path('ghost-allocator.json').write_text(json.dumps(results,indent=2))

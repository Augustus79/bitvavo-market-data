import json
import numpy as np
from datetime import datetime, timezone
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
rows=json.load(open('paired-events.json'))
t=np.array([r[0] for r in rows],dtype=np.int64)
X=np.array([r[2:-2] for r in rows],dtype=float)
y=np.array([r[-2] for r in rows],dtype=float)
assert np.isfinite(X).all() and np.isfinite(y).all()
def date(year): return int(datetime(year,1,1,tzinfo=timezone.utc).timestamp()*1000)
gap=72*3600000

u=np.array([r[-1] for r in rows],dtype=float)
results=[]
for year in range(2022,2027):
    train=t+gap<=date(year-1)
    val=(t>=date(year-1))&(t+gap<=date(year))
    test=(t>=date(year))&(t+gap<=date(year+1))
    if min(train.sum(),val.sum(),test.sum())<100: continue
    model=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,min_samples_leaf=100,l2_regularization=1,random_state=42)
    model.fit(X[train],y[train])
    pv,pt=model.predict(X[val]),model.predict(X[test])
    for fraction in [.01,.05]:
        sel=pt>=np.quantile(pv,1-fraction)
        a,b=y[test][sel],u[test][sel]
        for fee in [.0025,.006,.01]:
            adjusted=(1+b)*(1-fee/2)/(1+fee/2)/(.997/1.003)*(.997/1.003)-1
            results.append(dict(year=year,fraction=fraction,usdcFee=fee,n=int(sel.sum()),eurMeanPct=float(a.mean()*100) if len(a) else None,usdcMeanPct=float(adjusted.mean()*100) if len(b) else None))
report=dict(rows=len(rows),markets=sorted(set(r[1] for r in rows)),results=results,note='Matched historical signals; both pairs have independent barrier paths; USDC converted to EUR using hourly FX marks; extra 0.6% round-trip conversion cost assumed; no portfolio; insufficient annual history may prevent ML evaluation.')
json.dump(report,open('ml-paired-report.json','w'),indent=2)
print(json.dumps(report,indent=2))

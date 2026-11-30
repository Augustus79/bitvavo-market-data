import json
import numpy as np
from datetime import datetime, timezone
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
rows=json.load(open('ml-events.json'))
t=np.array([r[0] for r in rows],dtype=np.int64)
X=np.array([r[2:-1] for r in rows],dtype=float)
y=np.array([r[-1] for r in rows],dtype=float)
assert np.isfinite(X).all() and np.isfinite(y).all()
def date(year): return int(datetime(year,1,1,tzinfo=timezone.utc).timestamp()*1000)
gap=24*3600000
results=[]
for year in range(2022,2027):
    train=t+gap<=date(year-1)
    val=(t>=date(year-1))&(t+gap<=date(year))
    test=(t>=date(year))&(t+gap<=date(year+1))
    if min(train.sum(),val.sum(),test.sum())<500: continue
    assert t[train].max()+gap<=t[val].min() and t[val].max()+gap<=t[test].min()
    for name,model in [('ridge-baseline',make_pipeline(StandardScaler(),Ridge(alpha=10))),('ridge',make_pipeline(StandardScaler(),Ridge(alpha=10))),('logistic',make_pipeline(StandardScaler(),LogisticRegression(max_iter=500))),('boosting',HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,min_samples_leaf=100,l2_regularization=1,random_state=42))]:
        Z=X[:,:11] if name=='ridge-baseline' else X
        model.fit(Z[train],(y[train]>0).astype(int) if name=='logistic' else y[train])
        predict=lambda x: model.predict_proba(x)[:,1] if name=='logistic' else model.predict(x)
        pv,pt=predict(Z[val]),predict(Z[test])
        for fraction in [.01,.05,.1]:
            threshold=float(np.quantile(pv,1-fraction))
            selected=pt>=threshold
            ret=y[test][selected]
            results.append(dict(year=year,model=name,fraction=fraction,threshold=threshold,n=int(selected.sum()),testN=int(test.sum()),meanNetPct=float(ret.mean()*100) if len(ret) else None,winPct=float((ret>0).mean()*100) if len(ret) else None,baselinePct=float(y[test].mean()*100),stressMeanPct=float(((1+ret)*(.995/1.005)/(.997/1.003)-1).mean()*100) if len(ret) else None))
report=dict(rows=len(rows),results=results,note='Fixed 24h +5/-3 barrier; purged annual train/calibration/test; thresholds from previous year only; overlapping events; no portfolio; historical universe bias; retrospective research.')
json.dump(report,open('ml-short-report.json','w'),indent=2)
print(json.dumps(report,indent=2))

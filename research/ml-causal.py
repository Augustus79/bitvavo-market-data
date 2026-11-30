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
assert np.isfinite(X).all()
known=np.isfinite(y)
def date(year): return int(datetime(year,1,1,tzinfo=timezone.utc).timestamp()*1000)
gap=72*3600000

results=[]
for year in range(2022,2027):
    train=(t+gap<=date(year-1))&known
    val=(t>=date(year-1))&(t+gap<=date(year))
    test=(t>=date(year))&(t+gap<=date(year+1))
    model=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,min_samples_leaf=100,l2_regularization=1,random_state=42)
    model.fit(X[train],y[train])
    pv,pt=model.predict(X[val]),model.predict(X[test])
    for fraction in [.01,.05]:
        sel=pt>=np.quantile(pv,1-fraction)
        ret=y[test][sel]
        observed=ret[np.isfinite(ret)]
        stressed=np.where(np.isfinite(ret),ret,-.10)
        results.append(dict(year=year,fraction=fraction,n=len(ret),missing=int((~np.isfinite(ret)).sum()),observedMeanPct=float(observed.mean()*100) if len(observed) else None,missingStressMeanPct=float(stressed.mean()*100) if len(ret) else None))
report=dict(rows=len(rows),missingLabels=int((~known).sum()),results=results,note='Calibration and prediction include unlabeled candidates; training uses known labels only; missing outcomes stressed at -10% not a guaranteed bound; event study not portfolio.')
json.dump(report,open('ml-causal-report.json','w'),indent=2)
print(json.dumps(report,indent=2))

"""Exploratory check proposed during cross-review. Fixed unshifted baseline spread."""
import json

import numpy as np
from tools.timing_review import width as w


def run():
    spreads = []
    events = w.load(spreads)
    spread = np.concatenate(spreads)
    results, matrices = {}, {}
    rng = np.random.default_rng(w.SEED)
    ref = json.loads((w.OUT/"width.json").read_text())["periods"]
    for key in w.PERIODS:
        lo,hi=w.original.PERIODS[key]
        include=(events.time>=lo)&(events.time<hi)
        e=events.select(include)
        s=spread[include]
        ok=e.valid.all(axis=1)
        table={}
        for arm,sel in (("shocks",e.shock),("controls",~e.shock)):
            x=s[ok & sel]
            if len(x)!=ref[key]["fixed"][arm] or not np.all(x>0):
                raise ValueError("changed support or invalid spread")
            table[arm]=dict(n=len(x),one_cent=int((x==1).sum()),share_pct=round(100*float((x==1).mean()),4),
                p10_median_p90=np.quantile(x,[.1,.5,.9]).tolist(),mean=round(float(x.mean()),5))
        # Keep same occupied hour population, filter only which paths contribute.
        e.valid &= (s==1)[:,None]
        fixed,rows,matrices[key]=w.sweep(e,rng,w.original.DRAWS)
        results[key]=dict(distribution=table,selected=fixed,rows=rows)
        print(key,table,fixed["translated_width_ms"])
    meta,diffs=w.family(matrices,300)
    print(meta,diffs)
    return dict(schema="width-spread-v1",seed=w.SEED,draws=w.original.DRAWS,
                restriction="strictly prior original bid–ask spread exactly one cent",
                periods=results,band=meta,comparisons=diffs)

if __name__ == "__main__":
    (w.OUT/"spread.json").write_text(json.dumps(run(),indent=2,allow_nan=False)+"\n")

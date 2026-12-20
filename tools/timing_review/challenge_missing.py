"""Additional checks after seeing X25. Independent scoring from the underlying quote tapes."""
import json
import numpy as np
from tools.signal_lab.challenge import first_hit, flags
from tools.timing_review.missing import (HOUR, LIFE, OUT, REPS, BINS, DAYS, WORK, SHIFTS, CENTER,
    SEVERITY, Recording, ownership, strata, draws, bands, surfaces, estimates, first, triple)


def labels():
    chunks = []
    for day in DAYS:
        with np.load(WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
            meta, starts, tick, frozen = z["meta"], z["contract"], z["cell"][:,4], z["y"][:,:,0,1]
        rec = Recording.load(day)
        ids = {m.start:i for i,m in enumerate(rec.markets)}
        result = np.empty((len(meta),len(SHIFTS)),dtype=np.int8)
        good = np.zeros(len(meta),bool)
        diff = np.zeros((len(meta),len(SHIFTS)),bool)
        alt = np.empty_like(result)
        for start in np.unique(starts):
            tape = rec.tape(ids[start])
            ok = tape.valid()
            sel = np.flatnonzero(starts == start)
            ts, s = meta[sel,:2].T
            base = np.searchsorted(tape.t, ts, 'left')-1
            good[sel] = (base>=0) & ok[base]
            at = (ts[:,None] - SHIFTS * 1000).ravel()
            end = np.tile(start + LIFE - np.maximum(SHIFTS,0)*1000, len(sel))
            sign = np.repeat(s, len(SHIFTS))
            size = np.repeat(np.rint(tick[sel]*200).astype(int),len(SHIFTS))
            def calc(at,end,sign,delta):
                l, stop = first_hit(tape.t,tape.mid2,ok,at,end,sign,delta)
                return flags(l,stop,[250]).ravel()
            f = calc(at,end,sign,size)
            result[sel] = f.reshape(len(sel),-1)
            delta = 2*tape.ticks(at)
            flip = size != delta
            if flip.any():
                f[flip] = calc(at[flip],end[flip],sign[flip],delta[flip])
            diff[sel] = flip.reshape(len(sel),-1)
            alt[sel] = f.reshape(len(sel),-1)
        if not np.array_equal(alt[:,40:81:2],frozen):
            raise AssertionError(day)
        chunks.append((meta,starts,result,good,alt,diff))
    return tuple(np.concatenate(xs) for xs in zip(*chunks))


def conditional(a,b,owner,prior_a,prior_b,hours):
    count = np.bincount(owner, prior_b, minlength=len(a))
    use = prior_a & (count > 0)
    eligible = prior_b & use[owner]
    control_hits = np.bincount(owner, (b!=0) & prior_b, minlength=len(a))
    values = 100*((a[use] == 1) - control_hits[use]/count[use])
    h = hours[use]
    blocks = np.unique(h)
    boot = estimates(values[:,None], h, blocks, draws(len(blocks),REPS))[:,0]
    return dict(shocks=int(use.sum()),no_prior=int((~prior_a).sum()),
        no_eligible_control=int((prior_a & ~use).sum()),controls=int(eligible.sum()),
        unknown_shocks=int(((a<0) & use).sum()), unknown_controls=int(((b<0) & eligible).sum()),
        worst_pp=triple([boot[0],*np.quantile(boot[1:],[.025,.975])]))


def run():
    m, starts, score, valid, alt, changed = labels()
    from tools.timing_review.missing import score as path_labels
    saved_meta, saved_starts, saved_score, _ = path_labels()
    for a1,b1 in ((m,saved_meta),(starts,saved_starts),(score,saved_score)):
        np.testing.assert_array_equal(a1,b1)
    i,j,own,free=ownership(m,starts)
    h=m[i,0]//HOUR
    days,group=np.unique(h//24,return_inverse=True)
    assert len(days)==23
    w=np.vstack([np.ones(len(days)), draws(len(days),REPS)])
    g=strata(starts + LIFE - m[:,0])
    a,b=score[i],score[j]
    left,right,_,_,_,stats,*_=surfaces(a,b,own,free,g[i],g[j],group,w)
    ref=json.loads((OUT/'missing.json').read_text())
    if stats!=ref["strata"]:
        raise ValueError("Independent hit and missing counts differ")
    v=left[:,:,None]+(right-left)[:,:,None]*SEVERITY
    band,critical=bands(v.reshape(len(v),-1))
    band=band.reshape(len(SHIFTS),len(SEVERITY),3)
    np.testing.assert_allclose(band[:,:,0],np.array(ref["grid"])[:,:,0],atol=1e-6,rtol=0)
    other=surfaces(alt[i],alt[j],own,free,g[i],g[j],group,w[:1])
    max_delta=max(np.max(np.abs(other[k][0]-p[0])) for k,p in enumerate((left,right)))
    ans=dict(days=len(days),critical=critical,grid=triple(band),
        first_lower_nonpositive_pct=[first(r[:,1],np.rint(SEVERITY*100)) for r in band],
        original_cells_verified=len(m)*len(SHIFTS),ticks_changed=int(changed.sum()),
        labels_changed=int((score!=alt).sum()),max_effect_change_pp=float(max_delta),
        baseline_restriction=conditional(a[:,CENTER],b[:,CENTER],own,valid[i],valid[j],h))
    (OUT/'missing-days.json').write_text(json.dumps(ans,indent=1,allow_nan=False)+'\n')
    print({k:v for k,v in ans.items() if k!='grid'})
    print("At zero, 50, 100 ms",[(o,ans["grid"][o][10],ans["first_lower_nonpositive_pct"][o]) for o in (60,70,80)])

if __name__ == "__main__":
    run()

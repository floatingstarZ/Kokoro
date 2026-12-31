"""Small supervised pairwise regression, one equal vote per mapped developer question."""
import numpy as np
from navrank import WIDTH


def statistics(pool, targets, width):
    hit = [v[:width] for k,v in pool.vectors.items() if k in targets]
    miss = [v[:width] for k,v in pool.vectors.items() if k not in targets]
    if not hit or not miss:
        return None
    pos = np.asarray(hit,dtype=np.float64)
    neg = np.asarray(miss,dtype=np.float64)
    weights = np.full(len(neg),.5/len(neg))
    # A deterministic hard-negative half among the first 24 non-evidence hits.
    hard = min(24,len(neg))
    weights[:hard] += .5/hard
    p,n = pos.mean(axis=0),neg.T@weights
    second = pos.T@pos/len(pos)+(neg.T*weights)@neg-np.outer(p,n)-np.outer(n,p)
    return second,p-n


def fit(targets, pools, name):
    width = WIDTH[name]
    xx = np.zeros((width,width))
    xy = np.zeros(width)
    trained = []
    for k in sorted(targets):
        pair = statistics(pools[k],targets[k],width)
        if pair is None:
            continue
        xx += pair[0]
        xy += pair[1]
        trained.append(k)
    assert trained
    coef = np.linalg.solve(xx/len(trained)+.01*np.eye(width),xy/len(trained))
    assert np.all(np.isfinite(coef))
    return [round(float(v),9) for v in coef],trained

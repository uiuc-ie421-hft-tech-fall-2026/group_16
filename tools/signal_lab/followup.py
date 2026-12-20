"""Review X1–X3 and X10. Diagnose pretrends, control scale and clustered shocks.

See the dated review addenda in challenge-plan.md. All estimates use the
frozen 1.5 bp detector, published midpoint, zero relative stamp adjustment.
X10 changes only the reference print used to classify the prior move.
"""

from __future__ import annotations
import numpy as np
from .challenge import WORK, RAW, SAMPLES, DRAWS, Z, merge
from .stress import EVIDENCE, HOUR, draws, rounded, json_write
from tools.speed_bump.tape import SECOND, load_trades
from datetime import datetime, timezone

GROUPS = ("flat", "aligned", "opposite", "unknown")
X1 = (None, 100000)
# X10 variants: (reference venue, or None for the sample's own; maximum endpoint age in µs, or None).
X10 = {
    "own_any_age": (None, None),
    "own_1s": (None, 1000000),
    "perp_100ms": ("um", 100000),
    "perp_any_age": ("um", None),
}


def categorize(t, p, when, side, max_age=100000):
    at = when[:, None] + np.array([-1000000, -250000])
    ix = np.searchsorted(t, at, "right") - 1
    safe = np.maximum(ix, 0)
    ok = (ix >= 0).all(1)
    if max_age is not None:
        ok &= (at - t[safe] <= max_age).all(1)
    log = side * 1e4 * np.log(p[safe[:, 1]] / p[safe[:, 0]])
    return np.where(~ok, 3, np.where(abs(log) < 0.5, 0, np.where(log > 0, 1, 2)))


def joint(a, b):
    """C6: flat when both references are flat; a direction when one moved and the other agrees or is flat."""
    up = (a == 1) | (b == 1)
    down = (a == 2) | (b == 2)
    known = (a < 3) & (b < 3)
    return np.where(~known | (up & down), 3, np.where(up, 1, np.where(down, 2, 0)))


def trends(t, side, sample, variants):
    """Classify every event under each (venue, max_age) variant, loading each day's prints once."""
    own = "um" if sample == "perp" else "spot"
    result = {k: np.full(len(t), 3) for k in variants}
    for day in np.unique(t // (86400 * SECOND)):
        use = t // (86400 * SECOND) == day
        date = datetime.fromtimestamp(int(day) * 86400, timezone.utc).date().isoformat()
        prints = {}
        for key, (venue, age) in variants.items():
            venue = venue or own
            if venue not in prints:
                prints[venue] = load_trades(RAW, date, venue=venue)
            stamps, p = prints[venue]
            result[key][use] = categorize(stamps, p, t[use], side[use], age)
    return result


def neighbours(t, side, center, radius):
    """Count other same-direction events in the closed interval."""
    v = np.empty(len(t), int)
    for sign in (-1, 1):
        keep = side == sign
        x = np.sort(t[keep])
        a = t[keep] + center
        v[keep] = (
            np.searchsorted(x, a + radius, "right")
            - np.searchsorted(x, a - radius, "left")
            - int(abs(center) <= radius)
        )
    return v


def score(y, t, real, control):
    take = real | control
    blocks = np.unique(t[take] // HOUR)
    if not len(blocks):
        return None
    w = draws(len(blocks), DRAWS)
    result = {"blocks": len(blocks)}
    estimates = []
    for name, ix in [("real", real), ("control", control)]:
        z = y[ix]
        ids = np.searchsorted(blocks, t[ix] // HOUR)
        cnt = np.column_stack([np.bincount(ids[q], minlength=len(blocks)) for q in (z == 1, z >= 0)])
        hits, known = cnt.sum(0)
        result[name] = [int(ix.sum()), int(hits), int(known)]
        count = np.vstack((cnt.sum(0), w @ cnt))
        with np.errstate(invalid="ignore"):
            estimates.append(count[:, 0] / count[:, 1])
    a, b = estimates
    with np.errstate(divide="ignore", invalid="ignore"):
        for name, x in [("pp", 100 * (a - b)), ("rr", a / b)]:
            finite = x[1:][np.isfinite(x[1:])]
            result[name + "_valid"] = len(finite)
            result[name] = (
                rounded([x[0], *np.quantile(finite, [0.025, 0.975])], 5)
                if len(finite) and np.isfinite(x[0])
                else None
            )
    return result


def classes(trend, t, real, origin, pre, post):
    """Score each prior-move class against the shock's inherited controls."""
    inherited = dict(zip(t[real], trend[real], strict=True))
    tag = np.array([inherited[i] for i in origin])
    cases = {}
    for g, title in enumerate(GROUPS):
        mask = tag == g
        kept = origin[(~real) & mask & (trend == g)]
        paired = mask & (trend == g) & np.isin(origin, kept)
        q = {}
        for name, event in (("pre", pre), ("post", post)):
            q[name] = score(event, t, mask & real, mask & ~real)
            q["matched_" + name] = score(event, t, paired & real, paired & ~real)
        cases[title] = q
    return cases


def evaluate(sample):
    data = merge(WORK, sample)
    use = data["meta"][:, -1] == 1
    t, side, kind, origin, _ = data["meta"][use].T
    real = kind == 0
    pre, minus, plus = data["alts"].T
    post = data["y"][use, Z, 0, 1]
    s = t[real]
    direction = side[real]
    variants = {"x1": X1, **{k: v for k, v in X10.items() if not (sample == "perp" and v[0] == "um")}}
    trend = trends(t, side, sample, variants)
    if "perp_any_age" in trend:
        trend["both_any_age"] = joint(trend["own_any_age"], trend["perp_any_age"])
        variants["both_any_age"] = ("spot+um", None)
    cases = classes(trend["x1"], t, real, origin, pre, post)
    x10 = {}
    for key in variants:
        if key == "x1":
            continue
        moves = np.zeros((4, 4), int)
        np.add.at(moves, (trend["x1"][real], trend[key][real]), 1)
        x10[key] = {
            "groups": classes(trend[key], t, real, origin, pre, post),
            "moves_from_x1": moves.tolist(),
            "reference": variants[key][0] or ("um" if sample == "perp" else "spot"),
            "max_age_ms": None if variants[key][1] is None else variants[key][1] // 1000,
        }
    isolated = neighbours(s, direction, 0, 20 * SECOND) == 0
    subset = np.isin(origin, s[isolated])
    checks = {}
    for name, event, d in (("minus10", minus, -10), ("plus10", plus, 10)):
        close = neighbours(s, direction, d * SECOND, 2 * SECOND) > 0
        checks[name] = {
            "near": int(close.sum()),
            "share": float(close.mean()),
            "isolated": score(event, t, subset & real, subset & ~real),
            "all": score(event, t, real, ~real),
        }
    rev = data["rev"]
    checks["reverse"] = score(rev[:, 4], rev[:, 0], rev[:, 2] == 0, rev[:, 2] > 0)
    checks["forward"] = score(post, t, real, ~real)
    checks["pre"] = score(pre, t, real, ~real)
    return {"groups": cases, "n": len(s), "isolated": int(isolated.sum()), "checks": checks}, x10


def main():
    out = {"design": "X1-X3", "counts": ["drawn", "hits", "scored"], "seed": 421, "draws": DRAWS}
    extra = {
        "design": "X10: X1 with other reference prints; moves_from_x1 rows are X1 classes, columns the variant's",
        "classes": list(GROUPS),
        "variants": {},
    }
    for name in SAMPLES:
        item, x10 = evaluate(name)
        out[name] = item
        for key, v in x10.items():
            extra["variants"].setdefault(key, {})[name] = v
            print(
                "X10",
                name,
                key,
                [
                    (g, *((z["real"][0], z["pp"]) if z else ()))
                    for g in GROUPS
                    for z in [v["groups"][g]["pre"]]
                ],
                flush=True,
            )
        print(name, item["n"], item["isolated"], flush=True)
        for k, row in item["groups"].items():
            print(
                k,
                [
                    (a, row[a]["real"][0], row[a]["pp"]) if row[a] else None
                    for a in ("pre", "post", "matched_pre", "matched_post")
                ],
            )
        print(item["checks"], flush=True)
    out["x10"] = extra
    json_write(EVIDENCE / "followup.json", out)


if __name__ == "__main__":
    main()

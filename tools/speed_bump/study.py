"""Reference valuation and contract anchors for the August analysis."""
import math
from bisect import bisect_right
from .tape import STEP, SECOND


def fair_value(reference, market, ts, strike, basis):
    """Approximate the final 60-second mean with known past prices and future spot."""
    price = reference.at(ts)
    if ts >= market.end or price is None or strike is None or basis is None:
        return None
    tau = (market.end - ts) / SECOND
    remaining = min(tau, 60)
    known = 60 - remaining
    anchor = price
    if known > STEP / SECOND:
        past_average = reference.mean(market.end - 60 * SECOND, ts)
        if past_average is None:
            return None
        anchor = (known * past_average + remaining * price) / 60
    # A Brownian approximation gives the variance of the average of the unknown interval.
    variance_time = (remaining ** 2 * (tau - remaining) + remaining ** 3 / 3) / 60 ** 2
    sigma = float(reference.sigma[(ts - reference.start) // SECOND])
    sd = price * basis * sigma * math.sqrt(variance_time)
    return (1 + math.erf((anchor * basis - float(strike)) / (math.sqrt(2) * sd))) / 2 if sd else None


def anchor_prices(market, oracle, reference):
    candidates = sorted(oracle)
    ends = []
    for when in (market.start, market.end):
        idx = bisect_right(candidates, when) - 1
        ends.append(oracle[candidates[idx]] if idx >= 0 and when - candidates[idx] <= 3 * SECOND else None)
    opening, closing = ends
    strike = opening[1] if opening else None
    # Do not use the opening anchor until the recorder actually received it.
    ready = max(market.start, opening[0]) if opening else None
    local_mean = reference.mean(market.start - 60 * SECOND, market.start)
    basis = float(strike) / local_mean if strike is not None and local_mean else None
    return strike, ready, basis, closing[1] if closing else None

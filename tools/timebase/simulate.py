"""Synthetic feeds whose clocks and delays are known, to check the model against the truth.

The receiver's clock wanders (a random walk plus a steady rate) and can step. Each venue's clock sits at a
fixed offset from true time. A message's delay is the route's propagation time times a route factor, plus
fixed processing, plus jitter, an occasional heavy-tailed delay and congestion bursts; one connection
delivers in order, so a slow message holds back the ones behind it. A few venue stamps are wrong.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .geo import FIBER_INDEX, great_circle_km, one_way_ms, parse_site
from .model import NS_PER_MS, Feed

START_NS = 1_798_761_600 * 10**9     # 2027-01-01 00:00 UTC


@dataclass
class Venue:
    name: str
    site: str
    rate_hz: float
    clock_ms: float = 0.0            # venue clock minus true time
    route_factor: float = 1.5        # route length over great-circle distance
    processing_ms: float = 2.0       # fixed delay on top of propagation
    stamped: bool = True


DEFAULT_VENUES = (
    Venue("binance", "Tokyo", 30, clock_ms=3.0, route_factor=1.6, processing_ms=2.0),
    Venue("polymarket", "London", 15, clock_ms=-2.0, route_factor=1.4, processing_ms=3.0),
    Venue("coinbase", "N. Virginia", 8, route_factor=1.3, processing_ms=1.0, stamped=False),
)


@dataclass
class Scenario:
    venues: tuple = DEFAULT_VENUES
    receiver_site: str = "Champaign"
    hours: float = 2.0
    seed: int = 0
    receiver_rate_ms_per_hour: float = 10.0
    receiver_walk_ms: float = 1.0                     # random-walk standard deviation per minute
    receiver_steps: tuple = ((1.0, 40.0),)            # (hours after the start, size in ms)
    jitter_ms: float = 3.0                            # mean of the exponential jitter
    tail_share: float = .05
    tail_scale_ms: float = 30.0                       # Pareto tail, shape 1.5
    bursts_per_hour: float = 3.0
    burst_seconds: tuple = (5.0, 90.0)
    burst_ms: tuple = (150.0, 1500.0)
    bad_stamp_share: float = 1e-4
    bad_stamp_ms: tuple = (200.0, 2000.0)             # a bad venue stamp is this much too late


def receiver_offset(s, rng):
    """(grid in ns, receiver clock minus true time in ms) at one-second spacing."""
    seconds = int(s.hours * 3600) + 600
    walk = np.cumsum(rng.normal(0, s.receiver_walk_ms / np.sqrt(60), seconds))
    hours = np.arange(seconds) / 3600
    offset = walk + s.receiver_rate_ms_per_hour * hours
    for at_hours, size in s.receiver_steps:
        offset += np.where(hours >= at_hours, size, 0.0)
    return START_NS + np.arange(seconds, dtype=np.int64) * 10**9, offset


def simulate(scenario=None):
    """Feeds as a receiver would record them, plus the truth for each message."""
    s = scenario or Scenario()
    rng = np.random.default_rng(s.seed)
    grid_ns, phi = receiver_offset(s, rng)
    receiver = parse_site(s.receiver_site)
    duration_ns = int(s.hours * 3600 * 10**9)
    feeds, truth = [], {}
    for venue in s.venues:
        km = great_circle_km(parse_site(venue.site), receiver)
        floor_delay = venue.route_factor * one_way_ms(km, FIBER_INDEX) + venue.processing_ms
        n = rng.poisson(venue.rate_hz * s.hours * 3600)
        event = START_NS + np.sort(rng.integers(0, duration_ns, n))
        delay = floor_delay + rng.exponential(s.jitter_ms, n)
        tail = rng.random(n) < s.tail_share
        delay[tail] += s.tail_scale_ms * (rng.pareto(1.5, tail.sum()) + 1)
        for _ in range(rng.poisson(s.bursts_per_hour * s.hours)):
            start = START_NS + rng.integers(0, duration_ns)
            inside = (event >= start) & (event < start + int(rng.uniform(*s.burst_seconds) * 1e9))
            delay[inside] += rng.uniform(*s.burst_ms) * rng.uniform(.5, 1, inside.sum())
        arrival = np.maximum.accumulate(event + np.round(delay * NS_PER_MS).astype(np.int64))   # in order
        delay = (arrival - event) / NS_PER_MS
        phi_at_arrival = np.interp(arrival, grid_ns, phi)
        recv = arrival + np.round(phi_at_arrival * NS_PER_MS).astype(np.int64)
        venue_ns, bad = None, np.zeros(n, dtype=bool)
        if venue.stamped:
            bad = rng.random(n) < s.bad_stamp_share
            venue_ns = event + int(round(venue.clock_ms * NS_PER_MS))
            venue_ns[bad] += np.round(rng.uniform(*s.bad_stamp_ms, bad.sum()) * NS_PER_MS).astype(np.int64)
        feeds.append(Feed(venue.name, recv, venue_ns, site=venue.site))
        truth[venue.name] = pd.DataFrame({
            "event_ns": event,                                       # true time of the event
            "event_receiver_ns": event + np.round(np.interp(event, grid_ns, phi) * NS_PER_MS).astype(np.int64),
            "receiver_ms": phi_at_arrival,                           # receiver clock - true time at receipt
            "venue_ms": venue.clock_ms,
            "delay_ms": delay,
            "excess_ms": delay - floor_delay,
            "floor_delay_ms": floor_delay,
            "bad_stamp": bad,
        })
    return feeds, {"messages": truth, "grid_ns": grid_ns, "receiver_ms": phi, "scenario": s}

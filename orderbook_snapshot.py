"""Fetch public Polymarket L2 books and render full-depth and near-market charts.

Run `python orderbook_snapshot.py --help` for market selection and output options.
Prices and sizes stay Decimal until plotting; no returned depth is truncated.
"""

import argparse
import csv
import json
import sys
import textwrap
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from itertools import accumulate, zip_longest
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
ZERO = Decimal(0)


@dataclass(frozen=True)
class Level:
    price: Decimal
    size: Decimal


@dataclass
class Book:
    outcome: str
    raw: dict
    bids: list[Level]
    asks: list[Level]

    @property
    def spread(self):
        return self.asks[0].price - self.bids[0].price if self.bids and self.asks else None


def array_field(value):
    """Gamma has both JSON-encoded strings (v1) and arrays (v2)."""
    value = json.loads(value) if isinstance(value, str) else value
    if not isinstance(value, list):
        raise ValueError("Expected an array of outcome labels or IDs")
    return value


def outcome_ids(market):
    version = market.get("version")
    if version not in ("v1", "v2"):
        raise ValueError(f"Unsupported market version: {version!r}")
    ids = array_field(market.get("positionIds" if version == "v2" else "clobTokenIds"))
    labels = array_field(market.get("outcomes"))
    if not ids or len(ids) != len(labels):
        raise ValueError("Outcome labels and IDs are missing or do not match")
    if any(not isinstance(i, str) or not i.isascii() or not i.isdecimal() for i in ids):
        raise ValueError("Outcome IDs must be decimal strings")
    return list(zip(labels, ids))


def parse_levels(rows, *, bids=False):
    """Aggregate equal prices defensively, discard zero size, sort best first."""
    grouped = {}
    for row in rows:
        price, size = Decimal(row["price"]), Decimal(row["size"])
        if not price.is_finite() or not size.is_finite():
            raise ValueError("Non-finite order-book price or size")
        if not ZERO <= price <= 1 or size < ZERO:
            raise ValueError("Price outside [0, 1] or negative order-book size")
        if size:
            grouped[price] = grouped.get(price, ZERO) + size
    return [Level(p, grouped[p]) for p in sorted(grouped, reverse=bids)]


def parse_book(raw, outcome, token_id):
    if str(raw.get("asset_id")) != token_id:
        raise ValueError("Order-book asset ID does not match the requested outcome")
    return Book(outcome, raw, parse_levels(raw["bids"], bids=True), parse_levels(raw["asks"]))


def get_json(session, url, **params):
    response = session.get(url, params=params, timeout=(5, 20))
    response.raise_for_status()
    return response.json()


def market_candidates(session, slug=None):
    if slug:
        yield get_json(session, f"{GAMMA}/markets/slug/{slug}")
        return
    # Prefer a liquid market, rather than whichever market Gamma happens to list first.
    for offset in range(0, 500, 100):
        markets = get_json(session, f"{GAMMA}/markets", active="true", closed="false",
                           limit=100, offset=offset, order="liquidityNum", ascending="false")
        yield from markets
        if len(markets) < 100:
            break


def fetch_books(session, *, slug=None, token_id=None, outcome=None):
    if token_id:
        raw = get_json(session, f"{CLOB}/book", token_id=token_id)
        return "Polymarket outcome", [parse_book(raw, "Selected token", token_id)]
    for market in market_candidates(session, slug):
        if not market.get("enableOrderBook") or market.get("closed") or market.get("acceptingOrders") is False:
            if slug:
                raise ValueError("This market is not currently accepting order-book orders")
            continue
        try:
            pairs = outcome_ids(market)
        except ValueError:
            if slug:
                raise
            continue
        if outcome:
            pairs = [(label, asset) for label, asset in pairs if label.casefold() == outcome.casefold()]
            if not pairs:
                if slug:
                    raise ValueError(f"Outcome {outcome!r} not found in this market")
                continue
        books = []
        try:
            for label, asset in pairs:
                raw = get_json(session, f"{CLOB}/book", token_id=asset)
                books.append(parse_book(raw, label, asset))
        except requests.HTTPError as exc:
            # Gamma's active flag alone does not guarantee a CLOB book still exists.
            if not slug and exc.response is not None and exc.response.status_code == 404:
                continue
            raise
        if slug or any(book.bids or book.asks for book in books):
            return market["question"], books
    raise ValueError("No suitable order book found among the first 500 liquid active markets")


def cents(price):
    return f"{price * 100:.2f}c" if price is not None else "N/A"


def timestamp(raw):
    value = raw.get("timestamp")
    if value is None:
        return "not supplied"
    return datetime.fromtimestamp(int(value) / 1000, timezone.utc).isoformat(timespec="milliseconds")


def print_book(book, levels):
    print(f"\n{book.outcome.upper()} | {len(book.bids)} bid levels / {len(book.asks)} ask levels")
    print(f"Asset: {book.raw['asset_id']}")
    print(f"Book timestamp (UTC): {timestamp(book.raw)}")
    print(f"Tick: {book.raw.get('tick_size', 'N/A')} | Minimum order: {book.raw.get('min_order_size', 'N/A')} shares")
    best_bid = book.bids[0].price if book.bids else None
    best_ask = book.asks[0].price if book.asks else None
    mid = (best_bid + best_ask) / 2 if best_bid is not None and best_ask is not None else None
    print(f"Best bid {cents(best_bid)} | Best ask {cents(best_ask)} | Spread {cents(book.spread)} | Mid {cents(mid)}")
    if book.spread is not None and book.spread < 0:
        print("Crossed snapshot: best bid exceeds best ask.")
    for name, side in (("Bids", book.bids), ("Asks", book.asks)):
        shares = sum((level.size for level in side), ZERO)
        notional = sum((level.price * level.size for level in side), ZERO)
        print(f"{name}: {shares:,.2f} shares | {notional:,.2f} pUSD total price x size")
    print(f"Nearest {levels} levels per side (all levels retained in chart and CSV):")
    print(f"{'Bid price':>10} {'Size':>14} {'Cum. shares':>15} | {'Ask price':>10} {'Size':>14} {'Cum. shares':>15}")
    bid_cum = ask_cum = ZERO
    for bid, ask in zip_longest(book.bids[:levels], book.asks[:levels]):
        bid_cum += bid.size if bid else ZERO
        ask_cum += ask.size if ask else ZERO
        left = f"{cents(bid.price):>10} {bid.size:>14,.2f} {bid_cum:>15,.2f}" if bid else " " * 41
        right = f"{cents(ask.price):>10} {ask.size:>14,.2f} {ask_cum:>15,.2f}" if ask else " " * 41
        print(f"{left} | {right}")
    if not book.bids and not book.asks:
        print("No resting liquidity in this snapshot.")


def save_csv(books, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["outcome", "asset_id", "timestamp_ms", "side", "level", "price",
                         "size_shares", "cumulative_shares", "notional_pusd", "cumulative_notional_pusd"])
        for book in books:
            for name, side in (("bid", book.bids), ("ask", book.asks)):
                shares = notional = ZERO
                for rank, level in enumerate(side, 1):
                    shares += level.size
                    value = level.price * level.size
                    notional += value
                    writer.writerow([book.outcome, book.raw["asset_id"], book.raw.get("timestamp", ""),
                                     name, rank, level.price, level.size, shares, value, notional])


def plot_books(question, books, path, levels=12, show=False):
    # Saving works on a server without a desktop; --show opts into a GUI backend.
    import matplotlib
    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    colors = {"Bids": "#07966c", "Asks": "#db5064"}
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "bold", "axes.facecolor": "#f7f9fc",
                         "figure.facecolor": "white", "grid.alpha": 0.18}):
        fig, axes = plt.subplots(len(books), 2, figsize=(15, 4.4 * len(books) + 1.7), squeeze=False)
        fig.suptitle("POLYMARKET  /  ORDER BOOK\n" + textwrap.fill(question, 90),
                     fontsize=17, fontweight="bold", y=0.98)
        for book, (depth, ladder) in zip(books, axes):
            depth.set_title(f"{book.outcome} | All {len(book.bids)} bid + {len(book.asks)} ask levels", loc="left", pad=14)
            ladder.set_title(f"{book.outcome} | Nearest {levels} levels per side", loc="left", pad=14)
            visible_prices = []
            for name, side in (("Bids", book.bids), ("Asks", book.asks)):
                if not side:
                    continue
                prices = [float(level.price * 100) for level in side]
                cumulative = [float(total) for total in accumulate(level.size for level in side)]
                # A vertical jump at the best quote, then increasing size away from it.
                x = [prices[0]] + prices
                y = [0] + cumulative
                depth.step(x, y, where="post", color=colors[name], label=name, linewidth=1.8)
                depth.fill_between(x, y, step="post", color=colors[name], alpha=0.12)
                near = side[:levels]
                tick = float(book.raw.get("tick_size") or "0.001") * 100
                ladder.barh([float(level.price * 100) for level in near],
                            [float(level.size) for level in near], height=tick * 0.72,
                            color=colors[name], label=name, alpha=0.88)
                visible_prices.extend(float(level.price * 100) for level in near)
            if book.bids and book.asks:
                lo, hi = float(book.bids[0].price * 100), float(book.asks[0].price * 100)
                depth.axvspan(lo, hi, color="#667085", alpha=0.10)
                ladder.axhspan(lo, hi, color="#667085", alpha=0.10)
                ladder.axhline(lo, color=colors["Bids"], linestyle=":", linewidth=1)
                ladder.axhline(hi, color=colors["Asks"], linestyle=":", linewidth=1)
            quotes = (f"Bid {cents(book.bids[0].price if book.bids else None)} | "
                      f"Ask {cents(book.asks[0].price if book.asks else None)} | Spread {cents(book.spread)}")
            ladder.text(0, 1.01, quotes, transform=ladder.transAxes, fontsize=8, color="#526077")
            note = f"Spread {cents(book.spread)} | Book time {timestamp(book.raw)}"
            if book.spread is not None and book.spread < 0:
                note += " | CROSSED"
            depth.text(0, 1.01, note, transform=depth.transAxes, fontsize=8, color="#526077")
            depth.set(xlim=(0, 100), ylim=(0, None), xlabel="Outcome price (cents)", ylabel="Cumulative shares")
            ladder.set(xlim=(0, None), xlabel="Shares resting at each price", ylabel="Outcome price (cents)")
            if visible_prices:
                padding = max((max(visible_prices) - min(visible_prices)) * 0.07, 0.1)
                ladder.set_ylim(max(0, min(visible_prices) - padding), min(100, max(visible_prices) + padding))
            else:
                for ax in (depth, ladder):
                    ax.text(0.5, 0.5, "No resting liquidity", ha="center", transform=ax.transAxes)
            for ax in (depth, ladder):
                ax.grid(True)
                ax.set_axisbelow(True)
                if visible_prices:
                    ax.legend(loc="upper right", frameon=False)
            formatter = FuncFormatter(lambda value, _: f"{value / 1e6:.1f}M" if abs(value) >= 1e6
                                      else f"{value / 1e3:.0f}k" if abs(value) >= 1e3 else f"{value:g}")
            depth.yaxis.set_major_formatter(formatter)
            ladder.xaxis.set_major_formatter(formatter)
        fig.text(0.06, 0.025, "Public L2 snapshot: sizes aggregated by price. Each outcome fetched separately.\n"
                 "Full depth on the left; nearest levels on the right. YES / NO books can reflect complementary liquidity; do not add them together.",
                 fontsize=9, color="#526077")
        fig.tight_layout(rect=(0.015, 0.075, 0.995, 0.91), h_pad=3.5, w_pad=3)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=160)
        if show:
            plt.show()
        plt.close(fig)


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--slug", help="Gamma market slug (not an event slug); default: discover a liquid market")
    select.add_argument("--token-id", help="Read a single token/position ID directly")
    parser.add_argument("--outcome", help="Outcome label, e.g. Yes; default: fetch every outcome")
    parser.add_argument("--levels", type=positive_int, default=12, help="Nearest levels to display; never limits fetched depth")
    parser.add_argument("--output", type=Path, default=Path("orderbook.png"), help="Chart path; full-depth CSV saved beside it")
    parser.add_argument("--show", action="store_true", help="Also open a Matplotlib window on a desktop")
    args = parser.parse_args()
    if args.token_id and args.outcome:
        parser.error("--outcome requires a discovered market or --slug")
    if args.output.suffix.lower() not in (".png", ".svg", ".pdf"):
        parser.error("--output must end in .png, .svg, or .pdf")
    try:
        with requests.Session() as session:
            retry = Retry(total=2, backoff_factor=0.4, status_forcelist=(429, 500, 502, 503, 504))
            session.mount("https://", HTTPAdapter(max_retries=retry))
            question, books = fetch_books(session, slug=args.slug, token_id=args.token_id, outcome=args.outcome)
        print(f"Market: {question}")
        for book in books:
            print_book(book, args.levels)
        plot_books(question, books, args.output, args.levels, args.show)
        csv_path = args.output.with_suffix(".csv")
        save_csv(books, csv_path)
        print(f"\nChart: {args.output.resolve()}\nFull-depth CSV: {csv_path.resolve()}")
        print("Depth: all public /book price levels; no depth/pagination parameter is documented.")
        print("This is a REST snapshot. Use the market WebSocket for ongoing book updates.")
    except ImportError as exc:
        print(f"Error: plotting dependencies are missing or broken ({exc}).\n"
              "Install requirements.txt in a clean virtual environment and run with its Python.", file=sys.stderr)
        return 1
    except (requests.RequestException, ValueError, KeyError, TypeError, InvalidOperation, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

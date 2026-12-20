"""Offline input and rebuild checks. Never copy a raw archive or a recorder identity to the display."""

from __future__ import annotations
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
from platform import python_version

import numpy as np

from .recorder_fetch import DAYS, OUT as FALL
from .stress import EVIDENCE, RUNS, WORK, ROOT, json_write

RAW = Path("data/local/speed-bump/raw")
CHECK = Path("data/local/signal-lab/raw-check")
DATASETS = [
    "calibration",
    "step-guard",
    "bounds",
    "challenge",
    "delay",
    "depth",
    "episodes",
    "followup",
    "injection",
    "lifetime",
    "order",
    "paired",
    "print-pairs",
    "recorder",
    "recorder-book",
    "recorder-monitor",
    "recovery",
    "regimes",
    "review",
    "rotation",
    "settlement",
    "stress",
    "travel",
]


def digest(path, unpack=False):
    with gzip.open(path, "rb") if unpack else path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_manifest(root, files):
    seen = {}
    for row in files:
        name = row["name"]
        p = root / name
        if Path(name).is_absolute() or not p.resolve().is_relative_to(root.resolve()):
            raise ValueError("Path outside input root")
        if name in seen and seen[name]["sha256"] != row["sha256"]:
            raise ValueError("Conflicting manifest hashes")
        size = p.stat().st_size
        if size != row.get("bytes", size) or row["sha256"] != digest(p):
            raise ValueError(f"Manifest mismatch for {name}")
        seen[name] = {"sha256": row["sha256"], "bytes": size}
        if name.endswith(".zip"):
            checksum = Path(str(p) + ".CHECKSUM").read_text().strip().split()
            if checksum[0] != row["sha256"] or checksum[1].lstrip("*") != p.name:
                raise ValueError(f"Checksum sidecar mismatch for {name}")
    return seen


def summarize(seen):
    fingerprint = "".join(f"{v['sha256']}  {k}\n" for k, v in sorted(seen.items()))
    return {
        "files": len(seen),
        "bytes": sum(v["bytes"] for v in seen.values()),
        "sha256": hashlib.sha256(fingerprint.encode()).hexdigest(),
    }


def verify_rebuild(check):
    rows = {}
    for key, (date, folder) in RUNS.items():
        base = f"windows-spot-2026-08-{date}.npz"
        n = 0
        with (
            np.load(WORK / base, allow_pickle=False) as old,
            np.load(check / base, allow_pickle=False) as new,
        ):
            if set(old.files) != set(new.files):
                raise ValueError("Window schema differs")
            for name in old.files:
                a, b = old[name], new[name]
                if a.dtype != b.dtype or not np.array_equal(a, b, equal_nan=True):
                    raise ValueError(f"Mismatch for {key} {name}")
                n += a.size
            cols = len(old.files)
        for name in ("events.csv.gz", "placebo.csv.gz"):
            if digest(folder / name, True) != digest(check / key / name, True):
                raise ValueError(f"Mismatch on regenerated {name} in {key}")
        rows[key] = {"match": True, "arrays": cols, "values": n, "csv_streams": 2}
    return rows


def load(path):
    return json.loads(path.read_text())


def fall_files(root=FALL):
    """Hash the kept columns of the October-November recording and tie them to the pinned source files."""
    index = load(root / "index.json")
    names = [r["path"] for r in index["files"]]
    if names != sorted(f"{feed}/{day}.parquet" for feed in ("btc", "polymarket") for day in DAYS):
        raise ValueError("The October-November download is incomplete")
    for r in index["files"]:
        if r["source_bytes"] != r["published"]["bytes"] or not r["published"]["sha256"]:
            raise ValueError(f"{r['path']} differs from the pinned revision")
    with ThreadPoolExecutor(6) as pool:
        hashes = list(pool.map(lambda name: digest(root / name), names))
    seen = {n: {"sha256": h, "bytes": (root / n).stat().st_size} for n, h in zip(names, hashes)}
    source = {r["path"]: {"sha256": r["published"]["sha256"], "bytes": r["source_bytes"]} for r in index["files"]}
    return {
        **summarize(seen),
        **{k: index[k] for k in ("repository", "revision", "license")},
        "source": summarize(source),
        "source_rows": sum(r["source_rows"] for r in index["files"]),
        "rows_kept": sum(r["rows_kept"] for r in index["files"]),
    }


def run(check=None):
    manifests = sorted(RAW.glob("manifest*.json"))
    if len(manifests) != 3:
        raise ValueError("Expected two spot manifests and one perpetual manifest")
    rows = [r for path in manifests for r in load(path)["files"]]
    aug = check_manifest(RAW, rows)
    out = {
        "schema": "signal-delay.v2",
        "archive": {"august": summarize(aug), "fall": fall_files()},
        "hash_rule": "SHA-256 of sorted lines SHA-256, two spaces, path relative to archive, LF.",
        "august_manifests": {p.name: digest(p) for p in manifests},
        "environment": {
            "python": python_version(),
            **{k: version(k) for k in ("numpy", "scipy", "pandas", "pyarrow", "matplotlib")},
        },
        "evidence": {k: digest(EVIDENCE / (k + ".json")) for k in DATASETS},
    }
    out["baseline"] = {
        str(f.relative_to(ROOT)): digest(f) for f in sorted(ROOT.rglob("rigor-summary.json"))
    }
    out["baseline"]["analysis/hy-summary.json"] = digest(ROOT / "analysis/hy-summary.json")
    for date, folder in RUNS.values():
        for name in ("events.csv.gz", "placebo.csv.gz"):
            out["baseline"][str((folder / name).relative_to(ROOT))] = digest(folder / name)
        z = WORK / f"windows-spot-2026-08-{date}.npz"
        out.setdefault("compressed_windows", {})[z.name] = digest(z)
    for name in ("events.csv.gz", "placebo.csv.gz"):
        out["baseline"]["perp/" + name] = digest(ROOT / "perp" / name)
    out["research_files"] = {
        n: digest(ROOT / n)
        for n in (
            "analysis-plan.md",
            "extension-design.md",
            "challenge-plan.md",
            "evidence/specifications.csv",
        )
    }
    timing = Path("reports/timebase/pmdata-aug2026")
    out["timebase"] = {
        k: digest(timing / k)
        for k in ("summary.json", "edges.json", "trade-gap.json", "fill-pairing.json")
    }
    review = Path("reports/timing-review")
    out["timing_review"] = {k: digest(review / k) for k in ("missing.json", "missing-days.json", "width.json", "width-days.json", "spread.json", "anchor.json")}
    if load(EVIDENCE / "print-pairs.json")["sha256_c5"] != out["timebase"]["trade-gap.json"]:
        raise ValueError("Candidate print audit uses stale timing estimates")
    c8 = load(timing / "fill-pairing.json")
    candidates = load(EVIDENCE / "print-pairs.json")["pooled"]["0"]
    for ours, theirs in [("nearest", "all"), ("mutual", "one_to_one")]:
        a, b = candidates[ours], c8["pairs"][theirs]
        if (
            a["n"] != b["pairs"]
            or a["change_minus_trade_stamp_ms"]["p50"] != b["stamp_gap_ms"]["p50"]
            or a["trade_minus_change_receipt_ms"]["p50"] != b["receipt_gap_ms"]["p50"]
        ):
            raise ValueError("Independent trade-pair audit disagrees")
    out["pairing_check"] = {
        "days": c8["days"],
        "strict": c8["pairs"]["strict"],
        "shifts_s": c8["shifts_s"],
        "shifted_share": c8["chance"]["mean_share_over_shifts"],
        "excess_median_ms": c8["excess"]["excess_median_ms"],
    }
    out["analysis_code"] = {
        str(p): digest(p)
        for package in ("signal_lab", "timebase", "speed_bump", "timing_review")
        for p in sorted((Path("tools") / package).glob("*.py"))
    }
    if check:
        out["independent_rebuild"] = verify_rebuild(check)
    return out


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--check-rebuild", type=Path, nargs="?", const=CHECK)
    p.add_argument("--out", type=Path, default=EVIDENCE / "provenance.json")
    args = p.parse_args()
    data = run(args.check_rebuild)
    json_write(args.out, data)
    print(data["archive"], data.get("independent_rebuild"))


if __name__ == "__main__":
    main()

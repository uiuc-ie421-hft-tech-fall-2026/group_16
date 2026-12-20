"""Pack verified study outputs into a static, network-free reader. No credentials or raw files."""

from argparse import ArgumentParser
import json
import re
from pathlib import Path
from shutil import copyfile
from tools.timing_review import reader as reader_data
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from .provenance import DATASETS, digest, load, EVIDENCE, ROOT

REVIEW = Path("reports/timing-review")
SITE = REVIEW / "edition"


def check_autumn(r, baseline):
    """The autumn files must describe the same shocks and pairs, and both August programs must agree."""
    v, days = r["recorder"]["venue"], r["delay"]["days"]
    autumn = sum(d["shocks"] for d in days if d["day"] >= "2026-10")
    if not autumn == v["shocks"] == sum(d["shocks"] for d in v["days"]["days"]) == v["missing"]["shocks"]:
        raise ValueError("Autumn shock counts differ between files")
    if sum(d["shocks"] for d in days if d["day"] < "2026-09") != baseline["main"]["n"] + baseline["replication"]["n"]:
        raise ValueError("August shock counts differ between the two programs")
    if v["shocks"] - v["missing"]["unknown_shocks"] != v["forward"]["real"][1]:
        raise ValueError("Autumn unknown outcomes do not reconcile")
    if not v["timing"]["n"] == v["matched"]["paired"]["n"] == v["split_move"]["all"]["sets"]:
        raise ValueError("The autumn stress test lost matched sets")
    ours, published = r["delay"]["first_quote"]["250-50"], r["regimes"]["historical"]
    if ours["raw"]["medians_ms"] != published["tie_stable"]["medians_ms"] or ours["matched"]["medians_ms"] != published["overlap"]["medians_ms"]:
        raise ValueError("August 17 medians differ between the two programs")
    pairs = r["order"]["pairs"]
    flipped = sum(arrival < 0 for _, arrival in pairs["points_ms"])
    if len(pairs["points_ms"]) != pairs["pairs"] or abs(100 * flipped / pairs["pairs"] - pairs["quote_first"][0]) > 0.006:
        raise ValueError("The plotted pairs differ from the summary")
    watch = r["recorder-monitor"]
    if not sum(d["warned"] for d in watch["by_day"]) == watch["warned"] == sum(watch["by_feed"].values()):
        raise ValueError("Monitor warnings do not add up")
    if any(watch["planted_constant"]["changed_verdicts"]):
        raise ValueError("A constant delay now changes a monitor verdict")


def missing_map(hours, days, autumn):
    """The autumn excess for every quote shift and every assumption about missing outcomes (Codex, X25)."""
    shifts, grid = hours["offsets_ms"], hours["grid"]
    now = shifts.index(0)
    if (
        abs(grid[now][-1][0] - autumn["missing"]["lower"][0]) > 1e-3
        or abs(hours["observed_pp"][now] - autumn["forward"]["pp"][0]) > 1e-3
        or [[c[0] for c in row] for row in grid] != [[c[0] for c in row] for row in days["grid"]]
    ):
        raise ValueError("The missing-outcome map differs from the autumn result")
    cut = lambda table, at: [[[round(v, 3) for v in cell[at]] for cell in row] for row in table]
    return {
        "offsets_ms": shifts,
        "severity_pct": hours["severity_pct"],
        "pp": [[round(cell[0], 3) for cell in row] for row in grid],
        "hours": cut(grid, slice(1, 3)),
        "days": cut(days["grid"], slice(1, 3)),
    }


def gather():
    manifest = load(EVIDENCE / "provenance.json")
    for key, directory in (("research_files", ROOT), ("timebase", Path("reports/timebase/pmdata-aug2026"))):
        for name, expected in manifest[key].items():
            if digest(directory / name) != expected:
                raise ValueError(f"File differs from documented inputs: {name}")
    result = {"provenance": manifest}
    for key in DATASETS:
        f = EVIDENCE / (key + ".json")
        if digest(f) != manifest["evidence"][key]:
            raise ValueError(f"Output changed since input verification: {key}")
        result[key] = load(f)
    baseline = result["baseline"] = {}
    for name, sub in (("main", ""), ("replication", "replication-aug08-13"), ("perp", "perp")):
        path = ROOT / sub / "analysis" / "rigor-summary.json"
        if digest(path) != manifest["baseline"][str(path.relative_to(ROOT))]:
            raise ValueError("Unverified published baseline")
        x = load(path)
        km = x["kaplan_meier_from_trigger"]["real"]
        baseline[name] = dict(
            n=x["counts"]["shocks"],
            response=x["response_by_horizon"]["250"],
            median=km["median_ms"],
            ci=km["median_ci_95"],
        )
    # Fixed cross-component definitions. Never silently change the dashboard's denominators.
    for key in ("main", "replication"):
        t = result["stress"][key]
        if t["n"][0] + sum(t["excluded"][0].values()) != baseline[key]["n"]:
            raise ValueError("Historical attrition cannot be reconciled")
        bounds = result["bounds"][key]
        scores = baseline[key]["response"]
        if (
            bounds["shocks"] - bounds["unknown_shocks"] != scores["real"]["scored"]
            or bounds["drawn"] - bounds["unknown_drawn"] != scores["placebo"]["scored"]
        ):
            raise ValueError("Unknown outcomes do not reconcile")
        if t["checks"]["paired"]["n"] != t["paired_stress"]["n"]:
            raise ValueError("Stress test lost matched sets")
    for key, sample in result["challenge"]["samples"].items():
        grid = sample["grid"]["rows"]
        if len(grid) != 756 or len(set(tuple(row[:5]) for row in grid)) != 756:
            raise ValueError("Incomplete or repeated August grid")
        fixed = next(row for row in grid if row[:5] == [1.5, 0, 250, 0, 0])
        if abs(fixed[11] - 100 * baseline[key]["response"]["excess"]) > 0.00001:
            raise ValueError("Specification curve disagrees with original hit rate")
        scores = result["followup"][key]["checks"]["forward"]
        expected = [scores[arm][1:] for arm in ("real", "control")]
        rotation = result["rotation"]["samples"][key]
        if any(q["original"] != expected for q in (rotation, rotation["staggered"])):
            raise ValueError("Unrotated labels disagree with assigned controls")
        if scores["real"][0] != baseline[key]["n"]:
            raise ValueError("Prior-move sample size changed")
        for variant in result["followup"]["x10"]["variants"].values():
            if key in variant and sum(map(sum, variant[key]["moves_from_x1"])) != baseline[key]["n"]:
                raise ValueError("Incomplete prior-move classification")
        if key in ("main", "replication"):
            audit = result["paired"][key]
            both = result["followup"]["x10"]["variants"]["both_any_age"][key]
            if audit["prior_drawn"] != both["groups"]["flat"]["matched_pre"]["real"][0]:
                raise ValueError("Matched set denominators differ")
            counts = audit["controls_per_shock"]
            if (
                sum(counts) != audit["shocks"]
                or sum(i * n for i, n in enumerate(counts, 1)) != audit["controls"]
            ):
                raise ValueError("Matched control weights do not reconcile")
            pre, post, diff = [v[0] for v in audit["pp"]]
            if abs(post - pre - diff) > 2e-6:
                raise ValueError("Complete-set contrasts disagree")
    trade_pairs = result["print-pairs"]
    if trade_pairs["sha256_c5"] != manifest["timebase"]["trade-gap.json"] or not all(
        trade_pairs["matches_c5"].values()
    ):
        raise ValueError("Independent print audit differs from the source summary")
    check_autumn(result, baseline)
    for name, expected in manifest["timing_review"].items():
        if digest(REVIEW / name) != expected:
            raise ValueError(f"Output changed since input verification: {name}")
    tables = (load(REVIEW / name) for name in ("missing.json", "missing-days.json"))
    result["missing-map"] = missing_map(*tables, result["recorder"]["venue"])
    return result


ASSETS = (
    "index.html",
    "icon.svg",
    "style.css",
    "app.js",
    "replay.js",
    "study.js",
    "delay.js",
    "clocks.js",
    "checks.js",
    "orderbook-3d.html",
    "vendor/three.min.js",
    "vendor/OrbitControls.js",
    "vendor/LICENSE-three.txt",
    "sensitivity.html",
    "timing-review.pdf",
    "evidence.js",
    "signal-and-delay.pdf",
)


def version_assets(site):
    """Keep data and charts in sync when a browser reuses a cached script."""
    page = site / "index.html"
    if not page.exists():
        return
    html = page.read_text()
    for name in ASSETS:
        if "/" in name or not name.endswith((".css", ".js", ".svg")):
            continue
        version = digest(site / name)[:12]
        pattern = r'((?:src|href)=")' + re.escape(name) + r'(?:\?v=[0-9a-f]+)?"'
        html, matches = re.subn(pattern, lambda m: m[1] + name + "?v=" + version + '"', html)
        if matches != 1:
            raise ValueError(f"Expected exactly one local reference to {name}")
    if html != page.read_text():
        page.write_text(html)


def package_site(site, destination):
    """Pack only reviewed portable files. Never recurse into local settings or archives."""
    if digest(site / "signal-and-delay.pdf") != digest(ROOT / "signal-and-delay.pdf"):
        raise ValueError("Rebuild with --include-pdf before distributing the reader")
    with ZipFile(destination, "w") as archive:
        for name in ASSETS:
            meta = ZipInfo("Signal and Delay/" + name, (2026, 12, 19, 0, 0, 0))
            meta.external_attr = 0o100644 << 16
            archive.writestr(meta, (site / name).read_bytes(), compress_type=ZIP_DEFLATED)
    with ZipFile(destination) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(ASSETS):
            raise ValueError("Reader failed the archive check")
    print("Verified offline archive", destination)


def refresh(site):
    """The redesigned UI is the only source of the bundled static assets."""
    data = gather()
    site.mkdir(parents=True, exist_ok=True)
    if site.resolve() != SITE.resolve():
        for name in ASSETS:
            if name not in ("evidence.js", "signal-and-delay.pdf", "timing-review.pdf"):
                (site / name).parent.mkdir(parents=True, exist_ok=True)
                copyfile(SITE / name, site / name)
    payload = json.dumps(data, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
    (site / "evidence.js").write_text("window.EVIDENCE = " + payload + ";\n")
    copyfile(ROOT / "signal-and-delay.pdf", site / "signal-and-delay.pdf")
    copyfile(REVIEW / "timing-review.pdf", site / "timing-review.pdf")
    reader_data.build(site)
    version_assets(site)
    terrain=site/"orderbook-3d.html"
    html=terrain.read_text()
    for asset in ("evidence.js", "vendor/three.min.js", "vendor/OrbitControls.js"):
        html,n=re.subn(r'src="'+re.escape(asset)+r'(?:\?v=[0-9a-f]+)?"',
                       f'src="{asset}?v={digest(site/asset)[:12]}"',html)
        if n!=1:
            raise ValueError(f"Missing 3D asset {asset}")
    terrain.write_text(html)
    for name in ASSETS:
        if name.endswith(".html"):
            for url in re.findall(r'(?:src|href)="([^"]*)"', (site/name).read_text()):
                if url.startswith(("#","https://","mailto:")):
                    continue
                if url.split("?")[0].split("#")[0] not in ASSETS:
                    raise ValueError(f"Missing local target in {name}: {url}")
    return site


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=SITE)
    parser.add_argument("--include-pdf", action="store_true", help="Retained for compatibility. Both PDFs are always included.")
    parser.add_argument("--zip", type=Path, nargs="?", const=Path("Signal-and-Delay.zip"))
    args=parser.parse_args()
    site=refresh(args.site)
    release=site/"SHA256SUMS.txt"
    release.write_text("".join(f"{digest(site/name)}  {name}\n" for name in ASSETS))
    if args.zip:
        dest=site/args.zip if args.zip==Path("Signal-and-Delay.zip") else args.zip
        package_site(site,dest)
    print("Verified dashboard",site)


if __name__ == "__main__":
    main()

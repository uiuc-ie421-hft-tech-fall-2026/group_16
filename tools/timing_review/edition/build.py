"""Build the portable Dec 20 edition in isolation, leaving the concurrent working tree intact.

At project root use .venv/bin/python -I -B tools/timing_review/edition/build.py
Requires the current local inputs for the study's provenance check, and ReportLab.
"""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json, re, shutil, subprocess, sys, tempfile
from hashlib import sha256

base = Path.cwd()
sys.path.insert(0, str(base))
from tools.signal_lab import build, provenance

review = Path("reports/timing-review")
study = Path("reports/btc-lead-lag")
edition = review / "edition"
runtime = Path.home()/".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"

def edit(s, old, new):
    if old not in s:
        raise ValueError("Check changed source text: " + old[:70])
    return s.replace(old,new)

def manuscript(s):
    # Apply presentation edits only in the packaged copy. No numbers are recomputed here.
    for a,b in [
        ("Milliseconds after the Binance trade, on the venues’ own clocks.", "Milliseconds after the BTC trigger on venue clocks."),
        ("quiet moments in the same contract","control times in the same contract"),
        ("more than at quiet moments in August","more than at control times in August"),
        ("Give every matched group its own worst-case clock error. The effect stays clearly above zero for errors up to {lost[0]} ms in August’s main sample and {lost[1]} ms in autumn (page 6).",
         "With a worst-case shift per set, the hourly band stays positive through ±{lost[0]} ms in August’s main sample and ±{lost[1]} ms in autumn. By day, autumn reaches zero at ±50 ms (page 6)."),
        ("Quotes follow trades in both seasons, and these clocks cannot fix the exact lag. Report a lag with the clock used, the message timed and the clock error it can survive.",
         "The association repeats in both seasons. The recordings cannot establish which market moved first. Each timing estimate depends on the clock and the event being timed."),
        ("Draw three random moments","Draw up to three random moments"),
        ("No real clock would behave this way, so this is the strictest test a timing error can set. Limits rise in steps of 5 ms, and within each limit the search covers every possible error.",
         "One shift applies to a whole set. The search covers every shift within each 5 ms limit on the stored paths. It leaves the original matched sample fixed."),
        ("A clock error does not explain it either.", "The gap survives constant clock shifts."),
        ("Allow errors up to 300 ms, different in each period.", "Shift each period separately in 25 ms steps through ±300 ms."),
    ]:
        s=edit(s,a,b)
    return s

def render(out, source):
    # The trusted project package is imported from an isolated staging tree.
    stage=out.parent/'src'
    mod=stage/'tools/signal_lab'
    mod.mkdir(parents=True)
    for d in (stage/'tools',mod):
        (d/'__init__.py').touch()
    (mod/'report.py').write_text(source)
    shutil.copyfile('tools/signal_lab/paperkit.py',mod/'paperkit.py')
    try:
        import reportlab
        python=sys.executable
    except ImportError:
        python=runtime
    subprocess.run([str(python),'-I','-B','-c',
        'import sys;sys.path.insert(0,sys.argv.pop(1));from tools.signal_lab.report import main;main()',
        str(stage.resolve()),'--out',str(out/'signal-and-delay')], check=True)

def main():
    edition.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=edition) as temp:
        out=Path(temp)/'Signal and Delay'
        out.mkdir()
        data=build.gather()
        new=provenance.run(provenance.CHECK)
        old=data["provenance"]
        for key in old.keys() | new.keys():
            if old.get(key)!=new.get(key) and key not in ('research_files','analysis_code'):
                raise ValueError("Changed study input: "+key)
        data["provenance"]=new
        original=Path("tools/signal_lab/report.py").read_text()
        source=manuscript(original)
        render(out,source)
        for name in build.ASSETS:
            if name not in ("signal-and-delay.pdf","evidence.js"):
                shutil.copyfile(build.SITE/name,out/name)
        (out/"evidence.js").write_text("window.EVIDENCE = "+json.dumps(data,allow_nan=False,ensure_ascii=False,separators=(",",":"))+";\n")
        for name in ("timing-review.pdf","missing.csv","width.csv"):
            shutil.copyfile(review/name,out/name)
        shutil.copyfile(review/"index.html",out/"sensitivity.html")
        page=out/'index.html'
        page.write_text(edit(page.read_text(),'<span>Historical observations · All times UTC</span>',
            '<span><a href="sensitivity.html">Sensitivity tests</a> · <a href="timing-review.pdf">Scientific review</a></span>'))
        build.version_assets(out)
        for k,h in new["analysis_code"].items():
            if build.digest(Path(k))!=h:
                raise ValueError("Source changed during build: "+k)
        guide=(study/'defense.md').read_text().replace('signal-lab/dist/index.html','index.html')
        guide=edit(guide,'../../tools/signal_lab/README.md','rebuild.md')
        guide=edit(guide,'the result stays above zero up to','the hourly lower bound stays above zero up to')
        guide=edit(guide,'| Its 95% band reaches zero | ±135 ms | ±85 ms | ±55 ms |',
            '| Hourly 95% band reaches zero | ±135 ms | ±85 ms | ±55 ms |\n| Daily 95% band reaches zero | ±135 ms | ±85 ms | ±50 ms |')
        guide=edit(guide,'A clock error does not explain it.', 'The gap persists under the tested constant shifts.')
        guide=edit(guide,'## A three-minute demonstration',
          'The main comparison uses random non-shock controls. All 37 daily averages are positive. Requiring nearly still BTC prices leaves 34 positive dates among 36 with eligible observations.\n\n[Interactive sensitivity tests](sensitivity.html) · [Technical review](timing-review.pdf)\n\n## A three-minute demonstration')
        (out/'defense.md').write_text(guide)
        (out/'rebuild.md').write_text("This guide uses paths in the original research repository. The offline edition includes derived evidence only. Run tools/timing_review/edition/build.py there after the steps below to apply the presentation edits.\n\n"+Path("tools/signal_lab/README.md").read_text())
        for name in ("challenge-plan.md","paper.md","timestamp-audit.md"):
            shutil.copyfile(study/name,out/name)
        (out/'evidence').mkdir()
        # The simulation cited in the defense guide is outside the main paper manifest.
        calibration=study/'evidence/calibration.json'
        sim=json.loads(calibration.read_text())
        assert len(sim["seeds"])==5 and sim["cases"][0]["extra_ms"]==0
        shutil.copyfile(calibration,out/'evidence/calibration.json')
        for k,h in new["evidence"].items():
            path=out/'evidence'/(k+'.json')
            shutil.copyfile(study/'evidence'/path.name,path)
            assert build.digest(path)==h
        (out/'evidence/provenance.json').write_text(json.dumps(new,indent=2))
        # Keep historical material limited to the professor's questions and the timestamp audit.
        history=(study/'paper.md').read_text()
        (out/'paper.md').write_text("# December 10 baseline excerpt\n\nFor historical context only. See defense.md for the revised evidence.\n\n"+history[history.index('## 9. '):history.index('## 10. ')])
        shutil.copyfile(study/'timestamp-audit.json',out/'timestamp-audit.json')
        def portable_link(m):
            label,url=m.groups()
            if url.startswith(('https://','http://','#','mailto:')):
                return m[0]
            target=url.removeprefix('../../reports/btc-lead-lag/').replace('signal-lab/dist/index.html','index.html').replace('../timing-review/audit.md','timing-review.pdf')
            if '..' not in Path(target).parts and (out/target.split('#')[0]).is_file():
                return f'[{label}]({target})'
            return label+" (project file `"+url+"`)"
        for name in ('challenge-plan.md','timestamp-audit.md','rebuild.md','paper.md'):
            doc=out/name
            doc.write_text(re.sub(r'!?\[([^\]]+)\]\(([^)]+)\)',portable_link,doc.read_text()))
        for link in re.findall(r'\]\(([^)]+)\)',guide):
            if not link.startswith("https://"):
                assert (out/link.split('#')[0]).is_file(),link
        (out/'START HERE.txt').write_text(
            "Signal & Delay   /   IE 421   /   December 20, 2026\n\n"
            "Extract the entire folder. Open index.html locally to explore the study.\n"
            "Read signal-and-delay.pdf for the paper and defense.md for the presentation guide.\n"
            "Open sensitivity.html to vary missing outcomes and quote timestamps.\n"
            "The technical review examines the earlier December 19 analysis. Its bootstrap uses a separate implementation. "
            "Read the updated paper for the main estimates. The observed arrival order cannot establish physical event order.\n\n"
            "The evidence manifest identifies the underlying analysis code. This edition clarifies control selection, resampling and clock assumptions. "
            "SHA256SUMS.txt identifies the resulting presentation files. The original repository and local data are required to reproduce the study.\n")
        for p in out.glob("*.js"):
            subprocess.run(["node","--check",str(p)],check=True)
        files=sorted(p for p in out.rglob('*') if p.is_file())
        hashes="".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out)}\n" for p in files)
        check=out/'SHA256SUMS.txt'
        check.write_text(hashes)
        files.append(check)
        dest=Path(temp)/'Signal-and-Delay.zip'
        with ZipFile(dest,'w') as z:
            for p in files:
                z.writestr(ZipInfo(str(p.relative_to(temp)),(2026,12,20,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
        with ZipFile(dest) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for p in files:
                assert z.read(str(p.relative_to(temp)))==p.read_bytes()
        for p in files:
            target=edition/p.relative_to(out)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,target)
        dest.replace(edition/dest.name)
        print("Verified",len(files),"offline files")

if __name__=='__main__':
    main()

"""Bundle only the reviewed public analysis outputs, scripts, tests and documentation."""
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT=Path("reports/timing-review")
SRC=Path("tools/timing_review")
FINAL=ROOT/"timing-review.zip"
FILES=(
    "README.md reference.json protocol.md followup.md audit.md replication.md replication.txt missing-methods.md "
    "width-methods.md timing-review.pdf index.html missing.json missing.csv missing-days.json "
    "width.csv width.json width-days.json spread.json anchor.json"
).split()
SOURCES=("__init__.py anchor_audit.py challenge_missing.py independent.py missing.py package.py "
         "print_review.py reader.html reader.py spread.py width.py width_days.py").split()
TESTS=["test_review_width.py","test_review_missing.py"]


def checked():
    files=[ROOT/name for name in FILES]+[SRC/name for name in SOURCES]+[Path("tests")/name for name in TESTS]
    for p in files:
        if not p.is_file() or p.is_symlink():
            raise ValueError(str(p))
        if p.suffix==".md":
            for dest in re.findall(r"\]\(([^ )]+)\)",p.read_text()):
                if dest.startswith("https://"):
                    continue
                if not (p.parent/dest.split("#")[0]).exists():
                    raise ValueError((p,dest))
    html=(ROOT/"index.html").read_text()
    data=json.loads(html.split("const [M,D,W]=",1)[1].split(";\n",1)[0])
    if data != [json.loads((ROOT/f"{n}.json").read_text()) for n in ("missing","missing-days","width")]:
        raise ValueError("Reader data differ")
    if len((ROOT/'missing.csv').read_text().splitlines())!=2542 or len((ROOT/'width.csv').read_text().splitlines())!=76:
        raise ValueError("Wrong number of scenarios")
    return files


def run():
    files=checked()
    data={str(p):p.read_bytes() for p in files}
    data["SHA256SUMS.txt"]="".join(f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k,v in data.items()).encode()
    data["START HERE.txt"]=("Signal & Delay  /  Scientific supplement\n\n"
        "Extract the archive, then open reports/timing-review/index.html or timing-review.pdf.\n"
        "The two files also work individually offline. All source tables and review notes are alongside them.\n"
        "The complete project with its cached inputs is needed for reruns and original study references.\n").encode()
    with ZipFile(FINAL,"w") as f:
        for path,body in data.items():
            info=ZipInfo("Signal and Delay Review/"+path,(2026,12,20,0,0,0))
            info.compress_type=ZIP_DEFLATED
            f.writestr(info,body)
    with ZipFile(FINAL) as f:
        if f.testzip() is not None or len(f.namelist())!=len(data):
            raise ValueError("Archive integrity failure")
        for path,body in data.items():
            if f.read("Signal and Delay Review/"+path)!=body:
                raise ValueError(path)
    print("Verified",len(data),"entries,",FINAL.stat().st_size,"bytes")


if __name__=="__main__":
    run()

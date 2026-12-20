"""Render the lead–lag paper from Markdown to a print-ready PDF.

The Markdown is converted with the `markdown` package and styled for US Letter print, then printed with the
project's headless Chromium. The HTML is written to a temporary folder with a <base> element pointing at the
paper's folder, so the figure paths in the Markdown resolve without copying files.

    .venv/bin/python -m tools.speed_bump.render_paper
"""

from argparse import ArgumentParser
from pathlib import Path
import html
import re
import subprocess
import tempfile

import markdown

CHROME = Path("data/local/speed-bump/browser/chromium_headless_shell-1234/chrome-headless-shell-mac-arm64/"
              "chrome-headless-shell")

CSS = """
@page { size: Letter; margin: 0.75in 0.8in 0.8in; }
@page { @bottom-center { content: counter(page); font: 8.5pt "Helvetica Neue", Arial, sans-serif; color: #5f6d7b; } }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: Charter, "Iowan Old Style", Georgia, serif; font-size: 10.4pt; line-height: 1.45;
       color: #16263f; margin: 0; }
h1, h2, h3, h4 { font-family: "Helvetica Neue", Arial, sans-serif; color: #16263f; line-height: 1.2;
                 break-after: avoid; }
h1 { font-size: 19pt; margin: 0 0 6pt; }
h2 { font-size: 13pt; margin: 18pt 0 6pt; padding-bottom: 3pt; border-bottom: 1px solid #e4e9ef; }
h3 { font-size: 11pt; margin: 12pt 0 4pt; }
h1 + p { color: #5f6d7b; font-size: 9.5pt; margin-top: 0; }
p, li { orphans: 3; widows: 3; }
p:has(> strong:only-child) { break-after: avoid; }
a { color: #125d9f; text-decoration: none; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.6pt; background: #f3f5f8; padding: 0 2px;
       border-radius: 2px; }
pre { background: #f3f5f8; padding: 6pt 8pt; border-radius: 3px; font-size: 7.8pt; line-height: 1.3;
      white-space: pre-wrap; }
pre code { background: none; padding: 0; }
blockquote { margin: 8pt 0; padding: 4pt 10pt; border-left: 3px solid #125d9f; background: #f5f8fb; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0 10pt; font-size: 8.8pt; line-height: 1.3; }
thead { display: table-header-group; }
th { text-align: left; border-bottom: 1.2px solid #16263f; padding: 3pt 5pt; font-family: "Helvetica Neue",
     Arial, sans-serif; font-weight: 600; }
td { border-bottom: 1px solid #e4e9ef; padding: 3pt 5pt; vertical-align: top; }
p:has(> img) { margin: 10pt 0 2pt; text-align: center; break-inside: avoid; break-after: avoid; }
img { max-width: 100%; }
p:has(> img) + p { font-size: 8.8pt; color: #3d4b5c; margin-top: 2pt; break-before: avoid; }
h2#references { break-before: page; }
tr { break-inside: avoid; }
table + p:has(> em:only-child) { break-before: avoid; }
.footnote { font-size: 8.6pt; }
"""


LIST_ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s")


def github_lists(text):
    """Python-Markdown needs a blank line before a list; GitHub does not. Insert one outside code fences."""
    out, fenced = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        previous = out[-1] if out else ""
        if (not fenced and LIST_ITEM.match(line) and previous.strip() and not LIST_ITEM.match(previous)
                and not previous.startswith(" ")):
            out.append("")
        out.append(line)
    return "\n".join(out) + "\n"


def render(source, pdf, chrome):
    text = source.read_text(encoding="utf-8")
    # Two-space nesting, as GitHub renders it.
    body = markdown.markdown(github_lists(text), tab_length=2,
                             extensions=["tables", "fenced_code", "footnotes", "sane_lists", "toc", "attr_list", "smarty"])
    title = html.escape(text.splitlines()[0].lstrip("# ").strip())
    page = (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{title}</title>"
            f"<base href='{source.parent.resolve().as_uri()}/'><style>{CSS}</style></head><body>{body}</body></html>")
    with tempfile.TemporaryDirectory() as folder:
        index = Path(folder) / "paper.html"
        index.write_text(page, encoding="utf-8")
        subprocess.run([str(chrome.resolve()), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", f"--print-to-pdf={pdf.resolve()}", index.as_uri()],
                       check=True, capture_output=True)
    return pdf


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("reports/btc-lead-lag/paper.md"))
    parser.add_argument("--pdf", type=Path, default=Path("reports/btc-lead-lag/paper.pdf"))
    parser.add_argument("--chrome", type=Path, default=CHROME)
    args = parser.parse_args()
    print(render(args.source, args.pdf, args.chrome))


if __name__ == "__main__":
    main()

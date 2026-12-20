# Verification note

December 20, 2026, for the 24-page [paper.pdf](paper.pdf). All checks pass. The items under "Differences from the original" and "Not confirmed" need an author's eye.

## Numbers

`check.py` compares the paper with the hash-checked evidence files and with the original report.

| Check | Result |
| --- | --- |
| Table rows rebuilt from the evidence | 71, all match |
| Sentences with estimates rebuilt from the evidence, word for word | 110, all match (350 numbers) |
| Other numbers in the text: dates, thresholds and definitions | 175, each found in the original or in the list of additions below; I read them in context |
| Numbers of the original report missing from the paper | 0 of 339 |
| Original report: `.md`, `.pdf` and the copy in `Submission/` | unchanged, same hashes as before the rewrite |

Series in the 12 figures come from the original report's own drawing code. The exception is the arrival-time rows of Figure 8, which come straight from the evidence. Redrawing gives identical files.

## References and layout

- A build from an empty folder gives no overfull or underfull boxes, undefined references, missing citations or other warnings.
- All 19 tables and 12 figures are cited in the text and numbered in order of first mention. All 11 references are cited.
- Every embedded font is Computer Modern, including inside the figures, which are vector graphics.
- I looked at all 24 rendered pages. Margins are clean, no heading is stranded at the foot of a page, and no label or table is clipped.

## Differences from the original

**Numbers it does not print.** They come from the evidence files and mostly fill in denominators:

- 20,102 shocks in total, and the known controls in Table 3
- matched sets for the lower rows of Table 4
- shocks behind Figures 2, 3 and 9 and Tables 11 and 12
- pairs outside the axis of Figure 5, and 8,405 futures shocks in Figure 7 and Table B1
- estimates and counts for the arrival rows of Figure 8
- pair counts in Table 13 and outcome counts in Table 14
- the distance of 9,562.4 km and the refractive index of 1.47
- the 0.1-cent tick and the recording times of the plans, from `challenge-plan.md`

**Statements it does not make:**

- Both records use Binance's spot BTC/USDT trades. For autumn I confirmed this from the raw file: its trade IDs continue the August spot series, and its prices have the spot market's 0.01 step.
- Young (2026) also concludes that a one-site recording leaves a constant clock offset unresolved. This rests on that paper's abstract.
- Proposition 1 and the numbered equations write out definitions and arguments that the original gives in words.
- "5 to 8 points" in Section 5.3 summarizes estimates from 5.09 to 7.80.

## Not confirmed

- **Soler Gonzálvez, "The Magic Window":** cited as in the original. A web search found no public copy.
- **The December 10 paper:** the original calls it unchanged, and Appendix D says it has not been revised. On this branch, `reports/btc-lead-lag/paper.md` is staged for deletion by someone else.
- **The plans in Appendix C:** these are the project's own records and have no outside registration.
- **Biographies and contact details:** Shuming Zhao's email and LinkedIn address stand in the note on page 1, as they supplied them on December 20. The original and the repository have no biographies and no contact details for the other three authors, so the paper has none. A comment near the end of `paper.tex` marks where they can go.

The analysis code did not change, so I did not rerun the repository's tests.

## Repeat the checks

Run these from the project folder:

```bash
.venv/bin/python -I -B reports/paper/check.py
```

```bash
.venv/bin/python -I -B reports/paper/figures.py
```

```bash
cd reports/paper && latexmk -pdf paper.tex && latexmk -bibtex -c paper.tex
```

# The argument of the paper, section by section

[paper.pdf](paper.pdf) rewrites [signal-and-delay.md](https://github.com/uiuc-ie421-hft-tech-fall-2026/group_16/blob/4bd1ac36e873dd1eb19f01e6d566c056a09a738b/reports/btc-lead-lag/signal-and-delay.md) around one question: when the price of Bitcoin jumps on Binance, how long do Polymarket's five-minute quotes take to follow?

| Section | Question it answers | Why the next section follows |
| --- | --- | --- |
| 1 Introduction | What do we want to know? | The delay looks like a difference between two timestamps, so the paper starts by taking it. |
| 2.1 The two records | Which data can show a response? | With contracts and stamps defined, one jump can be followed by hand. |
| 2.2 One price move | What does a single jump look like? | The quote moved after 72 ms, but quotes move all the time, so ordinary movement must be measured. |
| 2.3 Shocks, controls, hits | Do quotes move more often after a jump? | They do, but a hit does not say how far, and a quote already drifting would count. |
| 2.4 Size | How far do they move? | +3.96 cents in August and +1.15 in autumn. Autumn looks smaller because it is slower, which returns to the question of time. |
| 2.5 Time | How long do they take? | The medians are 95 to 278 ms. Each is the difference between two clocks, so we must ask what it measures. |
| 3 Differences between timestamps | Do the records determine the delay? | They do not. Two clock histories fit the same file, 19.4% of autumn pairs change order on one server's clock, and planted delays are mistimed. The association hardly changes, so the question becomes how much error it can bear. |
| 4 Bounded clock error | How large an error does the association withstand? | Up to 130 ms in August and 50 ms in autumn, in the worst case. Clock error is only one way to be misled. |
| 5 Other explanations | Could missing outcomes, chosen settings or the procedure itself produce it? | Where both sides are quoted, missing outcomes and settings do not explain it. Two of the four falsification checks fail, so we claim a link and no measured lead. A comparison between periods asks less of the clocks. |
| 6 The order hold (secondary) | Does the delay change when Polymarket changes its rule? | It fell on August 17, but the autumn prediction failed and the meaning of a stamp changed. The records should therefore be searched for signs of clock error. |
| 7 Two diagnostics (secondary) | Do the records show such signs? | Some quotes move sooner than distance allows, and an alarm finds changes but never a constant error. The evidence is then complete. |
| 8 Discussion | What does each technique establish, what should others do, and what limits the study? | The opening question can now be answered. |
| 9 Conclusion | How long do the quotes take? | The association is established. The delay, the order of the markets and the role of the hold are not. |

The appendices hold supporting detail: A settlement windows, B data quality and verification, C which analyses were fixed in advance and which were added later, D code.

Sections 2 to 5 hold the primary results. Table C1 gives the status of each analysis, for August and for autumn.

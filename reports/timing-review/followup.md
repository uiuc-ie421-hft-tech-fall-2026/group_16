# Post-score checks · December 19

The hour-based results were visible before these checks. We retain the original protocol and add the following challenges.

- Resample whole UTC dates instead of hours in each new experiment. In the width comparison weight the two parts of August 17 together. There are 14 August dates and 23 autumn dates. Retain 2,000 draws, the grid and the respective band rules.
- Independently rebuild the autumn 250 ms outcomes using the tape's first crossing at each shifted trigger. Repeat the main scenario using the pre-shift tick. Compare with the alternate rule that re-reads the tick size at each shifted trigger. The alternate rule is a diagnostic. Do not retune the grid.
- At zero shift restrict attention to records with valid two-sided quotes strictly before the detector time. For each shock with at least one such control, average those controls. Stress every loss of follow-up against the result. Report the discarded counts separately. This answers a narrower question and does not recover missing prices.
- Cross-check quoted results against stored output. Examine how using the first qualifying Binance trade instead of the last print at the detector, allowing both orders in the publication timing check, and filling in the gaps between the original clock grid points change the interpretation.

## December 20 UTC · response to Claude Code

The CLI reviewer asked whether the undrawn control slots used the shock group's hit rate. The script already uses the observed **control** rate. Only the time group comes from the parent shock. Also show all undrawn slots as hits.

Claude raised potential differences in pre-trigger bid–ask spreads. Report the distribution among eligible shocks and controls using the last valid quote strictly before the original anchor, and repeat the width comparison using observations with a one-cent spread at that time. Freeze the selection across offsets. A quoted spread is a price difference. Response width is an elapsed time. This restriction checks baseline composition only. It cannot control every difference between seasons.

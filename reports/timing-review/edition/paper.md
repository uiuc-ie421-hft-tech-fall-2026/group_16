# December 10 baseline excerpt

For historical context only. See defense.md for the revised evidence.

## 9. The professor's questions

| Question (paraphrased) | Evidence in this study | Status |
| --- | --- | --- |
| **Where are the systems hosted?** | **Third-party.** CCXT's July 2026 latency map: Binance's public order-book endpoint answers fastest from Tokyo (8 ms to first byte), Polymarket's from London (17 ms, against 32 ms from Frankfurt and 87 ms from New York). Polymarket's NEX documentation recommends AWS PrivateLink in London, "in the same zone as NEX". **Archive.** In the audited August 20 contract, PMData's receipt time minus Polymarket's timestamp has a median of 5.5 ms, which fits a collector close to Polymarket's publisher if the two clocks agree. **Live.** The minimum receipt differences sit just above the fiber times from Tokyo and London (Section 7). | Reported, not confirmed for the matching engines. Used only to set speed-of-light scenarios. |
| **Who sets the BTC reference, and when is it official?** | Chainlink BTC/USD, as a 60-second TWAP since August 14 (30 seconds from August 7). In the archive, observation timestamps fall on whole seconds, and on August 20 PMData received each report a median 1.400 s after observation (p95 2.018 s). Node identities, locations and quorum times are not in the archive. | Documented to the archive's limits. Chainlink sets the strike and fair value; it is not used as a clock. |
| **List every timestamp from both venues.** | Section 3.2 and the [timestamp audit](timestamp-audit.md): Binance `T` (and `E` live); Polymarket `timestamp`; PMData receipt; Chainlink observation, validity and receipt times; the laptop's wall-clock and monotonic receipt. Order-receipt, matching, send and NIC times are not available. | Complete for the available fields. |
| **A receipt time belongs to one observer.** | The live recorder scores the same events on venue and receipt clocks, matches shocks across the two, and measures each feed's receipt delay (Section 7). | One two-hour run in Champaign. A second recorder elsewhere is the next step. |
| **Use the prior IE 421 work on AWS, PTP and hardware timestamps.** | AWS's enhanced Time Sync Service gives supported Linux EC2 instances a local PTP hardware clock with microsecond-level accuracy, and its ClockBound daemon reports error bounds. A prior IE 421 project built a distributed recorder for crypto exchange feeds with nanosecond-accuracy timestamping. Recorders near Tokyo and London on such clocks would put both feeds on one bounded timebase at each site. | Not run: no cloud deployment within the project's scope. Proposed as the validation design. |


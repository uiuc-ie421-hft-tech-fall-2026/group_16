# Tool inventory

Run every command from the repository root with the virtual environment active.
Use `--help` for complete arguments. Outputs should normally go under ignored
`data/local/` unless a compact artifact is deliberately reviewed for `reports/`.

## Order-book capture and historical data

| Tool | Purpose | Network or input |
|---|---|---|
| [`orderbook-analysis/analyze.py`](orderbook-analysis/README.md) | Reconstruct flattened L2 Parquet, audit gaps and ordering, and produce charts | Local Parquet |
| `vike_archive_probe.py` | Inventory the Vike archive and inspect bounded downloads | Vike manifest/archive; full partitions may require `VIKE_API_KEY` |
| `profile_vike_books.py` | Stream and summarize a local Vike book-events partition | Local Parquet |
| `fetch_vike_market_details.py` | Resolve condition IDs observed in a Vike file | Local Parquet and Vike API |
| `vike_other_event_probe.py` | Join Gamma event metadata to exact-token Vike statistics | Saved Gamma JSON and Vike API |
| `vike_partition_scan.py` | Scan synchronized as-of books for an exact-one basket | Saved event probe and Vike API |
| `fetch_vike_partition_depth.py` | Fetch finite depth for a saved partition observation | Saved candidate and Vike API |

## Logical graphs and arbitrage

| Tool | Purpose | Network or input |
|---|---|---|
| `dynamic_relation_graph.py` | Fetch a keyset-paginated Gamma census, retrieve candidate neighborhoods, and compile independently audited relations | Public Gamma API or saved catalog |
| `audit_relation_discovery.py` | Audit conservative negative-risk groups and Vike replay readiness | Saved Gamma and probe JSON |
| `combinatorial_arbitrage.py` | Compile relation constraints and solve quote/depth LPs | Local relation and quote JSON |
| `replicate_shi_zhai.py` | Reproduce the repository's paper-style Fed and live graph experiments | Saved local research artifacts |

Vike credentials are optional for the repository as a whole. Tools that call
keyed Vike endpoints read `VIKE_API_KEY` from the environment and never write it
to reports. Public Polymarket snapshot, Gamma, and WebSocket workflows require no
wallet or API key.

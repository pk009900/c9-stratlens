# C9 StratLens — Contract-First Engineering Guidelines

## 1. Strict GRID Data Compliance (Zero-Leak Rule)
- NEVER copy, decompress to disk, or commit any file from `../stl-hackathon-2026-grid-starter/`, `*.zst`, `*.jsonl`, `meta/*.csv`, `*.parquet`, `*.sqlite`, or `*.duckdb`.
- Always stream `.jsonl.zst` via `zstandard.open(...)` using `STL_DATA_DIR` (default `../stl-hackathon-2026-grid-starter`).
- Only aggregated, coach-facing scouting summaries (cluster counts, rates, sample sizes) may be written to `web/public/data/`.
- Run `python3 scripts/verify_no_data_leak.py` before every commit.

## 2. GRID Event & Supplement Parsing Invariants
- Split multi-session feeds (`2855006`, `2890336`) on `grid-started-feed` -> `grid-ended-feed`.
- Respect `session_valid` from `meta/games.csv` and final `seriesState.valid`.
- Drop rolled-back games (`series-!started-game`) and reversed purchases (`player-!purchased-item`).
- Join teams and players by GRID string `id`, never by broadcast name.
- Quality-aware 3D supplement extraction:
  - `quality == "ok"`: use `interpolated.position` and `interpolated.view`.
  - `quality == "gap_exceeded"`: NEVER use `interpolated`; pick `frame_before` or `frame_after` with smaller `abs(offset_ms)`.
  - Recover `in_grid == false` pre-round Sentinel setups by matching `(game_id, player_id, occurred_at)` into each round's `[freezetime_start, freezetime_end]` window.
  - Tag precision (`5hz` vs `1hz`) from `frame_after.offset_ms - frame_before.offset_ms > 600`.

## 3. Coach-First UX & Evidence Contract
- Every tendency must display exact evidence (`n/N` rounds, percentage, sample size, and Wilson 95% confidence interval).
- Time-slice Operator/Odin profiling into `0-20s`, `20-40s`, and `40s+` windows from `round-ended-freezetime`.
- Zero raw chatbot prompt box: all scouting insights must be visually inspectable via interactive map heatmaps, aim vectors, filters, and anti-strat cards.

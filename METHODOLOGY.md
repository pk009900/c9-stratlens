# C9 StratLens — Technical Methodology

## 1. Contract-First GRID Ingestion & Data Hygiene
Raw GRID feeds contain structural edge cases that silently corrupt naive analytics. Our streaming ETL (`etl/build_scouting_data.py`) streams `.jsonl.zst` files directly via `zstandard.open` (never decompressing to disk) and enforces:
1. **Multi-session isolation:** Resets active state on every `grid-started-feed` envelope (safely handling multi-session series such as `2855006` and `2890336`).
2. **Rollback removal:** Tracks `series-!started-game` target IDs and excludes all events from abandoned/restarted maps (11 rolled-back maps cleanly dropped).
3. **Session validity & stable IDs:** Joins strictly on GRID string `team_id` / `player_id` and filters against `session_valid` in `meta/games.csv`.
4. **Zero-leak enforcement:** Only aggregated team/map summaries (cluster counts, percentages, Wilson CIs) are written to `web/public/data/`. `scripts/verify_no_data_leak.py` runs locally and in GitHub Actions CI.

## 2. Quality-Aware 3D Ability & Pre-Round Setup Recovery
- **Quality handling:** For `quality == "ok"`, we use `interpolated.position` and `interpolated.view`. For `quality == "gap_exceeded"` (typically when a caster dies immediately after casting, causing `frame_after` to come from the next round), we **never** use `interpolated`; instead we select whichever of `frame_before` or `frame_after` has the smaller `abs(offset_ms)` (16,398 artifacts prevented).
- **Pre-round buy-phase recovery:** Sentinels place a large share of defensive trapwires, turrets, and walls during buy phase, which appear in `val-ability-supplements` with `in_grid: false`. By indexing each round's `[freezetime_start, freezetime_end]` timestamps and matching `(game_id, player_id, occurred_at)`, we recover **+46,943 buy-phase setups**.
- **Placement inference:** Because GRID records cast origin rather than landing point, Placeable Sentinel utility applies a 2.5m (250 cm) forward projection along the normalized horizontal aim ray `(vx, vy)` clamped to `map.bounds`, while retaining the mean aim vector for map arrow visualization.

## 3. Time-Sliced Operator Aggression Scoring
At every `round-ended-freezetime` full state, we snapshot team spawn centroids (`defender` and `attacker`) and weapon inventories (`operator`, `odin`, plus mid-round `player-pickedUp-item` events). Every subsequent positional sample (setup, kill, damage, death) is bucketed into `0-20s`, `20-40s`, and `40s+` from freeze end. We project each sample onto the `defender_spawn -> attacker_spawn` axis; defender positions projected `> 0.42` toward attacker spawn are classified as **aggressive forward angles**, directly answering how an Operator player's aggression shifts from early-round (`0-20s`) to mid-round (`20-40s`).

## 4. Spatial Clustering, Evidence & Anti-Strat Generation
Normalized `(nx, ny)` coordinates are clustered on a `16x16` grid with 8-neighbor greedy hotspot merging. Every hotspot reports exact `rounds_hit / total_rounds`, percentage, and **95% Wilson score confidence intervals**. High-confidence patterns feed deterministic **Cloud9 Anti-Strat** counter-plays (and **Self-Scout Predictability Alerts** when inspecting Cloud9 or Cloud9 GC).

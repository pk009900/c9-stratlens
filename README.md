# C9 StratLens — VALORANT & Game Changers Tactical Utility & Operator Profiler

**Cloud9 x JetBrains: Sky's The Limit Hackathon 2026 — Category 1 (VALORANT Tactical Scouting) + Best AI-Powered Workflow Story**

- **Live Zero-Install Demo:** https://pk009900.github.io/c9-stratlens/
- **Methodology:** METHODOLOGY.md
- **JetBrains AI-Powered Workflow Story:** WORKFLOW_STORY.md

## What It Solves
Before every VCT Americas or Game Changers match, coaches spend hours manually scrubbing VODs to map opponent Sentinel setups (Cypher trapwires, Killjoy turrets, Vyse walls, Chamber trips) and track when and where an opponent's Operator player holds aggressive forward angles vs. passive anchors.

**C9 StratLens** turns official GRID VALORANT telemetry + 3D ability supplements into an interactive, coach-first visual scouting platform (zero chatbot prompts, zero API keys, zero setup) covering **329 valid pro series, 812 maps, 16,900 rounds, and 72 teams**—including **Cloud9** (962 rounds) and **Cloud9 GC** (442 rounds).

## Core Capabilities
1. **Utility Placement & Ability Analysis Engine**
   - Priority taxonomy: **Placeable** (Sentinel traps/turrets/walls with 2.5m forward 3D aim-ray placement inference), **Recon**, **Smokes**, **Flashes**, and **Stall**.
   - **Pre-Round Setup Recovery:** Matches `in_grid: false` ability supplement records into each round's `[freezetime_start, freezetime_end]` window—recovering **+46,943 buy-phase setups** that naive `if in_grid` parsers drop.
   - **Quality-Aware 3D Telemetry:** Repairs **16,398 `gap_exceeded`** records (using nearest valid frame instead of corrupted cross-round interpolation) and surfaces `5 Hz` vs `1 Hz` precision badges alongside exact `n/N rounds` and **95% Wilson confidence intervals**.
2. **Time-Sliced Operator & Odin Sniper Profiler**
   - Profiles **5,182 Operator rounds** across `0-20s`, `20-40s`, and `40s+` windows from `round-ended-freezetime`.
   - Computes spawn-vector **Aggressive vs. Passive** angle splits, **Win Rate with OP vs. without OP**, First Blood / First Death impact, and **Player & Agent possession shifts**.
3. **Cloud9 Anti-Strat & 1-Click Self-Scouting**
   - Generates evidence-backed Cloud9 counter-strategies with exact `n/N` sample sizes, plus 1-click **Self-Scout Cloud9** and **Self-Scout Cloud9 GC** predictability audits and **Export Tactical Brief (.md)**.

## Verified GRID Telemetry Audit
| Metric | Verified Count |
|---|---:|
| Valid Pro Series Streamed (VCT Americas, Masters Toronto, GC NA & Championship) | 329 |
| Valid Games (Maps) Analyzed | 812 |
| Rolled-Back Games Dropped (`series-!started-game`) | 11 |
| Total Rounds Analyzed | 16,900 |
| In-Grid Ability Casts Processed | 435,114 |
| Pre-Round Buy-Phase Casts Recovered (`in_grid: false`) | +46,943 |
| `gap_exceeded` Pose Artifacts Repaired | 16,398 |
| Operator Rounds Profiled | 5,182 |
| Raw GRID Data Leaks in Repo (`verify_no_data_leak.py`) | 0 |

## JetBrains Tools Used
- **PyCharm Professional** (`.idea/runConfigurations/`): Unified Python 3.12 ETL + React/TypeScript/Vite development, debugging, and run configurations (`Run_ETL_Pipeline`, `Verify_No_Data_Leak`).
- **JetBrains AI Ultimate / Junie & JetBrains Air** (`.junie/guidelines.md`, `AGENTS.md`): Contract-first guardrails enforcing GRID schema invariants, quality-aware 3D pose extraction, and zero-data-leak compliance.

## Running Locally
1. Keep `stl-hackathon-2026-grid-starter` in a sibling folder (NEVER inside this repo).
2. Run `python3 scripts/verify_no_data_leak.py` to confirm zero GRID data leaks.
3. Optional: run `python3 etl/build_scouting_data.py --scope c9-circuit` to regenerate aggregated bundles.
4. Run `cd web && npm install && npm run dev` to launch locally.

## License & Attribution
Source code is MIT-licensed (see `LICENSE`). Match telemetry is derived strictly as aggregated scouting statistics from official GRID esports data provided for the Cloud9 x JetBrains Sky's The Limit 2026 Hackathon. Raw GRID feeds are excluded from this repository in compliance with the hackathon data license. VALORANT is a trademark of Riot Games, Inc. This project is not endorsed by Riot Games.

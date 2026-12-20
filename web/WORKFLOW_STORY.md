
# Best AI-Powered Workflow Story — Contract-First Guardrails in PyCharm Professional

## The Challenge

Official GRID VALORANT telemetry spans 857 compressed `.jsonl.zst` series (~160 GB uncompressed) plus 856 3D ability supplements, with strict non-redistribution rules and subtle traps (`gap_exceeded` cross-round interpolation, `in_grid: false` buy-phase casts, `series-!started-game` rollbacks, and 1 Hz vs 5 Hz movement rates). Letting an AI coding agent "vibe-code" directly against raw feeds risks both **silent data corruption** and **accidental license violations**.

## Our Contract-First JetBrains Workflow

Before writing ETL or UI code, we authored `.junie/guidelines.md` (mirrored to `[invalid URL]`) inside **PyCharm Professional** with explicit invariants, paired with dedicated PyCharm Run Configurations (`.idea/runConfigurations/Run_ETL_Pipeline.xml` and `Verify_No_Data_Leak.xml`) and automated unit tests (`tests/test_etl_and_compliance.py`).

## Quantified Before vs. After Impact

| Trap Caught by Contract-First Guidelines | Naive First-Pass Behavior | After `.junie/guidelines.md` + PyCharm Tests |
| --- | --- | --- |
| Pre-round Sentinel setups (`in_grid: false`) | Dropped silently (`if c["in_grid"]`) | **+46,943 buy-phase setups recovered** into freezetime windows |
| `gap_exceeded` death-boundary casts | Cross-round teleported coordinates | **16,398 poses repaired** via min `abs(offset_ms)` frame fallback |
| Abandoned/restarted maps (`series-!started-game`) | Inflated round counts & phantom utility | **11 rolled-back maps cleanly dropped** |
| GRID License / Raw File Leaks | Risk of committing `.zst`/`.jsonl`/`meta/*.csv` | **0 leaks** enforced by `verify_no_data_leak.py` in PyCharm & GitHub Actions |

## Why JetBrains Tools Made the Difference

Running the Python 3.12 ETL, compliance test suite, and React/TypeScript/Vite tactical map canvas inside a single **PyCharm Professional** workspace—governed by `.junie/guidelines.md` and accelerated with **Junie / JetBrains Air**—compressed a multi-week esports analytics pipeline into a verified, zero-leak, coach-ready product in a single sprint.

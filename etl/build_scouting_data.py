#!/usr/bin/env python3
"""
C9 StratLens — Contract-First GRID VALORANT ETL Pipeline.

Streams compressed GRID .jsonl.zst feeds + val-ability-supplements directly from
STL_DATA_DIR (never decompressing to disk or copying raw data into the repo) and
writes compact, strictly aggregated scouting bundles to web/public/data/.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import pathlib
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

import zstandard as zstd

# Priority utility taxonomy matching Cloud9 Category 1 Submission Specifics
ABILITY_TIERS: dict[str, set[str]] = {
    "placeable": {
        "trapwire", "cyber-cage", "spycam",
        "turret", "alarmbot", "nanoswarm",
        "shear", "arc-rose", "razorvine",
        "trademark", "rendezvous",
        "sonic-sensor", "barrier-mesh", "gravnet",
        "barrier-orb",
    },
    "recon": {
        "recon-bolt", "owl-drone",
        "haunt", "prowler", "seize",
        "stealth-drone", "trailblazer", "seek",
        "dizzy", "wingman", "boom-bot", "zero-point",
    },
    "smokes": {
        "dark-cover", "sky-smoke", "toxic-screen", "poison-cloud",
        "nebula", "high-tide", "ruse", "fast-lane", "cascade", "cove",
        "cosmic-divide", "viper-s-pit", "orbital-strike", "smoke",
    },
    "flashes": {
        "flashpoint", "paranoia", "blindside", "flash-drive",
        "guiding-light", "leer", "curveball", "fault-line",
        "aftershock", "nova-pulse", "relay-bolt", "flash",
    },
    "stall": {
        "paint-shells", "snake-bite", "incendiary", "hot-hands",
        "mosh-pit", "slow-orb", "guided-salvo", "frag-ment",
        "blaze", "blast-pack", "shock-bolt", "rolling-thunder",
    },
}

ABILITY_TO_TIER: dict[str, str] = {}
for _tier, _names in ABILITY_TIERS.items():
    for _n in _names:
        ABILITY_TO_TIER[_n] = _tier

# Target pro circuits covering Cloud9 (VCT Americas), Cloud9 GC (GC NA), & international benchmarks
C9_CIRCUIT_PREFIXES = (
    "VCT Americas",
    "VALORANT Masters",
    "Game Changers NA",
    "Game Changers Championship",
)

SNIPER_WEAPONS = {"operator", "odin"}
PLACEABLE_PROJECTION_CM = 250.0  # 2.5m forward aim-ray placement inference


def classify_ability(ability_id: str | None) -> str:
    if not ability_id:
        return "other"
    a = ability_id.strip().lower()
    if a in ABILITY_TO_TIER:
        return ABILITY_TO_TIER[a]
    if any(k in a for k in ("trap", "turret", "bot", "wall", "wire", "trip", "cage", "sensor", "vine", "shear", "rose")):
        return "placeable"
    if any(k in a for k in ("recon", "drone", "haunt", "prowler", "eye", "scan", "dart", "dog", "wolf")):
        return "recon"
    if any(k in a for k in ("smoke", "screen", "cloud", "nebula", "tide", "cover", "ruse")):
        return "smokes"
    if any(k in a for k in ("flash", "blind", "paranoia", "leer", "stun", "fault")):
        return "flashes"
    if any(k in a for k in ("molly", "swarm", "bite", "burn", "slow", "nade", "shell", "salvo", "shock")):
        return "stall"
    return "other"


def parse_iso_ms(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1))


def extract_supplement_pose(rec: dict[str, Any]) -> tuple[dict[str, float] | None, dict[str, float] | None, bool]:
    """
    Contract-first quality-aware 3D pose extractor:
    - quality == 'ok': use interpolated position & view
    - quality == 'gap_exceeded': NEVER use interpolated; use frame_before or frame_after
      with smaller abs(offset_ms)
    - missing_after / missing_before: use interpolated if present else available frame
    Returns (pos, view, is_5hz).
    """
    quality = rec.get("quality", "")
    fb = rec.get("frame_before")
    fa = rec.get("frame_after")
    interp = rec.get("interpolated")

    is_5hz = True
    if fb and fa and fb.get("offset_ms") is not None and fa.get("offset_ms") is not None:
        if (fa["offset_ms"] - fb["offset_ms"]) > 600:
            is_5hz = False

    if quality == "gap_exceeded":
        candidates = [f for f in (fb, fa) if f and f.get("position")]
        if not candidates:
            return None, None, is_5hz
        best = min(candidates, key=lambda f: abs(f.get("offset_ms", 1e9)))
        return best.get("position"), best.get("view"), is_5hz

    if interp and interp.get("position"):
        return interp.get("position"), interp.get("view"), is_5hz

    for f in (fb, fa):
        if f and f.get("position"):
            return f.get("position"), f.get("view"), is_5hz

    return None, None, is_5hz


def norm_xy(x: float, y: float, bounds: dict[str, Any]) -> tuple[float, float]:
    mn = bounds.get("min") or {}
    mx = bounds.get("max") or {}
    x0, x1 = float(mn.get("x", 0.0)), float(mx.get("x", 1.0))
    y0, y1 = float(mn.get("y", 0.0)), float(mx.get("y", 1.0))
    dx = (x1 - x0) if abs(x1 - x0) > 1e-6 else 1.0
    dy = (y1 - y0) if abs(y1 - y0) > 1e-6 else 1.0
    nx = max(0.0, min(1.0, (x - x0) / dx))
    ny = max(0.0, min(1.0, (y - y0) / dy))
    return nx, ny


def zone_label(nx: float, ny: float) -> str:
    row = "North" if ny < 0.33 else ("Mid" if ny < 0.67 else "South")
    col = "West" if nx < 0.33 else ("Center" if nx < 0.67 else "East")
    return f"{row}-{col}" if row != "Mid" or col != "Center" else "Mid-Center"


def time_bucket(elapsed_s: float) -> str:
    if elapsed_s < 0:
        return "buy_phase"
    if elapsed_s < 20.0:
        return "0-20s"
    if elapsed_s < 40.0:
        return "20-40s"
    return "40s+"


def process_series(args: tuple[str, str, str, str, str, set[str]]) -> dict[str, Any]:
    """Process one VALORANT series (.jsonl.zst + optional ability supplement)."""
    series_id, event_name, feed_path, supp_path, scheduled_start, valid_game_ids = args

    stats = {
        "series_id": series_id,
        "event": event_name,
        "games_valid": 0,
        "games_rolled_back": 0,
        "rounds_total": 0,
        "casts_in_grid": 0,
        "casts_recovered_pre_round": 0,
        "casts_gap_fixed": 0,
        "op_rounds": 0,
    }

    # 1. Load supplement records for this series (if present)
    supp_by_event_id: dict[str, dict[str, Any]] = {}
    supp_off_grid: list[dict[str, Any]] = []
    if supp_path and os.path.exists(supp_path):
        with zstd.open(supp_path, "rt", encoding="utf-8") as sf:
            for line in sf:
                rec = json.loads(line)
                if rec.get("in_grid") and rec.get("grid_event_id"):
                    supp_by_event_id[rec["grid_event_id"]] = rec
                else:
                    supp_off_grid.append(rec)

    # 2. Stream GRID feed, splitting multi-session files and dropping rolled-back games
    rolled_back_games: set[str] = set()
    # Per-game extracted structures
    game_meta: dict[str, dict[str, Any]] = {}
    # round_windows[game_id] = list of dicts with round_num, freeze_start_ts, freeze_end_ts, end_ts, teams_info
    round_windows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    active_game_id: str | None = None
    active_round: dict[str, Any] | None = None

    # Raw per-series event records (only kept in memory during worker execution, aggregated immediately)
    ability_events: list[dict[str, Any]] = []
    weapon_round_records: list[dict[str, Any]] = []
    weapon_samples: list[dict[str, Any]] = []

    with zstd.open(feed_path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            ts_str = env.get("occurredAt")
            ts = parse_iso_ms(ts_str)
            for ev in env.get("events", []):
                etype = ev.get("type", "")

                if etype == "grid-started-feed":
                    active_game_id = None
                    active_round = None
                    continue

                if etype == "series-!started-game":
                    tgt_id = (ev.get("target") or {}).get("id")
                    if tgt_id:
                        rolled_back_games.add(str(tgt_id))
                        stats["games_rolled_back"] += 1
                    continue

                if etype == "round-started-freezetime":
                    st = ev.get("seriesState") or {}
                    games = st.get("games") or []
                    if games:
                        g = games[-1]
                        gid = str(g.get("id", ""))
                        active_game_id = gid
                        if gid not in game_meta:
                            game_meta[gid] = {
                                "map": (g.get("map") or {}).get("name", "unknown"),
                                "bounds": (g.get("map") or {}).get("bounds") or {},
                                "patch": (g.get("titleVersion") or {}).get("name", "unknown"),
                                "event": event_name,
                                "date": (scheduled_start or "")[:10],
                                "teams": {},
                            }
                        rnum = len(round_windows[gid]) + 1
                        active_round = {
                            "game_id": gid,
                            "round_num": rnum,
                            "freeze_start_ts": ts,
                            "freeze_end_ts": None,
                            "end_ts": None,
                            "players": {},       # player_id -> {team_id, team_name, side, agent, weapons, money, pos}
                            "team_sides": {},    # team_id -> side
                            "team_names": {},    # team_id -> name
                            "team_buy": {},      # team_id -> avg_money + loadout
                            "spawn_centroids": {},  # side -> (x, y)
                            "winner_team_id": None,
                            "first_kill_seen": False,
                            "sniper_holders": {},  # player_id -> weapon ("operator"/"odin")
                        }
                        round_windows[gid].append(active_round)
                    continue

                if etype == "round-ended-freezetime":
                    st = ev.get("seriesState") or {}
                    games = st.get("games") or []
                    if not games:
                        continue
                    g = games[-1]
                    gid = str(g.get("id", ""))
                    active_game_id = gid
                    if gid not in game_meta:
                        game_meta[gid] = {
                            "map": (g.get("map") or {}).get("name", "unknown"),
                            "bounds": (g.get("map") or {}).get("bounds") or {},
                            "patch": (g.get("titleVersion") or {}).get("name", "unknown"),
                            "event": event_name,
                            "date": (scheduled_start or "")[:10],
                            "teams": {},
                        }
                    if active_round is None or active_round["game_id"] != gid or active_round["freeze_end_ts"] is not None:
                        rnum = len(round_windows[gid]) + 1
                        active_round = {
                            "game_id": gid,
                            "round_num": rnum,
                            "freeze_start_ts": (ts - 30.0) if ts else None,
                            "freeze_end_ts": ts,
                            "end_ts": None,
                            "players": {},
                            "team_sides": {},
                            "team_names": {},
                            "team_buy": {},
                            "spawn_centroids": {},
                            "winner_team_id": None,
                            "first_kill_seen": False,
                            "sniper_holders": {},
                        }
                        round_windows[gid].append(active_round)
                    else:
                        active_round["freeze_end_ts"] = ts

                    # Parse full state at freeze end: teams, players, agents, spawns, weapons
                    side_positions: dict[str, list[tuple[float, float]]] = defaultdict(list)
                    for tm in g.get("teams") or []:
                        tid = str(tm.get("id", ""))
                        tname = tm.get("name", tid)
                        side = (tm.get("side") or "").lower()
                        active_round["team_sides"][tid] = side
                        active_round["team_names"][tid] = tname
                        game_meta[gid]["teams"][tid] = tname
                        for pl in tm.get("players") or []:
                            pid = str(pl.get("id", ""))
                            pname = pl.get("name", pid)
                            agent = ((pl.get("character") or {}).get("id") or (pl.get("character") or {}).get("name") or "unknown").lower()
                            inv_items = (pl.get("inventory") or {}).get("items") or []
                            weapons = {str(it.get("id", "")).lower() for it in inv_items}
                            pos = pl.get("position") or {}
                            if pos.get("x") is not None and pos.get("y") is not None and side:
                                side_positions[side].append((float(pos["x"]), float(pos["y"])))
                            active_round["players"][pid] = {
                                "team_id": tid,
                                "team_name": tname,
                                "player_name": pname,
                                "side": side,
                                "agent": agent,
                                "weapons": weapons,
                                "money": pl.get("money", 0),
                                "pos": pos,
                            }
                            for sw in SNIPER_WEAPONS:
                                if sw in weapons:
                                    active_round["sniper_holders"][pid] = sw
                                    # Record freeze-end setup position as 0-20s baseline if valid
                                    if pos.get("x") is not None and pos.get("y") is not None:
                                        weapon_samples.append({
                                            "game_id": gid,
                                            "round_num": active_round["round_num"],
                                            "team_id": tid,
                                            "player_id": pid,
                                            "player_name": pname,
                                            "agent": agent,
                                            "side": side,
                                            "weapon": sw,
                                            "elapsed_s": 0.0,
                                            "x": float(pos["x"]),
                                            "y": float(pos["y"]),
                                            "kind": "setup",
                                        })
                    for sd, pts in side_positions.items():
                        active_round["spawn_centroids"][sd] = (
                            sum(p[0] for p in pts) / len(pts),
                            sum(p[1] for p in pts) / len(pts),
                        )
                    continue

                if active_round is None:
                    continue

                if etype == "player-pickedUp-item":
                    actor_id = str((ev.get("actor") or {}).get("id", ""))
                    item_id = str((ev.get("target") or {}).get("id", "")).lower()
                    if item_id in SNIPER_WEAPONS and actor_id in active_round["players"]:
                        active_round["sniper_holders"][actor_id] = item_id
                    continue

                if etype == "player-used-ability":
                    ev_id = ev.get("id")
                    actor_id = str((ev.get("actor") or {}).get("id", ""))
                    pinfo = active_round["players"].get(actor_id)
                    if not pinfo:
                        continue
                    ab_id = str((ev.get("target") or {}).get("id") or "").lower()
                    fe = active_round.get("freeze_end_ts")
                    elapsed = (ts - fe) if (ts is not None and fe is not None) else 0.0

                    supp = supp_by_event_id.get(ev_id) if ev_id else None
                    pos = None
                    view = None
                    is_5hz = True
                    if supp:
                        if supp.get("quality") == "gap_exceeded":
                            stats["casts_gap_fixed"] += 1
                        pos, view, is_5hz = extract_supplement_pose(supp)
                        if not ab_id and supp.get("ability"):
                            ab_id = str(supp["ability"]).lower()
                    else:
                        gpos = ((ev.get("actor") or {}).get("state") or {}).get("game", {}).get("position")
                        if gpos and gpos.get("x") is not None:
                            pos = gpos
                            is_5hz = False

                    if pos and pos.get("x") is not None and pos.get("y") is not None:
                        stats["casts_in_grid"] += 1
                        ability_events.append({
                            "game_id": active_round["game_id"],
                            "round_num": active_round["round_num"],
                            "team_id": pinfo["team_id"],
                            "player_id": actor_id,
                            "player_name": pinfo["player_name"],
                            "agent": pinfo["agent"],
                            "side": pinfo["side"],
                            "ability": ab_id,
                            "tier": classify_ability(ab_id),
                            "elapsed_s": elapsed,
                            "x": float(pos["x"]),
                            "y": float(pos["y"]),
                            "vx": float(view["x"]) if view and view.get("x") is not None else 0.0,
                            "vy": float(view["y"]) if view and view.get("y") is not None else 0.0,
                            "is_5hz": is_5hz,
                            "recovered_pre_round": False,
                        })
                    continue

                if etype in ("player-killed-player", "player-damaged-player"):
                    fe = active_round.get("freeze_end_ts")
                    if ts is None or fe is None:
                        continue
                    elapsed = max(0.0, ts - fe)
                    actor = ev.get("actor") or {}
                    target = ev.get("target") or {}
                    aid = str(actor.get("id", ""))
                    tid_p = str(target.get("id", ""))

                    is_kill = (etype == "player-killed-player")
                    is_first_kill = is_kill and (not active_round["first_kill_seen"])
                    if is_kill:
                        active_round["first_kill_seen"] = True

                    # Check if actor or target holds a sniper weapon
                    w_delta = ((actor.get("stateDelta") or {}).get("game") or {}).get("weaponKills") or {}
                    for pid_check, is_actor in ((aid, True), (tid_p, False)):
                        sw = active_round["sniper_holders"].get(pid_check)
                        if not sw and is_actor:
                            for k in w_delta:
                                if str(k).lower() in SNIPER_WEAPONS:
                                    sw = str(k).lower()
                                    active_round["sniper_holders"][pid_check] = sw
                        if sw and pid_check in active_round["players"]:
                            pinfo = active_round["players"][pid_check]
                            node = actor if is_actor else target
                            pos = ((node.get("state") or {}).get("game") or {}).get("position") or {}
                            if pos.get("x") is not None and pos.get("y") is not None:
                                weapon_samples.append({
                                    "game_id": active_round["game_id"],
                                    "round_num": active_round["round_num"],
                                    "team_id": pinfo["team_id"],
                                    "player_id": pid_check,
                                    "player_name": pinfo["player_name"],
                                    "agent": pinfo["agent"],
                                    "side": pinfo["side"],
                                    "weapon": sw,
                                    "elapsed_s": elapsed,
                                    "x": float(pos["x"]),
                                    "y": float(pos["y"]),
                                    "kind": "kill" if (is_kill and is_actor) else ("death" if (is_kill and not is_actor) else "engage"),
                                    "first_blood": bool(is_first_kill and is_actor),
                                    "first_death": bool(is_first_kill and not is_actor),
                                })
                    continue

                if etype == "team-won-round":
                    wt = str((ev.get("actor") or {}).get("id", ""))
                    if wt:
                        active_round["winner_team_id"] = wt
                    continue

                if etype == "game-ended-round":
                    active_round["end_ts"] = ts
                    continue

    # 3. Recover off-grid (in_grid=false) pre-round buy-phase Sentinel/utility casts
    for rec in supp_off_grid:
        gid = str(rec.get("game_id", ""))
        if gid in rolled_back_games or (valid_game_ids and gid not in valid_game_ids):
            continue
        rlist = round_windows.get(gid)
        if not rlist:
            continue
        cts = parse_iso_ms(rec.get("occurred_at"))
        if cts is None:
            continue
        pid = str(rec.get("player_id", ""))
        ab_id = str(rec.get("ability") or "").lower()
        # Match to the round whose freezetime contains cts (with 2s buffer)
        matched_r = None
        for r in rlist:
            fs, fe = r.get("freeze_start_ts"), r.get("freeze_end_ts")
            if fs is not None and fe is not None and (fs - 2.0) <= cts <= (fe + 0.5):
                matched_r = r
                break
        if matched_r is None:
            continue
        pinfo = matched_r["players"].get(pid)
        if not pinfo:
            continue
        pos, view, is_5hz = extract_supplement_pose(rec)
        if pos and pos.get("x") is not None and pos.get("y") is not None:
            if rec.get("quality") == "gap_exceeded":
                stats["casts_gap_fixed"] += 1
            stats["casts_recovered_pre_round"] += 1
            ability_events.append({
                "game_id": gid,
                "round_num": matched_r["round_num"],
                "team_id": pinfo["team_id"],
                "player_id": pid,
                "player_name": pinfo["player_name"],
                "agent": pinfo["agent"],
                "side": pinfo["side"],
                "ability": ab_id,
                "tier": classify_ability(ab_id),
                "elapsed_s": -5.0,
                "x": float(pos["x"]),
                "y": float(pos["y"]),
                "vx": float(view["x"]) if view and view.get("x") is not None else 0.0,
                "vy": float(view["y"]) if view and view.get("y") is not None else 0.0,
                "is_5hz": is_5hz,
                "recovered_pre_round": True,
            })

    # 4. Build per-series compact summary records filtered strictly to valid non-rolled-back games
    valid_gids = {
        gid for gid in game_meta
        if gid not in rolled_back_games and (not valid_game_ids or gid in valid_game_ids)
    }
    stats["games_valid"] = len(valid_gids)

    # Round denominators & sniper round summaries
    round_rows: list[dict[str, Any]] = []
    spawn_lookup: dict[tuple[str, int], dict[str, tuple[float, float]]] = {}
    for gid in valid_gids:
        gm = game_meta[gid]
        for r in round_windows.get(gid, []):
            if not r["team_sides"]:
                continue
            stats["rounds_total"] += 1
            spawn_lookup[(gid, r["round_num"])] = r["spawn_centroids"]
            for tid, side in r["team_sides"].items():
                team_snipers = [
                    (pid, sw, r["players"][pid]["player_name"], r["players"][pid]["agent"])
                    for pid, sw in r["sniper_holders"].items()
                    if r["players"].get(pid, {}).get("team_id") == tid
                ]
                has_op = any(sw == "operator" for _, sw, _, _ in team_snipers)
                has_odin = any(sw == "odin" for _, sw, _, _ in team_snipers)
                if has_op:
                    stats["op_rounds"] += 1
                round_rows.append({
                    "game_id": gid,
                    "round_num": r["round_num"],
                    "map": gm["map"],
                    "patch": gm["patch"],
                    "team_id": tid,
                    "side": side,
                    "won": r["winner_team_id"] == tid,
                    "has_op": has_op,
                    "has_odin": has_odin,
                    "snipers": team_snipers,
                })

    # Normalize coordinates for abilities & weapon samples
    norm_abilities: list[dict[str, Any]] = []
    for a in ability_events:
        gid = a["game_id"]
        if gid not in valid_gids:
            continue
        gm = game_meta[gid]
        x, y = a["x"], a["y"]
        vx, vy = a["vx"], a["vy"]
        # For placeable utility, project 2.5m along horizontal aim ray for placement inference
        if a["tier"] == "placeable" and (abs(vx) > 1e-4 or abs(vy) > 1e-4):
            mag = math.hypot(vx, vy)
            if mag > 1e-4:
                x += (vx / mag) * PLACEABLE_PROJECTION_CM
                y += (vy / mag) * PLACEABLE_PROJECTION_CM
        nx, ny = norm_xy(x, y, gm["bounds"])
        norm_abilities.append({
            "team_id": a["team_id"],
            "map": gm["map"],
            "patch": gm["patch"],
            "side": a["side"],
            "agent": a["agent"],
            "player_name": a["player_name"],
            "ability": a["ability"],
            "tier": a["tier"],
            "bucket": time_bucket(a["elapsed_s"]),
            "nx": nx,
            "ny": ny,
            "vx": vx,
            "vy": vy,
            "is_5hz": a["is_5hz"],
            "recovered_pre_round": a["recovered_pre_round"],
            "rk": f"{gid}:{a['round_num']}",
        })

    norm_weapons: list[dict[str, Any]] = []
    for w in weapon_samples:
        gid = w["game_id"]
        if gid not in valid_gids:
            continue
        gm = game_meta[gid]
        nx, ny = norm_xy(w["x"], w["y"], gm["bounds"])
        # Aggression score: projection along defender_spawn -> attacker_spawn vector
        sp = spawn_lookup.get((gid, w["round_num"]), {})
        agg = False
        if "defender" in sp and "attacker" in sp:
            dx, dy = sp["defender"]
            ax, ay = sp["attacker"]
            ux, uy = ax - dx, ay - dy
            denom = ux * ux + uy * uy
            if denom > 1e-3:
                proj = ((w["x"] - dx) * ux + (w["y"] - dy) * uy) / denom
                # Defender pushing >42% toward attacker spawn = aggressive forward angle
                agg = (proj > 0.42) if w["side"] == "defender" else (proj < 0.58)
        norm_weapons.append({
            "team_id": w["team_id"],
            "map": gm["map"],
            "patch": gm["patch"],
            "side": w["side"],
            "agent": w["agent"],
            "player_name": w["player_name"],
            "weapon": w["weapon"],
            "bucket": time_bucket(w["elapsed_s"]),
            "nx": nx,
            "ny": ny,
            "kind": w["kind"],
            "aggressive": agg,
            "first_blood": w.get("first_blood", False),
            "first_death": w.get("first_death", False),
            "rk": f"{gid}:{w['round_num']}",
        })

    return {
        "stats": stats,
        "rounds": round_rows,
        "abilities": norm_abilities,
        "weapons": norm_weapons,
    }


def cluster_points(points: list[dict[str, Any]], total_rounds: int, grid_n: int = 16, top_k: int = 8) -> list[dict[str, Any]]:
    """Aggregate normalized (nx, ny) events onto a tactical grid and return top clusters with Wilson CI."""
    if not points:
        return []
    bins: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for p in points:
        gx = min(grid_n - 1, max(0, int(p["nx"] * grid_n)))
        gy = min(grid_n - 1, max(0, int(p["ny"] * grid_n)))
        bins[(gx, gy)].append(p)

    # Sort bins by unique rounds hit, merge immediate 8-neighbors greedily into hotspots
    ordered = sorted(bins.items(), key=lambda kv: len({x["rk"] for x in kv[1]}), reverse=True)
    used: set[tuple[int, int]] = set()
    clusters = []
    for (gx, gy), pts in ordered:
        if (gx, gy) in used:
            continue
        merged = list(pts)
        used.add((gx, gy))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nb = (gx + dx, gy + dy)
                if nb not in used and nb in bins:
                    merged.extend(bins[nb])
                    used.add(nb)
        uniq_rounds = {x["rk"] for x in merged}
        r_hit = len(uniq_rounds)
        denom = max(total_rounds, r_hit, 1)
        nx = sum(x["nx"] for x in merged) / len(merged)
        ny = sum(x["ny"] for x in merged) / len(merged)
        vx = sum(x.get("vx", 0.0) for x in merged) / len(merged)
        vy = sum(x.get("vy", 0.0) for x in merged) / len(merged)
        buckets = Counter(x["bucket"] for x in merged)
        agents = Counter(x["agent"] for x in merged)
        players = Counter(x["player_name"] for x in merged)
        abilities = Counter(x.get("ability", x.get("weapon", "")) for x in merged)
        ci_lo, ci_hi = wilson_ci(r_hit, denom)
        pct_5hz = round(100.0 * sum(1 for x in merged if x.get("is_5hz", True)) / len(merged), 1)
        pre_cnt = sum(1 for x in merged if x.get("recovered_pre_round"))
        agg_cnt = sum(1 for x in merged if x.get("aggressive"))
        clusters.append({
            "nx": round(nx, 4),
            "ny": round(ny, 4),
            "vx": round(vx, 3),
            "vy": round(vy, 3),
            "zone": zone_label(nx, ny),
            "rounds_hit": r_hit,
            "total_rounds": denom,
            "pct": round(100.0 * r_hit / denom, 1),
            "ci_low": ci_lo,
            "ci_high": ci_hi,
            "events": len(merged),
            "top_ability": abilities.most_common(1)[0][0] if abilities else "",
            "top_agent": agents.most_common(1)[0][0] if agents else "",
            "top_player": players.most_common(1)[0][0] if players else "",
            "buckets": dict(buckets),
            "pct_5hz": pct_5hz,
            "recovered_pre_round": pre_cnt,
            "agg_pct": round(100.0 * agg_cnt / len(merged), 1),
        })
        if len(clusters) >= top_k:
            break
    return clusters


def build_anti_strats(team_name: str, is_c9: bool, map_name: str, util_clusters: list[dict[str, Any]], op_profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Generate deterministic, evidence-backed Cloud9 Anti-Strat (or Self-Scouting) recommendations."""
    cards = []
    # Top placeable / sentinel clusters
    for cl in util_clusters[:2]:
        if cl["rounds_hit"] < 3 or cl["pct"] < 18.0:
            continue
        ab = cl["top_ability"].replace("-", " ").title()
        ag = cl["top_agent"].title()
        pre_note = f" ({cl['recovered_pre_round']} recovered from buy-phase supplement)" if cl["recovered_pre_round"] > 0 else ""
        if is_c9:
            headline = f"Self-Scout Predictability Alert: {ag} {ab} at {cl['zone']}"
            evidence = (
                f"{team_name} places {ag} {ab} at {cl['zone']} ({cl['nx']:.2f}, {cl['ny']:.2f}) "
                f"in {cl['rounds_hit']}/{cl['total_rounds']} defense rounds ({cl['pct']}%, 95% CI {cl['ci_low']}-{cl['ci_high']}%){pre_note}."
            )
            action = (
                f"Vary {cl['top_player']}'s setup timing or shift {ab} depth by 1-2 chokes on alternate gun rounds "
                f"so opponents cannot pre-clear {cl['zone']} with default initiator utility."
            )
        else:
            headline = f"Counter {team_name}'s {ag} {ab} Lock at {cl['zone']}"
            evidence = (
                f"{team_name} uses {ag} {ab} at {cl['zone']} ({cl['nx']:.2f}, {cl['ny']:.2f}) "
                f"in {cl['rounds_hit']}/{cl['total_rounds']} defense rounds ({cl['pct']}%, 95% CI {cl['ci_low']}-{cl['ci_high']}%){pre_note}."
            )
            action = (
                f"Assign Cloud9 initiator/duelist pre-clear utility (Shock Bolt / Paint Shells / Recon) onto {cl['zone']} "
                f"within 0-15s, or default opposite lane to force {cl['top_player']} off anchor."
            )
        cards.append({
            "type": "self_scout" if is_c9 else "anti_strat",
            "category": "utility",
            "map": map_name,
            "headline": headline,
            "evidence": evidence,
            "action": action,
            "confidence": "High" if cl["rounds_hit"] >= 8 else "Medium",
            "sample": f"{cl['rounds_hit']}/{cl['total_rounds']} rounds",
        })

    # Operator timing & aggression card
    op_r = op_profile.get("op_rounds", 0)
    if op_r >= 3:
        prim = op_profile.get("primary_sniper") or {}
        pname = prim.get("player", "Primary OP")
        pagent = (prim.get("agent") or "duelist").title()
        t_slices = op_profile.get("time_slices", {})
        s0 = t_slices.get("0-20s", {})
        s20 = t_slices.get("20-40s", {})
        agg0 = s0.get("agg_pct", 0.0)
        agg20 = s20.get("agg_pct", 0.0)
        if is_c9:
            headline = f"Self-Scout OP Timing: {pname} ({pagent}) Early-Round Exposure"
            evidence = (
                f"{team_name} fields the Operator in {op_r}/{op_profile['total_rounds']} rounds ({op_profile['op_rate_pct']}%). "
                f"{pname} ({pagent}) plays aggressive angles {agg0}% in 0-20s vs {agg20}% in 20-40s."
            )
            action = (
                f"Mix passive second-contact setups in 0-20s when {pname} holds Operator on {map_name.title()} "
                f"to avoid predictable flash/drone punish timings."
            )
        else:
            headline = f"Neutralize {team_name}'s Operator ({pname} on {pagent})"
            evidence = (
                f"{team_name} fields the Operator in {op_r}/{op_profile['total_rounds']} rounds ({op_profile['op_rate_pct']}%), "
                f"winning {op_profile['win_rate_with_op']}% with OP vs {op_profile['win_rate_without_op']}% without. "
                f"{pname} holds aggressive angles {agg0}% in 0-20s vs {agg20}% in 20-40s."
            )
            action = (
                f"Smoke/jump-spot {pname}'s primary sightline during 0-20s (peak aggression window) and delay site hit past 25s "
                f"where aggressive OP presence drops to {agg20}%."
                if agg0 >= agg20 else
                f"Fast-exec before 20s to deny {pname}'s passive retake/post-20s OP lockdown ({agg20}% mid-round hold)."
            )
        cards.append({
            "type": "self_scout" if is_c9 else "anti_strat",
            "category": "operator",
            "map": map_name,
            "headline": headline,
            "evidence": evidence,
            "action": action,
            "confidence": "High" if op_r >= 10 else "Medium",
            "sample": f"{op_r} OP rounds",
        })
    return cards


def main() -> int:
    parser = argparse.ArgumentParser(description="Build aggregated C9 StratLens scouting bundles from GRID data.")
    parser.add_argument("--data-dir", default=os.environ.get("STL_DATA_DIR", "../stl-hackathon-2026-grid-starter"))
    parser.add_argument("--out-dir", default="web/public/data")
    parser.add_argument("--scope", choices=["c9-circuit", "all"], default="c9-circuit")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 1))
    args = parser.parse_args()

    t0 = time.time()
    data_dir = pathlib.Path(args.data_dir).resolve()
    out_dir = pathlib.Path(args.out_dir).resolve()
    (out_dir / "teams").mkdir(parents=True, exist_ok=True)

    # Load meta tables (read-only from sibling STL_DATA_DIR, never copied)
    team_names: dict[str, str] = {}
    with open(data_dir / "meta" / "teams.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["title"] == "val":
                team_names[r["team_id"]] = r["name"]

    valid_games_by_series: dict[str, set[str]] = defaultdict(set)
    invalid_series = 0
    with open(data_dir / "meta" / "games.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["title"] != "val":
                continue
            if str(r.get("session_valid", "true")).lower() == "true":
                valid_games_by_series[r["series_id"]].add(r["game_id"])
            else:
                invalid_series += 1

    # Select series
    jobs = []
    with open(data_dir / "val" / "series.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ev = r["event"]
            if args.scope == "c9-circuit" and not ev.startswith(C9_CIRCUIT_PREFIXES):
                continue
            sid = r["series_id"]
            if sid not in valid_games_by_series:
                continue
            feed = str(data_dir / r["file"])
            supp = str(data_dir / r["ability_supplement"]) if r.get("ability_supplement") else ""
            if os.path.exists(feed):
                jobs.append((sid, ev, feed, supp, r["scheduled_start"], valid_games_by_series[sid]))

    print(f"[ETL] Scope={args.scope} | Processing {len(jobs)} valid VALORANT series with {args.workers} workers...")

    all_rounds: list[dict[str, Any]] = []
    all_abilities: list[dict[str, Any]] = []
    all_weapons: list[dict[str, Any]] = []
    audit = Counter()

    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(process_series, j) for j in jobs]
        done = 0
        for fut in as_completed(futs):
            res = fut.result()
            st = res["stats"]
            audit["series_processed"] += 1
            audit["games_valid"] += st["games_valid"]
            audit["games_rolled_back"] += st["games_rolled_back"]
            audit["rounds_total"] += st["rounds_total"]
            audit["casts_in_grid"] += st["casts_in_grid"]
            audit["casts_recovered_pre_round"] += st["casts_recovered_pre_round"]
            audit["casts_gap_fixed"] += st["casts_gap_fixed"]
            audit["op_rounds"] += st["op_rounds"]
            all_rounds.extend(res["rounds"])
            all_abilities.extend(res["abilities"])
            all_weapons.extend(res["weapons"])
            done += 1
            if done % 50 == 0 or done == len(jobs):
                print(f"  ... {done}/{len(jobs)} series ({time.time() - t0:.1f}s)")

    # Group by team_id and emit compact aggregated team bundles
    rounds_by_team: dict[str, list[dict[str, Any]]] = defaultdict(list)
    ab_by_team: dict[str, list[dict[str, Any]]] = defaultdict(list)
    wp_by_team: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for r in all_rounds:
        rounds_by_team[r["team_id"]].append(r)
    for a in all_abilities:
        ab_by_team[a["team_id"]].append(a)
    for w in all_weapons:
        wp_by_team[w["team_id"]].append(w)

    index_teams = []
    all_maps_set: set[str] = set()
    all_patches_set: set[str] = set()

    for tid, t_rounds in rounds_by_team.items():
        if len(t_rounds) < 20:  # skip tiny 1-map noise teams
            continue
        tname = team_names.get(tid, tid)
        is_c9 = "cloud9" in tname.lower()
        t_abs = ab_by_team.get(tid, [])
        t_wps = wp_by_team.get(tid, [])

        maps_played = sorted({r["map"] for r in t_rounds})
        patches_played = sorted({r["patch"] for r in t_rounds})
        all_maps_set.update(maps_played)
        all_patches_set.update(patches_played)

        map_bundles: dict[str, Any] = {}
        for m in maps_played:
            mr = [r for r in t_rounds if r["map"] == m]
            def_r = [r for r in mr if r["side"] == "defender"]
            atk_r = [r for r in mr if r["side"] == "attacker"]
            ma = [a for a in t_abs if a["map"] == m]
            mw = [w for w in t_wps if w["map"] == m]

            # Utility clusters by (side, tier) + heatmap grid
            util_by_side_tier: dict[str, dict[str, Any]] = {}
            for side in ("defender", "attacker"):
                s_rounds = len(def_r) if side == "defender" else len(atk_r)
                util_by_side_tier[side] = {}
                for tier in ("placeable", "recon", "smokes", "flashes", "stall", "all"):
                    pts = [a for a in ma if a["side"] == side and (tier == "all" or a["tier"] == tier)]
                    util_by_side_tier[side][tier] = {
                        "total_rounds": s_rounds,
                        "total_casts": len(pts),
                        "recovered_pre_round": sum(1 for p in pts if p["recovered_pre_round"]),
                        "clusters": cluster_points(pts, s_rounds, grid_n=16, top_k=8),
                        "top_abilities": [
                            {"ability": k, "casts": v}
                            for k, v in Counter(p["ability"] for p in pts).most_common(6)
                        ],
                    }

            # Operator & Odin profiler
            op_r = [r for r in mr if r["has_op"]]
            no_op_r = [r for r in mr if not r["has_op"]]
            op_def_r = [r for r in def_r if r["has_op"]]
            op_atk_r = [r for r in atk_r if r["has_op"]]
            odin_r = [r for r in mr if r["has_odin"]]

            # Player / Agent possession shift
            sniper_counts = Counter()
            for r in mr:
                for _, sw, pname, agent in r["snipers"]:
                    if sw == "operator":
                        sniper_counts[(pname, agent)] += 1
            holders = [
                {"player": p, "agent": ag, "rounds": cnt, "share_pct": round(100.0 * cnt / max(1, len(op_r)), 1)}
                for (p, ag), cnt in sniper_counts.most_common(6)
            ]

            # Time-sliced OP positioning (0-20s, 20-40s, 40s+)
            op_pts_def = [w for w in mw if w["weapon"] == "operator" and w["side"] == "defender"]
            op_pts_all = [w for w in mw if w["weapon"] == "operator"]
            time_slices = {}
            for tb in ("0-20s", "20-40s", "40s+"):
                sub = [w for w in op_pts_def if w["bucket"] == tb]
                agg_c = sum(1 for w in sub if w["aggressive"])
                time_slices[tb] = {
                    "samples": len(sub),
                    "agg_pct": round(100.0 * agg_c / max(1, len(sub)), 1) if sub else 0.0,
                    "passive_pct": round(100.0 * (len(sub) - agg_c) / max(1, len(sub)), 1) if sub else 0.0,
                    "clusters": cluster_points(sub, max(1, len(op_def_r)), grid_n=16, top_k=5),
                }

            fb_op = sum(1 for w in op_pts_all if w["first_blood"])
            fd_op = sum(1 for w in op_pts_all if w["first_death"])
            op_profile = {
                "total_rounds": len(mr),
                "op_rounds": len(op_r),
                "op_rate_pct": round(100.0 * len(op_r) / max(1, len(mr)), 1),
                "op_def_rounds": len(op_def_r),
                "op_def_rate_pct": round(100.0 * len(op_def_r) / max(1, len(def_r)), 1),
                "op_atk_rounds": len(op_atk_r),
                "op_atk_rate_pct": round(100.0 * len(op_atk_r) / max(1, len(atk_r)), 1),
                "odin_rounds": len(odin_r),
                "win_rate_with_op": round(100.0 * sum(1 for r in op_r if r["won"]) / max(1, len(op_r)), 1) if op_r else 0.0,
                "win_rate_without_op": round(100.0 * sum(1 for r in no_op_r if r["won"]) / max(1, len(no_op_r)), 1) if no_op_r else 0.0,
                "first_bloods": fb_op,
                "first_deaths": fd_op,
                "primary_sniper": holders[0] if holders else None,
                "holders": holders,
                "time_slices": time_slices,
                "all_def_clusters": cluster_points(op_pts_def, max(1, len(op_def_r)), grid_n=16, top_k=6),
            }

            anti_strats = build_anti_strats(
                tname, is_c9, m,
                util_by_side_tier["defender"]["placeable"]["clusters"],
                op_profile,
            )

            map_bundles[m] = {
                "map": m,
                "rounds_total": len(mr),
                "rounds_def": len(def_r),
                "rounds_atk": len(atk_r),
                "win_rate_pct": round(100.0 * sum(1 for r in mr if r["won"]) / max(1, len(mr)), 1),
                "utility": util_by_side_tier,
                "operator": op_profile,
                "anti_strats": anti_strats,
            }

        team_payload = {
            "team_id": tid,
            "team_name": tname,
            "is_c9": is_c9,
            "rounds_total": len(t_rounds),
            "games_total": len({r["game_id"] for r in t_rounds}),
            "maps": maps_played,
            "patches": patches_played,
            "map_data": map_bundles,
        }
        (out_dir / "teams" / f"{tid}.json").write_text(json.dumps(team_payload, separators=(",", ":")), encoding="utf-8")

        index_teams.append({
            "team_id": tid,
            "team_name": tname,
            "is_c9": is_c9,
            "games_total": team_payload["games_total"],
            "rounds_total": team_payload["rounds_total"],
            "maps": maps_played,
            "op_rounds": sum(1 for r in t_rounds if r["has_op"]),
            "casts_total": len(t_abs),
        })

    # Sort Cloud9 teams first, then by rounds_total descending
    index_teams.sort(key=lambda x: (not x["is_c9"], -x["rounds_total"], x["team_name"]))

    index_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": args.scope,
        "audit": dict(audit),
        "invalid_game_rows_skipped": invalid_series,
        "maps": sorted(all_maps_set),
        "patches": sorted(all_patches_set),
        "teams": index_teams,
    }
    (out_dir / "index.json").write_text(json.dumps(index_payload, indent=2), encoding="utf-8")

    elapsed = time.time() - t0
    print(f"\n[DONE] Built {len(index_teams)} team scouting bundles in {elapsed:.1f}s")
    print(f"  Audit: {dict(audit)}")
    print(f"  Top 8 teams: {[t['team_name'] + ' (' + str(t['rounds_total']) + 'r)' for t in index_teams[:8]]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

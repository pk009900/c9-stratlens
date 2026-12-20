"""Contract-first unit tests for C9 StratLens GRID ETL & zero-leak compliance."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from etl.build_scouting_data import (
    classify_ability,
    cluster_points,
    extract_supplement_pose,
    wilson_ci,
)


def test_gap_exceeded_never_uses_interpolated():
    rec = {
        "quality": "gap_exceeded",
        "interpolated": {"position": {"x": 99999, "y": 99999, "z": 0}, "view": {"x": 0, "y": 0, "z": 0}},
        "frame_before": {"offset_ms": -80, "position": {"x": 1000, "y": 2000, "z": 0}, "view": {"x": 1, "y": 0, "z": 0}},
        "frame_after": {"offset_ms": 42000, "position": {"x": 50000, "y": 50000, "z": 0}, "view": {"x": 0, "y": 1, "z": 0}},
    }
    pos, view, is_5hz = extract_supplement_pose(rec)
    assert pos == {"x": 1000, "y": 2000, "z": 0}
    assert view == {"x": 1, "y": 0, "z": 0}
    assert is_5hz is False  # gap > 600ms


def test_ok_quality_uses_interpolated_and_detects_5hz_vs_1hz():
    rec_5hz = {
        "quality": "ok",
        "interpolated": {"position": {"x": 10, "y": 20, "z": 0}, "view": {"x": 0.6, "y": 0.8, "z": 0}},
        "frame_before": {"offset_ms": -90},
        "frame_after": {"offset_ms": 110},
    }
    pos, view, is_5hz = extract_supplement_pose(rec_5hz)
    assert pos["x"] == 10 and is_5hz is True

    rec_1hz = {
        "quality": "ok",
        "interpolated": {"position": {"x": 10, "y": 20, "z": 0}, "view": {"x": 0.6, "y": 0.8, "z": 0}},
        "frame_before": {"offset_ms": -400},
        "frame_after": {"offset_ms": 600},
    }
    _, _, is_5hz_low = extract_supplement_pose(rec_1hz)
    assert is_5hz_low is False


def test_ability_tier_taxonomy():
    assert classify_ability("trapwire") == "placeable"
    assert classify_ability("turret") == "placeable"
    assert classify_ability("arc-rose") == "placeable"
    assert classify_ability("recon-bolt") == "recon"
    assert classify_ability("dark-cover") == "smokes"
    assert classify_ability("flashpoint") == "flashes"
    assert classify_ability("paint-shells") == "stall"


def test_wilson_ci_and_clustering():
    lo, hi = wilson_ci(18, 25)
    assert 50.0 < lo < 72.0 < hi < 90.0
    pts = [
        {"nx": 0.25, "ny": 0.70, "vx": 1.0, "vy": 0.0, "rk": f"g1:{i}", "bucket": "buy_phase",
         "agent": "cypher", "player_name": "Xeppaa", "ability": "trapwire", "is_5hz": True,
         "recovered_pre_round": True, "aggressive": False}
        for i in range(1, 11)
    ]
    cls = cluster_points(pts, total_rounds=20)
    assert len(cls) == 1
    assert cls[0]["rounds_hit"] == 10
    assert cls[0]["pct"] == 50.0
    assert cls[0]["recovered_pre_round"] == 10


def test_zero_data_leak_guardrail():
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_no_data_leak.py")], capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr

#!/usr/bin/env python3
"""Pre-commit & CI guardrail: ensures zero raw GRID data files exist in the repo."""
import pathlib
import re
import subprocess
import sys

FORBIDDEN_EXTS = {".zst", ".jsonl", ".parquet", ".sqlite", ".duckdb"}
FORBIDDEN_PATH_RE = re.compile(r"(stl-hackathon-2026-grid-starter|meta/.*\.csv)", re.I)

def main() -> int:
    root = pathlib.Path(__file__).resolve().parent.parent
    checked = 0
    violations = []

    # Check all tracked + untracked non-ignored files via git
    res = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root, capture_output=True, text=True, check=True
    )
    files = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    for rel in files:
        checked += 1
        p = pathlib.Path(rel)
        if p.suffix.lower() in FORBIDDEN_EXTS or FORBIDDEN_PATH_RE.search(rel):
            violations.append(f"FORBIDDEN FILE: {rel}")

    if violations:
        print("[FAIL] GRID data leak detected:")
        for v in violations:
            print("  -", v)
        return 1

    print(f"[PASS] Checked {checked} candidate/tracked files. Zero GRID data leaks.")
    return 0

if __name__ == "__main__":
    sys.exit(main())

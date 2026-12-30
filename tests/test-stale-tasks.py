#!/usr/bin/env python3
"""Tests for scripts/stale_tasks.py and the verdict forms of the plan section open_tasks (close, keep)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolated_home import process_env  # noqa: E402

ENV, ISO_HOME = process_env()
ERRORS = TESTS = 0
CREATED = []


def check(cond, msg):
    global ERRORS, TESTS
    TESTS += 1
    ERRORS += 0 if cond else 1
    print(f"  {'PASS' if cond else 'FAIL'}: {msg}")


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script), *args], capture_output=True,
                          text=True, encoding="utf-8", env=ENV, stdin=subprocess.DEVNULL, timeout=60)


def tasks_path(mem):
    return os.path.join(mem, "context", "open-tasks.json")


def store(tasks):
    base = tempfile.mkdtemp(prefix="stale-tasks-")
    CREATED.append(base)
    mem = os.path.join(base, ".agent-memory")
    os.makedirs(os.path.join(mem, "context"))
    os.makedirs(os.path.join(mem, "working"))
    with open(tasks_path(mem), "w", encoding="utf-8") as fh:
        fh.write(tasks if isinstance(tasks, str) else json.dumps(tasks))
    return mem


def raw(mem):
    with open(tasks_path(mem), "rb") as fh:
        return fh.read()


def apply(mem, open_tasks):
    plan = os.path.join(os.path.dirname(mem), "plan.json")
    with open(plan, "w", encoding="utf-8") as fh:
        json.dump({"date": "2026-12-30", "open_tasks": open_tasks}, fh)
    p = run("apply_wrapup.py", mem, "--session-id", "s1", "--plan", plan)
    try:
        return p.returncode, json.loads(p.stdout or "{}")
    except ValueError:
        return p.returncode, {"error": (p.stdout + p.stderr)[-300:]}


ROWS = [{"id": "T-001", "title": "alt", "status": "open", "created": "2026-10-01", "updated": "2026-10-02"},
        {"id": "T-002", "title": "neu", "status": "open", "created": "2026-10-01", "updated": "2026-12-20"},
        {"id": "T-003", "title": "zu", "status": "closed", "created": "2026-10-01", "updated": "2026-10-02"},
        {"id": "T-004", "title": "Grenze", "status": "in_progress", "created": "2026-11-30"},
        {"id": "T-005", "title": "ohne Datum", "status": "open"}]


def main():
    print("=== stale_tasks.py ===")
    mem = store(ROWS)
    before = raw(mem)
    p = run("stale_tasks.py", mem, "--today", "2026-12-30")
    out = json.loads(p.stdout)
    check(p.returncode == 0 and out["open"] == 4 and [t["id"] for t in out["tasks"]] == ["T-005", "T-001"],
          f"open and untouched > 30 days, undated first; closed, fresh and exactly 30 days left out {out}")
    check(out["tasks"][1]["days"] == 89 and out["tasks"][1]["touched"] == "2026-10-02", "days counted from updated")
    check(raw(mem) == before, "read-only")
    check(json.loads(run("stale_tasks.py", mem, "--today", "2026-12-30", "--days", "5").stdout)["stale"] == 4, "--days")
    check(run("stale_tasks.py", store("{kaputt")).returncode == 1, "unreadable file -> exit 1")
    check(json.loads(run("stale_tasks.py", store({"tasks": ROWS}), "--today", "2026-12-30").stdout)["stale"] == 2,
          "object form {tasks: []}")

    print("=== open_tasks.close / keep ===")
    rc, out = apply(mem, {"close": ["T-002", {"id": "T-001", "reason": "Termin vorbei"}],
                          "keep": [{"id": "T-005", "reason": "wartet auf Antwort"}]})
    rows = {r["id"]: r for r in json.loads(raw(mem))}
    tally = out.get("tally") or {}
    check(rc == 0 and tally.get("tasks_closed") == 2 and tally.get("tasks_kept") == 1, f"tally {rc} {str(out)[:200]}")
    check(rows["T-001"]["status"] == "closed" and rows["T-001"].get("resolution") == "Termin vorbei", "close with a reason")
    check(rows["T-002"].get("resolution") == "resolved in wrap-up", "close as plain id: resolution as before")
    check(rows["T-005"]["status"] == "open" and rows["T-005"].get("updated") == "2026-12-30"
          and rows["T-005"].get("kept") == [{"date": "2026-12-30", "reason": "wartet auf Antwort"}], f"keep {rows['T-005']}")
    check(json.loads(run("stale_tasks.py", mem, "--today", "2026-12-30").stdout)["stale"] == 0,
          "a kept task is no candidate in the next run")
    rc, out = apply(mem, {"keep": [{"id": "T-005", "reason": "wartet auf Antwort"}]})
    row = next(r for r in json.loads(raw(mem)) if r["id"] == "T-005")
    check(rc == 0 and len(row["kept"]) == 1 and out["tally"]["tasks_kept"] == 0, f"the same keep twice is written once {row}")
    before = raw(mem)
    for bad, why in (({"close": [{"id": "T-004"}]}, "close object without reason"),
                     ({"keep": ["T-004"]}, "keep without reason"),
                     ({"keep": [{"id": "T-999", "reason": "x"}]}, "keep of an unknown id"),
                     ({"keep": [{"id": "T-003", "reason": "x"}]}, "keep of a closed task"),
                     ({"close": ["T-004"], "keep": [{"id": "T-004", "reason": "x"}]}, "close and keep of one id")):
        rc, out = apply(mem, bad)
        check(rc == 2 and raw(mem) == before, f"{why} -> exit 2, file untouched ({rc} {str(out.get('error'))[:90]})")
    print(f"\n{TESTS - ERRORS}/{TESTS} passed, {ERRORS} failed")
    return 1 if ERRORS else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        for path in [*CREATED, ISO_HOME]:
            shutil.rmtree(path, ignore_errors=True)
    sys.exit(code)

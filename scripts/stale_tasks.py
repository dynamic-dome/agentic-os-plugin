#!/usr/bin/env python3
"""Open tasks nobody touched for a while - candidate source of the Pflegelauf (/agentic-os:maintain).

Read-only. A task is touched by its `updated` date (`created` when missing). Age makes a task a
CANDIDATE, never a verdict: the agent judges the content and writes `open_tasks.close` or
`open_tasks.keep` through apply_wrapup.py (D-021: nothing is closed because of its age).

Usage: python stale_tasks.py <mem-dir> [--days 30] [--today YYYY-MM-DD]
Output: JSON {"open", "stale", "tasks": [{"id", "title", "touched", "days"}]}, oldest first;
        a task without a readable date has touched/days null and comes first.
Exit: 0 ok, 1 open-tasks.json unreadable, 2 usage.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reentry_check import CLOSED_TASK_STATUSES  # noqa: E402

DEFAULT_DAYS = 30


def _date(value):
    try:
        return dt.date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def stale(rows, today, days=DEFAULT_DAYS):
    open_rows = [r for r in rows if isinstance(r, dict) and r.get("status") not in CLOSED_TASK_STATUSES]
    out = []
    for r in open_rows:
        touched = _date(r.get("updated")) or _date(r.get("created"))
        age = (today - touched).days if touched else None
        if age is None or age > days:
            out.append({"id": r.get("id"), "title": r.get("title"),
                        "touched": touched.isoformat() if touched else None, "days": age})
    out.sort(key=lambda t: (t["days"] is not None, -(t["days"] or 0)))
    return {"open": len(open_rows), "stale": len(out), "tasks": out}


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Open tasks without a touch for more than --days days (read-only).")
    ap.add_argument("mem")
    ap.add_argument("--days", type=int, default=DEFAULT_DAYS)
    ap.add_argument("--today", type=dt.date.fromisoformat, default=None)
    args = ap.parse_args(argv)
    path = os.path.join(args.mem, "context", "open-tasks.json")
    rows = []
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            print(f"open-tasks.json unreadable: {exc}", file=sys.stderr)
            return 1
        rows = data.get("tasks", []) if isinstance(data, dict) else data
        if not isinstance(rows, list):
            print("open-tasks.json unreadable: no list of tasks", file=sys.stderr)
            return 1
    print(json.dumps(stale(rows, args.today or dt.date.today(), args.days), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

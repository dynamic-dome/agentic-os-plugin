#!/usr/bin/env python3
"""PreCompact hook: safety net for long sessions (agentic-os).

A session that runs for days is never quiet, so the night run defers its whole store every night
(`deferred(store not quiet)`) and the work piles up unconsolidated. Before Claude Code compacts the
context, this hook runs the mechanical half of a wrap-up for the session's project:

    wrapup_core.py apply --headless --mem <project>/.agent-memory --live-session <session_id>

Contract (must never break):
- Fail-soft: never blocks or fails a compaction. Any error -> exit 0, nothing on stdout.
- Only an existing store (no auto-init); the project is CLAUDE_PROJECT_DIR or the payload cwd,
  the same rule as the dirty tracker.
- Only the calling session is exempt from the active/quiet guards: while its PreCompact hook runs
  the session is paused, no tool call can write. Every OTHER dirty session of the store must still
  pass both guards, else the run skips or defers exactly like the night run (apply_consolidation
  resets every dirty file of the store, a running parallel session must never lose its flag).
- Mechanical only. Never invoke a judge, advance its cursor or write
  learnings, decisions or tasks through this hook.
- Off switch: env AGENTIC_OS_PRECOMPACT=off, or the file .agent-memory/working/precompact.off.
- The last result lands in .agent-memory/working/precompact-last.json (status only, for debugging).
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "wrapup_core.py")
CORE_TIMEOUT_S = 50  # the hook entry in hooks.json allows 60 s


def _write_last(working, result):
    try:
        os.makedirs(working, exist_ok=True)
        tmp = os.path.join(working, "precompact-last.json.tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(working, "precompact-last.json"))
    except OSError:
        pass


def run(data, env=None):
    """-> result dict, or None when the hook has nothing to do (no store, switched off, no session id)."""
    env = os.environ if env is None else env
    if str(env.get("AGENTIC_OS_PRECOMPACT", "")).strip().lower() in ("off", "0", "false", "no"):
        return None
    project_dir = env.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ""
    sid = str(data.get("session_id") or "")[:64]
    if not project_dir or not sid:
        return None
    mem = os.path.join(project_dir, ".agent-memory")
    if not os.path.isdir(mem):
        return None  # project does not use agentic-os
    working = os.path.join(mem, "working")
    if os.path.exists(os.path.join(working, "precompact.off")):
        return None
    cmd = [sys.executable, CORE, "apply", "--headless", "--mem", mem, "--live-session", sid]
    result = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "session_id": sid,
              "trigger": str(data.get("trigger") or ""), "mode": "headless", "evaluation": "disabled"}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=CORE_TIMEOUT_S, cwd=project_dir,
                           env={**env, "PYTHONIOENCODING": "utf-8"})
        out = json.loads(p.stdout) if p.stdout.strip() else {}
        result.update({"rc": p.returncode, "status": out.get("status") or out.get("error") or "no output",
                       "iterations": out.get("iterations"), "sessions": out.get("sessions"),
                       "marker_written": out.get("marker_written")})
    except subprocess.TimeoutExpired:
        result.update({"rc": None, "status": f"failed(timeout {CORE_TIMEOUT_S}s)"})
    except (OSError, ValueError) as exc:
        result.update({"rc": None, "status": f"failed({type(exc).__name__})"})
    _write_last(working, result)
    return result


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", errors="replace") or "{}")
        if isinstance(data, dict):
            run(data)
    except Exception:  # noqa: BLE001 - a memory hook never breaks a compaction
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

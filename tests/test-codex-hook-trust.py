#!/usr/bin/env python3
"""Tests for scripts/codex-hook-trust.py (6.2.3) against a fake `codex app-server`.

The fake keeps its hooks in a JSON file in a temp folder; the real Codex and its config are never started
(PATH of the child begins with the fake, HOME is a throwaway home).

Exit codes: 0 = all pass, 1 = failures found.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _isolated_home import process_env  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "codex-hook-trust.py"
ENV, _HOME = process_env(PYTHONIOENCODING="utf-8")
PLUGIN = "agentic-os@agentic-os-marketplace"
FAKE = r'''
import json, sys
state_file = sys.argv[1]
for line in sys.stdin:
    req = json.loads(line)
    with open(state_file, encoding="utf-8") as fh:
        state = json.load(fh)
    if req["method"] == "hooks/list":
        result = {"data": [{"hooks": state["hooks"]}]}
    elif req["method"] == "config/batchWrite":
        value = req["params"]["edits"][0]["value"]
        state["written"] = value
        for h in state["hooks"]:
            if h["key"] in value and not state.get("ignore_write"):
                h["trustStatus"], h["enabled"] = "trusted", True
        state["hooks"] = [dict(h, currentHash=state.get("swap", {}).get(h["eventName"], h["currentHash"]))
                          for h in state["hooks"] if h["eventName"] not in state.get("drop", [])]
        with open(state_file, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
        result = {"status": "ok"}
    else:
        result = {}
    print(json.dumps({"id": req["id"], "result": result}), flush=True)
'''
failed = 0


def check(cond, msg):
    global failed
    print(f"  {'PASS' if cond else 'FAIL'}: {msg}")
    failed += not cond


def hook(event, status="modified", plugin=PLUGIN):
    return {"key": f"{plugin}:{event}", "eventName": event, "pluginId": plugin, "enabled": True,
            "trustStatus": status, "currentHash": f"sha256:{event}"}


def run(tmp, hooks, *args, script=SCRIPT, **extra):
    state = Path(tmp) / "state.json"
    state.write_text(json.dumps({"hooks": hooks, **extra}), encoding="utf-8")
    env = dict(ENV)
    path_key = next((k for k in env if k.upper() == "PATH"), "PATH")
    env[path_key] = str(tmp) + os.pathsep + env.get(path_key, "")
    p = subprocess.run([sys.executable, str(script), "--cwd", str(tmp), *args], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    return p, json.loads(state.read_text(encoding="utf-8")).get("written")


def main():
    tmp = tempfile.mkdtemp(prefix="hooktrust-")
    try:
        fake = Path(tmp) / "fake_codex.py"
        fake.write_text(FAKE, encoding="utf-8")
        state = Path(tmp) / "state.json"
        if os.name == "nt":
            (Path(tmp) / "codex.cmd").write_text(f'@"{sys.executable}" "{fake}" "{state}"\n', encoding="utf-8")
        else:
            sh = Path(tmp) / "codex"
            sh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "{state}"\n', encoding="utf-8")
            sh.chmod(sh.stat().st_mode | stat.S_IXUSR)

        names = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        events = [n[0].lower() + n[1:] for n in names]
        check("preCompact" in events and len(events) >= 3, f"hooks.json names preCompact ({events})")

        foreign = hook("preCompact", plugin="other@market")
        p, written = run(tmp, [hook(e) for e in events] + [foreign])
        check(p.returncode == 0 and set(written or {}) == {f"{PLUGIN}:{e}" for e in events},
              f"default: every event of hooks.json is trusted, no foreign hook (rc={p.returncode}, {written}, {p.stderr})")
        check((written or {}).get(f"{PLUGIN}:preCompact") == {"enabled": True, "trusted_hash": "sha256:preCompact"},
              "the current hash is written")

        p, written = run(tmp, [hook(e, "trusted") for e in events])
        check(p.returncode == 0 and written is None and "Nichts zu tun" in p.stdout, "all trusted: nothing written")

        p, written = run(tmp, [hook(e, "trusted") for e in events if e != "preCompact"] + [foreign])
        check(p.returncode == 1 and "preCompact" in p.stderr and written is None,
              f"Codex lists no preCompact of this plugin: exit 1, named (rc={p.returncode})")

        p, written = run(tmp, [])
        check(p.returncode == 1, "plugin not known to Codex: exit 1 instead of 'nothing to do'")

        p, written = run(tmp, [hook(e) for e in events], "--dry-run")
        check(p.returncode == 0 and written is None, "--dry-run writes nothing")

        p, written = run(tmp, [hook(e) for e in events], "--events", "sessionStart")
        check(p.returncode == 0 and set(written or {}) == {f"{PLUGIN}:sessionStart"}, "--events still narrows")

        p, written = run(tmp, [hook(e) for e in events], ignore_write=True)
        check(p.returncode == 1 and "nicht getrustet" in p.stderr, "write without effect: exit 1")

        # 6.2.4: Codex swaps the plugin folder while the trust is written
        p, written = run(tmp, [hook(e) for e in events], drop=["preCompact"])
        check(p.returncode == 1 and "preCompact" in p.stderr and written, "hook gone after the write: exit 1, named")
        p, written = run(tmp, [hook(e) for e in events], drop=events)
        check(p.returncode == 1, "all hooks gone after the write: exit 1")
        p, written = run(tmp, [hook(e) for e in events], swap={"preCompact": "sha256:new"})
        check(p.returncode == 1 and "preCompact" in p.stderr, "hash changed after the write: exit 1, named")

        for empty in ("", " , "):
            p, written = run(tmp, [hook(e) for e in events], "--events", empty)
            check(p.returncode == 2 and written is None, f"--events {empty!r}: exit 2, nothing written")

        # The default really is read from the manifest: a copy of the script next to another hooks.json
        copy = Path(tmp) / "plugin" / "scripts" / SCRIPT.name
        copy.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, copy)
        (Path(tmp) / "plugin" / "hooks").mkdir()
        (Path(tmp) / "plugin" / "hooks" / "hooks.json").write_text(
            json.dumps({"hooks": {"SessionStart": [], "BrandNew": []}}), encoding="utf-8")
        p, written = run(tmp, [hook(e) for e in events + ["brandNew"]], script=copy)
        check(p.returncode == 0 and set(written or {}) == {f"{PLUGIN}:sessionStart", f"{PLUGIN}:brandNew"},
              f"default follows hooks.json: a new event is trusted, a removed one is not ({written})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("codex-hook-trust tests: " + ("ALL PASSED" if not failed else f"{failed} FAILED"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for the judge path of the wrap-up core (T-028b): wrapup_core.py pre / apply / followup.

Every case runs against throwaway dirs - a fake project (git repo + .agent-memory), a fake central
dir and a fake wiki root. Subprocesses run with a fresh temp home (tests/_isolated_home.py), so the
real stores, the real central handoff and the real wiki are never touched.

Exit codes: 0 = all pass, 1 = failures found.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")  # the results quote "→" (Windows console: cp1252)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolated_home import process_env  # noqa: E402

ENV, ISO_HOME = process_env()
ENV.pop("CLAUDE_CODE_SESSION_ID", None)
GIT = shutil.which("git")
CORE = os.path.join(ROOT, "scripts", "wrapup_core.py")
SID = "abcdef12-3456-7890-abcd-ef1234567890"
PARENT = tempfile.mkdtemp(prefix="wrapupjudge-")

TESTS = PASSED = ERRORS = 0


def check(cond, msg):
    global TESTS, PASSED, ERRORS
    TESTS += 1
    if cond:
        PASSED += 1
        print(f"  PASS: {msg}")
    else:
        ERRORS += 1
        print(f"  FAIL: {msg}")


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read(path):
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def git(repo, *args):
    subprocess.run([GIT, "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True, text=True, encoding="utf-8", env=ENV)


def setup(learnings="[]", old_commits=False):
    base = tempfile.mkdtemp(dir=PARENT)
    proj = os.path.join(base, "proj")
    os.makedirs(proj)
    git(proj, "init", "-q")
    for name, msg in (("a.txt", "feat: add a"), ("b.txt", "fix(core): repair b")):
        put(os.path.join(proj, name), name)
        git(proj, "add", name)
        if old_commits:
            stamp = {"GIT_AUTHOR_DATE": "2001-01-01T12:00:00", "GIT_COMMITTER_DATE": "2001-01-01T12:00:00"}
            subprocess.run([GIT, "-C", proj, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg],
                           check=True, capture_output=True, env={**ENV, **stamp})
        else:
            git(proj, "commit", "-q", "-m", msg)
    mem = os.path.join(proj, ".agent-memory")
    wiki = os.path.join(base, "wiki")
    central = os.path.join(base, "central")
    home = os.path.join(base, "home")
    for d in (os.path.join(wiki, "wiki", "queries"), os.path.join(central, ".agent-memory"), home):
        os.makedirs(d)
    put(os.path.join(wiki, "index.md"), "# Index\n\n## Queries\n")
    put(os.path.join(wiki, "log.md"), "# Log\n")
    put(os.path.join(mem, "config.json"), json.dumps({"project_id": "projA", "wiki_root": wiki, "sync_enabled": True,
                                                       "session_note_threshold": 1}))
    put(os.path.join(mem, "context", "open-tasks.json"), json.dumps([
        {"id": "T-1", "title": "offene Aufgabe", "status": "open"},
        {"id": "T-2", "title": "gemeinsam", "status": "open", "cross_project": True}]))
    put(os.path.join(mem, "context", "decisions.json"), "[]")
    put(os.path.join(mem, "learnings", "learnings.json"), learnings)
    put(os.path.join(mem, "identity", "user.md"), "# User\n\n## Preferences\n- (Will be populated)\n")
    put(os.path.join(mem, "iterations", "errors.json"), "[]")
    put(os.path.join(mem, "working", f"dirty-{SID}.json"), json.dumps({
        "session_id": SID, "agent": "claude-code", "dirty": True, "started": "2000-01-01T00:00:00+00:00",
        "updated": "2000-01-01T00:00:00+00:00", "touched_files": [os.path.join(proj, "c.txt")], "write_count": 1}))
    return {"base": base, "proj": proj, "mem": mem, "wiki": wiki, "central": central, "home": home}


def run(env, cmd, plan=None, *extra, raw=None):
    args = [sys.executable, CORE, cmd, "--mem", env["mem"], "--session-id", SID, *extra]
    if cmd != "pre":
        args += ["--central-dir", env["central"], "--home", env["home"]]
    data = raw if raw is not None else (json.dumps(plan, ensure_ascii=False) if plan is not None else "")
    p = subprocess.run(args, input=data.encode("utf-8"), capture_output=True, timeout=180, env=ENV)
    text = p.stdout.decode("utf-8", "replace")
    try:
        out = json.loads(text)
    except ValueError:
        out = {"_raw": text[-800:], "_err": p.stderr.decode("utf-8", "replace")[-800:]}
    return p.returncode, out


def snapshot(*roots):
    seen = {}
    for root in roots:
        for d, _, files in os.walk(root):
            if os.sep + ".git" in d:
                continue
            for f in files:
                if f == "store.lock":  # the lock file itself: empty, created by whoever waits for the lock
                    continue
                path = os.path.join(d, f)
                with open(path, "rb") as fh:
                    seen[path] = (hashlib.sha256(fh.read()).hexdigest(), os.path.getmtime(path))
    return seen


def plan(**over):
    base = {"summary": {"what_was_done": ["Core gebaut", "Tests geschrieben"], "active_task": "T-1",
                        "current_state": "Branch grün", "blockers": "keine",
                        "checks": {"tests": "bestanden", "lint": "n/a"}}}
    base.update(over)
    return base


def learning(text, importance=3, **extra):
    return {"text": text, "importance": importance, "tags": ["t1", "t2"], "derived_from": [], **extra}


def test_pre():
    print("=== pre ===")
    env = setup(json.dumps([{"id": "L1", "date": "2026-01-01", "text": "Alter Kandidat mit Text", "importance": 4,
                             "tags": [], "layer": "long-term", "bridge_status": "candidate"}]))
    try:
        put(os.path.join(env["mem"], "working", "user-candidates.json"), json.dumps([
            {"id": "UC1", "key": "vorhandener-schluessel", "observation": "Mag kurze Antworten", "status": "observed",
             "occurrences": 1, "confidence": 0.5, "first_seen": "2026-01-01", "last_seen": "2026-01-01",
             "trust_source": "conversation", "sessions": ["alt"]}]))
        put(os.path.join(env["mem"], "session-summary.md"),
            "# Last Session\n\n## What Was Done\n\n- x\n\n## Active Warnings\n\n- Gilt noch\n- Auch das\n\n## Handoff Context\n\n- y\n")
        before = snapshot(env["mem"], env["central"], env["wiki"])
        rc, out = run(env, "pre")
        check(rc == 0 and out.get("ok"), f"pre exits 0 {rc} {str(out)[:300]}")
        check(snapshot(env["mem"], env["central"], env["wiki"]) == before, "pre writes nothing (hash and mtime of every file)")
        check(out.get("session_id") == SID, "brief carries the session id")
        titles = [i.get("title") for i in out.get("iterations_harvested", [])]
        check("add a" in titles and "repair b" in titles, f"brief lists the harvested iterations {titles}")
        check([t.get("id") for t in out.get("open_tasks", [])] == ["T-1", "T-2"], "brief lists the open tasks")
        check([c.get("id") for c in out.get("bridge_candidates", [])] == ["L1"], "brief lists the open bridge candidates")
        check("user_candidates" not in out and "user_candidates_total" not in out and "errors_today" not in out,
              f"6.0.0: the brief carries no identity keys and no errors of today {sorted(out)}")
        check(out.get("active_warnings") == ["Gilt noch", "Auch das"], f"brief shows the active warnings {out.get('active_warnings')}")
        check("rule_class_open" in out and "validation_errors" in out, "brief carries rule queue and validation errors")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup("{kaputt")
    try:
        rc, out = run(env, "pre")
        check(rc == 0 and out.get("ok") and any("learnings" in str(e) for e in out.get("validation_errors", [])),
              f"unreadable store is reported, not a crash {str(out)[:300]}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_rejected_plans():
    print("=== rejected plans write nothing ===")
    env = setup()
    try:
        before = snapshot(env["mem"], env["central"], env["wiki"])
        bad = [("no summary", {"identity": {"candidates": [], "none_because": "x"}}),
               ("summary without work", plan(summary={"what_was_done": []})),
               ("session_summary is the core's", plan(session_summary={"what_was_done": ["x"]})),
               # M1: the Pflegelauf sections belong to /agentic-os:maintain; a wrap-up stamp would reset the trigger
               ("learning_updates is maintain's", plan(learning_updates=[{"id": "L1", "review_after": "2027-05-16",
                                                                          "reason": "bleibt"}])),
               ("pflegelauf_stamp is maintain's", plan(pflegelauf_stamp=True))]
        for name, p in bad:
            rc, out = run(env, "apply", p)
            check(rc == 2 and out.get("ok") is False, f"{name}: exit 2 {rc} {str(out)[:200]}")
            if "maintain's" in name:
                check("/agentic-os:maintain" in str(out.get("error")), f"{name}: the error names maintain {out.get('error')}")
            check(snapshot(env["mem"], env["central"], env["wiki"]) == before, f"{name}: nothing written")
        rc, out = run(env, "apply", raw="kein json")
        check(rc == 2 and out.get("ok") is False, f"unreadable plan: exit 2 {rc}")
        rc, out = run(env, "apply", raw="[]")
        check(rc == 2 and out.get("ok") is False, f"plan that is no object: exit 2 {rc}")
        rc, out = run(env, "apply", plan(decisions=[{"title": "x", "supersedes": "D-999"}]))
        check(rc == 2 and out.get("marker_written") is False, f"plan the applier refuses: exit 2, no marker {rc}")
        check(not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")), "refused plan: marker absent")
        check(json.loads(read(os.path.join(env["mem"], "working", f"dirty-{SID}.json"))).get("dirty") is True,
              "refused plan: dirty flag stays")
        check(snapshot(env["mem"], env["central"], env["wiki"]) == before, "refused plan: nothing written")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_apply():
    print("=== apply ===")
    env = setup()
    try:
        before = snapshot(env["mem"], env["central"], env["wiki"])
        rc, out = run(env, "apply", plan(), "--dry-run")
        check(rc == 0 and out.get("dry_run") is True, f"dry run exits 0 {rc} {str(out)[:300]}")
        check(snapshot(env["mem"], env["central"], env["wiki"]) == before, "dry run writes nothing")

        p = plan(consolidate=False, open_tasks={"add": [{"title": "neue Aufgabe", "source": "wrap-up"}]},
                 identity={"candidates": [{"key": "mag-kurze-antworten", "observation": "Will kurze Antworten",
                                           "signal_type": "preference", "confidence": 0.5, "evidence": [],
                                           "trust_source": "conversation"}], "none_because": ""})
        rc, out = run(env, "apply", p)
        mem = env["mem"]
        check(rc == 0 and out.get("ok") and out.get("mode") == "wrap-up", f"apply exits 0 {rc} {str(out)[:500]}")
        check(out.get("harvest_used") is True, "no iterations in the plan -> harvest used")
        log = read(os.path.join(mem, "iterations", "iteration-log.md"))
        check("add a" in log and "headless" not in log, "harvested iterations are not marked headless")
        summ = read(os.path.join(mem, "session-summary.md"))
        check("Core gebaut" in summ and "offene Aufgabe" in summ, "summary: judge lines plus open tasks from the store")
        check("neue Aufgabe" in summ, "summary sees the tasks this plan added")
        check("Iterations: 3" in summ, f"statistics measured, not typed {[l for l in summ.splitlines() if 'Iterations' in l]}")
        check(not os.path.exists(os.path.join(mem, "working", "user-candidates.json")),
              "6.0.0: identity candidates never reach the queue")
        hand = read(os.path.join(env["central"], ".agent-memory", "session-summary.md"))
        check(hand.startswith("# Letzte Session") and "*Agent: Claude Code*" in hand and "*Projekt: projA*" in hand,
              "central handoff block written in the template")
        check("Core gebaut" in hand and "Branch grün" in hand and "Tests: bestanden" in hand and "Blocker: keine" in hand,
              "handoff carries the judge's lines")
        check("[cross-project] gemeinsam" in hand and "Projekt-Next-Steps:" in hand,
              "next steps: one pointer plus cross-project items only")
        check("headless" not in hand, "handoff is not marked headless")
        check("## projA" in read(os.path.join(env["central"], "cross-project-status.md")), "status board updated")
        note = os.path.join(env["wiki"], "wiki", "queries", f"{out.get('date')}-session-projA-{SID[:8]}.md")
        text = read(note)
        check("Core gebaut" in text and "headless" not in text, f"session note per session, judge lines {note}")
        check(f"{out.get('date')}-session-projA-{SID[:8]}" in read(os.path.join(env["wiki"], "index.md")), "wiki index line")
        check(str(out.get("wiki_sync_line", "")).startswith("Wiki-Sync: Note geschrieben"), f"visible wiki line {out.get('wiki_sync_line')}")
        marker = json.loads(read(os.path.join(mem, "consolidation-marker.json")) or "{}")
        check(marker.get("mode") == "wrap-up" and out.get("marker_written") is True, f"marker says wrap-up {marker}")
        dirty = json.loads(read(os.path.join(mem, "working", f"dirty-{SID}.json")))
        check(dirty.get("dirty") is False and dirty.get("consolidated_by") == "wrap-up", "dirty flag reset by wrap-up")
        check("identity_status_line" not in out and out.get("ignored_status_line") == "Ignoriert (6.0.0): identity",
              f"6.0.0: no identity line, the ignored section is named {out.get('ignored_status_line')!r}")
        check("projections" in out and "reports" in out and "handoff" in out, "result carries the report data")
        check(out.get("reports", {}).get("state_hash") == "ok", "state hash refreshed")
        check("threshold_lines" not in out.get("reports", {}), f"6.0.0: no THRESHOLD lines in the wrap-up report {out.get('reports')}")
        check("review_sweep" not in out.get("reports", {}) and not os.path.exists(os.path.join(mem, "working", "review-sweep.md")),
              f"6.0.0 (spec 4.2): no review_sweep report from wrap-up {out.get('reports')}")
        check(os.path.exists(os.path.join(mem, "working", "state-hash")), "state hash file exists")
        check(str(out.get("reports", {}).get("cost_trace")).startswith("skipped("), f"no transcript: the trace is skipped, no estimate {out.get('reports', {}).get('cost_trace')}")
        check(not os.path.exists(os.path.join(mem, "metrics", "cost-trace.jsonl")), "no estimate row is written")
        written = [os.path.join(env["central"], ".agent-memory", "session-summary.md"), note,
                   os.path.join(mem, "session-summary.md"), os.path.join(mem, "iterations", "iteration-log.md")]
        marker_time = os.path.getmtime(os.path.join(mem, "consolidation-marker.json"))
        check(all(os.path.getmtime(f) <= marker_time for f in written), "the marker is written after handoff, note and store")

        store = ("iterations/iteration-log.md", "learnings/learnings.json", "context/decisions.json",
                 "context/open-tasks.json", "working/user-candidates.json")
        first = {r: read(os.path.join(mem, *r.split("/"))) for r in store}
        rc, out2 = run(env, "apply", p)
        check(rc == 0, f"second run exits 0 {rc}")
        same = [r for r in store if read(os.path.join(mem, *r.split("/"))) == first[r]]
        check(len(same) == len(store), f"same plan twice leaves the store unchanged {sorted(set(store) - set(same))}")
        hand2 = read(os.path.join(env["central"], ".agent-memory", "session-summary.md"))
        check(hand2.count("*Projekt: projA*") == 1, "handoff keeps one block per project")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_plan_iterations_and_cap():
    print("=== plan iterations, learnings cap ===")
    env = setup()
    try:
        ls = [learning(f"Learning Nummer {w} mit eigenem Inhalt", i) for w, i in
              (("eins", 3), ("zwei", 5), ("drei", 3), ("vier", 4), ("fuenf", 4))]
        ls.append(learning("Regel: Goals nie am Zeilenumbruch abschneiden, das aendert die Verfassung", 3, rule_class=True))
        its = [{"type": "feature", "title": "Eigene Iteration", "tags": ["a", "b"], "files_changed": [], "summary": "s",
                "errors": [{"category": "runtime", "tags": ["a", "b"], "trigger": "t", "problem": "p", "root_cause": "r",
                            "fix": "f", "severity": "minor", "attempts": 1, "confidence": 3}]}]
        rc, out = run(env, "apply", plan(iterations=its, learnings=ls))
        check(rc == 0 and out.get("harvest_used") is False, f"plan iterations win over the harvest {rc} {str(out)[:400]}")
        log = read(os.path.join(env["mem"], "iterations", "iteration-log.md"))
        check("Eigene Iteration" in log and "add a" not in log, "only the judge's iteration is logged")
        rows = json.loads(read(os.path.join(env["mem"], "learnings", "learnings.json")))
        texts = " ".join(r.get("text", "") for r in rows)
        check(out.get("learnings_dropped_by_cap") == 2, f"cap drops two {out.get('learnings_dropped_by_cap')}")
        check("zwei" in texts and "vier" in texts and "fuenf" in texts, "highest importance stays")
        check("Nummer eins" not in texts and "Nummer drei" not in texts, "lowest importance goes")
        check("Regel: Goals" in texts, "a rule-class learning never falls to the cap")
        check(any("cap" in str(w).lower() for w in out.get("warnings", [])), f"cap is warned about {out.get('warnings')}")
        summ = read(os.path.join(env["mem"], "session-summary.md"))
        check(out.get("tally", {}).get("ignored_sections") == ["errors"],
              f"iteration errors are ignored and counted {out.get('tally', {}).get('ignored_sections')}")
        check("- Iterations: 1" in summ and "Errors:" not in summ,
              f"statistics counted from the plan, no error count (6.0.0) {[l for l in summ.splitlines() if 'Iterations' in l]}")
        check([c.get("id") for c in out.get("bridge_candidates", [])] != [], "new candidates reported for the followup")
        check("needs_explanation" in str(out.get("rule_class_open")), "rule queue reported")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_failsoft_and_guards():
    print("=== fail-soft and guards ===")
    env = setup()
    try:  # wiki fails: the store is consolidated, the marker says so
        os.remove(os.path.join(env["wiki"], "index.md"))
        os.makedirs(os.path.join(env["wiki"], "index.md"))
        rc, out = run(env, "apply", plan())
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("failed("), f"wiki failure is fail-soft {rc} {out.get('wiki_note')}")
        check(str(out.get("wiki_sync_line", "")).startswith("Wiki-Sync fehlgeschlagen"), f"wiki failure is visible {out.get('wiki_sync_line')}")
        check(out.get("marker_written") is True, "marker written despite the wiki failure")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup("{kaputt")
    try:  # store failure: no marker, dirty stays, file untouched
        rc, out = run(env, "apply", plan(learnings=[learning("Ein neuer Inhalt fuer den kaputten Store", 4)]))
        check(rc == 2 and out.get("marker_written") is False, f"store failure: exit 2 {rc} {str(out)[:300]}")
        check(read(os.path.join(env["mem"], "learnings", "learnings.json")) == "{kaputt", "broken file untouched")
        check(not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")), "store failure: no marker")
        check(json.loads(read(os.path.join(env["mem"], "working", f"dirty-{SID}.json"))).get("dirty") is True, "store failure: dirty stays")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # path guard: the central dir may not lie inside the store
        args = [sys.executable, CORE, "apply", "--mem", env["mem"], "--session-id", SID, "--home", env["home"],
                "--central-dir", os.path.join(env["mem"], "inner")]
        p = subprocess.run(args, input=json.dumps(plan()).encode("utf-8"), capture_output=True, timeout=180, env=ENV)
        out = json.loads(p.stdout.decode("utf-8"))
        check(out.get("handoff", {}).get("central") == "failed(path guard)", f"path guard {out.get('handoff')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # the store whose summary IS the central handoff is never overwritten
        cen_mem = os.path.join(env["central"], ".agent-memory")
        shutil.rmtree(cen_mem)
        shutil.move(env["mem"], cen_mem)
        put(os.path.join(cen_mem, "session-summary.md"), "# Letzte Session\n\n*Datum: 2026-01-01 10:00*\n*Agent: Claude Code*\n*Projekt: fremd*\n\n## Was wurde gemacht\n- alt\n")
        env2 = {**env, "mem": cen_mem}
        rc, out = run(env2, "apply", plan(), "--project-root", env["proj"])
        text = read(os.path.join(cen_mem, "session-summary.md"))
        check(rc == 0 and "fremd" in text and "Core gebaut" in text, f"central store: block prepended, foreign block kept {rc} {str(out)[:300]}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_review_round_1():
    print("=== review round 1 ===")
    env = setup()
    try:  # F-03: a file that is not UTF-8 fails its step, the store still gets its marker
        with open(os.path.join(env["wiki"], "index.md"), "wb") as fh:
            fh.write(b"# Index\xff\n")
        rc, out = run(env, "apply", plan())
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("failed("), f"index.md not UTF-8: fail-soft {rc} {out.get('wiki_note')}")
        check(out.get("marker_written") is True, "index.md not UTF-8: marker written")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:
        with open(os.path.join(env["central"], ".agent-memory", "session-summary.md"), "wb") as fh:
            fh.write(b"# Letzte Session\xff\n")
        rc, out = run(env, "apply", plan())
        check(rc == 0 and str(out.get("handoff", {}).get("central", "")).startswith("failed("), f"handoff not UTF-8: fail-soft {rc} {str(out)[:300]}")
        check(out.get("marker_written") is True, "handoff not UTF-8: marker written")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # the status board is not UTF-8: its step fails, and so does the rescue of a block pushed out by cap 5
        with open(os.path.join(env["central"], "cross-project-status.md"), "wb") as fh:
            fh.write(b"# Board\xff\n")
        heads = ["# Letzte Session"] + [f"# Vorherige Session (2026-01-0{n} 10:00 P{n}, erhalten)" for n in range(1, 5)]
        blocks = [f"{h}\n\n*Datum: 2026-01-0{n + 1} 10:00*\n*Agent: Claude Code*\n*Projekt: P{n}*\n\n## Was wurde gemacht\n- Arbeit {n}\n"
                  for n, h in enumerate(heads)]
        put(os.path.join(env["central"], ".agent-memory", "session-summary.md"), "\n---\n\n".join(blocks))
        rc, out = run(env, "apply", plan())
        hand = out.get("handoff", {})
        check(rc == 0 and str(hand.get("board", "")).startswith("failed("), f"board not UTF-8: fail-soft {rc} {str(out)[:300]}")
        check("failed(" in str(hand.get("rescued", {}).get("status")), f"rescue into that board: fail-soft {hand.get('rescued')}")
        check(out.get("marker_written") is True, "board not UTF-8: marker written")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup(json.dumps([{"id": "L1", "date": "2026-01-01", "text": "Alter Kandidat mit Text", "importance": 4,
                             "tags": [], "layer": "long-term", "bridge_status": "candidate"}]))
    try:
        s = plan()["summary"]
        s["handoff"] = {"active_task": "Aufgabe H", "current_state": "Stand H", "active_patterns": "Muster H", "open_questions": "Frage H"}
        p = plan(summary=s, bridge_decisions=[{"id": "L1", "status": "rejected", "note": "zu speziell", "plain": "Bleibt draußen."}])
        rc, out = run(env, "apply", p)
        summ = read(os.path.join(env["mem"], "session-summary.md"))
        check(rc == 0 and "## Handoff Context" in summ and "Frage H" in summ, f"handoff mode reaches the summary {rc}")
        check("Active patterns" not in summ and "Muster H" not in summ,
              "6.0.0: an old active_patterns field is not rendered (the pattern mechanics are gone)")
        check(str(out.get("bridge_status_line", "")).startswith("Bridge: 0 approved, 1 rejected"), f"bridge line of the main plan is reported {out.get('bridge_status_line')}")
        check(out.get("repo", {}).get("memory_uncommitted") == "ja" and out.get("repo", {}).get("uncommitted") == "nein",
              f"memory-only changes have their own flag {out.get('repo')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # F-06: in a linked worktree .git is a file
        tree = os.path.join(env["base"], "tree")
        git(env["proj"], "worktree", "add", "-q", "-b", "nebenast", tree)
        put(os.path.join(tree, "a.txt"), "geändert")
        mem2 = os.path.join(tree, ".agent-memory")
        shutil.copytree(env["mem"], mem2)
        rc, out = run({**env, "mem": mem2}, "apply", plan())
        check(rc == 0 and out.get("repo", {}).get("branch") == "nebenast" and out.get("repo", {}).get("uncommitted") == "ja",
              f"worktree: branch and changes are seen {rc} {out.get('repo')}")
        titles = [i.get("title") for i in run({**env, "mem": mem2}, "pre")[1].get("iterations_harvested", [])]
        log = read(os.path.join(mem2, "iterations", "iteration-log.md"))
        check("add a" in log, f"worktree: the harvest sees the commits {titles}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_summary_limit():
    print("=== session-summary.md stays within 30 lines (DCO #10330) ===")
    env = setup()
    try:
        tasks = [{"id": f"T-{n}", "title": f"Aufgabe {n}", "status": "open"} for n in range(1, 9)]
        put(os.path.join(env["mem"], "context", "open-tasks.json"), json.dumps(tasks))
        s = plan()["summary"]
        s["what_was_done"] = [f"Arbeit {n}" for n in range(1, 9)]
        s["warnings"] = [f"Warnung {n}" for n in range(1, 6)]
        rc, out = run(env, "apply", plan(summary=s))
        summ = read(os.path.join(env["mem"], "session-summary.md"))
        check(rc == 0 and len(summ.splitlines()) <= 30, f"full plan fits {rc} {len(summ.splitlines())} lines")
        check(not any("lines (contract" in str(w) for w in out.get("warnings", [])), f"no contract warning {out.get('warnings')}")
        check("Arbeit 1" in summ and "Warnung 1" in summ and "Aufgabe 1" in summ, "every section keeps its first lines")
        check("Projekt-Next-Steps" in summ and "8 offen" in summ, "the pointer still names all open tasks")
        hand = read(os.path.join(env["central"], ".agent-memory", "session-summary.md"))
        check("Arbeit 8" in hand, "the handoff block keeps all eight lines")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # F20: the cut warnings are named, not dropped silently
        s = plan()["summary"]
        s["warnings"] = ["W1", "W2", "W3", "W4"]
        rc, out = run(env, "apply", plan(summary=s))
        check(rc == 0 and out.get("reports", {}).get("summary_warnings_dropped") == ["W4"],
              f"F20: the dropped warning is named {rc} {out.get('reports')}")
        summ = read(os.path.join(env["mem"], "session-summary.md"))
        check("W3" in summ and "W4" not in summ, "F20: the file still holds the first three")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:
        s = plan()["summary"]
        s["warnings"] = ["W1", "W2"]
        rc, out = run(env, "apply", plan(summary=s))
        check(out.get("reports", {}).get("summary_warnings_dropped") == [], "F20: nothing cut -> empty list")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # a small plan loses nothing
        s = plan()["summary"]
        s["warnings"] = ["Einzige Warnung"]
        rc, out = run(env, "apply", plan(summary=s))
        summ = read(os.path.join(env["mem"], "session-summary.md"))
        check("Core gebaut" in summ and "Tests geschrieben" in summ and "Einzige Warnung" in summ and "gemeinsam" in summ,
              "a small plan is not cut")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_wiki_gate():
    print("=== wiki gate (obsidian-sync's substantiality rule) ===")
    one = [{"type": "fix", "title": "Einzige Iteration", "tags": ["a", "b"], "files_changed": [], "summary": "s"}]
    env = setup()
    try:
        cfg = json.loads(read(os.path.join(env["mem"], "config.json")))
        cfg["session_note_threshold"] = 5  # the night run's threshold must not hide a judged session
        put(os.path.join(env["mem"], "config.json"), json.dumps(cfg))
        rc, out = run(env, "apply", plan(iterations=one))
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("wiki/queries/"), f"one iteration warrants a note {out.get('wiki_note')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup(old_commits=True)
    try:
        rc, out = run(env, "apply", plan(iterations=[]))
        check(rc == 0 and out.get("wiki_note") == "skipped(Session nicht substanziell)", f"nothing happened: no note {out.get('wiki_note')}")
        check("nicht substanziell" in str(out.get("wiki_sync_line")), f"and the skip is visible {out.get('wiki_sync_line')}")
        check(out.get("marker_written") is True, "a skipped note still consolidates")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup(old_commits=True)
    try:
        rc, out = run(env, "apply", plan(iterations=[], learnings=[learning("Eine echte Erkenntnis ohne Iteration in dieser Sitzung", 4)]))
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("wiki/queries/"), f"a learning alone warrants a note {out.get('wiki_note')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup(old_commits=True)
    try:  # logged mid-session with /agentic-os:log, so the plan sends no iterations
        today = datetime.date.today().isoformat()
        put(os.path.join(env["mem"], "iterations", "iteration-log.md"), f"# Log\n\n## {today} — feature: Schon geloggt\n- **Type:** feature\n")
        rc, out = run(env, "apply", plan(iterations=[]))
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("wiki/queries/"), f"an iteration logged today warrants a note {out.get('wiki_note')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # commits today, no iteration in the plan
        rc, out = run(env, "apply", plan(iterations=[]))
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("wiki/queries/"), f"a commit today warrants a note {out.get('wiki_note')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def test_followup():
    print("=== followup ===")
    env = setup()
    put(os.path.join(env["proj"], "AGENTS.md"), "# Agents\n")
    try:
        rc, out = run(env, "apply", plan(learnings=[learning("Unter Windows Hook-stdin als Bytes lesen und selbst dekodieren", 4)]))
        ids = [c.get("id") for c in out.get("bridge_candidates", [])]
        check(rc == 0 and len(ids) == 1, f"new learning is an open candidate {ids}")
        rc, out = run(env, "followup", {"bridge_decisions": [{"id": ids[0], "status": "approved", "note": "gilt immer",
                                                               "plain": "Hook-Eingaben werden sicher gelesen."}]})
        check(rc == 0 and out.get("ok"), f"followup exits 0 {rc} {str(out)[:400]}")
        check(str(out.get("bridge_status_line", "")).startswith("Bridge: 1 approved"), f"bridge line {out.get('bridge_status_line')}")
        rows = json.loads(read(os.path.join(env["mem"], "learnings", "learnings.json")))
        check(rows[0].get("bridge_status") == "approved", "verdict stored")
        check(out.get("projections", {}).get("bridge") == "ok" and out.get("projections", {}).get("index") == "ok",
              f"projections rerun {out.get('projections')}")
        check("Hook-stdin" in read(os.path.join(env["proj"], "AGENTS.md")), "approved learning reaches AGENTS.md")
        before = snapshot(env["mem"])
        for name, p in (("iterations", {"iterations": []}), ("consolidate", {"consolidate": True}),
                        ("learnings", {"learnings": [learning("Nicht ueber den Nachlauf", 3)]})):
            rc, out = run(env, "followup", p)
            check(rc == 2 and out.get("ok") is False, f"followup refuses {name}")
        check(snapshot(env["mem"]) == before, "refused followup: nothing written")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def _usage_record(mid, model, read=100, out=5):
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "model": model, "usage": {
        "input_tokens": 1, "output_tokens": out, "cache_read_input_tokens": read, "cache_creation_input_tokens": 0}}}


def _trace_rows(mem):
    return [json.loads(line) for line in read(os.path.join(mem, "metrics", "cost-trace.jsonl")).splitlines() if line.strip()]


def test_cost_trace_windows():
    print("=== cost trace: wrap-up window and whole session (F18) ===")
    transcript = os.path.join(ISO_HOME, ".claude", "projects", "proj", f"{SID}.jsonl")
    slash = {"type": "user", "message": {"role": "user", "content":
             "<command-message>agentic-os:wrap-up</command-message>\n<command-name>/agentic-os:wrap-up</command-name>"}}
    env = setup()
    try:
        os.makedirs(os.path.dirname(transcript), exist_ok=True)
        with open(transcript, "w", encoding="utf-8", newline="\n") as fh:
            for rec in (_usage_record("a1", "claude-a"), _usage_record("a2", "claude-a"), slash,
                        _usage_record("w1", "claude-b")):
                fh.write(json.dumps(rec) + "\n")
        rc, out = run(env, "apply", plan())
        rows = _trace_rows(env["mem"])
        check(rc == 0 and out.get("reports", {}).get("cost_trace") == "ok", f"two measured rows are ok {rc} {out.get('reports', {}).get('cost_trace')}")
        check([r.get("task") for r in rows] == ["wrap-up", "session"], f"one wrap-up row, one session row {[r.get('task') for r in rows]}")
        check(rows and (rows[0]["window"], rows[0]["api_calls"], rows[0]["models"]) == ("wrap-up", 1, ["claude-b"]),
              f"the wrap-up row counts only the window {rows[:1]}")
        check(len(rows) > 1 and (rows[1]["window"], rows[1]["api_calls"], rows[1]["models"]) == ("session", 3, ["claude-a", "claude-b"]),
              f"the session row counts everything {rows[1:]}")
        check(all(r.get("price_basis") == "opus-5-list" and r.get("estimate") is False for r in rows), "rows name their price basis")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    env = setup()
    try:  # no wrap-up start in the transcript: one honest session row, never a wrap-up label
        with open(transcript, "w", encoding="utf-8", newline="\n") as fh:
            for rec in (_usage_record("a1", "claude-a"), _usage_record("a2", "claude-a")):
                fh.write(json.dumps(rec) + "\n")
        rc, out = run(env, "apply", plan())
        rows = _trace_rows(env["mem"])
        check(out.get("reports", {}).get("cost_trace") == "ok", f"unmarked transcript is ok {out.get('reports', {}).get('cost_trace')}")
        check([(r.get("task"), r.get("window")) for r in rows] == [("session", "session")],
              f"no start: exactly one session row {[(r.get('task'), r.get('window')) for r in rows]}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
        shutil.rmtree(os.path.dirname(transcript), ignore_errors=True)


def sha256_of(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def test_old_sections_ignored():
    print("=== 6.0.0: identity optional, old sections ignored and counted ===")
    # test_plan_ohne_identity_ok
    env = setup()
    try:
        rc, out = run(env, "apply", {"summary": {"what_was_done": ["Nur die Summary"]}})
        check(rc == 0 and out.get("ok") is True and out.get("marker_written") is True,
              f"test_plan_ohne_identity_ok: a plan with only `summary` exits 0 {rc} {str(out)[:300]}")
        check(out.get("tally", {}).get("ignored_sections") == [] and "ignored_status_line" not in out,
              f"test_plan_ohne_identity_ok: ignored_sections == [] and no status line {out.get('tally', {}).get('ignored_sections')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)
    # test_identity_wird_ignoriert
    env = setup()
    try:
        mem = env["mem"]
        queue = os.path.join(mem, "working", "user-candidates.json")
        put(queue, json.dumps([{"id": "UC1", "key": "alt", "observation": "Alt", "status": "observed",
                                "occurrences": 1, "trust_source": "conversation", "sessions": ["frueher"]}]))
        profile_queue = os.path.join(env["home"], ".agent-memory", "identity", "profile-candidates.json")
        before = {queue: sha256_of(queue), profile_queue: sha256_of(profile_queue)}
        user_md = read(os.path.join(mem, "identity", "user.md"))
        cand = {"key": "alt", "observation": "Will kurze Antworten", "signal_type": "preference", "confidence": 0.9,
                "confirmed": True, "quote": "kurze Antworten bitte immer", "trust_source": "conversation"}
        rc, out = run(env, "apply", plan(identity={"candidates": [cand, dict(cand, key="neu")], "none_because": ""}))
        check(rc == 0 and out.get("ok") is True, f"test_identity_wird_ignoriert: exit 0 {rc} {str(out)[:300]}")
        check({k: sha256_of(k) for k in before} == before and read(os.path.join(mem, "identity", "user.md")) == user_md,
              "test_identity_wird_ignoriert: user-candidates.json / profile-candidates.json sha256 unchanged, user.md too")
        check("identity" in out.get("tally", {}).get("ignored_sections", []),
              f"test_identity_wird_ignoriert: 'identity' in tally.ignored_sections {out.get('tally', {}).get('ignored_sections')}")
        # a malformed identity section is ignored as well: the old shape checks are gone
        rc, out = run(env, "apply", plan(identity=[cand], user_candidates=[cand],
                                          iterations=[{"title": "Mit Fehler", "errors": [{"problem": "p"}]}]))
        check(rc == 0 and out.get("tally", {}).get("ignored_sections") == ["errors", "identity", "user_candidates"]
              and out.get("ignored_status_line") == "Ignoriert (6.0.0): errors, identity, user_candidates",
              f"identity of the wrong type, user_candidates and iteration errors: ignored, sorted "
              f"{rc} {out.get('tally', {}).get('ignored_sections')} {out.get('ignored_status_line')!r}")
        check({k: sha256_of(k) for k in before} == before, "the queue stays untouched on the second run too")
        # test_leere_identity_zaehlt_nicht: an old skill's "no candidates" answer carries nothing to ignore
        rc, out = run(env, "apply", plan(identity={"candidates": [], "none_because": "nichts Neues"}, user_candidates=[],
                                          iterations=[{"title": "Ohne Fehler", "errors": []}]), "--dry-run")
        check(rc == 0 and out.get("tally", {}).get("ignored_sections") == [] and "ignored_status_line" not in out,
              f"test_leere_identity_zaehlt_nicht: empty identity candidates / lists are not counted "
              f"{out.get('tally', {}).get('ignored_sections')}")
        rc, out = run(env, "apply", plan(identity={"candidates": [cand], "none_because": ""}), "--dry-run")
        check(rc == 0 and out.get("tally", {}).get("ignored_sections") == ["identity"],
              f"--dry-run reports the ignored sections {out.get('tally', {}).get('ignored_sections')}")
        # 6.0.2 (Codex): the old Handoff Mode pattern field is counted, an empty one is not
        old_handoff = {"what_was_done": ["Alt"], "handoff": {"active_task": "T-1", "current_state": "x",
                                                             "open_questions": "", "active_patterns": ["P-001"]}}
        rc, out = run(env, "apply", {"summary": old_handoff}, "--dry-run")
        check(rc == 0 and out.get("tally", {}).get("ignored_sections") == ["summary.handoff.active_patterns"]
              and "summary.handoff.active_patterns" in (out.get("ignored_status_line") or ""),
              f"summary.handoff.active_patterns is ignored and counted {out.get('tally', {}).get('ignored_sections')}")
        old_handoff["handoff"]["active_patterns"] = []
        rc, out = run(env, "apply", {"summary": old_handoff}, "--dry-run")
        check(rc == 0 and out.get("tally", {}).get("ignored_sections") == [],
              f"an empty active_patterns is not counted {out.get('tally', {}).get('ignored_sections')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def _codex_rows(mem):
    path = os.path.join(mem, "learnings", "learnings.json")
    rows = json.loads(read(path) or "[]")
    return [r for r in rows if isinstance(r, dict) and r.get("source_agent") == "codex"]


def test_codex_central():
    print("=== 6.2.0: codex ingest goes to the central store only ===")
    fixture = os.path.join(ROOT, "tests", "fixtures", "codex-memory-summary.md")
    env = setup()
    try:
        codex = os.path.join(env["base"], "codex-memories")
        os.makedirs(codex)
        shutil.copy(fixture, os.path.join(codex, "memory_summary.md"))
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), "[]")
        child_env = {**ENV, "AGENTIC_OS_CODEX_MEMORIES": codex}
        args = [sys.executable, CORE, "apply", "--mem", env["mem"], "--session-id", SID, "--central-dir", env["central"],
                "--home", env["home"], "--identity-store", central]
        p = subprocess.run(args, input=json.dumps(plan()).encode("utf-8"), capture_output=True, timeout=180, env=child_env)
        out = json.loads(p.stdout.decode("utf-8", "replace") or "{}")
        check(p.returncode == 0 and out.get("ok"), f"apply exits 0 {p.returncode} {str(out)[:300]}")
        check(_codex_rows(env["mem"]) == [], f"project store gets no codex rows {len(_codex_rows(env['mem']))}")
        check(len(_codex_rows(central)) == 5, f"central store gets the 5 fixture rows {len(_codex_rows(central))}")
        check(str(out.get("reports", {}).get("codex_ingest", "")).startswith("central: "),
              f"report names the central store {out.get('reports', {}).get('codex_ingest')}")

        # a session in the home folder: project store == central store -> one ingest, same result
        home_env = setup()
        try:
            put(os.path.join(home_env["mem"], "learnings", "learnings.json"), "[]")
            args = [sys.executable, CORE, "apply", "--mem", home_env["mem"], "--session-id", SID, "--central-dir",
                    home_env["central"], "--home", home_env["home"], "--identity-store", home_env["mem"]]
            p = subprocess.run(args, input=json.dumps(plan()).encode("utf-8"), capture_output=True, timeout=180,
                               env=child_env)
            out = json.loads(p.stdout.decode("utf-8", "replace") or "{}")
            check(p.returncode == 0 and len(_codex_rows(home_env["mem"])) == 5,
                  f"home session: one ingest into the shared store {len(_codex_rows(home_env['mem']))}")
        finally:
            shutil.rmtree(home_env["base"], ignore_errors=True)

        # no central store -> skipped, the project store still gets nothing
        none_env = setup()
        try:
            args = [sys.executable, CORE, "apply", "--mem", none_env["mem"], "--session-id", SID, "--central-dir",
                    none_env["central"], "--home", none_env["home"],
                    "--identity-store", os.path.join(none_env["base"], "fehlt", ".agent-memory")]
            p = subprocess.run(args, input=json.dumps(plan()).encode("utf-8"), capture_output=True, timeout=180,
                               env=child_env)
            out = json.loads(p.stdout.decode("utf-8", "replace") or "{}")
            check(p.returncode == 0 and _codex_rows(none_env["mem"]) == []
                  and out.get("reports", {}).get("codex_ingest") == "skipped(no central store)",
                  f"no central store: skipped, nothing in the project {out.get('reports', {}).get('codex_ingest')}")
        finally:
            shutil.rmtree(none_env["base"], ignore_errors=True)
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def _texts(mem):
    return [r.get("text") for r in json.loads(read(os.path.join(mem, "learnings", "learnings.json")) or "[]")
            if isinstance(r, dict)]


def _apply(env, p, identity_store):
    args = [sys.executable, CORE, "apply", "--mem", env["mem"], "--session-id", SID, "--central-dir", env["central"],
            "--home", env["home"], "--identity-store", identity_store]
    proc = subprocess.run(args, input=json.dumps(p, ensure_ascii=False).encode("utf-8"), capture_output=True,
                          timeout=180, env=ENV)
    try:
        return proc.returncode, json.loads(proc.stdout.decode("utf-8", "replace"))
    except ValueError:
        return proc.returncode, {"_raw": proc.stdout.decode("utf-8", "replace")[-600:]}


def test_vorlieben_central():
    print("=== 6.2.0: learnings tagged vorliebe go to the central store ===")
    pref = "Der Nutzer will Ergebnisse kurz, weil er sie unterwegs liest"
    plain = "Der Hook braucht einen Timeout von 15 Sekunden auf langsamen Platten"
    p = plan(learnings=[learning(pref, 4, tags=["vorliebe"]), learning(plain, 3)])
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), "[]")
        rc, out = _apply(env, p, central)
        check(rc == 0 and out.get("ok"), f"apply exits 0 {rc} {str(out)[:300]}")
        check(_texts(central) == [pref], f"the vorliebe lands in the central store {_texts(central)}")
        check(_texts(env["mem"]) == [plain], f"the plain learning stays in the project {_texts(env['mem'])}")
        check(out.get("tally", {}).get("vorlieben_central") == 1, f"tally counts it {out.get('tally', {}).get('vorlieben_central')}")

        other = setup()
        try:
            rc, out = _apply(other, plan(learnings=[learning(pref, 4, tags=["vorliebe"])]), central)
            check(rc == 0 and _texts(central) == [pref], f"same vorliebe from another project: deduplicated {_texts(central)}")
        finally:
            shutil.rmtree(other["base"], ignore_errors=True)
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    env = setup()
    try:
        rc, out = _apply(env, p, os.path.join(env["base"], "fehlt", ".agent-memory"))
        check(rc == 0 and sorted(_texts(env["mem"])) == sorted([pref, plain]),
              f"no central store: both stay in the project {_texts(env['mem'])}")
        check(any("kein zentraler Store" in str(w) for w in out.get("warnings", [])),
              f"no central store: a warning says so {out.get('warnings')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # Codex round 1, blocker 4: the central store refuses before its first byte -> the rows go into the project
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), "{kaputt")
        rc, out = _apply(env, p, central)
        check(rc == 0 and sorted(_texts(env["mem"])) == sorted([pref, plain])
              and any("lehnte ab" in str(w) for w in out.get("warnings", [])),
              f"central refuses: the vorliebe is written into the project {_texts(env['mem'])} {out.get('warnings')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # JSON written centrally, markdown failed -> the core checks the central file, no duplicate in the project
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), "[]")
        os.makedirs(os.path.join(central, "learnings", "learnings.md"))  # a folder: rendering fails after the JSON
        rc, out = _apply(env, p, central)
        check(rc == 0 and _texts(central) == [pref] and _texts(env["mem"]) == [plain],
              f"partial central write: the vorliebe is there once, not in the project too {_texts(central)} {_texts(env['mem'])}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # Codex round 3: the central store skips the vorliebe as duplicate of a SUPERSEDED row -> the project keeps it
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), json.dumps([
            {"id": "L1", "date": "2026-01-01", "text": pref, "importance": 4, "tags": ["vorliebe"],
             "layer": "long-term", "superseded_by": "obsolete:test"}], ensure_ascii=False))
        rc, out = _apply(env, p, central)
        check(rc == 0 and pref in _texts(env["mem"]) and any("übersprungen" in str(w) for w in out.get("warnings", [])),
              f"duplicate of a superseded central row: written into the project {_texts(env['mem'])} {out.get('warnings')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # Codex round 6: a live central codex row with the same text (no vorliebe tag) does not swallow the vorliebe
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), json.dumps([
            {"id": "L1", "date": "2026-01-01", "text": pref, "importance": 2, "tags": ["codex-native", "feedback"],
             "layer": "short-term", "superseded_by": None, "kind": "feedback", "bridge_status": "candidate",
             "source_agent": "codex", "derived_from": ["codex:memory_summary:12345678"]}], ensure_ascii=False))
        rc, out = _apply(env, p, central)
        check(rc == 0 and pref in _texts(env["mem"]),
              f"central codex twin: the vorliebe is written into the project {_texts(env['mem'])} {out.get('warnings')}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # Codex round 7: the fallback keeps the plan order - the vorliebe before a same-text plain learning is the row stored
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), json.dumps([
            {"id": "L1", "date": "2026-01-01", "text": pref, "importance": 2, "tags": ["codex-native"],
             "layer": "short-term", "superseded_by": None, "kind": "feedback", "bridge_status": "candidate",
             "source_agent": "codex", "derived_from": ["codex:memory_summary:12345678"]}], ensure_ascii=False))
        rc, out = _apply(env, plan(learnings=[learning(pref, 4, tags=["vorliebe"]), learning(pref, 4)]), central)
        rows = json.loads(read(os.path.join(env["mem"], "learnings", "learnings.json")) or "[]")
        stored = [r for r in rows if r.get("text") == pref]
        check(rc == 0 and len(stored) == 1 and "vorliebe" in stored[0].get("tags", []),
              f"fallback order: the stored row is the vorliebe {stored}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # Codex round 4: a vorliebe with a project-local source or a rule tag stays in the project
    env = setup()
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), "[]")
        local = learning("Vorliebe mit Projektquelle, weil die Regel hier gilt", 4, tags=["vorliebe"], derived_from=["L1"])
        rule = learning("Vorliebe als Regel, aber nur hier", 2, tags=["vorliebe", "regel"])
        # Codex round 5: every rule tag of the writer, plural included, keeps a vorliebe in the project
        rules = [learning(f"Vorliebe mit Regel-Tag {t} bleibt im Projekt", 4, tags=["vorliebe", t])
                 for t in ("regeln", "rule", "rules", "verfassung", "constitution")]
        rc, out = _apply(env, plan(learnings=[local, rule, *rules]), central)
        check(rc == 0 and _texts(central) == [] and local["text"] in _texts(env["mem"]),
              f"local source / rule tag: nothing central, the project keeps them {_texts(central)} {_texts(env['mem'])}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    # blocker 5: a vorliebe that names a project id as duplicate_of stays in the project
    env = setup(json.dumps([{"id": "L1", "date": "2026-01-01", "text": "Vorhandene Projekt-Vorliebe", "importance": 4,
                             "tags": ["vorliebe"], "layer": "long-term"}]))
    try:
        central = os.path.join(env["base"], "zentral", ".agent-memory")
        put(os.path.join(central, "learnings", "learnings.json"), json.dumps([
            {"id": "L1", "date": "2026-01-01", "text": "Ganz andere zentrale Zeile", "importance": 3, "tags": [],
             "layer": "long-term"}]))
        dup = learning("Vorhandene Projekt-Vorliebe, leicht anders", 4, tags=["vorliebe"], duplicate_of="L1")
        rc, out = _apply(env, plan(learnings=[dup]), central)
        check(rc == 0 and _texts(central) == ["Ganz andere zentrale Zeile"],
              f"duplicate_of with a project id: nothing lands in the central store {_texts(central)} {str(out)[:200]}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)

    env = setup()
    try:
        rc, out = _apply(env, p, env["mem"])
        check(rc == 0 and sorted(_texts(env["mem"])) == sorted([pref, plain]) and not out.get("tally", {}).get("vorlieben_central"),
              f"home session (project == central): one store, both rows {_texts(env['mem'])}")
    finally:
        shutil.rmtree(env["base"], ignore_errors=True)


def main():
    if not GIT:
        print("SKIPPED: git not found")
        return 0
    try:
        test_pre()
        test_rejected_plans()
        test_apply()
        test_old_sections_ignored()
        test_plan_iterations_and_cap()
        test_failsoft_and_guards()
        test_review_round_1()
        test_summary_limit()
        test_wiki_gate()
        test_followup()
        test_cost_trace_windows()
        test_codex_central()
        test_vorlieben_central()
    finally:
        shutil.rmtree(PARENT, ignore_errors=True)
    print(f"\n{PASSED}/{TESTS} passed, {ERRORS} failed")
    return 1 if ERRORS else 0


if __name__ == "__main__":
    sys.exit(main())

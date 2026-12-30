#!/usr/bin/env python3
"""Tests for the headless wrap-up core (T-028): scripts/wrapup_parts/* and scripts/wrapup_core.py.

Every case runs against throwaway dirs under tempfile.mkdtemp() - a fake project (git repo +
.agent-memory), a fake central dir (~/AI stand-in) and a fake wiki root. The real stores,
the real central handoff and the real wiki are never touched.

Exit codes: 0 = all pass, 1 = failures found.
"""

from __future__ import annotations

import json
import os
import io
import shutil
import subprocess
import sys
import tempfile
import threading
import time

sys.stdout.reconfigure(encoding="utf-8")  # results quote "→"; run-all.sh may start python3 without PYTHONIOENCODING (cp1252)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolated_home import process_env  # noqa: E402

# Subprozesse laufen mit frischem Temp-Home statt mit dem echten Home (P0, tests/_isolated_home.py)
ENV, ISO_HOME = process_env()
GIT = shutil.which("git")

TESTS = PASSED = ERRORS = 0


def pass_(msg):
    global TESTS, PASSED
    TESTS += 1
    PASSED += 1
    print(f"  PASS: {msg}")


def fail(msg):
    global TESTS, ERRORS
    TESTS += 1
    ERRORS += 1
    print(f"  FAIL: {msg}")


def check(cond, msg):
    pass_(msg) if cond else fail(msg)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def git(repo, *args):
    subprocess.run([GIT, "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True, text=True, encoding="utf-8", env=ENV)


def make_project(dirty_started="2000-01-01T00:00:00+00:00", touched=None):
    """Fake project: git repo with 3 commits + .agent-memory with one dirty session file."""
    proj = tempfile.mkdtemp(prefix="wrapupcore-proj-")
    git(proj, "init", "-q")
    for name, msg in (("a.txt", "feat: add a"), ("b.txt", "fix(core): repair b"), ("README.md", "update readme")):
        put(os.path.join(proj, name), name)
        git(proj, "add", name)
        git(proj, "commit", "-q", "-m", msg)
    mem = os.path.join(proj, ".agent-memory")
    for d in ("working", "iterations", "context", "learnings", "identity"):
        os.makedirs(os.path.join(mem, d), exist_ok=True)
    if touched is None:
        touched = [os.path.join(proj, "c.txt"), os.path.join(proj, "a.txt"),
                   os.path.join(proj, ".agent-memory", "context", "x.json")]
    put(os.path.join(mem, "working", "dirty-s1.json"), json.dumps({
        "session_id": "s1", "agent": "claude-code", "dirty": True, "started": dirty_started,
        "updated": dirty_started, "touched_files": touched, "write_count": 3}))
    return proj, mem


def test_harvest():
    print("=== harvest (Ticket A) ===")
    from wrapup_parts.harvest import harvest
    proj, mem = make_project()
    try:
        its = harvest(proj, mem, "2000-01-01T00:00:00+00:00")
        by_title = {i["title"]: i for i in its}
        check({"add a", "repair b", "update readme"} <= set(by_title), f"commit iterations {sorted(by_title)}")
        check(by_title.get("add a", {}).get("type") == "feature", "feat -> feature")
        check(by_title.get("repair b", {}).get("type") == "fix", "fix(scope) -> fix, scope stripped from title")
        check(by_title.get("update readme", {}).get("type") == "feature", "no prefix -> feature")
        check(by_title.get("add a", {}).get("files_changed") == ["a.txt"], "files_changed relative")
        check(all(len(i.get("tags") or []) >= 2 and "headless" in i["tags"] for i in its), "tags >= 2 incl. headless")
        unc = [i for i in its if i.get("recovered_from") == "s1"]
        check(len(unc) == 1 and unc[0]["files_changed"] == ["c.txt"],
              f"uncommitted iteration only for c.txt (not a.txt, not .agent-memory) {unc}")
        check(unc and unc[0]["type"] == "config", "uncommitted -> type config")
        # 2099, not 2999: git ignores --since dates beyond its range and would return everything
        future = harvest(proj, mem, "2099-01-01T00:00:00+00:00")
        check([i.get("recovered_from") for i in future] == ["s1"], "since in the future -> only the dirty iteration")
        for n in range(10):  # busy repo (real DCO: 145 commits in 6 days) -> one iteration per type
            put(os.path.join(proj, f"f{n}.txt"), str(n))
            git(proj, "add", f"f{n}.txt")
            git(proj, "commit", "-q", "-m", f"fix: bug {n}")
        many = harvest(proj, mem, "2000-01-01T00:00:00+00:00")
        commit_its = [i for i in many if not i.get("recovered_from")]
        by_type = {i["type"]: i for i in commit_its}
        check(len(commit_its) == 2 and set(by_type) == {"fix", "feature"},
              f"> 8 commits grouped by type {[i['title'] for i in commit_its]}")
        check(by_type.get("fix", {}).get("title", "").startswith("11 fix-Commits")
              and "bug 9" in by_type["fix"].get("summary", ""), "group title counts, summary names subjects")
        for n in range(3):  # real DCO subjects run to several hundred characters
            put(os.path.join(proj, f"g{n}.txt"), str(n))
            git(proj, "add", f"g{n}.txt")
            git(proj, "commit", "-q", "-m", "docs: " + "sehr lang " * 60 + str(n))
        docs = [i for i in harvest(proj, mem, "2000-01-01T00:00:00+00:00") if i["type"] == "docs"]
        check(docs and len(docs[0]["summary"]) <= 700, f"group summary bounded ({len(docs[0]['summary']) if docs else '-'})")
        plain = tempfile.mkdtemp(prefix="wrapupcore-nogit-")
        os.makedirs(os.path.join(plain, ".agent-memory", "working"))
        check(harvest(plain, os.path.join(plain, ".agent-memory"), "2000-01-01T00:00:00+00:00") == [],
              "no git repo, no dirty files -> [] without crash")
        shutil.rmtree(plain, ignore_errors=True)
    finally:
        shutil.rmtree(proj, ignore_errors=True)


def block(project, date, marker="Letzte Session"):
    return (f"# {marker}\n\n*Datum: {date}*\n*Agent: Claude Code*\n*Projekt: {project}*\n\n"
            f"## Was wurde gemacht\n- work in {project}\n")


def test_handoff():
    print("=== handoff (Ticket B) ===")
    from wrapup_parts.handoff import prepend_block, replace_board_section, write_central, write_board
    existing = "\n\n".join([block("X", "2026-09-23 10:00"),
                            block("Y", "2026-09-22 10:00", "Vorherige Session (2026-09-22 10:00 Y, erhalten)"),
                            block("Z", "2026-09-21 10:00", "Vorherige Session (2026-09-21 10:00 Z, erhalten)")])
    text, dropped = prepend_block(existing, block("Y", "2026-09-24 03:00"), "Y")
    heads = [ln for ln in text.splitlines() if ln.startswith("# ")]
    check(heads == ["# Letzte Session", "# Vorherige Session (2026-09-23 10:00 X, erhalten)",
                    "# Vorherige Session (2026-09-21 10:00 Z, erhalten)"], f"demote + ownership dedup {heads}")
    check(dropped == [], "nothing dropped under cap")
    again, _ = prepend_block(text, block("W", "2026-09-24 04:00"), "W")
    check(sum(1 for ln in again.splitlines() if "Vorherige Session (2026-09-23 10:00 X" in ln) == 1,
          "already demoted block is never re-wrapped")
    five = "\n\n".join([block("A", "2026-09-20 10:00")] + [
        block(p, f"2026-09-1{i} 10:00", f"Vorherige Session (2026-09-1{i} 10:00 {p}, erhalten)")
        for i, p in enumerate("BCDE")])
    capped, dropped = prepend_block(five, block("F", "2026-09-24 03:00"), "F")
    check(sum(1 for ln in capped.splitlines() if ln.startswith("# ")) == 5 and dropped == ["E"],
          f"hard cap 5, oldest dropped {dropped}")

    board = ("# Cross-Project Status Board\n\n## Cross-Project Notes\n- note\n\n---\n\n"
             "## Y (Extra)\n*Updated: old*\n- State: old\n\n---\n\n## Other\n- State: keep\n")
    nb = replace_board_section(board, "Y", "## Y (Extra)\n*Updated: new*\n- State: new\n\n---\n")
    check("- State: new" in nb and "- State: old" not in nb and "- State: keep" in nb and "- note" in nb,
          "board: only own section replaced (heading with suffix matched)")
    nb2 = replace_board_section(board, "Neu", "## Neu\n- State: x\n\n---\n")
    check(nb2.rstrip().endswith("## Neu\n- State: x\n\n---") and "## Y (Extra)" in nb2, "board: new section appended")
    check(replace_board_section(board, "Y-lang", "## Y-lang\n---\n").count("## Y (Extra)") == 1,
          "board: prefix of another project name does not match")
    real_board = board.replace("## Y (Extra)", "## dynamic_central_orchestrator (DCO)")
    nb3 = replace_board_section(real_board, ["dynamic-central-orchestrator"], "## dynamic-central-orchestrator\n- State: n\n\n---\n")
    check("## dynamic_central_orchestrator (DCO)" not in nb3 and nb3.count("- State: n") == 1 and "- State: keep" in nb3,
          "board: '-' vs '_' and suffix normalized (real DCO heading), no duplicate section")
    dco_old = block("dynamic_central_orchestrator", "2026-09-19 17:31",
                    "Vorherige Session (2026-09-19 17:31 dynamic_central_orchestrator, erhalten)")
    txt, _ = prepend_block(block("X", "2026-09-23 10:00") + "\n\n" + dco_old,
                           block("dynamic-central-orchestrator", "2026-09-24 03:00"),
                           ["dynamic-central-orchestrator", "dco"])
    check(sum(1 for ln in txt.splitlines() if ln.startswith("# ")) == 2, "central: ownership dedup across '-'/'_' spelling")

    central = tempfile.mkdtemp(prefix="wrapupcore-central-")
    try:
        check(write_central(central, "Y", block("Y", "2026-09-24 03:00")) == "skipped(no central dir)",
              "central .agent-memory missing -> skipped, nothing created")
        check(not os.path.exists(os.path.join(central, ".agent-memory")), "no dir created")
        os.makedirs(os.path.join(central, ".agent-memory"))
        hand = os.path.join(central, ".agent-memory", "session-summary.md")
        put(hand, existing)

        def foreign_write():
            put(hand, block("Q", "2026-09-24 02:59") + "\n\n" + existing.replace("# Letzte Session", "# Vorherige Session (2026-09-23 10:00 X, erhalten)", 1))
        status = write_central(central, "Y", block("Y", "2026-09-24 03:00"), _before_write=foreign_write)
        body = open(hand, encoding="utf-8").read()
        check(status == "drift-merged", f"drift detected and merged ({status})")
        check("*Projekt: Q*" in body and body.startswith("# Letzte Session") and "*Projekt: Y*" in body.split("---")[0],
              "foreign block preserved, own block on top")
        check(write_board(central, "Y", "## Y\n- State: s\n\n---\n") == "written", "board written")
        bfile = open(os.path.join(central, "cross-project-status.md"), encoding="utf-8").read()
        check(bfile.startswith("# Cross-Project Status Board") and "## Y\n- State: s" in bfile,
              "missing board created with stub + section")
        with open(hand, "wb") as fh:  # the real ~/AI files are CRLF (first real run 2026-09-24 made them LF)
            fh.write(existing.replace("\n", "\r\n").encode("utf-8"))
        write_central(central, "Y", block("Y", "2026-09-24 05:00"))
        raw = open(hand, "rb").read()
        check(raw.count(b"\r\n") > 5 and raw.count(b"\n") == raw.count(b"\r\n"),
              "CRLF file stays CRLF (no whole-file line-ending churn)")
        with open(hand, "wb") as fh:
            fh.write(b"\xef\xbb\xbf" + existing.encode("utf-8"))
        write_central(central, "Y", block("Y", "2026-09-24 06:00"))
        check(open(hand, "rb").read().startswith(b"\xef\xbb\xbf# Letzte Session"), "handoff keeps BOM")
    finally:
        shutil.rmtree(central, ignore_errors=True)

    # DCO #9424 / template 7.6a point 5: a block pushed out by cap 5 is that project's ONLY
    # block - its 1-line state moves into the board first. Existing sections stay untouched.
    from wrapup_parts.handoff import rescue_blocks, rescue_dropped
    central = tempfile.mkdtemp(prefix="wrapupcore-rescue-")
    try:
        os.makedirs(os.path.join(central, ".agent-memory"))
        hand = os.path.join(central, ".agent-memory", "session-summary.md")
        bpath = os.path.join(central, "cross-project-status.md")
        e_block = block("E", "2026-09-14 10:00", "Vorherige Session (2026-09-14 10:00 E, erhalten)") \
            + "\n## Aktueller Stand\n- E wartet auf Review\n"
        five = "\n\n".join([block("A", "2026-09-20 10:00")] + [
            block(p, f"2026-09-1{i} 10:00", f"Vorherige Session (2026-09-1{i} 10:00 {p}, erhalten)")
            for i, p in enumerate("BCD")] + [e_block])
        put(hand, five)
        put(bpath, "# Cross-Project Status Board\n\n## B\n- State: b\n\n---\n")
        r = rescue_dropped(central, "F", block("F", "2026-09-24 03:00"))
        check(r["rescued"] == ["E"] and r["lost"] == [] and r["status"] == "written", f"cap drop -> E rescued {r}")
        board_text = open(bpath, encoding="utf-8").read()
        check("## E\n" in board_text and "- State: E wartet auf Review" in board_text and "2026-09-14 10:00" in board_text
              and "## B\n- State: b" in board_text, "rescue section appended, 'Aktueller Stand' line, B untouched")
        before = open(bpath, "rb").read()
        mtime = os.path.getmtime(bpath)
        r = rescue_dropped(central, "F", block("F", "2026-09-24 03:00"))
        check(r["rescued"] == [] and r["lost"] == [] and r["status"] == "none", f"E already on the board -> nothing to do {r}")
        check(open(bpath, "rb").read() == before and os.path.getmtime(bpath) == mtime, "no rescue need -> board not rewritten")
        check(rescue_dropped(central, "A", block("A", "2026-09-24 03:00"))["status"] == "none",
              "own project re-prepended -> nothing dropped")

        # Pruefer AOS-2: drift between the pre-read and write_central drops a DIFFERENT block (D).
        # write_central hands out what it really dropped; rescue_blocks catches D afterwards.
        put(hand, five)
        put(bpath, "# Cross-Project Status Board\n\n---\n")
        pre = rescue_dropped(central, "F", block("F", "2026-09-24 03:00"))

        def foreign():
            put(hand, block("G", "2026-09-24 02:59") + "\n\n"
                + five.replace("# Letzte Session", "# Vorherige Session (2026-09-20 10:00 A, erhalten)", 1))
        dropped = []
        write_central(central, "F", block("F", "2026-09-24 03:00"), _before_write=foreign, dropped_out=dropped)
        post = rescue_blocks(central, dropped)
        board_text = open(bpath, encoding="utf-8").read()
        check(pre["rescued"] == ["E"] and sorted(b.split("*Projekt: ")[1][0] for b in dropped) == ["D", "E"]
              and post["rescued"] == ["D"] and "## D\n" in board_text and board_text.count("## E\n") == 1,
              f"drift: D dropped too and rescued afterwards, E not twice (pre {pre}, post {post})")

        # a dropped block without any state line cannot be rescued -> reported as lost, never silent
        put(hand, five.replace("- work in E\n", "").replace("\n## Aktueller Stand\n- E wartet auf Review\n", "\n"))
        put(bpath, "# Cross-Project Status Board\n\n---\n")
        r = rescue_dropped(central, "F", block("F", "2026-09-24 03:00"))
        check(r["rescued"] == [] and r["lost"] == ["E"], f"no state line -> E reported lost {r}")
    finally:
        shutil.rmtree(central, ignore_errors=True)


def test_handoff_real_overlap():
    print("=== handoff lock: real overlap (F12) ===")
    from wrapup_parts.handoff import write_central
    central = tempfile.mkdtemp(prefix="wrapupcore-overlap-")
    try:
        os.makedirs(os.path.join(central, ".agent-memory"))
        hand = os.path.join(central, ".agent-memory", "session-summary.md")
        put(hand, block("Q", "2026-09-23 10:00"))
        a_in, release_a, b_done = threading.Event(), threading.Event(), threading.Event()
        res = {}

        def hold():  # A stands between read and write, exactly where a parallel writer would slip in
            a_in.set()
            release_a.wait(10)

        def run_a():
            res["a"] = write_central(central, "A", block("A", "2026-09-24 03:00"), _before_write=hold)

        def run_b():
            res["b"] = write_central(central, "B", block("B", "2026-09-24 03:01"))
            b_done.set()

        ta = threading.Thread(target=run_a)
        ta.start()
        check(a_in.wait(10), "A reached the point between read and write")
        tb = threading.Thread(target=run_b)
        tb.start()
        check(not b_done.wait(0.5), "B waits while A holds the handoff lock")
        release_a.set()
        ta.join(15)
        tb.join(15)
        body = open(hand, encoding="utf-8").read()
        check("*Projekt: A*" in body and "*Projekt: B*" in body, "both blocks survive a real overlap")
        check(res.get("a") == "written" and res.get("b") == "written",
              f"both write cleanly, nobody had to drift-merge ({res})")
    finally:
        release_a.set()
        shutil.rmtree(central, ignore_errors=True)


def test_handoff_inside_project_lock():
    print("=== handoff lock: inside the central store lock (F12) ===")
    import store_lock
    from wrapup_parts.handoff import rescue_blocks, rescue_dropped, write_board, write_central
    central = tempfile.mkdtemp(prefix="wrapupcore-inside-")
    try:
        mem = os.path.join(central, ".agent-memory")
        os.makedirs(mem)
        hand = os.path.join(mem, "session-summary.md")
        e_block = block("E", "2026-09-14 10:00", "Vorherige Session (2026-09-14 10:00 E, erhalten)") \
            + "\n## Aktueller Stand\n- E wartet\n"
        put(hand, "\n\n".join([block("A", "2026-09-20 10:00")] + [
            block(p, f"2026-09-1{i} 10:00", f"Vorherige Session (2026-09-1{i} 10:00 {p}, erhalten)")
            for i, p in enumerate("BCD")] + [e_block]))
        # the wrap-up in the AI workspace holds store.lock of this very store while it publishes
        t0 = time.time()
        with store_lock.store_lock(mem):
            pre = rescue_dropped(central, "F", block("F", "2026-09-24 03:00"))
            dropped = []
            status = write_central(central, "F", block("F", "2026-09-24 03:00"), dropped_out=dropped)
            post = rescue_blocks(central, dropped)
            board = write_board(central, "F", "## F\n- State: s\n\n---\n")
        check(status == "written" and board == "written", f"handoff and board written under store.lock ({status}, {board})")
        check(pre["status"] == "written" and pre["rescued"] == ["E"], f"rescue pass under store.lock ({pre})")
        check(post["status"] == "none", f"second rescue pass finds nothing left ({post})")
        check(time.time() - t0 < 5, "no waiting on its own lock (default timeout is 10 s)")
    finally:
        shutil.rmtree(central, ignore_errors=True)


def test_handoff_lock_timeout():
    print("=== handoff lock: busy lock fails visibly (F12) ===")
    import store_lock
    from wrapup_parts import handoff
    central = tempfile.mkdtemp(prefix="wrapupcore-busy-")
    old_timeout = handoff.LOCK_TIMEOUT
    try:
        mem = os.path.join(central, ".agent-memory")
        os.makedirs(mem)
        hand = os.path.join(mem, "session-summary.md")
        bpath = os.path.join(central, "cross-project-status.md")
        put(hand, block("Q", "2026-09-23 10:00"))
        put(bpath, "# Cross-Project Status Board\n\n---\n")
        handoff.LOCK_TIMEOUT = 0.3
        gone = block("E", "2026-09-14 10:00", "Vorherige Session (2026-09-14 10:00 E, erhalten)") \
            + "\n## Aktueller Stand\n- E wartet\n"
        hand_before, board_before = open(hand, "rb").read(), open(bpath, "rb").read()
        with store_lock.store_lock(mem, lock_rel=handoff.HANDOFF_LOCK):
            s_central = handoff.write_central(central, "A", block("A", "2026-09-24 03:00"))
            s_board = handoff.write_board(central, "A", "## A\n- State: s\n\n---\n")
            s_rescue = handoff.rescue_blocks(central, [gone])
        check(s_central == "failed(LockTimeout)", f"write_central -> {s_central}")
        check(s_board == "failed(LockTimeout)", f"write_board -> {s_board}")
        check(s_rescue["status"] == "failed(LockTimeout)" and s_rescue["rescued"] == [] and s_rescue["lost"] == ["E"],
              f"rescue_blocks reports E as lost, not rescued ({s_rescue})")
        check(open(hand, "rb").read() == hand_before and open(bpath, "rb").read() == board_before,
              "handoff and board unchanged after the timeout")
        # without the outside holder the same calls go through
        check(handoff.write_central(central, "A", block("A", "2026-09-24 03:00")) == "written", "free lock -> written")
        # no central .agent-memory: no lock file, no new folder, board still written as before
        bare = tempfile.mkdtemp(prefix="wrapupcore-bare-")
        try:
            check(handoff.write_board(bare, "A", "## A\n- State: s\n\n---\n") == "written", "board without .agent-memory still written")
            check(not os.path.exists(os.path.join(bare, ".agent-memory")), "no folder and no lock file created")
        finally:
            shutil.rmtree(bare, ignore_errors=True)
    finally:
        handoff.LOCK_TIMEOUT = old_timeout
        shutil.rmtree(central, ignore_errors=True)


def make_wiki():
    wiki = tempfile.mkdtemp(prefix="wrapupcore-wiki-")
    put(os.path.join(wiki, "index.md"), "# Index\n\n## Queries\n- [old](wiki/queries/old.md) — x\n\n## Other\n- y\n")
    put(os.path.join(wiki, "log.md"), "# Log\n\n## [2026-09-21] agent-sync | other\n\n- Session-Note: x\n")
    os.makedirs(os.path.join(wiki, "wiki", "queries"))
    return wiki


def test_wikinote():
    print("=== wikinote (Ticket C) ===")
    from wrapup_parts.wikinote import write_session_note
    its = [{"type": "feature", "title": "add ä"}, {"type": "fix", "title": "repair b"}]
    wiki = make_wiki()
    try:
        check(write_session_note(wiki, "projA", "2026-09-24", its, enabled=False) == "skipped(sync disabled)",
              "sync_enabled false -> skipped")
        check(write_session_note(wiki, "projA", "2026-09-24", its, threshold=3) == "skipped(below threshold)",
              "iterations below session_note_threshold -> skipped")
        check(write_session_note(os.path.join(wiki, "nope"), "projA", "2026-09-24", its) == "skipped(no wiki root)",
              "missing wiki root -> skipped")
        rel = write_session_note(wiki, "projA", "2026-09-24", its)
        note = os.path.join(wiki, rel)
        check(rel == "wiki/queries/2026-09-24-session-projA-headless.md" and os.path.exists(note), f"note path {rel}")
        text = open(note, encoding="utf-8").read()
        check(all(s in text for s in ("type: query", "query_kind: session", "project: projA",
                                      "agent: claude-code\n", "  - headless", "iterations: 2", "authority: derived")),
              "frontmatter fields")
        # Wiki-Schema kennt nur kanonische agent-Werte (claude-code, codex, ...). "claude-code-headless"
        # war ungueltig und blockierte am 2026-09-24/25 den Wiki-Derived-Refresh; headless steht im Tag.
        check("claude-code-headless" not in text, "agent is canonical claude-code, headless only as tag")
        # Session-Notizen sind Snapshot-Artefakte: status final (Wiki-Template, DR-2026-07-17-002, DCO #9891)
        check("status: final\n" in text and "status: active" not in text, "session note status is final")
        check("add ä" in text and "repair b" in text, "iteration titles in body (utf-8)")
        idx = open(os.path.join(wiki, "index.md"), encoding="utf-8").read()
        check(idx.index("2026-09-24-session-projA-headless.md") < idx.index("## Other")
              and idx.index("## Queries") < idx.index("2026-09-24-session-projA-headless.md"), "index line under ## Queries")
        log = open(os.path.join(wiki, "log.md"), encoding="utf-8").read()
        check(log.rstrip().endswith("- Total pages touched: 3") and "## [2026-09-24] agent-sync | projA (headless)" in log,
              "log block appended")
        its.append({"type": "docs", "title": "third"})
        rel2 = write_session_note(wiki, "projA", "2026-09-24", its)
        idx2 = open(os.path.join(wiki, "index.md"), encoding="utf-8").read()
        log2 = open(os.path.join(wiki, "log.md"), encoding="utf-8").read()
        check(rel2 == rel and "iterations: 3" in open(note, encoding="utf-8").read(), "same day -> note updated in place")
        check(idx2.count("2026-09-24-session-projA-headless.md") == 1 and log2.count("| projA (headless)") == 1,
              "idempotent: no second index line, no second log block")
        with open(os.path.join(wiki, "index.md"), "wb") as fh:  # real wiki index.md/log.md carry a BOM
            fh.write(b"\xef\xbb\xbf# Index\n\n## Queries\n")
        write_session_note(wiki, "projB", "2026-09-24", its)
        check(open(os.path.join(wiki, "index.md"), "rb").read().startswith(b"\xef\xbb\xbf# Index"),
              "BOM of an existing file is kept (first real run stripped it)")
    finally:
        shutil.rmtree(wiki, ignore_errors=True)


CORE = os.path.join(ROOT, "scripts", "wrapup_core.py")
HOURS_AGO = 13 * 3600  # past the 12 h quiet rule (harvest_state.QUIET_HOURS)


def stamp(seconds):
    return __import__("datetime").datetime.fromtimestamp(
        __import__("time").time() - seconds).astimezone().isoformat(timespec="seconds")


def age(path, seconds):
    """Age a dirty file: its `updated` field (the activity signal since Scheibe 6) AND its mtime."""
    try:
        d = json.loads(read(path))
        if isinstance(d, dict):
            d["updated"] = stamp(seconds)
            put(path, json.dumps(d))
    except ValueError:
        pass  # a deliberately broken fixture keeps its bytes
    t = __import__("time").time() - seconds
    os.utime(path, (t, t))


def setup_core(active=False):
    """Project + central + wiki + fake home; returns dict of paths and byte snapshots of judge-only stores."""
    proj, mem = make_project()
    age(os.path.join(mem, "working", "dirty-s1.json"), 60 if active else HOURS_AGO)
    wiki = make_wiki()
    central = tempfile.mkdtemp(prefix="wrapupcore-central-")
    os.makedirs(os.path.join(central, ".agent-memory"))
    home = tempfile.mkdtemp(prefix="wrapupcore-home-")
    put(os.path.join(mem, "config.json"), json.dumps({"project_id": "projA", "wiki_root": wiki,
                                                       "sync_enabled": True, "session_note_threshold": 1}))
    put(os.path.join(mem, "context", "open-tasks.json"),
        json.dumps([{"id": "T-1", "title": "offene Aufgabe", "status": "open"}]))
    judge_only = {rel: "fixture " + rel for rel in ("learnings/learnings.json", "context/decisions.json",
                                                    "identity/user.md")}
    judge_only["learnings/learnings.json"] = "[]"
    judge_only["context/decisions.json"] = "[]"
    for rel, text in judge_only.items():
        put(os.path.join(mem, *rel.split("/")), text)
    return {"proj": proj, "mem": mem, "wiki": wiki, "central": central, "home": home, "judge_only": judge_only}


def run_core(env, *extra):
    cmd = [sys.executable, CORE, "apply", "--headless", "--mem", env["mem"], "--central-dir", env["central"],
           "--home", env["home"], *extra]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120, env=ENV)
    try:
        out = json.loads(p.stdout)
    except ValueError:
        out = {"_raw": p.stdout[-800:], "_err": p.stderr[-800:]}
    return p.returncode, out


def cleanup(env):
    for k in ("proj", "wiki", "central", "home"):
        shutil.rmtree(env[k], ignore_errors=True)


def read(path):
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def test_core():
    print("=== wrapup_core apply --headless (Ticket D) ===")
    env = setup_core()
    try:
        rc, out = run_core(env)
        mem = env["mem"]
        check(rc == 0 and out.get("ok") and out.get("mode") == "headless", f"exit 0, ok, mode headless {rc} {str(out)[:300]}")
        check("add a" in read(os.path.join(mem, "iterations", "iteration-log.md")), "iterations written via applier")
        summ = read(os.path.join(mem, "session-summary.md"))
        check("add a" in summ and "Headless" in summ, "session summary rendered with headless warning")
        hand = read(os.path.join(env["central"], ".agent-memory", "session-summary.md"))
        check(hand.startswith("# Letzte Session") and "*Projekt: projA*" in hand and "headless" in hand,
              "central handoff block written")
        check("## projA" in read(os.path.join(env["central"], "cross-project-status.md")), "status board section written")
        check(os.path.exists(os.path.join(env["wiki"], "wiki", "queries",
                                          f"{out.get('date')}-session-projA-headless.md")), "wiki note written")
        marker = json.loads(read(os.path.join(mem, "consolidation-marker.json")) or "{}")
        check(marker.get("consolidated_sessions") == ["s1"], f"marker names the session {marker}")
        dirty = json.loads(read(os.path.join(mem, "working", "dirty-s1.json")))
        check(dirty.get("dirty") is False, "dirty flag reset")
        check(dirty.get("consolidated_by") == "headless" and dirty.get("last_consolidated_by") == "headless"
              and marker.get("mode") == "headless",
              f"headless run is stamped 'headless', never 'wrap-up' {dirty.get('consolidated_by')} {marker.get('mode')}")
        check(all(read(os.path.join(mem, *rel.split("/"))) == text for rel, text in env["judge_only"].items()),
              "learnings/decisions/user.md untouched (no judge, no identity promotion)")
        check("identity_status_line" not in out and out.get("tally", {}).get("ignored_sections") == []
              and "errors_added" not in out.get("tally", {}),
              f"6.0.0: no identity line, the headless tally carries ignored_sections == [] {out.get('tally')}")
        check(max(len(ln) for ln in hand.split("\n---\n")[0].splitlines()) <= 200, "handoff block lines bounded")
        check(out.get("marker_written") is True and out.get("handoff", {}).get("central") == "written", "tally fields")
        rc2, out2 = run_core(env)
        check(rc2 == 0 and out2.get("status") == "skipped(nothing to consolidate)", f"second run is a no-op {out2.get('status')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # wrap-up's own tail writes after its marker: RECOVERY ignores them (session-start.sh), so must we
        dpath = os.path.join(env["mem"], "working", "dirty-s1.json")
        d = json.loads(read(dpath))
        d.update({"last_consolidated_at": "2026-09-24T08:20:00+02:00", "writes_since_consolidation": 3})
        put(dpath, json.dumps(d))
        age(dpath, HOURS_AGO)
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "skipped(nothing to consolidate)",
              f"post-wrap-up tail writes (<= 5) are not re-consolidated {out.get('status')}")
        check(not read(os.path.join(env["central"], ".agent-memory", "session-summary.md")),
              "tail writes: central handoff untouched")
        d["writes_since_consolidation"] = 6
        put(dpath, json.dumps(d))
        age(dpath, HOURS_AGO)
        rc, out = run_core(env)
        check(out.get("status") == "consolidated", f"more than 5 writes after wrap-up -> real new work {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # ...but a headless stamp has no tail: the night run is invisible to the tracker, so 3 writes are real work
        dpath = os.path.join(env["mem"], "working", "dirty-s1.json")
        d = json.loads(read(dpath))
        d.update({"last_consolidated_at": "2026-09-24T08:20:00+02:00", "last_consolidated_by": "headless",
                  "writes_since_consolidation": 3})
        put(dpath, json.dumps(d))
        age(dpath, HOURS_AGO)
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "consolidated",
              f"writes after a headless stamp are never treated as tail {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # a later wrap-up already covered the old commits: harvest only after the marker (real-data dry run: DCO 145)
        put(os.path.join(env["mem"], "consolidation-marker.json"),
            json.dumps({"last_wrapup": "2099-01-01T00:00:00+00:00", "consolidated_sessions": ["old"]}))
        age(os.path.join(env["mem"], "working", "dirty-s1.json"), HOURS_AGO)
        rc, out = run_core(env)
        log = read(os.path.join(env["mem"], "iterations", "iteration-log.md"))
        check(out.get("iterations") == 1 and "add a" not in log and "Uncommitted changes" in log,
              f"since = max(dirty started, marker last_wrapup) {out.get('iterations')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # work happened in other repos: nothing harvestable -> close RECOVERY, keep rich summaries/handoff intact
        dpath = os.path.join(env["mem"], "working", "dirty-s1.json")
        d = json.loads(read(dpath))
        d["touched_files"] = [os.path.join(os.path.dirname(env["proj"]), "other-repo", "x.py")]
        put(dpath, json.dumps(d))
        put(os.path.join(env["mem"], "consolidation-marker.json"),
            json.dumps({"last_wrapup": "2099-01-01T00:00:00+00:00", "consolidated_sessions": ["old"]}))
        put(os.path.join(env["mem"], "session-summary.md"), "# Last Session\n\nreiche manuelle Zusammenfassung\n")
        put(os.path.join(env["central"], ".agent-memory", "session-summary.md"), block("projA", "2026-09-24 08:20"))
        age(dpath, HOURS_AGO)
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "consolidated(empty)", f"empty harvest status {out.get('status')}")
        check("reiche manuelle" in read(os.path.join(env["mem"], "session-summary.md")), "empty: local summary kept")
        check(read(os.path.join(env["central"], ".agent-memory", "session-summary.md")) == block("projA", "2026-09-24 08:20"),
              "empty: central handoff untouched")
        check(json.loads(read(dpath)).get("dirty") is False and out.get("marker_written") is True,
              "empty: dirty reset + marker (RECOVERY closed)")
        check(json.loads(read(dpath)).get("consolidated_by") == "headless",
              "empty: the closed session is stamped 'headless' as well")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # DCO #9433: in the AI workspace the store's summary IS the central handoff
        handoff = block("projB", "2026-10-10 15:30") + "\n---\n\n" + block("projC", "2026-10-09 11:00")
        put(os.path.join(env["mem"], "session-summary.md"), handoff)
        rc, out = run_core(dict(env, central=env["proj"]))  # central/.agent-memory == mem
        hand = read(os.path.join(env["mem"], "session-summary.md"))
        check(rc == 0 and "work in projB" in hand and "work in projC" in hand,
              f"store == central: foreign handoff blocks survive {out.get('status')} {out.get('handoff')}")
        check(hand.startswith("# Letzte Session") and "*Projekt: projA*" in hand.split("\n---\n")[0],
              "store == central: own block prepended via write_central")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # 6.0.0: the pattern mechanics are gone - a leftover (even broken) patterns.json is never read or run
        put(os.path.join(env["mem"], "patterns", "patterns.json"), "{not json")
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "consolidated" and "patterns" not in out.get("reports", {}),
              f"leftover broken patterns.json is ignored: clean status, no pattern report {out.get('status')} {out.get('reports')}")
        check(out.get("marker_written") is True, "leftover patterns.json: marker written")
    finally:
        cleanup(env)

    env = setup_core(active=True)
    try:
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "skipped(active session)", f"active session skipped {out.get('status')}")
        check(not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")), "active: no marker")
    finally:
        cleanup(env)

    # Scheibe 6: a session counts as ended only with session_end (after its last activity) or 12 h quiet
    def dpath(env, sid="s1"):
        return os.path.join(env["mem"], "working", f"dirty-{sid}.json")

    env = setup_core()
    try:
        age(dpath(env), 3 * 3600)
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "deferred(store not quiet)"
              and json.loads(read(dpath(env))).get("dirty") is True
              and not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")),
              f"3 h quiet, no session_end -> deferred, nothing written {out.get('status')}")
        d = json.loads(read(dpath(env)))
        d["session_end"] = {"reason": "other", "ended_at": stamp(3 * 3600 - 60)}
        put(dpath(env), json.dumps(d))
        t = __import__("time").time() - 3 * 3600
        os.utime(dpath(env), (t, t))
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "consolidated" and out.get("sessions") == ["s1"],
              f"session_end after the last write proves the end -> consolidated, sid reported "
              f"{out.get('status')} {out.get('sessions')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:
        put(dpath(env, "s2"), json.dumps({"session_id": "s2", "dirty": True, "started": "2000-01-01T00:00:00+00:00",
                                         "touched_files": [], "write_count": 1}))
        age(dpath(env, "s2"), 3 * 3600)
        rc, out = run_core(env)
        check(out.get("status") == "deferred(store not quiet)" and json.loads(read(dpath(env))).get("dirty") is True,
              f"store level: one session not yet quiet defers the quiet one too {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:
        os.utime(dpath(env), None)  # fresh mtime (e.g. a stale stamp), but `updated` is 13 h old
        rc, out = run_core(env)
        check(out.get("status") == "consolidated", f"activity comes from `updated`, not the file mtime {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:
        rc, out = run_core(env, "--dry-run")
        check(rc == 0 and out.get("dry_run") is True, "dry-run exit 0")
        check(not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json"))
              and not os.path.exists(os.path.join(env["mem"], "session-summary.md"))
              and not read(os.path.join(env["central"], ".agent-memory", "session-summary.md")),
              "dry-run writes nothing")
    finally:
        cleanup(env)

    env = setup_core()
    try:
        date = __import__("datetime").date.today().isoformat()
        os.makedirs(os.path.join(env["wiki"], "wiki", "queries", f"{date}-session-projA-headless.md"))
        rc, out = run_core(env)
        check(rc == 0 and str(out.get("wiki_note", "")).startswith("failed("), f"wiki failure is fail-soft {out.get('wiki_note')}")
        check(os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")), "wiki failure: marker still written")
    finally:
        cleanup(env)

    env = setup_core()
    try:
        put(os.path.join(env["mem"], "working", "dirty-broken.json"), "{not json")
        age(os.path.join(env["mem"], "working", "dirty-broken.json"), HOURS_AGO)
        rc, out = run_core(env)
        check(rc == 2 and not out.get("ok"), f"corrupt dirty file -> exit 2 ({rc})")
        check(not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json"))
              and not os.path.exists(os.path.join(env["mem"], "iterations", "iteration-log.md")),
              "corrupt dirty file: nothing written, no marker")
    finally:
        cleanup(env)

    # 5.2.1 review: a store text file in a legacy encoding must end the night run with
    # a JSON error (rc 2, reported per project), never with a traceback and empty stdout.
    env = setup_core()
    try:
        log = os.path.join(env["mem"], "iterations", "iteration-log.md")
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "wb") as fh:
            fh.write("# Iteration Log\n\n## 2026-01-01 — fix: alt\n".encode("cp1252"))
        rc, out = run_core(env)
        check(rc == 2 and out.get("ok") is False and "_raw" not in out,
              f"non-UTF-8 iteration log -> exit 2 with JSON, no traceback ({rc}, {str(out)[:160]})")
        check(not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")),
              "non-UTF-8 iteration log: no marker")
    finally:
        cleanup(env)

    env = setup_core()
    try:
        env_inside = dict(env, central=os.path.join(env["mem"], "context"))
        os.makedirs(os.path.join(env_inside["central"], ".agent-memory"), exist_ok=True)
        rc, out = run_core(env_inside)
        check(out.get("handoff", {}).get("central") == "failed(path guard)", f"path guard {out.get('handoff')}")
        check(os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")), "path guard is fail-soft")
    finally:
        cleanup(env)


NIGHTLY = os.path.join(ROOT, "scripts", "nightly_consolidate.py")


def project_at(root, rel, seconds_old, tail=False, project_id=None):
    proj, mem = make_project()
    dest = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(proj, dest)
    mem = os.path.join(dest, ".agent-memory")
    dpath = os.path.join(mem, "working", "dirty-s1.json")
    if tail:
        d = json.loads(read(dpath))
        d.update({"last_consolidated_at": "2026-09-24T08:20:00+02:00", "writes_since_consolidation": 2})
        put(dpath, json.dumps(d))
    put(os.path.join(mem, "config.json"), json.dumps({"project_id": project_id or rel.split("/")[-1]}))
    age(dpath, seconds_old)
    return dest


def run_nightly(root, central, home, report, *extra):
    cmd = [sys.executable, NIGHTLY, "--root", root, "--central-dir", central, "--home", home, "--report", report,
           "--deny", os.path.join(root, "deny"), "--kill-switch", os.path.join(root, "OFF"),
           "--native-root", os.path.join(root, "native"), *extra]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=600, env=ENV)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, {"_raw": p.stdout[-800:], "_err": p.stderr[-800:]}


def test_nightly():
    print("=== nightly_consolidate (Ticket E) ===")
    root = tempfile.mkdtemp(prefix="wrapupcore-root-")
    central = tempfile.mkdtemp(prefix="wrapupcore-central-")
    home = tempfile.mkdtemp(prefix="wrapupcore-home-")
    os.makedirs(os.path.join(central, ".agent-memory"))
    report = os.path.join(central, "metrics", "nightly.jsonl")
    try:
        project_at(root, "projF", 14 * 3600)
        project_at(root, "sub/projA", 13 * 3600)
        project_at(root, "projB", 20 * 86400)
        project_at(root, "projC", 13 * 3600, tail=True)
        project_at(root, "node_modules/projD", 13 * 3600)
        project_at(root, "deny/projE", 13 * 3600)

        put(os.path.join(root, "OFF"), "off")
        rc, out = run_nightly(root, central, home, report)
        check(rc == 0 and out.get("status") == "killed" and not out.get("projects"), f"kill switch {out.get('status')}")
        os.remove(os.path.join(root, "OFF"))

        rc, out = run_nightly(root, central, home, report, "--dry-run")
        names = [os.path.basename(p["project_root"]) for p in out.get("projects", [])]
        check(rc == 0 and names == ["projF", "projA"], f"dry-run candidates oldest first, filters applied {names}")
        check(not read(os.path.join(central, ".agent-memory", "session-summary.md")), "dry-run: central untouched")

        rc, out = run_nightly(root, central, home, report)
        stats = [p.get("status") for p in out.get("projects", [])]
        check(rc == 0 and stats == ["consolidated", "consolidated"], f"both candidates consolidated {stats}")
        hand = read(os.path.join(central, ".agent-memory", "session-summary.md"))
        check(hand.split("---")[0].count("*Projekt: projA*") == 1, "most recently active project ends on top of the handoff")
        check(out.get("skipped", {}).get("stale", 0) == 1, f"stale project counted, not processed {out.get('skipped')}")
        check(all(p.get("sessions") == ["s1"] for p in out.get("projects", [])), "each harvested sid is in the report")
        ht = out.get("harvest_totals") or {}
        stale_roots = [os.path.basename(e["project_root"]) for e in out.get("harvest", []) if e.get("stale")]
        check(ht.get("stale") == 1 and stale_roots == ["projB"],
              f"harvest pass reports the 20-day marker as stale {ht} {stale_roots}")
        lines = [ln for ln in read(report).splitlines() if ln.strip()]
        check(len(lines) == 3 and json.loads(lines[-1]).get("status") == "done", f"one report line per run ({len(lines)})")
        rc, out = run_nightly(root, central, home, report)
        check(not out.get("projects"), "second night: nothing left to consolidate")
        check((out.get("harvest_totals") or {}).get("stale") == 0, "second night: stale is reported only once")
    finally:
        for d in (root, central, home):
            shutil.rmtree(d, ignore_errors=True)

    # Scheibe 6: the harvest pass closes a session whose own transcript holds a real wrap-up
    root = tempfile.mkdtemp(prefix="wrapupcore-root-")
    central = tempfile.mkdtemp(prefix="wrapupcore-central-")
    home = tempfile.mkdtemp(prefix="wrapupcore-home-")
    os.makedirs(os.path.join(central, ".agent-memory"))
    report = os.path.join(central, "metrics", "nightly.jsonl")
    try:
        proj = project_at(root, "projG", 14 * 3600)
        dpath = os.path.join(proj, ".agent-memory", "working", "dirty-s1.json")
        tr = os.path.join(root, "s1.jsonl")
        records = (
            {"type": "user", "message": {"role": "user", "content": "<command-name>/agentic-os:wrap-up</command-name>"}},
            {"type": "assistant", "message": {"role": "assistant",
                                              "content": [{"type": "tool_use", "name": "Edit", "input": {}}]}},
        )
        put(tr, "".join(json.dumps(r) + "\n" for r in records))
        t = __import__("time").time() - 14 * 3600
        os.utime(tr, (t, t))
        d = json.loads(read(dpath))
        d["transcript_path"] = tr
        put(dpath, json.dumps(d))
        age(dpath, 14 * 3600)
        old_proj = project_at(root, "projH", 20 * 86400)
        os.utime(os.path.join(old_proj, ".agent-memory", "working", "dirty-s1.json"), None)  # fresh mtime only
        rc, out = run_nightly(root, central, home, report, "--dry-run")
        closed = [c for e in out.get("harvest", []) for c in e.get("closed", [])]
        check(closed == [] and "harvest" not in json.loads(read(dpath)),
              f"dry-run consolidates nothing, so the still-dirty session is not closable yet; nothing written {closed}")
        rc, out = run_nightly(root, central, home, report)
        d = json.loads(read(dpath))
        check([p.get("status") for p in out.get("projects", [])] == ["consolidated"]
              and (d.get("harvest") or {}).get("closed_by") == "wrapup_im_transkript" and d.get("dirty") is False,
              f"consolidated headless, then closed by the wrap-up in its transcript {d.get('harvest')}")
        check((out.get("harvest_totals") or {}).get("closed") == 1, f"closure counted {out.get('harvest_totals')}")
        check(out.get("skipped", {}).get("stale") == 1,
              f"candidate choice reads `updated`: a 20-day marker with a fresh mtime is stale {out.get('skipped')}")
    finally:
        for d in (root, central, home):
            shutil.rmtree(d, ignore_errors=True)


def test_collision():
    """Red-team collision test (plan Phase 2, design A+): two sessions in one store, one still
    young. Night run, then GC --apply: every session keeps its marker OR has an evidence line."""
    print("=== collision: night run + GC --apply (Scheibe 7) ===")
    root = tempfile.mkdtemp(prefix="wrapupcore-root-")
    central = tempfile.mkdtemp(prefix="wrapupcore-central-")
    home = tempfile.mkdtemp(prefix="wrapupcore-home-")
    os.makedirs(os.path.join(central, ".agent-memory"))
    report = os.path.join(central, "metrics", "nightly.jsonl")
    try:
        proj = project_at(root, "projK", 14 * 3600)
        mem = os.path.join(proj, ".agent-memory")
        work = os.path.join(mem, "working")
        tr = os.path.join(root, "s1.jsonl")
        put(tr, json.dumps({"type": "user", "message": {"role": "user",
                                                        "content": "<command-name>/agentic-os:wrap-up</command-name>"}}) + "\n")
        t = __import__("time").time() - 14 * 3600
        os.utime(tr, (t, t))
        d1 = json.loads(read(os.path.join(work, "dirty-s1.json")))
        d1["transcript_path"] = tr
        put(os.path.join(work, "dirty-s1.json"), json.dumps(d1))
        age(os.path.join(work, "dirty-s1.json"), 14 * 3600)
        put(os.path.join(work, "dirty-s2.json"), json.dumps({"session_id": "s2", "agent": "claude", "dirty": True,
                                                            "started": "2000-01-01T00:00:00+00:00",
                                                            "touched_files": ["z.txt"], "write_count": 4}))
        age(os.path.join(work, "dirty-s2.json"), 3 * 3600)
        rc, out = run_nightly(root, central, home, report)
        check([p.get("status") for p in out.get("projects", [])] == ["deferred(store not quiet)"],
              f"store with a young session is deferred {[p.get('status') for p in out.get('projects', [])]}")
        gc = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "gc_dirty_markers.py"), mem, "--apply"],
                            capture_output=True, text=True, encoding="utf-8", env=ENV)
        ev_path = os.path.join(mem, "metrics", "harvest-closures.jsonl")
        evidence = {json.loads(ln)["sid"] for ln in read(ev_path).splitlines() if ln.strip()}
        for sid in ("s1", "s2"):
            check(os.path.exists(os.path.join(work, f"dirty-{sid}.json")) or sid in evidence,
                  f"{sid}: marker kept or evidence written (gc: {gc.stdout.strip()[-120:]})")
        s1 = json.loads(read(os.path.join(work, "dirty-s1.json")))
        check(not evidence and s1.get("dirty") is True and "harvest" not in s1,
              "deferred store: the quiet dirty session is NOT closed - its work was never consolidated (H1)")
        check(not os.path.exists(os.path.join(mem, "consolidation-marker.json")), "deferred store: no consolidation marker")
        # the next night: both sessions quiet -> consolidated together, then s1 closes by its wrap-up
        age(os.path.join(work, "dirty-s2.json"), 13 * 3600)
        rc, out = run_nightly(root, central, home, report)
        check([p.get("status") for p in out.get("projects", [])] == ["consolidated"]
              and sorted(out["projects"][0].get("sessions") or []) == ["s1", "s2"],
              f"next night: the whole store is consolidated {[p.get('status') for p in out.get('projects', [])]}")
        t = __import__("time").time() - 3600  # next daily run, outside the 30-min window
        for sid in ("s1", "s2"):
            os.utime(os.path.join(work, f"dirty-{sid}.json"), (t, t))
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "gc_dirty_markers.py"), mem, "--apply"],
                       capture_output=True, text=True, encoding="utf-8", env=ENV)
        evidence = {json.loads(ln)["sid"] for ln in read(ev_path).splitlines() if ln.strip()}
        for sid in ("s1", "s2"):
            check(os.path.exists(os.path.join(work, f"dirty-{sid}.json")) or sid in evidence,
                  f"after GC: {sid} marker kept or evidence written")
        check(evidence == {"s1"} and json.loads(read(os.path.join(work, "dirty-s2.json"))).get("dirty") is False,
              f"s1 (wrap-up in transcript) went with evidence, s2 stays pending {sorted(evidence)}")
    finally:
        for d in (root, central, home):
            shutil.rmtree(d, ignore_errors=True)


def test_silent_failures():
    print("=== stage-0 and cost-trace failures are visible (F19, F21) ===")
    import contextlib
    from unittest import mock
    import wrapup_core as wc
    proj, mem = make_project()
    try:
        buf = io.StringIO()
        with mock.patch.object(wc, "_child", return_value=(1, None, "boom")), contextlib.redirect_stdout(buf):
            wc.main(["pre", "--mem", mem, "--session-id", "s1"])
        errs = json.loads(buf.getvalue()).get("validation_errors", [])
        check(any("stage0 failed(exit 1)" in str(e) for e in errs), f"F21: stage-0 failure is visible {errs}")
        with mock.patch.object(wc, "_child", return_value=(0, {"ok": True, "trace_warning": "blocked"}, "")):
            res = wc._cost_trace(mem, "s1", proj)
        check(res == "failed(trace: blocked)", f"F19: a trace that was not written is not ok {res}")
        with mock.patch.object(wc, "_child", return_value=(0, {"ok": True}, "")):
            check(wc._cost_trace(mem, "s1", proj) == "ok", "F19: a written trace stays ok")
        # F18: two rows (wrap-up window, whole session); ok only when both were written
        answers = [(0, {"ok": True, "window": "wrap-up"}, ""), (0, {"ok": True, "trace_warning": "blocked"}, "")]
        with mock.patch.object(wc, "_child", side_effect=answers) as child:
            res = wc._cost_trace(mem, "s1", proj)
        check(res == "failed(trace: blocked)", f"F18: a session row that was not written is not ok {res}")
        check("--since-wrapup" in child.call_args_list[0][0][1] and "session" in child.call_args_list[1][0][1],
              f"F18: first call asks for the wrap-up window, second for the session {child.call_args_list}")
        with mock.patch.object(wc, "_child", return_value=(0, {"ok": True, "window": "session"}, "")) as child:
            res = wc._cost_trace(mem, "s1", proj)
        check(res == "ok" and child.call_count == 1, f"F18: no wrap-up start, the first row IS the session row {res} {child.call_count}")
        # V-03: exit 0 without a parsable JSON answer proves nothing - not ok, for either call
        with mock.patch.object(wc, "_child", return_value=(0, None, "garbage")):
            res = wc._cost_trace(mem, "s1", proj)
        check(res == "failed(trace: no JSON)", f"V-03: first call exit 0 but no JSON is not ok {res}")
        answers = [(0, {"ok": True, "window": "wrap-up"}, ""), (0, None, "garbage")]
        with mock.patch.object(wc, "_child", side_effect=answers):
            res = wc._cost_trace(mem, "s1", proj)
        check(res == "failed(trace: session row: no JSON)", f"V-03: second call exit 0 but no JSON is not ok {res}")
        # R2-01: a JSON answer without a boolean "ok" confirms nothing either - not ok, and no estimate row on top
        for bad in ({}, {"ok": "true"}, {"window": "session"}):
            with mock.patch.object(wc, "_child", return_value=(0, bad, "")) as child:
                res = wc._cost_trace(mem, "s1", proj)
            check(res == "failed(trace: no ok)" and child.call_count == 1,
                  f"R2-01: first call answers {bad} without a boolean ok is not ok {res} {child.call_count}")
            with mock.patch.object(wc, "_child", side_effect=[(0, {"ok": True, "window": "wrap-up"}, ""), (0, bad, "")]):
                res = wc._cost_trace(mem, "s1", proj)
            check(res == "failed(trace: session row: no ok)", f"R2-01: second call answers {bad} is not ok {res}")
    finally:
        shutil.rmtree(proj, ignore_errors=True)


def test_suggested_store():
    print("=== pre names the store that holds most of the work (T-079) ===")
    import contextlib
    import wrapup_core as wc
    proj, mem = make_project(touched=[])
    other = tempfile.mkdtemp(prefix="wrapupcore-other-")
    work = os.path.join(mem, "working")

    def pre(sid):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            wc.main(["pre", "--mem", mem, "--session-id", sid])
        return json.loads(buf.getvalue())

    def marker(sid, dirty, own, foreign):
        put(os.path.join(work, f"dirty-{sid}.json"), json.dumps({
            "session_id": sid, "dirty": dirty, "updated": "2000-01-01T00:00:00+00:00",
            "touched_files": own, "foreign_touched": {other: foreign} if foreign else {}}))

    try:
        os.remove(os.path.join(work, "dirty-s1.json"))
        foreign = [os.path.join(other, f"f{i}.txt") for i in range(3)]
        # the main case: a session in this store worked only elsewhere - its marker is not dirty
        marker("s9", False, [], foreign)
        res = pre("s9").get("suggested_store")
        check(isinstance(res, dict) and res.get("store") == other and res.get("files") == 3 and res.get("own_files") == 0,
              f"foreign-only session: pre names the other store {res}")
        check(res and res.get("mem") == os.path.join(other, ".agent-memory"), f"the hint carries the --mem path {res}")
        # own work outweighs: no hint
        marker("s9", True, [os.path.join(proj, f"o{i}.txt") for i in range(4)], foreign)
        check(pre("s9").get("suggested_store") is None, "own work is the larger part: no hint")
        # a tie is not "mostly elsewhere"
        marker("s9", True, [os.path.join(proj, f"o{i}.txt") for i in range(3)], foreign)
        check(pre("s9").get("suggested_store") is None, "tie: no hint")
        # another session's clean marker does not count, its dirty marker does
        marker("s9", True, [os.path.join(proj, "o.txt")], [])
        marker("s8", False, [], foreign)
        check(pre("s9").get("suggested_store") is None, "a clean marker of another session is not this wrap-up's work")
        marker("s8", True, [], foreign)
        check((pre("s9").get("suggested_store") or {}).get("files") == 3, "a dirty marker of another session counts")
        # store files themselves are no work
        marker("s8", False, [], [])
        marker("s9", True, [os.path.join(mem, "context", f"x{i}.json") for i in range(5)], foreign[:1])
        check((pre("s9").get("suggested_store") or {}).get("own_files") == 0, "files inside .agent-memory do not count as own work")
        # 5.14.0 Codex V1-01: two foreign stores tied at the top is no clear majority, in either insert order
        third = tempfile.mkdtemp(prefix="wrapupcore-third-")
        try:
            in_third = [os.path.join(third, f"t{i}.txt") for i in range(3)]
            for order in ((other, foreign), (third, in_third)), ((third, in_third), (other, foreign)):
                put(os.path.join(work, "dirty-s9.json"), json.dumps({
                    "session_id": "s9", "dirty": True, "updated": "2000-01-01T00:00:00+00:00",
                    "touched_files": [os.path.join(proj, "o.txt")], "foreign_touched": dict(order)}))
                res = pre("s9").get("suggested_store")
                check(res is None, f"two foreign stores tied at the top: no hint (order {order[0][0] == other}) {res}")
        finally:
            shutil.rmtree(third, ignore_errors=True)
        # 5.14.0 Codex V1-02: a valid JSON marker with broken field types never breaks pre
        put(os.path.join(work, "dirty-s9.json"), json.dumps({
            "session_id": "s9", "dirty": True, "updated": "2000-01-01T00:00:00+00:00",
            "touched_files": 7, "foreign_touched": {other: foreign}}))
        try:
            res = pre("s9").get("suggested_store")
            check(isinstance(res, dict) and res.get("own_files") == 0, f"touched_files not a list: pre still briefs {res}")
        except TypeError as exc:
            check(False, f"touched_files not a list: pre raised {exc!r}")
    finally:
        shutil.rmtree(proj, ignore_errors=True)
        shutil.rmtree(other, ignore_errors=True)


def test_pflegelauf_due():
    print("=== pre: pflegelauf_due replaces threshold_events (6.0.0) ===")
    import contextlib
    import wrapup_core as wc
    proj, mem = make_project()

    def pre():
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            wc.main(["pre", "--mem", mem, "--session-id", "s1"])
        return json.loads(buf.getvalue())

    try:
        res = pre()
        check("threshold_events" not in res, f"pre has no threshold_events {sorted(res)}")
        check(res.get("pflegelauf_due") == "", f"no learnings: pflegelauf_due is an empty string {res.get('pflegelauf_due')!r}")
        put(os.path.join(mem, "learnings", "learnings.json"), json.dumps([{"id": f"L{i}"} for i in range(1, 32)]))
        res = pre()
        check(res.get("pflegelauf_due") == "PFLEGELAUF: 31 Learnings, noch kein Pflegelauf → /agentic-os:maintain",
              f"31 learnings, no stamp: pflegelauf_due is the PFLEGELAUF line {res.get('pflegelauf_due')!r}")
        put(os.path.join(mem, "working", "pflegelauf.json"), json.dumps({"date": "2026-11-01", "id_keys": 31}))
        check(pre().get("pflegelauf_due") == "", "stamp at today's count: pflegelauf_due is empty again")
    finally:
        shutil.rmtree(proj, ignore_errors=True)


def test_prelude_gaps():
    print("=== pre: prelude_gaps lists prompts the memory had nothing for (6.0.0) ===")
    import contextlib
    import datetime as _d
    from unittest import mock
    import wrapup_core as wc
    from wrapup_parts import prelude_gaps as pg
    now = _d.datetime(2026, 11, 20, 12, 0, tzinfo=_d.timezone.utc)
    sid, other = "abcd1234-1111-2222-3333-444455556666", "abcd1234-9999-8888-7777-666655554444"
    log = tempfile.mkdtemp(prefix="wrapupcore-prelude-")
    n = [0]

    def entry(prompt, reason="empty", kept=None, session=sid, day=now, raw=None):
        n[0] += 1
        ts = int(day.timestamp() * 1000) + n[0]
        path = os.path.join(log, day.date().isoformat(), f"{ts}-{session[:8]}.json")
        put(path, raw if raw is not None else json.dumps(
            {"session": session, "ts": ts, "prompt": prompt, "reason": reason, "kept": {"learnings": kept or []}}))

    yesterday = now - _d.timedelta(days=1)
    entry("alter", day=yesterday)                                        # Lücke vom Vortag (Mitternacht UTC)
    entry("mit learning", reason="ok", kept=[{"cid": "l01"}])            # geprüft, keine Lücke
    entry("zu spaet", reason="budget")                                   # nicht geprüft
    entry("kurz", reason="skip")                                         # zählt nicht
    entry("fortsetzung", reason="repeat")                                # zählt nicht
    entry("fremd", session=other)                                        # gleiches 8er-Präfix, andere Sitzung
    entry("kaputt", raw="{kein json")                                    # unlesbar: überspringen
    entry("neuer " + "```\nprint(1)\n```" + " x" * 400)                  # jüngste Lücke, mit Code, lang
    entry("uralt", day=now - _d.timedelta(days=9))                       # außerhalb des Fensters
    proj, mem = make_project()
    try:
        r = pg.prelude_gaps(sid, log, now=now)
        prompts = [g["prompt"] for g in r["gaps"]]
        check(len(prompts) == 2 and prompts[0].startswith("neuer") and prompts[1] == "alter",
              f"own gaps only, newest first, yesterday counts {prompts}")
        # 6.0.2 (Codex): "uralt" lies 9 days back, outside the window - the list is incomplete, not "ok"
        check(r["status"] == "teilweise: Einträge vor 2026-11-17 nicht gelesen",
              f"an own entry before the window makes the status partial {r['status']!r}")
        check(r["geprueft"] == 3 and r["nicht_geprueft"] == 1, f"checked 3 (2 gaps + 1 with learning), unchecked 1 (budget) {r}")
        check("[Code]" in prompts[0] and "print(1)" not in prompts[0] and len(prompts[0]) <= 300 and "\n" not in prompts[0],
              f"code replaced, whitespace folded, cut to 300 {len(prompts[0])}")
        many = tempfile.mkdtemp(prefix="wrapupcore-prelude-many-")
        for i in range(20):
            p = os.path.join(many, now.date().isoformat(), f"{1000 + i}-{sid[:8]}.json")
            put(p, json.dumps({"session": sid, "ts": 1000 + i, "prompt": f"p{i}", "reason": "empty", "kept": {}}))
        res = pg.prelude_gaps(sid, many, now=now)
        check(len(res["gaps"]) == 15 and res["gaps"][0]["prompt"] == "p19" and res["geprueft"] == 20, f"cap 15, newest first {res['geprueft']}")
        check(res["status"] == "ok", f"only entries inside the window: ok {res['status']!r}")
        put(os.path.join(many, "2026-11-01", f"1-{'ffff0000'}.json"), "{}")  # an old day of another session
        check(pg.prelude_gaps(sid, many, now=now)["status"] == "ok", "an old day of another session keeps ok")
        put(os.path.join(many, "2026-11-01", f"2-{sid[:8]}.json"), "{}")
        check(pg.prelude_gaps(sid, many, now=now)["status"].startswith("teilweise:"), "an old day of this session: partial")
        shutil.rmtree(many, ignore_errors=True)
        only_old = tempfile.mkdtemp(prefix="wrapupcore-prelude-old-")
        put(os.path.join(only_old, "2026-11-10", f"3-{sid[:8]}.json"), "{}")
        res = pg.prelude_gaps(sid, only_old, now=now)
        check(res["status"].startswith("teilweise:") and res["gaps"] == [],
              f"only entries before the window: partial, not 'keine Einträge' {res['status']!r}")
        shutil.rmtree(only_old, ignore_errors=True)
        # Codex re-check: an older day that cannot be listed keeps the gaps found so far and says 'teilweise'
        real_listdir = os.listdir

        def listdir_old_fails(path):
            if os.path.basename(os.path.normpath(path)) == "2026-11-10":
                raise PermissionError("gesperrt")
            return real_listdir(path)
        sperre = tempfile.mkdtemp(prefix="wrapupcore-prelude-lock-")
        put(os.path.join(sperre, now.date().isoformat(), f"4-{sid[:8]}.json"),
            json.dumps({"session": sid, "ts": 4, "prompt": "heute", "reason": "empty", "kept": {}}))
        os.makedirs(os.path.join(sperre, "2026-11-10"))  # no own entry there - only the error can mark it partial
        check(pg.prelude_gaps(sid, sperre, now=now)["status"] == "ok", "without the error: ok")
        with mock.patch.object(pg.os, "listdir", side_effect=listdir_old_fails):
            res = pg.prelude_gaps(sid, sperre, now=now)
        check(res["status"].startswith("teilweise:") and [g["prompt"] for g in res["gaps"]] == ["heute"],
              f"unreadable older day: partial, the gap found today stays {res['status']!r} {res['gaps']}")
        shutil.rmtree(sperre, ignore_errors=True)
        check(pg.prelude_gaps(sid, None)["status"] == "nicht eingerichtet", "no setting: status says so")
        check(pg.prelude_gaps(sid, os.path.join(log, "gibt-es-nicht"))["status"] == "nicht geprüft: Ordner fehlt", "missing folder")
        with mock.patch.dict(os.environ, {"AGENTIC_OS_PRELUDE_LOG_DIR": "/aus/env"}):
            check(pg.resolve_log_dir({"prelude_log_dir": "/aus/config"}) == "/aus/config", "config wins over env")
            check(pg.resolve_log_dir({}) == "/aus/env", "env alone")
        with mock.patch.dict(os.environ, {"AGENTIC_OS_PRELUDE_LOG_DIR": ""}):
            check(pg.resolve_log_dir({"prelude_log_dir": ""}) is None, "both empty: None")
        # Final review 1: odd files never crash, they are skipped
        odd = tempfile.mkdtemp(prefix="wrapupcore-prelude-odd-")
        for i, body in enumerate(({"kept": ["x"]}, {"kept": "x"}, {"kept": {"learnings": "x"}}, {"ts": "²"}, {"ts": None})):
            rec = {"session": sid, "ts": 5000 + i, "prompt": f"odd{i}", "reason": "empty", **body}
            put(os.path.join(odd, now.date().isoformat(), f"{5000 + i}-{sid[:8]}.json"), json.dumps(rec))
        put(os.path.join(odd, now.date().isoformat(), f"9999-{sid[:8]}.json"), "[" * 100000 + "]" * 100000)
        try:
            res = pg.prelude_gaps(sid, odd, now=now)
            check(res["status"] == "ok" and res["geprueft"] >= 1, f"odd kept/ts values and deep JSON do not crash {res['status']} {res['geprueft']}")
        except Exception as exc:  # noqa: BLE001
            fail(f"odd log files crash prelude_gaps: {type(exc).__name__}")
        with mock.patch.object(wc, "prelude_gaps", side_effect=RuntimeError("boom")):
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    wc.main(["pre", "--mem", mem, "--session-id", sid])
                st = (json.loads(buf.getvalue()).get("prelude_gaps") or {}).get("status", "")
                check(st.startswith("nicht geprüft:"), f"a crash in prelude_gaps becomes a visible status in pre {st!r}")
            except Exception as exc:  # noqa: BLE001
                fail(f"a crash in prelude_gaps breaks pre: {type(exc).__name__}")
        shutil.rmtree(odd, ignore_errors=True)
        # Final review 2/3: no session id, or no entry of this session -> not a silent ok
        check(pg.prelude_gaps("", log, now=now)["status"] == "nicht geprüft: keine Sitzungs-ID", "empty session id is visible")
        check(pg.prelude_gaps("ffff0000-0000", log, now=now)["status"] == "nicht geprüft: keine Einträge dieser Sitzung",
              "folder without entries of this session is visible")
        put(os.path.join(mem, "config.json"), json.dumps({"prelude_log_dir": log}))
        buf = io.StringIO()
        # pre runs on the same fixed clock as the log above; with the real clock the 3-day window left the
        # fixture behind from 2026-11-24 on and the test went red without a code change.
        fixed = lambda s, d: pg.prelude_gaps(s, d, now=now)  # noqa: E731
        with mock.patch.object(wc, "prelude_gaps", side_effect=fixed), contextlib.redirect_stdout(buf):
            wc.main(["pre", "--mem", mem, "--session-id", sid])
        brief = json.loads(buf.getvalue()).get("prelude_gaps") or {}
        check(brief.get("status") == r["status"] and len(brief.get("gaps") or []) == 2,
              f"pre carries prelude_gaps {brief.get('status')}")
    finally:
        shutil.rmtree(log, ignore_errors=True)
        shutil.rmtree(proj, ignore_errors=True)


def _dirty(env, sid):
    return os.path.join(env["mem"], "working", f"dirty-{sid}.json")


def _second(env, sid, seconds):
    put(_dirty(env, sid), json.dumps({"session_id": sid, "dirty": True, "started": "2000-01-01T00:00:00+00:00",
                                      "touched_files": [], "write_count": 1}))
    age(_dirty(env, sid), seconds)


JUDGED_SUMMARY = ("# Last Session\n\n*Date: 2026-09-23 10:00*\n*Agent: Claude Code*\n\n## What Was Done\n\n"
                  "- reiche Zusammenfassung vom Judge\n\n## Open Items\n\n- none\n")


def _judged_env(only_uncommitted):
    """setup_core plus a judged summary, a judged handoff block below a foreign one and a judged board section."""
    env = setup_core()
    if only_uncommitted:  # the marker covers all commits: only the touched, uncommitted c.txt is left
        put(os.path.join(env["mem"], "consolidation-marker.json"),
            json.dumps({"last_wrapup": "2099-01-01T00:00:00+00:00", "consolidated_sessions": ["old"]}))
    env["local"] = os.path.join(env["mem"], "session-summary.md")
    env["hand"] = os.path.join(env["central"], ".agent-memory", "session-summary.md")
    env["board"] = os.path.join(env["central"], "cross-project-status.md")
    put(env["local"], JUDGED_SUMMARY)
    put(env["hand"], block("projB", "2026-09-24 08:20") + "\n---\n\n"
        + block("projA", "2026-09-23 10:00", "Vorherige Session (2026-09-23 10:00 projA, erhalten)"))
    put(env["board"], "# Cross-Project Status Board\n\n## projA\n*Updated: 2026-09-23 10:00 by Claude Code*\n"
                      "- State: Judge-Stand\n- Next: Judge-Schritt\n- Repo: alt\n\n---\n")
    return env


def test_headless_keeps_judged():
    print("=== headless never replaces a judged summary (V1) ===")
    env = _judged_env(only_uncommitted=True)
    try:
        before = {k: read(env[k]) for k in ("local", "hand", "board")}
        rc, out = run_core(env)
        check(rc == 0 and out.get("status") == "consolidated" and out.get("marker_written") is True,
              f"uncommitted only: consolidated, marker written {rc} {str(out)[:300]}")
        check(all(read(env[k]) == before[k] for k in before),
              "uncommitted only: summary, central handoff and board stay byte-identical")
        check("Uncommitted changes" in read(os.path.join(env["mem"], "iterations", "iteration-log.md")),
              "uncommitted only: the fact still lands in the iteration log")
        check(str(out.get("handoff", {}).get("central")).startswith("skipped("), f"reported as skipped {out.get('handoff')}")
    finally:
        cleanup(env)

    env = setup_core()
    try:  # nothing to protect: a first summary is still written, the central handoff is not flooded
        put(os.path.join(env["mem"], "consolidation-marker.json"),
            json.dumps({"last_wrapup": "2099-01-01T00:00:00+00:00", "consolidated_sessions": ["old"]}))
        run_core(env)
        check("Uncommitted changes" in read(os.path.join(env["mem"], "session-summary.md")),
              "uncommitted only without a summary: the headless one is written")
    finally:
        cleanup(env)

    env = _judged_env(only_uncommitted=False)
    try:
        rc, out = run_core(env)
        local, hand, board = read(env["local"]), read(env["hand"]), read(env["board"])
        check(local.startswith(JUDGED_SUMMARY.rstrip("\n")) and "## Since Then (automatic)" in local and "add a" in local,
              f"commits: judged summary kept, commits appended {local[-300:]!r}")
        own = hand.split("\n---\n")[0]
        check(own.startswith("# Letzte Session") and "- work in projA" in own and "add a" in own
              and "## Seitdem (automatisch)" in own and "(headless)" not in own,
              f"commits: judged block kept, moved up, supplemented {own!r}")
        check(hand.count("*Projekt: projA*") == 1 and "- work in projB" in hand, "commits: one block per project, foreign block kept")
        check("- State: Judge-Stand" in board and "- Next: Judge-Schritt" in board and "- Repo: alt" not in board,
              f"commits: board keeps the judged state, repo line is new {board!r}")
        # second run with one more commit: the section grows, it is never doubled
        put(os.path.join(env["proj"], "n.txt"), "n")
        git(env["proj"], "add", "n.txt")
        git(env["proj"], "commit", "-q", "-m", "feat: zweite Runde")
        os.remove(os.path.join(env["mem"], "consolidation-marker.json"))
        d = json.loads(read(_dirty(env, "s1")))
        d.update({"dirty": True, "consolidated_at": None, "last_consolidated_at": None})
        put(_dirty(env, "s1"), json.dumps(d))
        age(_dirty(env, "s1"), HOURS_AGO)
        run_core(env)
        local, own = read(env["local"]), read(env["hand"]).split("\n---\n")[0]
        check(all(t.count("(automati") == 1 and "zweite Runde" in t and t.count("add a") == 1 for t in (local, own)),
              f"second run: one section, new commit added, no repeats {local[-400:]!r}")
        check("reiche Zusammenfassung vom Judge" in local and "- work in projA" in own, "second run: judged text still there")
    finally:
        cleanup(env)

    env = _judged_env(only_uncommitted=False)
    try:  # a headless summary carries nothing worth keeping: it is replaced as before
        put(env["local"], "# Last Session\n\n## What Was Done\n\n- alt\n\n## Active Warnings\n\n"
                          "- Headless konsolidiert (Nachtlauf, ohne Judge): x\n")
        run_core(env)
        check("- alt" not in read(env["local"]) and "add a" in read(env["local"]), "headless summary is replaced")
    finally:
        cleanup(env)


def test_supplement_edges():
    print("=== supplement.py: hand-written lines survive (review 2026-12-30) ===")
    from wrapup_parts import handoff, supplement as sup

    text = sup.supplement("# Last Session\n\n- echt\n", sup.LOCAL_HEAD, ["- feature: a"], "T1")
    text += "\n### Nachtrag\n\nWICHTIG: Deploy noch offen\n- Von Hand\n  * eingerueckt\n"
    for n in ("T2", "T3"):
        text = sup.supplement(text, sup.LOCAL_HEAD, ["- fix: b"], n)
    check(all(text.count(s) == 1 for s in ("### Nachtrag", "WICHTIG: Deploy noch offen", "- Von Hand", "  * eingerueckt",
                                           "- echt", "- feature: a", "- fix: b", sup.LOCAL_HEAD, "*Stand: T3*"))
          and "T2" not in text, f"A: lines added by hand below the automatic section stay, once {text!r}")
    many = sup.supplement(text, sup.LOCAL_HEAD, [f"- feature: n{i}" for i in range(12)], "T4")
    check("- Von Hand" in many and "WICHTIG" in many and many.count("- feature: n") == sup.MAX_BULLETS,
          "A: the cap counts automatic lines only")

    text = sup.supplement("# L\n\n- echt\n", sup.LOCAL_HEAD, ["- feature: a"], "T1")
    text = text.rstrip("\n") + "\n- achtung: direkt darunter\n  Grund: x\n\n- fix: von Hand nach der Leerzeile\n"
    for i in range(3):
        text = sup.supplement(text, sup.LOCAL_HEAD, [f"- feature: n{i}{j}" for j in range(8)], "T2")
    check("- achtung: direkt darunter\n  Grund: x\n" in text and text.count("- fix: von Hand") == 1,
          f"N1: hand-written bullets shaped like a commit line are no commit lines {text!r}")

    fresh = "## P\n*Updated: neu by X (headless)*\n- State: automatisch konsolidiert, 2 Iterationen\n- Next: auto\n- Repo: neu\n\n---\n"
    old = "## P\n*Updated: alt by X*\n- State: Stand\n- Next: Schritt\n- Blocker: wartet\n- Repo: alt\nFreitext\n\n---"
    got = sup.board_section(sup.board_section(old, fresh, 1), fresh, 2)
    check("- Blocker: wartet" in got and "Freitext" in got and "- Next: Schritt" in got and "- Repo: neu" in got
          and "Updated: neu" in got and "alt" not in got and got.count("seitdem automatisch") == 1 and got.count("---") == 1,
          f"B: a judged board section keeps every line, only Updated and Repo are renewed {got!r}")
    got = sup.board_section("## P\n- Blocker: ohne Stand\n", fresh, 1)
    check("ohne Stand" in got and "automatisch konsolidiert" not in got, f"B: section without a State line is kept {got!r}")
    check(sup.board_section("", fresh, 1) == fresh and sup.board_section(fresh, fresh, 1) == fresh, "B: none or headless -> fresh")

    schema = read(os.path.join(ROOT, "scripts", "mem-schema.sh"))
    stub = schema.split("session-summary.md\" << 'EOFILE'\n", 1)[1].split("\nEOFILE", 1)[0]
    check("First session" in stub and sup.summary_source(stub) == "none", "C: the stub of a new store is no judged summary")
    check(sup.summary_source(stub + "\n- von Hand\n") == "judged", "C: a stub somebody wrote into is kept")

    auto = "# Letzte Session\n\n*Datum: 2026-12-02 10:00*\n*Agent: X (headless)*\n*Projekt: P*\n\n- auto\n"
    real = "# Vorherige Session (2026-12-01 10:00 P-Alias, erhalten)\n\n*Datum: 2026-12-01 10:00*\n*Agent: X*\n\n- echter Text\n"
    new = lambda own: sup.central_block(own, auto, "P", ["- feature: a"], "T1")
    text = auto + "\n---\n\n" + real
    for _ in range(2):
        text = handoff.prepend_block(text, new, ["P", "P-Alias"])[0]
    check(text.count("- echter Text") == 1 and text.count("# Letzte Session") == 1 and "# Vorherige" not in text
          and "- auto" not in text, f"D: an older judged block under an alias wins over a newer headless one {text!r}")
    check(text.count("*Projekt: P*") == 1, f"F: a block without a project line gets one {text!r}")


def test_live_session():
    print("=== wrapup_core apply --headless --live-session (6.1.0, PreCompact safety net) ===")
    env = setup_core(active=True)
    try:  # the paused calling session itself is exempt from both guards
        rc, out = run_core(env, "--live-session", "s1")
        check(rc == 0 and out.get("status") == "consolidated" and out.get("marker_written") is True
              and out.get("live_session") == "s1",
              f"live session written 60 s ago -> consolidated {out.get('status')}")
        d = json.loads(read(_dirty(env, "s1")))
        check(d.get("dirty") is False and d.get("last_consolidated_by") == "headless",
              "live session marker reset and stamped headless (later writes are real work, never tail)")
    finally:
        cleanup(env)

    env = setup_core(active=True)
    try:  # the exemption is for the named session only
        rc, out = run_core(env, "--live-session", "s9")
        check(out.get("status") == "skipped(active session)", f"other id named -> s1 still guards {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core(active=True)
    try:  # a parallel session that is still writing must never lose its dirty flag
        _second(env, "s2", 60)
        rc, out = run_core(env, "--live-session", "s1")
        check(out.get("status") == "skipped(active session)"
              and json.loads(read(_dirty(env, "s2"))).get("dirty") is True
              and json.loads(read(_dirty(env, "s1"))).get("dirty") is True
              and not os.path.exists(os.path.join(env["mem"], "consolidation-marker.json")),
              f"parallel active session -> skipped, nothing written {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core(active=True)
    try:  # 3 h quiet without session_end is not yet ended
        _second(env, "s2", 3 * 3600)
        rc, out = run_core(env, "--live-session", "s1")
        check(out.get("status") == "deferred(store not quiet)"
              and json.loads(read(_dirty(env, "s2"))).get("dirty") is True,
              f"parallel session not provably ended -> deferred {out.get('status')}")
    finally:
        cleanup(env)

    env = setup_core(active=True)
    try:  # an ended parallel session is consolidated together with the live one
        _second(env, "s2", HOURS_AGO)
        rc, out = run_core(env, "--live-session", "s1")
        check(out.get("status") == "consolidated" and sorted(out.get("sessions") or []) == ["s1", "s2"]
              and json.loads(read(_dirty(env, "s2"))).get("dirty") is False,
              f"quiet parallel session + live session -> both consolidated {out.get('status')} {out.get('sessions')}")
    finally:
        cleanup(env)


HOOK = os.path.join(ROOT, "scripts", "precompact-consolidate.py")


def run_hook(payload, extra_env=None, raw=None):
    hook_env = ENV.copy()
    hook_env.pop("CLAUDE_PROJECT_DIR", None)
    hook_env.update(extra_env or {})
    data = raw if raw is not None else json.dumps(payload).encode("utf-8")
    p = subprocess.run([sys.executable, HOOK], input=data, capture_output=True, timeout=120, env=hook_env)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def test_agent_label():
    print("=== agent label in summary and handoff (6.2.2) ===")
    for agent, label in (("codex", "Codex"), ("claude", "Claude Code"), ("fremd", "Unbekannt")):
        env = setup_core(active=True)
        try:
            marker = json.loads(read(_dirty(env, "s1")))
            marker["agent"] = agent
            put(_dirty(env, "s1"), json.dumps(marker))
            rc, out = run_core(env, "--live-session", "s1")
            own = read(os.path.join(env["mem"], "session-summary.md"))
            central = read(os.path.join(env["central"], ".agent-memory", "session-summary.md"))
            check(rc == 0 and f"*Agent: {label}*" in own and f"*Agent: {label} (headless)*" in central,
                  f"marker agent {agent!r} -> {label} {out.get('status')}")
        finally:
            cleanup(env)


def test_precompact_hook():
    print("=== precompact-consolidate.py (PreCompact hook) ===")
    env = setup_core(active=True)
    last = os.path.join(env["mem"], "working", "precompact-last.json")
    try:
        # the hook calls wrapup_core without --central-dir/--home: point both at the fixture through HOME
        fake = {"USERPROFILE": env["home"], "HOME": env["home"]}
        os.makedirs(os.path.join(env["home"], "AI", ".agent-memory"), exist_ok=True)
        rc, out = run_hook({"session_id": "s1", "cwd": env["proj"], "hook_event_name": "PreCompact",
                            "trigger": "auto"}, fake)
        res = json.loads(read(last) or "{}")
        check(rc == 0 and out == "" and res.get("status") == "consolidated" and res.get("trigger") == "auto",
              f"hook consolidates the live session, prints nothing {rc} {out!r} {res}")
        check(json.loads(read(_dirty(env, "s1"))).get("dirty") is False, "hook: dirty flag reset")
        central = read(os.path.join(env["home"], "AI", ".agent-memory", "session-summary.md"))
        check("*Projekt: projA*" in central, "hook: central handoff goes to <HOME>/AI (here the fixture home)")
        kept = {rel: read(os.path.join(env["mem"], *rel.split("/"))) for rel in env["judge_only"]}
        tasks = json.loads(read(os.path.join(env["mem"], "context", "open-tasks.json")))
        check(kept == env["judge_only"] and [t["id"] for t in tasks] == ["T-1"]
              and (res.get("mode"), res.get("evaluation")) == ("headless", "disabled"),
              f"hook: mechanical only, learnings, decisions and tasks untouched {res}")
    finally:
        cleanup(env)

    env = setup_core(active=True)
    try:  # both off switches
        put(os.path.join(env["mem"], "working", "precompact.off"), "")
        rc, _ = run_hook({"session_id": "s1", "cwd": env["proj"]}, {"HOME": env["home"], "USERPROFILE": env["home"]})
        check(rc == 0 and json.loads(read(_dirty(env, "s1"))).get("dirty") is True
              and not os.path.exists(os.path.join(env["mem"], "working", "precompact-last.json")),
              "precompact.off in working/ -> nothing runs")
        os.remove(os.path.join(env["mem"], "working", "precompact.off"))
        rc, _ = run_hook({"session_id": "s1", "cwd": env["proj"]},
                         {"HOME": env["home"], "USERPROFILE": env["home"], "AGENTIC_OS_PRECOMPACT": "off"})
        check(rc == 0 and json.loads(read(_dirty(env, "s1"))).get("dirty") is True, "AGENTIC_OS_PRECOMPACT=off -> nothing runs")
    finally:
        cleanup(env)

    plain = tempfile.mkdtemp(prefix="wrapupcore-plain-")
    try:  # no store, broken stdin, no session id: exit 0, no output, no store created
        rc1, o1 = run_hook({"session_id": "s1", "cwd": plain})
        rc2, o2 = run_hook(None, raw=b"\xff{kaputt")
        rc3, o3 = run_hook({"cwd": plain})
        check((rc1, rc2, rc3) == (0, 0, 0) and (o1, o2, o3) == ("", "", "")
              and not os.path.exists(os.path.join(plain, ".agent-memory")),
              "fail-soft: no store / broken stdin / no session id -> exit 0, silent, no auto-init")
    finally:
        shutil.rmtree(plain, ignore_errors=True)


def main():
    if not GIT:
        print("SKIPPED: git not found")
        return 0
    test_harvest()
    test_handoff()
    test_handoff_real_overlap()
    test_handoff_inside_project_lock()
    test_handoff_lock_timeout()
    test_wikinote()
    test_core()
    test_headless_keeps_judged()
    test_supplement_edges()
    test_live_session()
    test_agent_label()
    test_precompact_hook()
    test_nightly()
    test_collision()
    test_silent_failures()
    test_suggested_store()
    test_pflegelauf_due()
    test_prelude_gaps()
    print(f"\n{PASSED}/{TESTS} passed, {ERRORS} failed")
    return 1 if ERRORS else 0


if __name__ == "__main__":
    sys.exit(main())

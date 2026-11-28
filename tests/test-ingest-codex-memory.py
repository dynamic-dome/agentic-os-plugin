#!/usr/bin/env python3
"""Tests for scripts/ingest_codex_memory.py (E1 Codex -> learnings.json).
Run: python tests/test-ingest-codex-memory.py  (exit 0 = pass)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "ingest_codex_memory.py")
FIXTURE = os.path.join(PLUGIN_ROOT, "tests", "fixtures", "codex-memory-summary.md")
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print(f"  PASS: {name}")
    else:
        print(f"  FAIL: {name} {detail}")
        FAILURES.append(name)


def run(args, cwd):
    return subprocess.run([sys.executable, SCRIPT] + args, capture_output=True,
                          encoding="utf-8", errors="replace", cwd=cwd)


def setup(tmp, learnings):
    mem = os.path.join(tmp, ".agent-memory")
    os.makedirs(os.path.join(mem, "learnings"), exist_ok=True)
    with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
        json.dump(learnings, f, ensure_ascii=False)
    codex = os.path.join(tmp, "codex-memories")
    os.makedirs(codex)
    shutil.copy(FIXTURE, os.path.join(codex, "memory_summary.md"))
    return mem, codex


def load(mem):
    with open(os.path.join(mem, "learnings", "learnings.json"), encoding="utf-8") as f:
        return json.load(f)


def codex_row(lid, text, status="candidate", **extra):
    return {"id": lid, "date": "2026-10-01", "text": text, "importance": 2, "tags": ["codex-native", "learning"],
            "layer": "short-term", "superseded_by": None, "last_relevant": "2026-10-01",
            "derived_from": ["codex:memory_summary:" + __import__("hashlib").sha1(text.encode("utf-8")).hexdigest()[:8]],
            "bridge_status": status,
            "source_agent": "codex", "kind": "learning", "origin": "agent", **extra}


def store_at(tmp, name, rows):
    mem = os.path.join(tmp, name, ".agent-memory")
    os.makedirs(os.path.join(mem, "learnings"), exist_ok=True)
    with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    return mem


def raw_bytes(mem):
    with open(os.path.join(mem, "learnings", "learnings.json"), "rb") as f:
        return f.read()


def release(mem, central, *extra, cwd):
    p = run([mem, "--release-copies", "--central", central, *extra], cwd=cwd)
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}
    return p.returncode, out


def test_release_copies():
    print("=== 6.2.0: --release-copies hides codex copies without an owner decision ===")
    with tempfile.TemporaryDirectory() as tmp:
        central = store_at(tmp, "zentral", [codex_row("L1", "Ein zentraler Tipp")])
        proj = store_at(tmp, "proj", [
            {"id": "L1", "date": "2026-09-01", "text": "Projekt-Learning bleibt", "importance": 3, "tags": [],
             "layer": "short-term", "superseded_by": None},
            codex_row("L2", "Kandidat aus Codex"),
            codex_row("L3", "Vom Owner abgelehnt", "rejected", bridge_note="2026-10-02 Owner: nein"),
            codex_row("L4", "Vom Owner freigegeben", "approved"),
            codex_row("L5", "Nicht mehr in Codex", "retired"),
            codex_row("L6", "Schon abgeloest", "retired", superseded_by="L2"),
            {"id": "L7", "date": "2026-09-01", "text": "Codex-Text ohne Herkunft", "importance": 2, "tags": [],
             "source_agent": "codex", "superseded_by": None}])
        before_c, before_p = raw_bytes(central), raw_bytes(proj)

        rc, out = release(proj, central, "--dry-run", cwd=tmp)
        check("release dry-run exit 0", rc == 0, str(out))
        check("release dry-run writes nothing", raw_bytes(central) == before_c and raw_bytes(proj) == before_p)
        check("release dry-run counts", out.get("moved") == 2 and out.get("kept_decision") == ["L4"]
              and out.get("kept_guarded") == ["L2"], str(out))

        rc, out = release(proj, central, cwd=tmp)
        prow = {r["id"]: r for r in load(proj)}
        check("release exit 0", rc == 0 and out.get("ok") is True, str(out))
        check("a retired copy is moved, text kept; the chain end L2 (L6 points at it) stays",
              prow["L5"]["superseded_by"] == "moved:central" and prow["L5"]["text"] == "Nicht mehr in Codex"
              and prow["L2"].get("superseded_by") is None, str({i: prow[i].get("superseded_by") for i in prow}))
        check("a rejected copy is hidden and keeps its veto",
              prow["L3"]["superseded_by"] == "moved:central" and prow["L3"]["bridge_status"] == "rejected"
              and prow["L3"]["bridge_note"] == "2026-10-02 Owner: nein")
        check("an approved copy stays visible",
              prow["L4"].get("superseded_by") is None and prow["L4"]["bridge_status"] == "approved")
        check("own learning and codex text without ingest provenance untouched",
              prow["L1"].get("superseded_by") is None and prow["L7"].get("superseded_by") is None)
        check("already superseded row untouched", prow["L6"]["superseded_by"] == "L2")
        check("row count unchanged", len(prow) == 7)
        check("the central store is never written", raw_bytes(central) == before_c)
        check("learnings.md rendered", os.path.exists(os.path.join(proj, "learnings", "learnings.md")))

        rc, out = release(proj, central, cwd=tmp)
        check("release is idempotent", rc == 0 and out.get("moved") == 0, str(out))

        rc, out = release(central, central, cwd=tmp)
        check("release refuses the central store itself", rc == 2 and raw_bytes(central) == before_c, str(out))
        before_p = raw_bytes(proj)
        rc, out = release(proj, os.path.join(tmp, "fehlt", ".agent-memory"), cwd=tmp)
        check("release refuses without a central store", rc == 2 and raw_bytes(proj) == before_p, str(out))

    test_release_guards()


def test_release_guards():
    print("=== 6.2.0: --release-copies guards ===")
    sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
    import ingest_codex_memory as icm

    # members of a live pointer and the whole successor chain of a non-codex row are never hidden
    with tempfile.TemporaryDirectory() as tmp:
        proj = store_at(tmp, "proj", [
            codex_row("L1", "Tipp eins"),
            codex_row("L2", "Tipp zwei, alte Fassung", "retired", superseded_by="L3"),
            codex_row("L3", "Tipp zwei, neue Fassung"),
            {"id": "L4", "date": "2026-10-01", "text": "Zeiger", "kind": "principle", "derived_from": ["L1"],
             "superseded_by": None, "importance": 4, "tags": []},
            {"id": "L5", "date": "2026-09-01", "text": "Alt", "superseded_by": "L2", "importance": 3, "tags": []},
            codex_row("L6", "Codex-Kette a", "retired", superseded_by="L7"),
            codex_row("L7", "Codex-Kette b")])
        out = icm.release_copies(proj)
        prow = {r["id"]: r for r in load(proj)}
        check("pointer member and chain ends (also of a pure codex chain) are kept",
              sorted(out["kept_guarded"]) == ["L1", "L3", "L7"] and prow["L1"].get("superseded_by") is None
              and prow["L3"].get("superseded_by") is None and prow["L7"].get("superseded_by") is None, str(out))

    # the source of a live rule-class learning stays: the rule would lose its evidence
    with tempfile.TemporaryDirectory() as tmp:
        proj = store_at(tmp, "proj", [
            codex_row("L1", "Beleg fuer eine Regel"), codex_row("L2", "Beleg ueber Regel-Tag"), codex_row("L3", "Frei"),
            {"id": "L4", "date": "2026-10-01", "text": "Regel", "rule_class": True, "derived_from": ["L1"],
             "superseded_by": None, "importance": 5, "tags": []},
            {"id": "L5", "date": "2026-10-01", "text": "Regel per Tag", "derived_from": ["L2"],
             "superseded_by": None, "importance": 5, "tags": ["regel"]}])
        out = icm.release_copies(proj)
        check("sources of rule-class learnings are kept", sorted(out["kept_guarded"]) == ["L1", "L2"]
              and out["moved"] == 1, str(out))

    # Codex round 6: the ingest's pass 3 does not retire a guarded row (source of a live rule here)
    with tempfile.TemporaryDirectory() as tmp:
        src = codex_row("L1", "Use cached data for daily reports.")
        mem = store_at(tmp, "zentral", [
            src, {"id": "L2", "date": "2026-10-01", "text": "Regel", "rule_class": True, "derived_from": ["L1"],
                  "superseded_by": None, "importance": 5, "tags": []}])
        codex = os.path.join(tmp, "codex-memories")
        os.makedirs(codex)
        with open(os.path.join(codex, "memory_summary.md"), "w", encoding="utf-8") as f:
            f.write("## General Tips\n\n- Use cached data for weekly reports.\n")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        rows = {r["id"]: r for r in load(mem)}
        check("ingest pass 3 keeps the source of a live rule", p.returncode == 0
              and rows["L1"].get("superseded_by") is None and rows["L1"]["bridge_status"] == "candidate"
              and "1 guarded" in p.stdout, p.stdout + str(rows["L1"]))

    # JSON written, markdown failed: the next run repairs learnings.md
    with tempfile.TemporaryDirectory() as tmp:
        proj = store_at(tmp, "proj", [codex_row("L1", "Tipp fuer die Markdown-Probe")])
        real_render = icm.render_learnings_md

        def broken(*args, **kwargs):
            raise OSError("simulierte Dateisperre")

        icm.render_learnings_md = broken
        try:
            try:
                icm.release_copies(proj)
                raised = False
            except OSError:
                raised = True
        finally:
            icm.render_learnings_md = real_render
        check("forced markdown failure: JSON already moved", raised and load(proj)[0]["superseded_by"] == "moved:central")
        out = icm.release_copies(proj)
        check("rerun renders learnings.md", out["moved"] == 0
              and os.path.exists(os.path.join(proj, "learnings", "learnings.md")))


def main():
    print("=== ingest_codex_memory.py tests ===")
    check("script exists", os.path.isfile(SCRIPT))
    if not os.path.isfile(SCRIPT):
        print("=== 1 failure (script missing) ===")
        return 1
    from ingest_codex_memory import norm as ingest_norm
    from apply_wrapup import norm as wrapup_norm
    for s in ["Hello, World!", "  Über-Prüfung: `code` [x]  ", "a  b\tc"]:
        check(f"norm identical to apply_wrapup: {s!r}", ingest_norm(s) == wrapup_norm(s))

    with tempfile.TemporaryDirectory() as tmp:
        existing = [{"id": "L3", "date": "2026-08-01", "text": "Old claude learning.", "importance": 3,
                     "tags": [], "layer": "short-term", "superseded_by": None, "last_relevant": "2026-08-01"},
                    {"id": "L7", "date": "2026-08-02", "importance": 3, "tags": [], "layer": "short-term",
                     "superseded_by": None, "last_relevant": "2026-08-02",
                     "text": "Treat exact file boundaries and STOP instructions as hard constraints."}]
        mem, codex = setup(tmp, existing)

        # dry-run: reports, writes nothing
        p = run([mem, "--codex-memories", codex, "--dry-run"], cwd=tmp)
        check("dry-run exit 0", p.returncode == 0, p.stderr[:300])
        check("dry-run line", p.stdout.strip().startswith("codex-ingest: 4 new, 1 dup, "), p.stdout)
        check("dry-run no write", len(load(mem)) == 2)

        # apply
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("apply exit 0", p.returncode == 0, p.stderr[:300])
        rows = load(mem)
        check("4 added", len(rows) == 6, str(len(rows)))
        new = [r for r in rows if r.get("source_agent") == "codex"]
        check("all new are codex candidates", len(new) == 4 and all(r.get("bridge_status") == "candidate" for r in new))
        ids = [r["id"] for r in new]
        check("ids continue L numbering", ids == ["L8", "L9", "L10", "L11"], str(ids))
        kinds = {r["text"][:20]: r["kind"] for r in new}
        check("preferences -> feedback", kinds.get("Start substantial wo") == "feedback", str(kinds))
        check("tips -> learning", kinds.get("Verify an installed ") == "learning", str(kinds))
        adhoc = [r for r in new if r["text"].startswith("Start substantial")][0]
        check("ad-hoc marker stripped + tagged", "[ad-hoc note]" not in adhoc["text"] and "ad-hoc" in adhoc["tags"], str(adhoc))
        check("nested + episodic lines ignored", not any("nested detail" in r["text"] or "Example topic" in r["text"] for r in rows))
        check("provenance hash", all(r["derived_from"][0].startswith("codex:memory_summary:") and len(r["derived_from"][0]) == len("codex:memory_summary:") + 8 for r in new))
        check("importance 2, review_after set", all(r["importance"] == 2 and r.get("review_after") for r in new))
        dup = [r for r in rows if r["id"] == "L7"][0]
        check("dup only last_relevant touched", dup["last_relevant"] == new[0]["date"] and "source_agent" not in dup, str(dup))
        old = [r for r in rows if r["id"] == "L3"][0]
        check("untouched old entry keeps no new fields", "source_agent" not in old and "kind" not in old)
        check("learnings.md regenerated", os.path.isfile(os.path.join(mem, "learnings", "learnings.md")))

        # idempotent
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("second run 0 new", p.stdout.strip().startswith("codex-ingest: 0 new, 5 dup"), p.stdout)
        check("second run no growth", len(load(mem)) == 6)
        rows = load(mem)
        check("T-52 origin=agent on codex entries", all(r.get("origin") == "agent" for r in rows if r.get("source_agent") == "codex"))
        check("T-52 no origin on non-codex entries", all("origin" not in r for r in rows if r["id"] in ("L3", "L7")))

        # snapshot-sync: Codex rewrote its summary (Codex's current text is canon)
        by_id = {r["id"]: r for r in rows}
        rag, terse, cli, shot = (by_id[i] for i in ("L8", "L9", "L10", "L11"))
        check("fixture order as expected", rag["text"].startswith("Start substantial") and terse["text"].startswith("For a terse")
              and cli["text"].startswith("Verify an installed") and shot["text"].startswith("Before overwriting"), str(ids))
        for r in rows:
            if r["id"] in ("L8", "L11"):
                r["bridge_status"] = "approved"
        rows.append({"id": "L12", "date": "2026-08-03", "text": "Verify an installed CLI through its resolved shim, installed package, and upstream version — never one signal alone.", "importance": 2, "tags": [],
                     "layer": "short-term", "superseded_by": None, "last_relevant": "2026-08-03",
                     "derived_from": ["codex:memory_summary:deadbeef"], "bridge_status": "rejected",
                     "source_agent": "codex", "kind": "learning", "bridge_note": "owner said no"})
        with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        v2 = ("v2\n\n## User preferences\n\n"
              "- Start substantial work RAG-first: check the local wiki and memory before planning. [ad-hoc note]\n"
              "- Treat exact file boundaries and STOP instructions as hard constraints.\n\n"
              "## General Tips\n\n"
              "- Verify an installed CLI through its resolved shim, installed package, and upstream version — not one signal alone.\n"
              "- Before a screenshot write, prove the page is loaded and not `about:blank`.\n")
        with open(os.path.join(codex, "memory_summary.md"), "w", encoding="utf-8") as f:
            f.write(v2)
        p = run([mem, "--codex-memories", codex, "--dry-run"], cwd=tmp)
        check("sync dry-run reports", "1 new" in p.stdout and "1 rephrased" in p.stdout and "2 retired" in p.stdout, p.stdout)
        check("sync dry-run no write", load(mem) == rows)
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("sync exit 0", p.returncode == 0, p.stderr[:300])
        rows = load(mem)
        by_id = {r["id"]: r for r in rows}
        check("sync: only the low-overlap rewrite is new", len(rows) == 8 and "L13" in by_id, str([r["id"] for r in rows]))
        rag = by_id["L8"]
        check("near-identical rewrite updated in place", rag["text"].startswith("Start substantial work RAG-first: check the local")
              and rag["bridge_status"] == "approved" and not rag.get("superseded_by")
              and len([d for d in rag["derived_from"] if d.startswith("codex:memory_summary:")]) == 2, str(rag))
        shot, new_shot = by_id["L11"], by_id["L13"]
        check("low-overlap rewrite retires old, links successor", shot["bridge_status"] == "retired"
              and shot["superseded_by"] == "L13" and shot.get("bridge_note"), str(shot))
        check("successor is a gated candidate", new_shot["bridge_status"] == "candidate"
              and "supersedes:L11" in new_shot["derived_from"] and new_shot["origin"] == "agent", str(new_shot))
        terse = by_id["L9"]
        check("dropped tip retired without successor", terse["bridge_status"] == "retired" and not terse.get("superseded_by"), str(terse))
        check("unchanged codex tip untouched", by_id["L10"]["bridge_status"] == "candidate" and not by_id["L10"].get("superseded_by"))
        check("rejected tip keeps owner decision", by_id["L12"]["bridge_status"] == "rejected" and by_id["L12"]["bridge_note"] == "owner said no")
        check("rejected tip text never rewritten", "never one signal" in by_id["L12"]["text"], by_id["L12"]["text"])
        with open(os.path.join(codex, "memory_summary.md"), "a", encoding="utf-8") as f:
            f.write("- Verify an installed CLI through its resolved shim, installed package, and upstream version — never rely on one signal alone.\n")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("rewording of a rejected tip is absorbed, not re-proposed", len(load(mem)) == 8 and "1 dup-rejected" in p.stdout
              and {r["id"]: r for r in load(mem)}["L12"]["bridge_status"] == "rejected", p.stdout)
        check("origin backfilled on every codex entry incl. rejected/retired",
              all(r.get("origin") == "agent" for r in load(mem) if r.get("source_agent") == "codex"),
              str([(r["id"], r.get("origin")) for r in load(mem) if r.get("source_agent") == "codex"]))
        with open(os.path.join(codex, "memory_summary.md"), "w", encoding="utf-8") as f:
            f.write(v2)
        check("non-codex entries untouched by sync", all("bridge_status" not in by_id[i] and not by_id[i]["superseded_by"]
              and "origin" not in by_id[i] for i in ("L3", "L7")), str([by_id["L3"], by_id["L7"]]))
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("sync idempotent", p.stdout.startswith("codex-ingest: 0 new, 4 dup") and "0 rephrased" in p.stdout
              and "0 retired" in p.stdout and len(load(mem)) == 8, p.stdout)
        with open(os.path.join(codex, "memory_summary.md"), "a", encoding="utf-8") as f:
            f.write("- For a terse, ambiguous request such as `update`, clarify the target before changing anything.\n")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        terse = {r["id"]: r for r in load(mem)}["L9"]
        check("returning tip revived as candidate", "1 revived" in p.stdout and terse["bridge_status"] == "candidate"
              and not terse["superseded_by"] and len(load(mem)) == 8, p.stdout + str(terse))

    # Verifier fe63f2b #1 + #2: veto wins over an equally close active entry;
    # a stale duplicate links to an EXISTING successor, not only to new ones.
    with tempfile.TemporaryDirectory() as tmp:
        def cx(i, text, status):
            return {"id": i, "date": "2026-09-08", "text": text, "importance": 2, "tags": [], "layer": "short-term",
                    "superseded_by": None, "last_relevant": "2026-09-08", "derived_from": [f"codex:memory_summary:{i:0>8}"],
                    "bridge_status": status, "source_agent": "codex", "kind": "learning"}
        base = "Verify an installed CLI through its resolved shim installed package and upstream version"
        rows0 = [cx("L1", base + " always.", "approved"), cx("L2", base + " never.", "rejected"),
                 cx("L3", "Start substantial work RAG-first: check relevant local wiki/memory/skill/tool surfaces first.", "approved"),
                 cx("L4", "Start substantial work RAG-first: check local wiki/memory/skill/tool surfaces first.", "approved")]
        mem, codex = setup(tmp, rows0)
        with open(os.path.join(codex, "memory_summary.md"), "w", encoding="utf-8") as f:
            f.write("## General Tips\n\n- " + base + " sometimes.\n"
                    "- Start substantial work RAG-first: check local wiki/memory/skill/tool surfaces first.\n")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        by_id = {r["id"]: r for r in load(mem)}
        check("tie between veto and active entry goes to the veto", "1 dup-rejected" in p.stdout and by_id["L1"]["text"] == base + " always."
              and by_id["L2"]["bridge_status"] == "rejected", p.stdout + str(by_id["L1"]))
        check("stale duplicate links to existing successor", by_id["L3"]["bridge_status"] == "retired"
              and by_id["L3"]["superseded_by"] == "L4" and "supersedes:L3" in by_id["L4"]["derived_from"], str(by_id["L3"]))

        # fail-soft: missing file
        p = run([mem, "--codex-memories", os.path.join(tmp, "nope")], cwd=tmp)
        check("missing summary exit 0 + skipped", p.returncode == 0 and "skipped" in p.stdout, p.stdout + p.stderr)

        # fail-soft: unknown structure
        with open(os.path.join(codex, "memory_summary.md"), "w", encoding="utf-8") as f:
            f.write("v2\n\n# totally different\n\nprose only\n")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("unknown structure exit 0, 0 new", p.returncode == 0 and "0 new" in p.stdout, p.stdout)
        check("unknown structure retires nothing (empty-parse guard)", "0 retired" in p.stdout
              and not any(r.get("bridge_status") == "retired" and r["id"] == "L10" for r in load(mem)), p.stdout)

        # invalid learnings.json -> exit 1
        with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        check("invalid store exit 1", p.returncode == 1)

    # DCO #9787: real rewordings of an owner-rejected tip score 0.50-0.77, so the
    # veto uses REJECTED_MIN (0.45), not REPHRASE_MIN (0.8). SYNTHETIC texts; the
    # Jaccard values are asserted so the fixture cannot drift away from the bands.
    from apply_wrapup import _jaccard
    rej_text = "Pin every release artifact checksum before publishing anywhere."
    reword = "Pin every release artifact checksum prior to uploading anywhere."          # ~0.545 to rej_text
    unrelated = "Pin every release artifact rotate keys."                              # 0.40 to rej_text
    closer = "Pin every release artifact checksum prior to uploading anywhere!"        # 1.0 to reword
    check("fixture band: reword of rejected is 0.45-0.8", 0.45 <= _jaccard(rej_text, reword) < 0.8,
          str(_jaccard(rej_text, reword)))
    check("fixture band: unrelated is below 0.45", _jaccard(rej_text, unrelated) < 0.45, str(_jaccard(rej_text, unrelated)))
    check("fixture band: closer active entry beats the rejected one", _jaccard(closer, reword) > _jaccard(rej_text, reword))
    with tempfile.TemporaryDirectory() as tmp:
        def cx9787(i, text, status):
            return {"id": i, "date": "2026-09-08", "text": text, "importance": 2, "tags": [], "layer": "short-term",
                    "superseded_by": None, "last_relevant": "2026-09-08", "derived_from": [f"codex:memory_summary:{i:0>8}"],
                    "bridge_status": status, "source_agent": "codex", "kind": "learning", "origin": "agent"}

        def ingest9787(rows0, tip):
            sub = tempfile.mkdtemp(dir=tmp)  # one fresh store per case
            mem, codex = setup(sub, rows0)
            with open(os.path.join(codex, "memory_summary.md"), "w", encoding="utf-8") as f:
                f.write("## General Tips\n\n- " + tip + "\n")
            p = run([mem, "--codex-memories", codex], cwd=sub)
            return p, {r["id"]: r for r in load(mem)}, load(mem)

        # (1) a reword at ~0.5 of a rejected tip is absorbed, not re-proposed
        p, by_id, rows = ingest9787([cx9787("L1", rej_text, "rejected")], reword)
        check("reword (~0.5) of a rejected tip is absorbed", "0 new" in p.stdout and "1 dup-rejected" in p.stdout
              and len(rows) == 1 and by_id["L1"]["bridge_status"] == "rejected" and by_id["L1"]["text"] == rej_text,
              p.stdout + p.stderr[:200])
        # (2) an unrelated tip at 0.40 stays a candidate
        p, by_id, rows = ingest9787([cx9787("L1", rej_text, "rejected")], unrelated)
        check("unrelated tip (0.40) to a rejected tip stays a candidate", "1 new" in p.stdout and "0 dup-rejected" in p.stdout
              and len(rows) == 2 and rows[1]["bridge_status"] == "candidate", p.stdout + p.stderr[:200])
        # (3) an active entry at ~0.5 is NOT rewritten in place (REPHRASE_MIN stays 0.8)
        p, by_id, rows = ingest9787([cx9787("L1", rej_text, "candidate")], reword)
        check("active entry at ~0.5 is not rewritten in place", "0 rephrased" in p.stdout and "1 new" in p.stdout
              and by_id["L1"]["text"] == rej_text and len(rows) == 2, p.stdout + str(by_id["L1"]))
        # (4) the closer active entry wins over a farther rejected one: no veto, rewrite in place
        p, by_id, rows = ingest9787([cx9787("L1", rej_text, "rejected"), cx9787("L2", closer, "approved")], reword)
        check("closer active entry wins over the rejected one (no veto)", "1 rephrased" in p.stdout and "0 dup-rejected" in p.stdout
              and by_id["L2"]["text"] == reword and by_id["L1"]["last_relevant"] == "2026-09-08" and len(rows) == 2,
              p.stdout + str(by_id["L2"]))

    # 5.2.1: a BOM is not corruption, and ids held by archive files are taken.
    with tempfile.TemporaryDirectory() as tmp:
        existing = [{"id": "L3", "date": "2026-08-01", "text": "Old claude learning.", "importance": 3,
                     "tags": [], "layer": "short-term", "superseded_by": None, "last_relevant": "2026-08-01"}]
        mem, codex = setup(tmp, existing)
        store = os.path.join(mem, "learnings", "learnings.json")
        raw = open(store, "rb").read()
        with open(store, "wb") as f:
            f.write(b"\xef\xbb\xbf" + raw)
        with open(os.path.join(mem, "learnings", "learnings-archive-2026-07.json"), "w", encoding="utf-8") as f:
            json.dump([{"id": "L20", "text": "archiviert"}], f)
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        rows = json.loads(open(store, encoding="utf-8-sig").read())
        new_ids = [r["id"] for r in rows if r.get("source_agent") == "codex"]
        check("BOM store is ingested, not rejected", p.returncode == 0 and rows[0]["id"] == "L3", p.stderr[:200])
        check("new codex ids skip archived ids", new_ids[:1] == ["L21"], str(new_ids))

    # DCO #9695 rest: a BOM in memory_summary.md must not hide the first section.
    with tempfile.TemporaryDirectory() as tmp:
        mem, codex = setup(tmp, [])
        with open(os.path.join(codex, "memory_summary.md"), "wb") as f:
            f.write(b"\xef\xbb\xbf## General Tips\n\n- Read the summary with utf-8-sig so the heading survives.\n")
        p = run([mem, "--codex-memories", codex], cwd=tmp)
        texts = [r.get("text") for r in load(mem)]
        check("BOM summary: first section is still parsed", p.returncode == 0
              and "Read the summary with utf-8-sig so the heading survives." in texts, p.stdout + p.stderr[:200])

    test_release_copies()

    n = len(FAILURES)
    print(f"=== {n} failure{'s' if n != 1 else ''} ===")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())

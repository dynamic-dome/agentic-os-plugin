#!/usr/bin/env python3
"""Tests for scripts/memory_index_projection.py (E2 hub -> Claude MEMORY.md block).
Run: python tests/test-memory-index-projection.py  (exit 0 = pass)"""
import json
import os
import re
import subprocess
import sys
import tempfile

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "memory_index_projection.py")
FAILURES = []
BEGIN = "<!-- bridge:claude-native:begin"
END = "<!-- bridge:claude-native:end -->"


def check(name, cond, detail=""):
    if cond:
        print(f"  PASS: {name}")
    else:
        # detail may hold non-ASCII (e.g. the pointer star); the runner sets no output encoding (cp1252)
        print(f"  FAIL: {name} {str(detail).encode('ascii', 'backslashreplace').decode()}")
        FAILURES.append(name)


def run(args, cwd):
    return subprocess.run([sys.executable, SCRIPT] + args, capture_output=True,
                          encoding="utf-8", errors="replace", cwd=cwd)


# 6.0.0: the MEMORY.md block lists kind "feedback" only, so fixtures default to it (kind=None -> no kind field)
def learning(lid, date, text, importance=3, bridge="approved", kind="feedback", agent=None, superseded=None):
    e = {"id": lid, "date": date, "text": text, "importance": importance, "tags": [],
         "layer": "short-term", "superseded_by": superseded, "last_relevant": date, "bridge_status": bridge}
    if kind:
        e["kind"] = kind
    if agent:
        e["source_agent"] = agent
    return e


def setup(tmp, learnings, memory_body=None):
    mem = os.path.join(tmp, ".agent-memory")
    os.makedirs(os.path.join(mem, "learnings"), exist_ok=True)
    with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
        json.dump(learnings, f, ensure_ascii=False)
    md = os.path.join(tmp, "memory", "MEMORY.md")
    if memory_body is not None:
        os.makedirs(os.path.dirname(md), exist_ok=True)
        with open(md, "w", encoding="utf-8") as f:
            f.write(memory_body)
    return mem, md


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main():
    print("=== memory_index_projection.py tests ===")
    check("script exists", os.path.isfile(SCRIPT))
    if not os.path.isfile(SCRIPT):
        print("=== 1 failure (script missing) ===")
        return 1

    hand = "- [pi-agent-ordner](pi-agent-ordner.md) — handwritten line\n- [x](x.md) — keep me\n"

    # 1. order, codex marker, block at the START (5.4.0, E14), byte-identical outside
    with tempfile.TemporaryDirectory() as tmp:
        rows = [learning("L1", "2026-08-01", "Older learning", importance=5),
                learning("L2", "2026-08-20", "Newer learning"),
                learning("L3", "2026-07-01", "A feedback rule"),
                learning("L4", "2026-08-10", "Codex tip", agent="codex"),
                learning("L5", "2026-08-30", "Candidate only", bridge="candidate"),
                learning("L6", "2026-08-30", "Superseded", superseded="L2")]
        mem, md = setup(tmp, rows, memory_body=hand)
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("exit 0", p.returncode == 0, p.stderr[:300])
        txt = read(md)
        check("handwritten intact (after the block)", txt.endswith(hand), txt[-120:])
        body = txt[txt.index(BEGIN):txt.index(END)]
        lines = [l for l in body.split("\n") if l.startswith("- [")]
        check("importance first, then date desc (E14)",
              [l[3:5] for l in lines] == ["L1", "L2", "L4", "L3"], str(lines))
        check("codex marker in line", "(2026-08-10, codex) Codex tip" in txt, txt)
        check("candidate + superseded excluded", "L5" not in txt and "L6" not in txt)
        check("heading present", "## Bridge: Learnings + Feedback (learnings.json, kuratiert)" in txt)
        check("block starts the file, END before the hand lines",
              txt.startswith(BEGIN) and txt.index(END) < txt.index(hand))
        # idempotent
        before = txt
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("second run byte-identical", read(md) == before and "up to date" in p.stdout, p.stdout)

    # 2. cap 20 + overflow line
    with tempfile.TemporaryDirectory() as tmp:
        rows = [learning(f"L{i}", f"2026-08-{(i % 28) + 1:02d}", f"Text {i}") for i in range(1, 26)]
        mem, md = setup(tmp, rows, memory_body="")
        run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        check("cap 20 lines", sum(1 for l in txt.split("\n") if l.startswith("- [")) == 20)
        check("overflow line", "(5 weitere approved: .agent-memory/learnings/learnings.json)" in txt, txt[-200:])

    # 3. no MEMORY.md -> created with block only; 0 approved -> block removed, file untouched otherwise
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Only one")])
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("missing file created", os.path.isfile(md) and read(md).startswith(BEGIN))
        with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump([learning("L1", "2026-08-01", "Only one", bridge="candidate")], f)
        run([mem, "--memory-md", md], cwd=tmp)
        check("0 approved -> block removed", BEGIN not in read(md), read(md))
        hand_only = "- [a](a.md) — a\n"
        with open(md, "w", encoding="utf-8") as f:
            f.write(hand_only)
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("0 approved + no block -> untouched", read(md) == hand_only and "nothing to do" in p.stdout, p.stdout)
        check("nothing listed: the status line speaks of pointers and feedback (6.0.0)",
              "no pointers and no feedback, nothing to do" in p.stdout, p.stdout)

    # 3b. 6.0.0: a store with rule pointers and no feedback renders the pointers only, no entry lines
    with tempfile.TemporaryDirectory() as tmp:
        rules = os.path.join(tmp, "regeln.md")
        with open(rules, "w", encoding="utf-8") as f:
            f.write("# Regeln\n")
        rows = [learning("M1", "2026-09-01", "Mitglied eins", kind=None),
                learning("M2", "2026-09-02", "Mitglied zwei", kind="learning"),
                learning("E1", "2026-09-03", "Plain approved learning", kind="learning"),
                learning("E2", "2026-09-04", "Approved row without kind", kind=None),
                {"id": "P1", "date": "2026-10-01", "kind": "principle", "text": "Regel eins", "summary": "Regel eins",
                 "anchor": rules, "importance": 4, "tags": [], "superseded_by": None,
                 "derived_from": ["M1", "M2"], "bridge_status": "approved"}]
        mem, md = setup(tmp, rows, memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        body = txt[txt.index(BEGIN):txt.index(END)] if BEGIN in txt and END in txt else ""
        lines = [l for l in body.split("\n") if l.startswith("- [")]
        check("pointers only: exit 0, exactly the pointer line, no entry lines",
              p.returncode == 0 and len(lines) == 1 and lines[0].startswith("- [P1]") and "★" in lines[0], str(lines))
        check("pointers only: status line counts pointers and feedback", "1 pointers, 0 feedback" in p.stdout, p.stdout)

    # 4. --project-root derives the native path
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        root = os.path.join(home, "dynamic_central_orchestrator")
        os.makedirs(root)
        mem, _ = setup(tmp, [learning("L1", "2026-08-01", "Derived path")])
        p = run([mem, "--project-root", root, "--home", home], cwd=tmp)
        import re
        expected = os.path.join(home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(root)), "memory", "MEMORY.md")
        check("project-root -> hashed native path", os.path.isfile(expected), expected + "\n" + p.stdout + p.stderr)
        check("underscore hashed to hyphen", "dynamic-central-orchestrator" in expected)

    # 5. invalid store -> exit 1; usage -> exit 2
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [], memory_body="")
        with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            f.write("{oops")
        check("invalid json exit 1", run([mem, "--memory-md", md], cwd=tmp).returncode == 1)
        check("usage exit 2", run([mem], cwd=tmp).returncode == 2)

    # 6. --print-native-dir prints the dirname of the derived native MEMORY.md path
    with tempfile.TemporaryDirectory() as tmp:
        p = run(["--print-native-dir", tmp, "--home", tmp], cwd=tmp)
        check("print-native-dir", p.returncode == 0 and p.stdout.strip().endswith(os.path.join("memory")), p.stdout)

    # 7. entries are short forms (~150 chars + [Lnn] reference), every block line <= 200 chars.
    #    MEMORY.md is loaded into every session; the native memory-index guard only sees
    #    Write/Edit tool calls, never this script, so the limit must hold here.
    with tempfile.TemporaryDirectory() as tmp:
        long_text = " ".join(f"wort{i:03d}" for i in range(80))          # ~640 chars of words
        wrapped = "Erste Zeile des Learnings\nzweite Zeile   mit  Luecken"  # newline must not split the entry
        no_space = "x" * 400                                               # a URL-like token without blanks
        rows = [learning("L101", "2026-08-03", long_text, agent="codex"),
                learning("L102", "2026-08-02", wrapped),
                learning("L103", "2026-08-01", no_space)]
        mem, md = setup(tmp, rows, memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        block = txt[txt.index(BEGIN):]
        entry = {l[3:7]: l for l in block.split("\n") if l.startswith("- [")}
        check("all three entries rendered", sorted(entry) == ["L101", "L102", "L103"], str(sorted(entry)))
        check("every block line <= 200 chars",
              all(len(l) <= 200 for l in block.split("\n")),
              str([len(l) for l in block.split("\n") if len(l) > 200]))
        long_line = entry.get("L101", "")
        summary = long_line.split(") ", 1)[-1]
        check("long text cut to a ~150-char summary with ellipsis",
              summary.endswith("…") and len(summary) <= 150 and long_text.startswith(summary[:-1].rstrip()),
              f"{len(summary)}: {summary!r}")
        check("cut lands on a word boundary", summary[:-1].rstrip().split(" ")[-1] in long_text.split(" "),
              summary)
        check("id + date + codex marker kept as the reference", long_line.startswith("- [L101] (2026-08-03, codex) "),
              long_line[:60])
        check("newlines and runs of blanks collapsed",
              entry.get("L102", "").endswith(") Erste Zeile des Learnings zweite Zeile mit Luecken"), entry.get("L102"))
        check("blank-free token hard-cut", entry.get("L103", "").endswith("…") and len(entry.get("L103", "")) <= 200,
              str(len(entry.get("L103", ""))))
        check("pointer to the full text present",
              "Volltext per ID: .agent-memory/learnings/learnings.json" in block, block[:400])

    # 7a. an author-written summary wins over the cut of the full text
    with tempfile.TemporaryDirectory() as tmp:
        e = learning("L7", "2026-08-01", "Kontext " * 40 + "Schluss: die Regel.")
        e["summary"] = "Die Regel in einem Satz."
        mem, md = setup(tmp, [e], memory_body="")
        run([mem, "--memory-md", md], cwd=tmp)
        check("summary used instead of the text cut",
              "- [L7] (2026-08-01) Die Regel in einem Satz." in read(md), read(md)[-300:])

    # 7b. the 200-char limit holds even when id/date alone are too long (Codex verifier P2)
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L" + "9" * 195, "2026-08-01", "kurz")], memory_body="")
        run([mem, "--memory-md", md], cwd=tmp)
        block = read(md)
        check("overlong id: every line <= 200 chars",
              all(len(l) <= 200 for l in block.split("\n")),
              str([len(l) for l in block.split("\n")]))

    # 8. load limit (200 lines / 25 000 bytes, same rule as native_memory_audit.py): the block
    #    sat at the END of MEMORY.md until 5.4.0; now at the start, the hand lines are cut first.
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Kurz")], memory_body="- [a](a.md) — a\n")
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("load share reported", "Ladegrenze" in p.stdout and "(ok)" in p.stdout
              and "WARNUNG" not in p.stdout, p.stdout)
    with tempfile.TemporaryDirectory() as tmp:
        hand_many = "".join(f"- [n{i}](n{i}.md) — zeile {i}\n" for i in range(230))
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Kurz")], memory_body=hand_many)
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("over the load limit -> warning, exit 0",
              p.returncode == 0 and "WARNUNG" in p.stdout and "(truncated)" in p.stdout, p.stdout)
        check("block is still written (warning, not refusal)", BEGIN in read(md))
    # 0 approved: no block, but an oversized MEMORY.md must still be reported (Codex verifier P2)
    with tempfile.TemporaryDirectory() as tmp:
        hand_many = "".join(f"- [n{i}](n{i}.md) — zeile {i}\n" for i in range(230))
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Kurz", bridge="candidate")],
                        memory_body=hand_many)
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("0 approved: load share + warning still reported",
              "Ladegrenze" in p.stdout and "WARNUNG" in p.stdout and read(md) == hand_many, p.stdout)

    # 9. line endings of the existing MEMORY.md are kept (a CRLF index stays CRLF, the
    #    handwritten part byte-identical); the load share counts the bytes really written
    with tempfile.TemporaryDirectory() as tmp:
        hand_crlf = "- [a](a.md) — a\r\n- [b](b.md) — b\r\n"
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Kurz")], memory_body="")
        with open(md, "wb") as f:
            f.write(hand_crlf.encode("utf-8"))
        p = run([mem, "--memory-md", md], cwd=tmp)
        with open(md, "rb") as f:
            data = f.read()
        check("CRLF file stays CRLF (no bare LF)",
              data.count(b"\n") == data.count(b"\r\n") and BEGIN.encode() in data,
              repr(data[-120:]))
        check("handwritten CRLF part byte-identical", data.endswith(hand_crlf.encode("utf-8")))
        sys.path.insert(0, os.path.dirname(SCRIPT))
        import native_memory_audit as nma
        pct, _limit, _lvl = nma.load_level(len(data), nma.count_lines(data))
        check("load share counts the written bytes (incl. CR)", f"Ladegrenze {pct} %" in p.stdout,
              f"{pct} vs {p.stdout.strip()}")
        p2 = run([mem, "--memory-md", md], cwd=tmp)
        with open(md, "rb") as f:
            check("CRLF: second run byte-identical", f.read() == data and "up to date" in p2.stdout, p2.stdout)

    # 9b. mixed line endings: the handwritten part stays byte-identical (only the block is ours)
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Kurz")], memory_body="")
        mixed = b"# Kopf\nNotiz\r\n"
        with open(md, "wb") as f:
            f.write(mixed)
        run([mem, "--memory-md", md], cwd=tmp)
        with open(md, "rb") as f:
            first = f.read()
        check("mixed line endings: handwritten part byte-identical", first.endswith(mixed), repr(first[-40:]))
        run([mem, "--memory-md", md], cwd=tmp)
        with open(md, "rb") as f:
            check("mixed line endings: second run byte-identical", f.read() == first)

    # 9c. a BOM before a block at the very start: block still found (no duplicate), BOM kept
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Kurz")], memory_body="")
        old = ("\ufeff" + BEGIN + " alt -->\n## alt\n- [L0] (2026-01-01) alt\n" + END + "\n").encode("utf-8")
        with open(md, "wb") as f:
            f.write(old)
        run([mem, "--memory-md", md], cwd=tmp)
        with open(md, "rb") as f:
            data = f.read()
        check("BOM + block at start: exactly one block, BOM kept",
              data.count(BEGIN.encode()) == 1 and data.startswith(b"\xef\xbb\xbf") and b"[L0]" not in data,
              repr(data[:80]))
        with open(os.path.join(mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump([learning("L1", "2026-08-01", "Kurz", bridge="candidate")], f)
        run([mem, "--memory-md", md], cwd=tmp)
        with open(md, "rb") as f:
            data = f.read()
        check("BOM + 0 approved: block removed, BOM kept",
              BEGIN.encode() not in data and data.startswith(b"\xef\xbb\xbf"), repr(data[:80]))

    # DCO #9695: a BOM'd learnings.json (PowerShell Set-Content -Encoding utf8) is not corruption
    # - the block comes out byte-identical to the BOM-less store (reader already utf-8-sig).
    results = {}
    for label, prefix in (("plain", b""), ("bom", b"\xef\xbb\xbf")):
        with tempfile.TemporaryDirectory() as tmp:
            mem, md = setup(tmp, [learning("L1", "2026-08-01", "Older learning", importance=5),
                                  learning("L2", "2026-08-20", "Newer learning")], memory_body=hand)
            lp = os.path.join(mem, "learnings", "learnings.json")
            with open(lp, "rb") as f:
                raw = f.read()
            with open(lp, "wb") as f:
                f.write(prefix + raw)
            p = run([mem, "--memory-md", md], cwd=tmp)
            with open(md, "rb") as f:
                results[label] = (p.returncode, f.read())
    check("BOM learnings.json: exit 0, block written, identical to the BOM-less result",
          results["bom"][0] == 0 and b"[L1]" in results["bom"][1] and results["bom"] == results["plain"],
          repr(results["bom"][1][:120]))

    # 10. rule pointers (P3-A): POINTER_CAP by relevance (live members, newest member), not (importance, date)
    with tempfile.TemporaryDirectory() as tmp:
        rules = os.path.join(tmp, "regeln.md")
        with open(rules, "w", encoding="utf-8") as f:
            f.write("# Regeln\n")
        rows = []
        for i in range(12):
            members = [f"L{i}x{k}" for k in range(12 - i)]   # P0: 12 live members ... P11: 1
            rows += [learning(m, "2026-09-01", f"Mitglied {m}") for m in members]
            rows.append({"id": f"P{i}", "date": "2026-10-0%d" % (1 + i % 9), "kind": "principle",
                         "text": f"Regel {i}", "summary": f"Regel {i}", "anchor": rules,
                         "importance": 5 if i >= 10 else 3, "tags": [], "superseded_by": None,
                         "derived_from": members, "bridge_status": "approved"})
        mem, md = setup(tmp, rows, memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        lines = [l for l in txt[txt.index(BEGIN):txt.index(END)].split("\n") if l.startswith("- [")]
        shown = [l.split("]")[0][3:] for l in lines if "★" in l]
        check("pointers: 10 shown, by live members (P10/P11 have importance 5 but 1-2 members)",
              shown == [f"P{i}" for i in range(10)], str(shown))
        check("pointers: overflow line for the hidden ones",
              "(2 weitere Regel-Zeiger: .agent-memory/learnings/learnings.json)" in txt, txt[:600])
        listed = {l.split("]")[0][3:] for l in lines if "★" not in l}
        check("pointers: members of hidden pointers stay visible, shown ones are folded",
              listed == {"L10x0", "L10x1", "L11x0"}, str(sorted(listed)))
        before = txt
        run([mem, "--memory-md", md], cwd=tmp)
        check("pointers: second run byte-identical", read(md) == before)
        sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
        import memory_index_projection as mip_mod
        rendered = [l.split("]")[0][3:] for l in lines]
        check("shown() is exactly the rendered selection, in block order (Codex P3-A-05)",
              [e["id"] for e in mip_mod.shown(mem)] == rendered, f"{[e['id'] for e in mip_mod.shown(mem)]} vs {rendered}")

    # 10b. newest member breaks a tie in live members; superseded members do not count
    with tempfile.TemporaryDirectory() as tmp:
        sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
        import memory_index_projection as mip
        rules = os.path.join(tmp, "regeln.md")
        with open(rules, "w", encoding="utf-8") as f:
            f.write("# Regeln\n")
        rows = [learning("A1", "2026-09-01", "alt"), learning("A2", "2026-09-02", "alt 2"),
                learning("B1", "2026-10-20", "neu"), learning("B2", "2026-09-01", "neu 2"),
                learning("C1", "2026-10-25", "neu"), learning("C2", "2026-10-25", "weg", superseded="fixed:x"),
                learning("C3", "2026-10-25", "weg 2", superseded="fixed:y")]
        for pid, members in (("PA", ["A1", "A2"]), ("PB", ["B1", "B2"]), ("PC", ["C1", "C2", "C3"])):
            rows.append({"id": pid, "date": "2026-10-01", "kind": "principle", "text": pid, "summary": pid,
                         "anchor": rules, "importance": 3, "tags": [], "superseded_by": None,
                         "derived_from": members, "bridge_status": "approved"})
        mem, _md = setup(tmp, rows)
        pointers, _approved = mip.load_entries(mem)
        check("pointers: tie on live members -> newest member first; superseded members do not count",
              [p["id"] for p in pointers] == ["PB", "PA", "PC"], str([p["id"] for p in pointers]))
        check("shown(): pointers first, then the listed learnings",
              [e["id"] for e in mip.shown(mem)][:3] == ["PB", "PA", "PC"], str(mip.shown(mem)))

    # 12. a managed block without its end marker must never swallow foreign lines
    for label, rows, raw in (
            ("approved learnings", [learning("L1", "2026-08-01", "Eine Regel")],
             ("Praeambel\n" + BEGIN + " x -->\nalt\nEIGENE ZEILE\n").encode("utf-8")),
            ("0 approved", [],
             ("Praeambel\n" + BEGIN + " x -->\nalt\nEIGENE ZEILE\n").encode("utf-8")),
            ("block on line 1", [learning("L1", "2026-08-01", "Eine Regel")],
             (BEGIN + " x -->\nalt\nEIGENE ZEILE\n").encode("utf-8")),
            # V-01: a second begin inside an open block - a later end marker is not the first block's end
            ("nested begin", [learning("L1", "2026-08-01", "Eine Regel")],
             ("Praeambel\n" + BEGIN + " x -->\nEIGENE ZEILE\n" + BEGIN + " y -->\ngeneriert\n"
              + END + "\nNachwort\n").encode("utf-8")),
            ("nested begin, 0 approved", [],
             ("Praeambel\n" + BEGIN + " x -->\nEIGENE ZEILE\n" + BEGIN + " y -->\ngeneriert\n"
              + END + "\nNachwort\n").encode("utf-8")),
            ("nested begin, block on line 1", [learning("L1", "2026-08-01", "Eine Regel")],
             (BEGIN + " x -->\nEIGENE ZEILE\n" + BEGIN + " y -->\ngeneriert\n"
              + END + "\nNachwort\n").encode("utf-8")),
            ("nested begin, block on line 1, 0 approved", [],
             (BEGIN + " x -->\nEIGENE ZEILE\n" + BEGIN + " y -->\ngeneriert\n"
              + END + "\nNachwort\n").encode("utf-8"))):
        with tempfile.TemporaryDirectory() as tmp:
            mem, md = setup(tmp, rows, memory_body="")
            with open(md, "wb") as f:
                f.write(raw)
            r = run([mem, "--memory-md", md], cwd=tmp)
            check(f"unterminated block ({label}): exit 3", r.returncode == 3, r.stdout + r.stderr)
            with open(md, "rb") as f:
                check(f"unterminated block ({label}): file untouched", f.read() == raw)
            check(f"unterminated block ({label}): reason named", "unterminated" in r.stdout, r.stdout + r.stderr)

    # 13. 6.0.0: the MEMORY.md block carries rule pointers and kind "feedback" only; plain
    #     learnings (and entries without a kind) stay out - the prelude / atlas serve them.
    with tempfile.TemporaryDirectory() as tmp:
        rules = os.path.join(tmp, "regeln.md")
        with open(rules, "w", encoding="utf-8") as f:
            f.write("# Regeln\n")
        rows = [learning("F1", "2026-08-01", "Feedback eins"),
                learning("F2", "2026-08-02", "Feedback zwei"),
                learning("N1", "2026-08-03", "Learning eins", kind="learning"),
                learning("N2", "2026-08-04", "Learning zwei", kind="learning"),
                learning("N3", "2026-08-05", "Ohne kind-Feld", kind=None),
                {"id": "P1", "date": "2026-10-01", "kind": "principle", "text": "Regel", "summary": "Regel",
                 "anchor": rules, "importance": 3, "tags": [], "superseded_by": None,
                 "derived_from": [], "bridge_status": "approved"}]
        mem, md = setup(tmp, rows, memory_body=hand)
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        body = txt[txt.index(BEGIN):txt.index(END)]
        ids = [l.split("]")[0][3:] for l in body.split("\n") if l.startswith("- [")]
        check("nur feedback im block: 1 pointer + 2 feedback, no learning line",
              sorted(ids) == ["F1", "F2", "P1"] and ids[0] == "P1", str(ids))
        check("nur feedback im block: hand lines intact", txt.endswith(hand))

    # 13b. nothing left to show (plain learnings only): the old block goes, the rest stays byte-identical
    with tempfile.TemporaryDirectory() as tmp:
        rows = [learning("N1", "2026-08-03", "Learning eins", kind="learning"),
                learning("N2", "2026-08-04", "Ohne kind-Feld", kind=None)]
        mem, md = setup(tmp, rows, memory_body="")
        old_block = BEGIN + " x -->\n## alt\n- [N1] (2026-08-03) Learning eins\n" + END + "\n"
        with open(md, "w", encoding="utf-8", newline="") as f:
            f.write(old_block + "\n" + hand)
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("leerer block: exit 0", p.returncode == 0, p.stdout + p.stderr)
        check("leerer block: stale learning block removed, hand lines byte-identical",
              read(md) == hand, repr(read(md)))
        check("leerer block: no marker left", BEGIN not in read(md) and END not in read(md))

    test_global_section()
    test_id_less_rows()
    test_native_path_git()

    n = len(FAILURES)
    print(f"=== {n} failure{'s' if n != 1 else ''} ===")
    return 1 if FAILURES else 0


def _pref(lid, text, importance=4, **extra):
    return {"id": lid, "date": "2026-11-20", "text": text, "importance": importance, "tags": ["vorliebe"],
            "layer": "long-term", "superseded_by": None, **extra}


def test_global_section():
    print("=== 6.2.0: global Vorlieben from the central store ===")
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Projekt-Feedback")], memory_body="")
        central = os.path.join(tmp, "zentral", ".agent-memory")
        os.makedirs(os.path.join(central, "learnings"))
        rows = [_pref("L1", "Ergebnisse kurz, weil sie unterwegs gelesen werden", 5),
                _pref("L2", "Kurze Freigaben nach begründeter Empfehlung"),
                _pref("L3", "Abgelöst", superseded_by="L2"),
                {"id": "L4", "date": "2026-11-01", "text": "Codex-Vorliebe freigegeben", "importance": 2, "tags": [],
                 "kind": "feedback", "bridge_status": "approved", "source_agent": "codex", "superseded_by": None},
                {"id": "L5", "date": "2026-11-01", "text": "Nur ein Learning", "importance": 5, "tags": [],
                 "superseded_by": None},
                _pref("L6", "Regelklasse bleibt draußen", rule_class=True)]
        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        p = run([mem, "--memory-md", md, "--central", central], cwd=tmp)
        txt = read(md)
        check("global: exit 0", p.returncode == 0, p.stderr[:300])
        check("global: heading inside the block", "Global (zentraler Store):" in txt
              and txt.index("Global (zentraler Store):") < txt.index(END), txt)
        glob = txt[txt.index("Global (zentraler Store):"):txt.index(END)]
        check("global: vorlieben only (codex feedback stays in its project), importance first",
              [l.split("]")[0][3:] for l in glob.split("\n") if l.startswith("- [")] == ["home:L1", "home:L2"],
              glob)
        check("global: superseded, plain learning and rule class left out",
              "Abgelöst" not in glob and "Nur ein Learning" not in glob and "Regelklasse" not in glob, glob)
        check("global: project feedback still listed", "Projekt-Feedback" in txt)

        many = [_pref(f"L{i}", f"Vorliebe {i}") for i in range(1, 8)]
        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump(many, f, ensure_ascii=False)
        run([mem, "--memory-md", md, "--central", central], cwd=tmp)
        glob = read(md)[read(md).index("Global (zentraler Store):"):read(md).index(END)]
        check("global: cap 5 plus overflow line", sum(1 for l in glob.split("\n") if l.startswith("- [home:")) == 5
              and "2 weitere" in glob, glob)

        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump([_pref("L1", "Vorliebe im Home-Store", 3),
                       {"id": "L2", "date": "2026-11-01", "text": "Freigegebenes Feedback", "importance": 4,
                        "tags": ["vorliebe"], "kind": "feedback", "bridge_status": "approved", "superseded_by": None}],
                      f, ensure_ascii=False)
        home_md = os.path.join(tmp, "home-memory", "MEMORY.md")
        p = run([central, "--memory-md", home_md, "--central", central], cwd=tmp)
        txt = read(home_md)
        check("global: the central store's own block shows its vorlieben once",
              "Vorliebe im Home-Store" in txt and txt.count("Freigegebenes Feedback") == 1, txt)

        before = read(md)
        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            f.write("{kaputt")
        p = run([mem, "--memory-md", md, "--central", central], cwd=tmp)
        after = read(md)
        check("global: unreadable central store -> block rebuilt without the global section",
              p.returncode == 0 and "Global (zentraler Store):" in before and "Global (zentraler Store):" not in after
              and "Projekt-Feedback" in after and "unlesbar" in p.stdout, p.stdout + after[:300])

    # Codex round 3: vetoes win - a central rejected vorliebe never shows, a project veto (also hidden) keeps a
    # centrally approved twin out of that project's block
    with tempfile.TemporaryDirectory() as tmp:
        veto = {"id": "L1", "date": "2026-10-01", "text": "Codex-Tipp, im Projekt abgelehnt", "importance": 2,
                "tags": ["codex-native"], "kind": "feedback", "bridge_status": "rejected", "source_agent": "codex",
                "derived_from": ["codex:memory_summary:abcd1234"], "superseded_by": "moved:central"}
        mem, md = setup(tmp, [veto, learning("L2", "2026-08-01", "Projekt-Feedback")], memory_body="")
        central = os.path.join(tmp, "zentral", ".agent-memory")
        os.makedirs(os.path.join(central, "learnings"))
        rows = [{"id": "L1", "date": "2026-10-01", "text": "Codex-Tipp, im Projekt abgelehnt", "importance": 2,
                 "tags": [], "kind": "feedback", "bridge_status": "approved", "source_agent": "codex",
                 "superseded_by": None},
                {"id": "L2", "date": "2026-10-01", "text": "Umformuliert, gleiche Herkunft", "importance": 2,
                 "tags": [], "kind": "feedback", "bridge_status": "approved", "source_agent": "codex",
                 "derived_from": ["codex:memory_summary:abcd1234"], "superseded_by": None},
                {"id": "L5", "date": "2026-10-01", "text": "Codex-Tipp, im Projekt abgelehnt worden", "importance": 2,
                 "tags": [], "kind": "feedback", "bridge_status": "approved", "source_agent": "codex",
                 "derived_from": ["codex:memory_summary:ffff0000"], "superseded_by": None},
                _pref("L6", "Ein ausführlicher Text, der mit dem Veto kaum Wörter teilt und lang genug ist",
                      summary="Codex-Tipp, im Projekt abgelehnt"),
                _pref("L3", "Zentral abgelehnte Vorliebe", bridge_status="rejected"),
                _pref("L4", "Gültige Vorliebe")]
        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        run([mem, "--memory-md", md, "--central", central], cwd=tmp)
        txt = read(md)
        check("veto: project veto keeps the approved twin out (same text, same provenance, rewording)",
              "im Projekt abgelehnt" not in txt and "gleiche Herkunft" not in txt
              and "abgelehnt worden" not in txt and "ausführlicher Text" not in txt, txt)
        check("veto: a centrally rejected vorliebe never shows", "Zentral abgelehnte" not in txt, txt)
        check("veto: the valid vorliebe still shows", "Gültige Vorliebe" in txt, txt)
        run([central, "--memory-md", os.path.join(tmp, "h", "MEMORY.md"), "--central", central], cwd=tmp)
        check("veto: the central rejected vorliebe stays out of the home block too",
              "Zentral abgelehnte" not in read(os.path.join(tmp, "h", "MEMORY.md")))

    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [], memory_body="- [x](x.md) — hand\n")
        central = os.path.join(tmp, "zentral", ".agent-memory")
        os.makedirs(os.path.join(central, "learnings"))
        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump([_pref("L1", "Einzige Vorliebe")], f, ensure_ascii=False)
        p = run([mem, "--memory-md", md, "--central", central], cwd=tmp)
        check("global: a project without own rows still gets the block",
              "Einzige Vorliebe" in read(md) and read(md).endswith("- [x](x.md) — hand\n"), read(md))


def test_id_less_rows():
    print("=== rows without an id are left out when reading (#10761) ===")
    with tempfile.TemporaryDirectory() as tmp:
        no_id_a = learning("X", "2026-08-05", "Ohne id eins")
        no_id_b = learning("X", "2026-08-06", "Ohne id zwei")
        del no_id_a["id"]
        no_id_b["id"] = None
        blank = learning("  ", "2026-08-07", "Leere id")
        pointer = learning("P1", "2026-08-01", "Zeiger mit Mitglied", kind="principle")
        pointer["derived_from"] = ["F1"]
        pointer["anchor"] = "agent-regeln.md#^r-test"
        frac = learning("F3", "2026-08-04", "Mit Bruch-id")
        frac["id"] = 1.5
        rows = [learning("F1", "2026-08-02", "Mit id eins"), learning("F2", "2026-08-03", "Mit id zwei"),
                frac, no_id_a, no_id_b, blank, pointer]
        mem, md = setup(tmp, rows, memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        body = txt[txt.index(BEGIN):txt.index(END)]
        check("id-lose Zeilen: exit 0", p.returncode == 0, p.stdout + p.stderr)
        check("id-lose Zeilen: kein [None]-Eintrag im Block", "[None]" not in body, body)
        check("id-lose Zeilen: weder Text noch leere id im Block",
              not any(t in body for t in ("Ohne id eins", "Ohne id zwei", "Leere id")), body)
        check("id-lose Zeilen: Zeilen mit id bleiben (F2 steht, F1 im Zeiger gefaltet)",
              "[F2]" in body and "[P1]" in body and "[F1]" not in body, body)
        check("id-lose Zeilen: Zahl-id 1.5 bleibt sichtbar", "[1.5]" in body, body)
        check("id-lose Zeilen: Meldung zaehlt 1 pointer, 2 feedback", "1 pointers, 2 feedback" in p.stdout, p.stdout)

    # the rule gate still sees a rule row with a blank id (Codex 6.2.1 round 2)
    with tempfile.TemporaryDirectory() as tmp:
        rule = learning("  ", "2026-08-05", "Regel ohne Freigabe", kind="learning")
        rule["rule_class"] = True
        rule["release"] = {"status": "pending"}
        ptr = learning("P1", "2026-08-01", "Zeiger auf ungepruefte Regel", kind="principle")
        ptr["derived_from"] = ["  "]
        ptr["anchor"] = "agent-regeln.md#^r-test"
        mem, md = setup(tmp, [rule, ptr, learning("F1", "2026-08-02", "Mit id eins")], memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        body = txt[txt.index(BEGIN):txt.index(END)]
        check("id-lose Regelzeile sperrt ihren Zeiger weiter", "[P1]" not in body and "[F1]" in body, body)

    # a later row without an id must not hide a rule row whose key collides with it
    with tempfile.TemporaryDirectory() as tmp:
        rule = learning("None", "2026-08-05", "Regel mit id None", kind="learning")
        rule["rule_class"] = True
        rule["release"] = {"status": "pending"}
        plain = learning("X", "2026-08-06", "Zeile ohne id", kind="learning")
        del plain["id"]
        ptr = learning("P1", "2026-08-01", "Zeiger auf Regel None", kind="principle")
        ptr["derived_from"] = ["None"]
        ptr["anchor"] = "agent-regeln.md#^r-test"
        mem, md = setup(tmp, [rule, plain, ptr, learning("F1", "2026-08-02", "Mit id eins")], memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        body = txt[txt.index(BEGIN):txt.index(END)]
        check("Kollision: Zeile ohne id verdeckt die Regel nicht", "[P1]" not in body and "[F1]" in body, body)

    # a later RELEASED rule with a colliding key must not hide an unreleased one either
    with tempfile.TemporaryDirectory() as tmp:
        pending = learning("X", "2026-08-05", "Regel ohne Freigabe", kind="learning")
        pending["id"] = None
        pending["rule_class"] = True
        pending["release"] = {"status": "pending"}
        released = learning("None", "2026-08-06", "Freigegebene Regel", kind="learning")
        released["rule_class"] = True
        released["release"] = {"status": "released"}
        ptr = learning("P1", "2026-08-01", "Zeiger auf None", kind="principle")
        ptr["derived_from"] = ["None"]
        ptr["anchor"] = "agent-regeln.md#^r-test"
        mem, md = setup(tmp, [pending, released, ptr, learning("F1", "2026-08-02", "Mit id eins")], memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        body = txt[txt.index(BEGIN):txt.index(END)]
        check("Kollision: freigegebene Regel verdeckt die unfreigegebene nicht", "[P1]" not in body and "[F1]" in body, body)

    # a rule row whose release is not an object must not abort the projection (Codex 6.2.1 round 5)
    with tempfile.TemporaryDirectory() as tmp:
        odd = learning("R1", "2026-08-05", "Regel mit kaputtem release", kind="learning")
        odd["rule_class"] = True
        odd["release"] = "pending"
        mem, md = setup(tmp, [odd, learning("F1", "2026-08-02", "Mit id eins")], memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        check("kaputtes release: Projektion laeuft, F1 steht", p.returncode == 0 and "[F1]" in txt, p.stdout + p.stderr)

    # a lone surrogate in a learning text must not abort the projection (Codex 6.2.1 round 6)
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("F1", "2026-08-02", "Platzhalter")], memory_body="")
        # the real store holds the surrogate as a JSON escape (ensure_ascii); write it the same way
        lj = os.path.join(mem, "learnings", "learnings.json")
        with open(lj, "w", encoding="utf-8") as f:
            json.dump([learning("F1", "2026-08-02", "Text mit \ud800 kaputt")], f, ensure_ascii=True)
        p = run([mem, "--memory-md", md], cwd=tmp)
        txt = read(md)
        check("einzelnes Surrogat: Projektion laeuft, F1 steht", p.returncode == 0 and "[F1]" in txt, p.stdout + p.stderr)

    # every derived_from form keeps the gate closed (Codex 6.2.1 round 7: a numeric member slipped past)
    # round 8: a bare string ("AB") was read whole by the gate but per character by the output, and a
    # falsy container (0, false, {}) skipped the type check
    for label, der in (("Zahl", [1]), ("String statt Liste", "1"), ("null-Mitglied", [None]),
                       ("Objekt statt Liste", {"a": 1}), ("Objekt-Mitglied", [{"id": 1}]), ("bool-Mitglied", [True]),
                       ("String mehrere Zeichen", "1B"), ("Zahl 0 als Container", 0), ("false als Container", False),
                       ("leeres Objekt", {}), ("Tupel-artig verschachtelt", [["1"]])):
        with tempfile.TemporaryDirectory() as tmp:
            rule = learning("X", "2026-08-05", "Regel ohne Freigabe", kind="learning")
            rule["id"] = 1
            rule["rule_class"] = True
            rule["release"] = {"status": "pending"}
            ptr = learning("P1", "2026-08-01", "Zeiger", kind="principle")
            ptr["derived_from"] = der
            ptr["anchor"] = "agent-regeln.md#^r-test"
            mem, md = setup(tmp, [rule, ptr, learning("F1", "2026-08-02", "Mit id eins")], memory_body="")
            p = run([mem, "--memory-md", md], cwd=tmp)
            txt = read(md)
            check(f"derived_from {label}: Zeiger gesperrt, Projektion laeuft",
                  p.returncode == 0 and "[P1]" not in txt and "[F1]" in txt, p.stdout + p.stderr)

    # an id-less row shares no key with another one: two of them must not shadow a row that has an id
    with tempfile.TemporaryDirectory() as tmp:
        only = [dict(learning("Z", "2026-08-05", "Nur ohne id")), dict(learning("Z", "2026-08-06", "Auch ohne id"))]
        for r in only:
            del r["id"]
        mem, md = setup(tmp, only, memory_body="")
        p = run([mem, "--memory-md", md], cwd=tmp)
        check("nur id-lose Zeilen: kein Block, nichts geschrieben", not os.path.isfile(md) or BEGIN not in read(md),
              p.stdout)

    # central store: an id-less vorliebe never reaches the global section ("home:None")
    with tempfile.TemporaryDirectory() as tmp:
        mem, md = setup(tmp, [learning("L1", "2026-08-01", "Projekt-Feedback")], memory_body="")
        central = os.path.join(tmp, "zentral", ".agent-memory")
        os.makedirs(os.path.join(central, "learnings"))
        loose = _pref("L9", "Vorliebe ohne id")
        del loose["id"]
        with open(os.path.join(central, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump([loose, _pref("L8", "Vorliebe mit id")], f, ensure_ascii=False)
        p = run([mem, "--memory-md", md, "--central", central], cwd=tmp)
        txt = read(md)
        check("id-lose Vorliebe: nicht im Global-Abschnitt", "home:None" not in txt and "Vorliebe ohne id" not in txt,
              txt)
        check("id-lose Vorliebe: Vorliebe mit id bleibt", "[home:L8]" in txt, txt)


def test_native_path_git():
    print("=== 6.2.0: native memory path per git repository (F11) ===")
    import shutil as _sh
    sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
    import memory_index_projection as mip
    git = _sh.which("git")
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        plain = os.path.join(tmp, "ohne-git")
        os.makedirs(plain)
        expected = os.path.join(home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(plain)),
                                "memory", "MEMORY.md")
        check("native path: no git -> today's path", mip.native_memory_md(plain, home) == expected,
              mip.native_memory_md(plain, home))
        if not git:
            print("  SKIP: git not found")
            return
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"],
                     ["worktree", "add", "-q", os.path.join(tmp, "wt"), "-b", "wt"]):
            subprocess.run([git, "-C", repo, *args], check=True, capture_output=True, env=env)
        main_path = mip.native_memory_md(repo, home)
        check("native path: repo root unchanged",
              main_path == os.path.join(home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(repo)),
                                        "memory", "MEMORY.md"), main_path)
        check("native path: worktree shares the repo's directory",
              mip.native_memory_md(os.path.join(tmp, "wt"), home) == main_path, mip.native_memory_md(os.path.join(tmp, "wt"), home))
        os.environ["GIT_DIR"] = os.path.join(tmp, "fremd", ".git")
        try:
            check("native path: an inherited GIT_DIR is ignored", mip.native_memory_md(repo, home) == main_path,
                  mip.native_memory_md(repo, home))
        finally:
            os.environ.pop("GIT_DIR", None)
        wt_mem = os.path.join(tmp, "wt", ".agent-memory")
        os.makedirs(os.path.join(wt_mem, "learnings"))
        with open(os.path.join(wt_mem, "learnings", "learnings.json"), "w", encoding="utf-8") as f:
            json.dump([learning("L1", "2026-08-01", "Worktree-Feedback")], f)
        p = run([wt_mem, "--project-root", os.path.join(tmp, "wt"), "--home", home], cwd=tmp)
        check("native path: a worktree store does not write the repo's MEMORY.md",
              p.returncode == 0 and "skipped" in p.stdout and not os.path.exists(main_path), p.stdout + p.stderr)
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = ""
        try:
            check("native path: git missing on PATH -> today's path",
                  mip.native_memory_md(os.path.join(tmp, "wt"), home).endswith(
                      re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(os.path.join(tmp, "wt"))) + os.sep + "memory" + os.sep + "MEMORY.md"))
        finally:
            os.environ["PATH"] = old


if __name__ == "__main__":
    sys.exit(main())

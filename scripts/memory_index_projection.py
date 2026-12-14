#!/usr/bin/env python3
"""E2: hub (learnings.json) -> managed block in Claude Code's native MEMORY.md.

MEMORY.md is the ONLY native-memory file Claude loads at session start, so
rule pointers + approved feedback rendered here are always present for Claude —
including source_agent=codex entries (that is the Codex->Claude half of the
bridge). Plain learnings are not rendered here since 6.0.0 (prelude / atlas
serve them; AGENTS.md keeps its own selection). Each entry is a short form
(~150 chars, line <= 200) behind its [id]; the full text stays in learnings.json.
Everything outside the markers (handwritten index lines) stays byte-identical.
learnings.json stays canonical; regenerate any time.

Usage:
  python memory_index_projection.py <mem-dir> --memory-md <path>
  python memory_index_projection.py <mem-dir> --project-root <dir> [--home <dir>]
  python memory_index_projection.py --print-native-dir <project-root> [--home <dir>]
Exit codes: 0 ok (also no-op) · 1 learnings.json unreadable · 2 usage error.

`--print-native-dir` is a separate, side-effect-free lookup: it prints the
native memory DIRECTORY (not the MEMORY.md file path) derived from the same
hashing rule as `native_memory_md()` and exits 0 — no learnings.json read, no
projection, no write.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# Load-limit rule (200 lines / 25 000 bytes) has one home: the native audit;
# the short-form rule (150 / 200 chars) one in projection_text (shared with AGENTS.md).
from native_memory_audit import count_lines, load_level
from projection_text import (BOM, POINTER, clean_text, gate_lookup, gated_pointer, anchor_ok, entry_line, pointer_line, pointer_overflow,
                             read_raw, select_pointers, with_eol)
from projection_text import UnterminatedBlock
from projection_text import strip_block as _strip_block

BEGIN = ("<!-- bridge:claude-native:begin — generiert von agentic-os "
         "memory_index_projection, NICHT von Hand editieren -->")
END = "<!-- bridge:claude-native:end -->"
BEGIN_PREFIX = "<!-- bridge:claude-native:begin"
HEADING = "## Bridge: Learnings + Feedback (learnings.json, kuratiert)"
CAP = 20
POINTER_CAP = 10   # rule pointers (kind "principle") shown first, D-021 (4)
CODEX_CAP = 3      # E14: codex tips (importance 2, fan-out) took half of the block
# MEMORY.md is loaded into every session: CAP bounds the count, projection_text the
# length. The native memory-index guard sees Write/Edit tool calls only, never this
# script — the line limit has to be enforced here.


def _repo_root(project_root):
    """6.2.0 (F11): the main checkout of the git repository project_root belongs to, or None.
    Claude Code: "The <project> path is derived from the git repository, so all worktrees and subdirectories
    within the same repo share one auto memory directory. Outside a git repo, the project root is used instead."
    (code.claude.com/docs/en/memory). The common dir is the main checkout's .git for every worktree."""
    git = shutil.which("git")
    if not git or not os.path.isdir(project_root):
        return None
    # an inherited GIT_DIR / GIT_COMMON_DIR / GIT_WORK_TREE would point rev-parse at another repo despite -C
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    try:
        p = subprocess.run([git, "-C", project_root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, timeout=5, encoding="utf-8", errors="replace", env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    common = p.stdout.strip()
    if p.returncode != 0 or not common or os.path.basename(os.path.normpath(common)) != ".git":
        return None
    return os.path.dirname(os.path.normpath(common))


def native_memory_md(project_root, home=None):
    """Same hashing rule as membrain/scripts/native_paths.py: every char outside
    [A-Za-z0-9] of the absolute project path becomes '-'. 6.2.0: the path is the git repository's main
    checkout when there is one (worktrees and subdirectories share it), else the project root."""
    return _native_md_for(_repo_root(project_root) or os.path.abspath(project_root), home)


def _native_md_for(base, home=None):
    home = home or os.path.expanduser("~")
    hashed = re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(base))
    return os.path.join(home, ".claude", "projects", hashed, "memory", "MEMORY.md")


def native_target(project_root, home=None):
    """-> (MEMORY.md path, foreign owner or None) from ONE git lookup (Codex round 2: owner check and target from
    the same result). The owner is the repo's main checkout when project_root is a worktree or a subdirectory of
    it: that MEMORY.md is the repo's one file, only the store at the main checkout writes the block there - a
    worktree's or subfolder's own store would replace it (Codex 28.11., finding 7). Before 6.2.0 such stores wrote
    into a folder Claude never loads, so skipping them loses nothing."""
    root = _repo_root(project_root)
    if root is None:
        return _native_md_for(os.path.abspath(project_root), home), None
    same = os.path.normcase(os.path.realpath(root)) == os.path.normcase(os.path.realpath(project_root))
    return _native_md_for(root, home), (None if same else root)


GLOBAL_CAP = 5
GLOBAL_HEADING = "Global (zentraler Store):"


def central_default():
    """The central store as identity_store resolves it, when it holds a learnings.json; else None."""
    import identity_store
    path, _ = identity_store.resolve_store(None, os.environ)
    return path if os.path.isfile(os.path.join(path, "learnings", "learnings.json")) else None


PROV = "codex:memory_summary:"


def _norm(text):
    from apply_wrapup import norm
    return norm(text or "")


def _prov(row):
    return {str(d) for d in (row.get("derived_from") or []) if str(d).startswith(PROV)}


def project_vetoes(project_mem):
    """(normalised texts, ingest provenance hashes, raw texts) of every row the project rejected - live or hidden."""
    try:
        with open(os.path.join(project_mem, "learnings", "learnings.json"), encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return set(), set(), []
    rows = data if isinstance(data, list) else data.get("learnings", []) if isinstance(data, dict) else []
    rejected = [r for r in rows if isinstance(r, dict) and r.get("bridge_status") == "rejected"]
    # text and summary of every rejected row (Codex round 5: the block prints the summary when there is one)
    raw = [str(r.get(k) or "") for r in rejected for k in ("text", "summary") if r.get(k)]
    return ({_norm(t) for t in raw}, {p for r in rejected for p in _prov(r)}, raw)


def _shown_texts(row):
    return [str(row.get(k) or "") for k in ("text", "summary") if row.get(k)]


def _vetoed(row, vetoed_text, vetoed_prov, vetoed_raw):
    """A central row a project veto covers: same normalised text or summary, same ingest provenance, or a rewording
    at Jaccard >= REJECTED_MIN (0.45) - the project ingest absorbed rewordings of a rejected tip at that threshold
    (Codex round 4). A wrong veto is cheap: the row only stays out of this project's block."""
    from apply_wrapup import _jaccard
    from ingest_codex_memory import REJECTED_MIN
    shown = _shown_texts(row)
    if any(_norm(t) in vetoed_text for t in shown) or vetoed_prov & _prov(row):
        return True
    return any(_jaccard(t, v) >= REJECTED_MIN for t in shown for v in vetoed_raw)


def load_global(central_mem, project_mem, shown_ids=()):
    """6.2.0: rows of the central store every project shows - live learnings tagged `vorliebe` whose source_agent is
    not "codex" (no codex rows, no rule class, not rejected or retired, not covered by a project veto); importance, then date,
    descending. [] when there is no central store. In the central store's own block only rows whose id the normal
    part does not already show (`shown_ids`). None when the central learnings.json exists but cannot be read or has
    no list of learnings: the caller rebuilds the block without the global section (Codex rounds 5 and 6)."""
    if not central_mem:
        return []
    import identity_store
    own = identity_store.same_store(central_mem, project_mem)
    path = os.path.join(central_mem, "learnings", "learnings.json")
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    rows = data if isinstance(data, list) else data.get("learnings", []) if isinstance(data, dict) else None
    if not isinstance(rows, list):  # Codex round 6: {"learnings": 42} is unreadable too
        return None
    vetoed_text, vetoed_prov, vetoed_raw = project_vetoes(project_mem)
    out = []
    for e in rows:
        if not isinstance(e, dict) or not _has_id(e) or e.get("superseded_by") or e.get("rule_class"):
            continue
        # Codex round 3: a central veto always wins, and a project's own veto (also on a hidden copy) keeps a
        # centrally approved twin out of that project's block - same text or same ingest provenance
        if e.get("bridge_status") in ("rejected", "retired"):
            continue
        if _vetoed(e, vetoed_text, vetoed_prov, vetoed_raw):
            continue
        tags = e.get("tags") if isinstance(e.get("tags"), list) else []
        # Codex round 6: only vorlieben go global. Codex feedback stays with its own project block (approved copies
        # are kept there), so a later central veto on a codex tip has no foreign blocks to go stale in. Known limit: a
        # vorliebe vetoed centrally later stays in other projects' blocks until their next projection (wrap-up).
        if "vorliebe" in tags and e.get("source_agent") != "codex" and not (own and str(e.get("id")) in shown_ids):
            out.append(e)
    out.sort(key=lambda e: (_imp(e), str(e.get("date", ""))), reverse=True)
    return out


def _has_id(e):
    """#10761: a row is addressable only with a real id (non-blank string or int). Without one,
    `str(e.get("id"))` turned every such row into the key "None": two rows collapsed into one by_id slot, the block
    printed `[None]`, and `home:None` was shown in the global section. Such rows are left out when reading;
    learnings.json keeps them untouched."""
    v = e.get("id")
    if isinstance(v, bool):
        return False
    if isinstance(v, float):
        return v == v  # any number except NaN (Codex 6.2.1: 1.5 was shown before the fix)
    return isinstance(v, int) or (isinstance(v, str) and bool(v.strip()))


def load_entries(mem_dir):
    """-> (pointers, approved) or None when learnings.json is unreadable. `pointers` is in render
    order (relevance, P3-A) and complete - the block shows the first POINTER_CAP; `approved` holds the
    approved feedback rows (6.0.0: nothing else is listed), already without the members of shown
    pointers. `shown()` is the exact rendered selection ("listed in MEMORY.md", not "all approved")."""
    path = os.path.join(mem_dir, "learnings", "learnings.json")
    if not os.path.isfile(path):
        return [], []
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"memory-index: learnings.json unreadable: {exc}", file=sys.stderr)
        return None
    live = [e for e in (data if isinstance(data, list) else data.get("learnings", []))
            if isinstance(e, dict) and not e.get("superseded_by")]
    entries = [e for e in live if _has_id(e)]
    # the gate and the pointer choice still see EVERY live row, as before #10761 (Codex 6.2.1 round 2):
    # a rule row with a blank id keeps gating its pointer, and the relevance order does not change.
    # Only what is LISTED needs a real id.
    by_id = {str(e.get("id")): e for e in live}
    # a pointer over an unreleased rule-class learning is not shown (gate, DCO #10057); the gate table
    # keeps every unreleased rule on its key (gate_lookup, shared with bridge_projection)
    gate_by_id = gate_lookup(live)
    pointers = [e for e in entries if e.get("kind") == "principle" and not gated_pointer(e, gate_by_id)]
    # fold only members of pointers that are actually SHOWN (Codex round 2); the cap goes by relevance (P3-A)
    shown, folded, _hidden = select_pointers(pointers, by_id, POINTER_CAP)
    pointers = shown + [p for p in pointers if p not in shown]
    # 6.0.0: only owner corrections (kind "feedback") sit beside the pointers; plain learnings (and rows
    # without a kind) reach Claude through the prelude / the atlas, AGENTS.md (bridge_projection) keeps them
    approved = [e for e in entries if e.get("kind") == "feedback"
                and e.get("bridge_status") == "approved" and str(e.get("id")) not in folded]
    # E14: importance before date (the 20 newest used to win, half of them codex tips)
    approved.sort(key=lambda e: (_imp(e), str(e.get("date", ""))), reverse=True)
    out, codex = [], 0
    for e in approved:
        if e.get("source_agent") == "codex":
            codex += 1
            if codex > CODEX_CAP:
                continue
        out.append(e)
    return pointers, out


def _imp(e):
    v = e.get("importance", 0)
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def load_approved(mem_dir):
    """Back-compat for callers that only need the listed entries."""
    loaded = load_entries(mem_dir)
    return None if loaded is None else loaded[1]


def shown(mem_dir):
    """The rows the block renders, in block order (pointers first), or None when learnings.json is
    unreadable. One selection for the projection and for measurements (erreichbarkeit_eval K3)."""
    loaded = load_entries(mem_dir)
    if loaded is None:
        return None
    pointers, approved = loaded
    return list(pointers[:POINTER_CAP]) + list(approved[:CAP])


def render_block(approved, pointers=(), global_rows=()):
    lines = [BEGIN, HEADING, POINTER]
    for p in list(pointers)[:POINTER_CAP]:
        members = [m for m in (p.get("derived_from") or []) if isinstance(m, str)]
        lines.append(pointer_line(p, len(members), anchor_ok(p.get("anchor"))))
    if len(pointers) > POINTER_CAP:
        lines.append(pointer_overflow(len(pointers) - POINTER_CAP))
    for e in approved[:CAP]:
        lines.append(entry_line(e))
    overflow = len(approved) - CAP
    if overflow > 0:
        lines.append(f"({overflow} weitere approved: .agent-memory/learnings/learnings.json)")
    global_rows = list(global_rows)
    if global_rows:
        lines.append(GLOBAL_HEADING)
        for e in global_rows[:GLOBAL_CAP]:
            lines.append(entry_line({**e, "id": f"home:{e.get('id')}"}))
        if len(global_rows) > GLOBAL_CAP:
            lines.append(f"({len(global_rows) - GLOBAL_CAP} weitere: ~/.agent-memory/learnings/learnings.json)")
    lines.append(END)
    return "\n".join(lines) + "\n"


def strip_block(text):
    """Remove the managed block (shared rule in projection_text). A block at the
    START also takes the one separator line the projection put after it."""
    if text.split("\n", 1)[0].startswith(BEGIN_PREFIX):
        _strip_block(text, BEGIN_PREFIX, END)  # the shared rule decides first: raises on an unclosed block
        lines = text.split("\n")
        end = next((i for i, line in enumerate(lines) if line.strip() == END), None)
        if end is not None:
            rest = lines[end + 1:]
            if rest and rest[0].strip() == "":
                rest = rest[1:]
            return "\n".join(rest)
    return _strip_block(text, BEGIN_PREFIX, END)


def assemble_top(bom, base, block, eol):
    """BOM + block + one separator + the untouched rest (E14: Claude Code loads the
    first 200 lines / 25 000 bytes, so the block must never be the part cut off)."""
    out = with_eol(block, eol)
    if base:
        out += eol + base
    return (BOM if bom else "") + out


def load_report(text):
    """Load share of the MEMORY.md as written -> (suffix for the status line, warning|None).
    Since 5.4.0 the block sits at the START; a truncated file now loses hand lines."""
    data = text.encode("utf-8")
    pct, limit, level = load_level(len(data), count_lines(data))
    warning = None
    if level == "truncated":
        warning = (f"memory-index: WARNUNG MEMORY.md liegt bei {pct} % der Ladegrenze "
                   f"(200 Zeilen / 25 000 Bytes, Engpass {limit}) — die letzten Index-Zeilen "
                   f"werden nicht geladen; handgeschriebene Index-Zeilen kuerzen")
    return f" · Ladegrenze {pct} % {limit} ({level})", warning


def write_atomic(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    # mkstemp, not path + ".tmp" (5.3.0): two runs at once shared one temp
    # file name and could publish each other's half-written text.
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv):
    if argv[:1] == ["--print-native-dir"]:
        home = argv[argv.index("--home") + 1] if "--home" in argv else None
        print(os.path.dirname(native_memory_md(argv[1], home)))
        return 0
    ap = argparse.ArgumentParser(prog="memory_index_projection.py")
    ap.add_argument("mem_dir")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--memory-md")
    g.add_argument("--project-root")
    ap.add_argument("--home")
    ap.add_argument("--central", default=None,
                    help="6.2.0: central store for the global section (default: $AGENTIC_OS_IDENTITY_STORE or "
                         "~/.agent-memory, when it holds a learnings.json)")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    target = a.memory_md
    if not target:
        target, owner = native_target(a.project_root, a.home)
        if owner is not None:
            print(f"memory-index: skipped - {a.project_root} is a worktree or subfolder of {owner}; "
                  "that repo's MEMORY.md belongs to the store at its main checkout")
            return 0

    loaded = load_entries(a.mem_dir)
    if loaded is None:
        return 1
    pointers, approved = loaded
    central = a.central or central_default()
    shown_ids = {str(e.get("id")) for e in list(pointers[:POINTER_CAP]) + list(approved[:CAP])}
    global_rows = load_global(central, a.mem_dir, shown_ids)
    if global_rows is None:
        # Codex round 5: an old block could show a tip vetoed since - rebuild without the unverifiable section
        print(f"memory-index: WARNUNG zentraler Store {central} unlesbar - Block ohne Global-Abschnitt")
        global_rows = []
    exists = os.path.isfile(target)
    bom, current, eol = read_raw(target) if exists else (False, "", "\n")
    on_disk = (BOM if bom else "") + current

    try:
        if not approved and not pointers and not global_rows:
            if exists and BEGIN_PREFIX in current:
                stripped = (BOM if bom else "") + strip_block(current)
                write_atomic(target, stripped)
                load, warning = load_report(stripped)
                print(f"memory-index: no pointers and no feedback — block removed from {target}{load}")
            else:
                load, warning = load_report(on_disk) if exists else ("", None)
                print(f"memory-index: no pointers and no feedback, nothing to do{load}")
            if warning:
                print(warning)
            return 0

        new = assemble_top(bom, strip_block(current) if exists else "", clean_text(render_block(approved, pointers, global_rows)),
                           eol)
    except UnterminatedBlock:
        # Refuse before the first byte: the file stays exactly as it is.
        print(f"memory-index: unterminated managed block in {target}, file left untouched")
        return 3
    load, warning = load_report(new)
    if exists and new == on_disk:
        print(f"memory-index: {len(pointers)} pointers, {len(approved)} feedback, {len(global_rows)} global — block up to date{load}")
    else:
        write_atomic(target, new)
        cap = f" (capped at {CAP})" if len(approved) > CAP else ""
        print(f"memory-index: {len(pointers)} pointers, {len(approved)} feedback, {len(global_rows)} global -> {target}{cap}{load}")
    if warning:
        print(warning)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Short-form text for the learnings projections (MEMORY.md and AGENTS.md).

Both blocks are loaded into every session of their agent (Claude Code reads
MEMORY.md, Codex reads AGENTS.md), so an entry is a short form behind its [id];
the full text stays in learnings.json. One home for the rule, so the two
projections cannot drift apart.
"""

import json
import os

SUMMARY_CHARS = 150
LINE_LIMIT = 200
ELLIPSIS = "…"
POINTER = "Kurzfassungen — Volltext per ID: .agent-memory/learnings/learnings.json"


BOM = "﻿"


def read_raw(path):
    """-> (bom, body exactly as on disk minus the BOM, eol for NEW lines).
    Projections never touch bytes outside their block: the rest of the file keeps
    its own line endings (even mixed ones), only the rendered block takes the
    file's style - CRLF as soon as one CRLF exists (handoff.py rule since 5.1.2).
    The BOM is split off so a block right at the start is still recognised."""
    with open(path, "r", encoding="utf-8", newline="") as f:
        raw = f.read()
    bom = raw.startswith(BOM)
    body = raw[1:] if bom else raw
    return bom, body, ("\r\n" if "\r\n" in body else "\n")


def clean_text(text):
    """Text that UTF-8 cannot encode (a lone surrogate from a hand-edited store) becomes '?' instead
    of aborting the projection before the write (Codex 6.2.1 round 6)."""
    return text.encode("utf-8", "replace").decode("utf-8")


def with_eol(text, eol):
    return text.replace("\n", eol) if eol != "\n" else text


def _ends_with_blank_line(text):
    return text.endswith("\n\n") or text.endswith("\n\r\n")


class UnterminatedBlock(ValueError):
    """A managed block opens but its end marker never comes."""


def strip_block(text, begin_prefix, end):
    """Remove a managed block; every other line keeps its bytes. Trailing blank
    lines left behind are trimmed - that is the separator the projection itself
    inserted before the block, for LF and CRLF alike (otherwise a CRLF file would
    grow one blank line per run). Returns text unchanged if no block exists.
    Raises UnterminatedBlock if the block is still open at the end of the text:
    cutting to the end of the file would destroy everything below the begin line.
    A second begin marker inside an open block means the first block never closed
    (the end marker that follows belongs to the second one), so it raises as well:
    taking it as the first block's end would swallow the foreign lines between."""
    out, inside, found, after, cut = [], False, False, False, 0
    for line in text.split("\n"):
        if inside and line.startswith(begin_prefix):
            raise UnterminatedBlock(begin_prefix)
        if not inside and line.startswith(begin_prefix):
            inside, found = True, True
            continue
        if inside:
            if line.strip() == end:
                inside = False
                cut = len(out)
            continue
        if found and line.strip():
            after = True
        out.append(line)
    if inside:
        raise UnterminatedBlock(begin_prefix)
    if not found:
        return text
    if after:
        # Block in the MIDDLE (a session appended lines below it): only the one
        # separator line the projection put before it goes; everything else -
        # including blank lines at the very end - keeps its bytes (Codex round 2).
        if cut and out[cut - 1].strip() == "":
            del out[cut - 1]
        return "\n".join(out)
    result = "\n".join(out)
    while _ends_with_blank_line(result):
        result = result[:-2] if result.endswith("\r\n") else result[:-1]
    return result


def assemble(bom, base, block, eol):
    """Existing content (raw) + separator + block, with the BOM put back."""
    if base and not base.endswith("\n"):
        base += eol
    return (BOM if bom else "") + base + (eol if base else "") + with_eol(block, eol)


def shorten(text, limit):
    """Whitespace-collapsed text, cut to <= limit chars at a word boundary + ellipsis."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    head = text[:limit - len(ELLIPSIS)]
    cut = head.rfind(" ")
    if cut > 0:
        head = head[:cut]
    return head.rstrip(" ,;:-—") + ELLIPSIS


def bounded_line(prefix, text, limit=SUMMARY_CHARS):
    """prefix + short form of text; the whole line never exceeds LINE_LIMIT."""
    room = max(LINE_LIMIT - len(prefix), len(ELLIPSIS))
    line = prefix + shorten(text, min(limit, room))
    # an absurdly long id/date alone could still exceed the limit: hard cap
    return line if len(line) <= LINE_LIMIT else line[:LINE_LIMIT - len(ELLIPSIS)] + ELLIPSIS


def entry_line(e):
    """'- [id] (date[, codex]) short form' for one learnings.json entry. An
    author-written `summary` (wrap-up, optional) wins over cutting the full text,
    whose first 150 chars are often context rather than the conclusion."""
    src = ", codex" if e.get("source_agent", "claude") == "codex" else ""
    summary = e.get("summary")
    text = summary if isinstance(summary, str) and summary.strip() else e.get("text")
    return bounded_line(f"- [{e.get('id')}] ({e.get('date')}{src}) ", text)


# ---------------------------------------------------------------- pointers (5.4.0)
# A principle pointer (kind "principle", D-021 (4)) names a rule that lives in a
# rule file or wiki page - the wording stays there, the store only points at it.
# `anchor` = "<path>[#<heading>|#^<block-id>]"; ~ is expanded.
ANCHOR_LOST = " (Anker fehlt — prüfen)"


def split_anchor(anchor):
    """-> (path, fragment). A '#' only counts as fragment marker when what follows
    it is no path (Windows paths and file names may contain '#')."""
    anchor = str(anchor or "").strip()
    if os.path.isfile(os.path.expanduser(anchor)):
        return os.path.expanduser(anchor), ""  # a file name may itself contain '#'
    if "#" in anchor:
        head, frag = anchor.rsplit("#", 1)
        if "/" not in frag and "\\" not in frag:
            return os.path.expanduser(head), frag.strip()
    return os.path.expanduser(anchor), ""


def anchor_ok(anchor):
    """True when the file exists and, if a fragment is given, the file holds it:
    '^id' as an Obsidian block id, otherwise as a markdown heading text."""
    path, frag = split_anchor(anchor)
    if not path or not os.path.isfile(path):
        return False
    if not frag:
        return True
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return False
    if frag.startswith("^"):
        return any(line.rstrip().endswith(frag) for line in text.splitlines())
    want = frag.strip().lower()
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#") and s.lstrip("#").strip().lower() == want:
            return True
    return False


def pointer_members(ptr):
    """The members of a pointer as ONE reading for gate, choice and output: a missing or null
    derived_from is no members, a list of strings is the members; any other form (a bare string,
    a number, false, an object, a list holding a non-string) returns None, and the gate hides such
    a pointer (Codex 6.2.1 rounds 7-8). apply_wrapup writes only lists of strings."""
    der = ptr.get("derived_from")
    if der is None:
        return []
    if isinstance(der, list) and all(isinstance(m, str) for m in der):
        return list(der)
    return None


def gate_lookup(rows):
    """id -> row for the gate. str() lets ids collide (None/"None", 1/"1"): the last row wins as in
    the pointer choice, but an unreleased rule-class row always holds its key, so no later row under
    the same key can hide it (Codex 6.2.1 rounds 3-4 and 8). Used by both projections."""
    table = {str(e.get("id")): e for e in rows if isinstance(e, dict)}
    for e in rows:
        if not isinstance(e, dict) or e.get("rule_class") is not True:
            continue
        rel = e.get("release")
        if (rel.get("status") if isinstance(rel, dict) else None) != "released":
            table[str(e.get("id"))] = e
    return table


def gated_pointer(ptr, by_id):
    """True when a pointer folds a LOCAL rule-class learning the owner has not released.

    The rule-class gate (DCO #9869, F4) must hold for a principle pointer too: a pointer
    is approved when it is written, so without this a rule could reach AGENTS.md /
    MEMORY.md through the `principles` section without second-model explanation and
    owner release (DCO #10057 (1)). `apply_wrapup.validate_principles` refuses such a
    plan; this guard catches rows written by hand or released-then-rejected later."""
    members = pointer_members(ptr)
    if members is None:
        return True   # a derived_from the gate cannot read hides the pointer (fail closed)
    for m in members:
        row = by_id.get(m)
        rel = row.get("release") if isinstance(row, dict) else None
        # a malformed release (not an object) counts as not released instead of aborting
        if (isinstance(row, dict) and row.get("rule_class") is True
                and (rel.get("status") if isinstance(rel, dict) else None) != "released"):
            return True
    return False


def local_config():
    """~/.claude/agentic-os.local.json as a dict ({} when missing or unreadable). Resolved at call
    time, never at import: tests redirect the home per process (tests/_isolated_home.py)."""
    path = os.path.join(os.path.expanduser("~"), ".claude", "agentic-os.local.json")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def always_loaded_files():
    """Rule files every session loads anyway: the user CLAUDE.md, plus `always_loaded` from the local
    config (paths stay out of the code - export hygiene). A pointer into one of them repeats a rule the
    agent already has in context."""
    paths = ["~/.claude/CLAUDE.md"] + [p for p in (local_config().get("always_loaded") or []) if isinstance(p, str)]
    return {os.path.normcase(os.path.abspath(os.path.expanduser(p))) for p in paths}


def is_always_loaded(ptr, files=None):
    path, _frag = split_anchor(ptr.get("anchor"))
    if not path:
        return False
    return os.path.normcase(os.path.abspath(path)) in (always_loaded_files() if files is None else files)


def select_pointers(pointers, by_id, cap, files=None):
    """-> (shown, folded ids, hidden count). P3-A: the cap goes by relevance - live members, then the
    newest member - not by (importance, date), which every pointer ties on. A pointer into an
    always-loaded rule file ranks last; when the cap leaves it out, its members still stay folded
    (silently), because the rule itself is in context anyway. Members of any other pointer that is not
    shown stay visible as plain entries - a pointer must never hide what it does not show."""
    files = always_loaded_files() if files is None else files

    def members(p):
        return [m for m in (p.get("derived_from") or []) if isinstance(m, str)]

    def rank(p):
        live = [by_id[m] for m in members(p) if isinstance(by_id.get(m), dict) and not by_id[m].get("superseded_by")]
        newest = max((str(r.get("date") or "") for r in live), default="")
        return (not is_always_loaded(p, files), len(live), newest, str(p.get("date") or ""), str(p.get("id")))

    ordered = sorted(pointers, key=rank, reverse=True)
    shown = ordered[:cap]
    folded = {m for p in shown for m in members(p)}
    folded |= {m for p in ordered[cap:] if is_always_loaded(p, files) for m in members(p)}
    return shown, folded, len(ordered) - len(shown)


def pointer_overflow(hidden):
    return f"({hidden} weitere Regel-Zeiger: .agent-memory/learnings/learnings.json)"


def anchor_display(anchor):
    """Short form for the projection: file name plus fragment."""
    path, frag = split_anchor(anchor)
    name = os.path.basename(path) or str(anchor)
    return f"{name}#{frag}" if frag else name


def pointer_line(e, folded=0, ok=True):
    """'- [id] ★ summary → file#rule (+n Belege)[ (Anker fehlt — prüfen)]'. The
    tail is never cut - only the summary gives way to the line limit."""
    tail = f" → {anchor_display(e.get('anchor'))}"
    if folded:
        tail += f" (+{folded} Beleg{'' if folded == 1 else 'e'})"
    if not ok:
        tail += ANCHOR_LOST
    prefix = f"- [{e.get('id')}] ★ "
    room = max(LINE_LIMIT - len(prefix) - len(tail), 20)
    text = e.get("summary") or e.get("text")
    line = prefix + shorten(text, min(SUMMARY_CHARS, room)) + tail
    # an absurdly long anchor can still overflow: hard cap, like bounded_line
    return line if len(line) <= LINE_LIMIT else line[:LINE_LIMIT - len(ELLIPSIS)] + ELLIPSIS

#!/usr/bin/env python3
"""apply_wrapup.py — single-pass batch writer for the wrap-up skill.

WHY THIS EXISTS
---------------
A measured wrap-up run (2026-07-20) took 28 API calls, 11.8M
cache-read + 1.38M cache-write tokens, but only 39k output tokens. 94% of the
cost was context transport, 6% was thinking.

The model is stateless, so every call resends the entire conversation. Cost is
therefore the SUM of context length over calls, not context length once - each
extra turn buys another full resend. The prompt cache makes a resend ~10x
cheaper, which is why the number is $15 and not ~$60; it dampens the problem
rather than removing it.

COUNTING CAVEAT (this was measured wrong on the first pass, 2026-07-27):
`usage` is reported per API response, but the transcript writes one record per
content block (text / thinking / tool_use), each carrying the same usage
object. Summing over assistant RECORDS overcounts by ~2.8x. Deduplicate by
`message.id` before adding anything up.

This script collapses all of wrap-up's file mutations into ONE call: the model
emits a single write plan, this script applies it and returns the resulting
tallies. Turn count for the write phase drops from ~40 to ~2.

Second benefit: the returned counts are computed from the files actually
written, so the report lines carry measured numbers instead of a model
self-report (see the verify-subagent-tallies rule).

WHAT IT DOES NOT DO
-------------------
No judgment. Deduplication beyond exact-text matching, learning importance,
what counts as ONE iteration or as a decision of record, which learning a
Pflegelauf supersedes — all of that stays with the model and arrives via the plan.
This script only applies deterministic rules that are already written down in
skills/wrap-up/SKILL.md.

OWNERSHIP (widened in T-015, not loosened)
------------------------------------------
Since the delegation rebuild the script also writes iteration-log.md
and decisions.json, because wrap-up no longer injects the
iteration-logger / context-keeper skill bodies just to have those files
written (a skill invocation triggered a full prefix-cache rewrite in 41% of
measured cases, L34). Ownership moved rather than disappeared: those files are
reachable ONLY through their named applier (see APPLIER_OWNED), so the generic
write path still refuses them. patterns.json/patterns.md and errors.json (data of the
pattern and error mechanics removed in 6.0.0) stay refused here: the files stay, nothing
writes them; soul.md is never written.
Since P1/B2 the identity files (user.md, user-changelog.json, user-candidates.json) are
owned the same way - applier "identity": encoding corrections and the plan sections
`user_md_supersede`, `user_md_retire` and `identity_expire` are the only ways in.

OLD PLAN SECTIONS (6.0.0)
-------------------------
The identity harvest (`user_candidates`: queue growth and promotion into user.md)
and the error log (`errors` inside an iteration) are gone. A plan that still
carries them is not refused: the sections are ignored, nothing is written for
them, and `tally.ignored_sections` names them (sorted, without duplicates).

PFLEGELAUF (6.0.0)
------------------
`learning_updates` is the write path of the maintenance run: it sets or clears
`superseded_by` or sets `review_after` on a learning, never its text, and logs
each change in the row's `update_log` ({date, reason, by, field, old, new}).
`obsolete: true` (verdict "gegenstandslos": the mechanism is gone, no successor)
sets `superseded_by = obsolete:pflegelauf-<plan date>`. A rule-class learning, a pointer row and
a pointer member are refused (no protection is loosened by the run; those keep
`principle_retire` and the rule-class gate). `pflegelauf_stamp: true` writes
working/pflegelauf.json = {date, id_keys, zaehlung}, the counter base of the trigger.

IDENTITY QUALITY (P1/B2, design 2026-10-27)
-------------------------------------------
- `user_md_supersede` replaces one user.md line losslessly, changelog entry first;
  `user_md_retire` removes one. Both need a literal `quote` that
  scripts/identity_quote.py finds in ONE genuine user message of the session transcript
  (read-only; --transcript or <HOME>/.claude/projects/*/<session-id>.jsonl).
- Every owner-facing proposal (bridge_decisions, rule_explanations, user_md_supersede) carries
  `plain` - plain German, 1..600 characters; a missing or longer one rejects the whole plan.

USAGE
-----
    python scripts/apply_wrapup.py .agent-memory --session-id <sid> < plan.json
    python scripts/apply_wrapup.py .agent-memory --session-id <sid> --dry-run < plan.json
    python scripts/apply_wrapup.py .agent-memory --session-id <sid> --transcript <session.jsonl> < plan.json

Plan schema: skills/wrap-up/references/wrapup-schemas.md §Write plan.

Exit codes:
  0 = applied
  1 = usage error (bad arguments, memory dir missing) - nothing attempted
  2 = plan rejected OR IO failure mid-run - the run stopped before
      consolidation, so the marker is absent and dirty flags stay set

A programming error (TypeError and friends) is deliberately NOT caught: it
must crash loudly rather than be reported as a well-formed failure.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import difflib
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata

# Files no path in this script may ever touch.
FORBIDDEN = {
    "patterns/patterns.json",         # data of the removed pattern mechanics: kept, never written
    "patterns/patterns.md",
    "iterations/errors.json",         # data of the removed error log (6.0.0): kept, never written
    "identity/soul.md",               # read-only history since 5.11.0: never written
}

# Files that carry their own deterministic ruleset. Since T-015 the wrap-up run
# no longer injects the iteration-logger / context-keeper skill bodies to get
# them written - the rules live here instead. The ownership is NOT dropped, it
# moves: each file is reachable ONLY through the applier named below, so the
# generic write path still cannot touch it (a hard bug, not a warning).
APPLIER_OWNED = {
    "iterations/iteration-log.md":   "iterations",
    "working/current-session.json":  "iterations",
    "context/decisions.json":        "decisions",
    # 5.3.0: the generic path could overwrite the whole store with any plan-
    # supplied content; now only the learnings applier reaches it.
    "learnings/learnings.json":      "learnings",
    # P1/B2: the identity pipeline has one writer too. user.md and its audit log change only
    # through the encoding corrections, user_md_supersede and user_md_retire - all of them
    # `identity`; the queue file itself (identity_expire) belongs to the same applier.
    "identity/user.md":              "identity",
    "identity/user-changelog.json":  "identity",
    "working/user-candidates.json":  "identity",
    # P2: the same files in the central store (identity_store.PROFILE_*), plus the briefing projection
    "identity/profile.md":              "identity",
    "identity/profile-changelog.json":  "identity",
    "identity/profile-candidates.json": "identity",
    "identity/briefing-lines.txt":      "identity",
    "identity/profile-briefing.txt":    "identity",
    # 6.0.0: the Pflegelauf stamp (date + id_keys of learnings.json), the counter base of the trigger
    "working/pflegelauf.json":          "learning_updates",
}
_FORBIDDEN_CI = {k.lower() for k in FORBIDDEN}
_OWNED_CI = {k.lower(): v for k, v in APPLIER_OWNED.items()}

SUMMARY_MAX_LINES = 30
REVIEW_AFTER_DAYS = 90
# Step 3a in code (5.3.0): token Jaccard >= DUP_MIN to any live learning is a
# duplicate - the rule the skill text always stated, now applied without the
# model reading the whole learnings.json. NEAR_MIN..DUP_MIN goes back to the
# model as near_duplicates for its own verdict (plan field `duplicate_of`).
DUP_MIN = 0.6
NEAR_MIN = 0.2
NEAR_TOP = 3
DERIVED_MAX = 30
SUPERSEDE_PREFIXES = ("fixed:", "obsolete:", "moved:", "codex:")
# One home for the 150: the projections' short-form rule. The own dir goes on the
# path because callers also load this file by path (importlib), not only as a script.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from projection_text import SUMMARY_CHARS as SUMMARY_MAX  # noqa: E402
from projection_text import anchor_ok, local_config, split_anchor  # noqa: E402
import store_lock  # noqa: E402
from reentry_check import CLOSED_TASK_STATUSES  # noqa: E402
import store_snapshot  # noqa: E402
import harvest_state  # noqa: E402
import identity_quote  # noqa: E402
import identity_store  # noqa: E402
import learning_count  # noqa: E402
import identity_briefing  # noqa: E402
from identity_briefing import is_placeholder_line  # noqa: E402,F401  (one home for the placeholder rule)


class PlanError(Exception):
    """Plan is malformed - nothing gets written."""


# ---------------------------------------------------------------- io helpers

def canon(rel: str) -> str:
    """Reduce a memory-relative path to the form the ownership tables use.

    Without this the guard compares raw strings: "iterations/../iterations/
    iteration-log.md" is not in APPLIER_OWNED, yet resolves to a protected file -
    a verified bypass of the generic writer (Codex review of 1e5c504). Any
    path that leaves the memory dir is refused outright.
    """
    norm = os.path.normpath(rel.replace("\\", "/")).replace("\\", "/")
    if norm.startswith("../") or norm == ".." or os.path.isabs(norm):
        raise PlanError(f"refusing to write {rel}: path escapes the memory dir")
    return norm


def _p(mem: str, rel: str, via: str | None = None) -> str:
    key = canon(rel)
    # Case-folded lookup: Windows resolves "Learnings/Learnings.json" to the
    # protected file, so a case variant must not pass the guard (5.3.0).
    if key.lower() in _FORBIDDEN_CI:
        raise PlanError(f"refusing to write {key}: owned by another script")
    owner = _OWNED_CI.get(key.lower())
    if owner and owner != via:
        raise PlanError(f"refusing to write {key}: only the '{owner}' applier may touch it")
    return os.path.join(mem, key)


def load_json(mem: str, rel: str, default, via: str | None = None):
    """Read a store file. Missing -> default. Unreadable -> PlanError, and the
    file stays exactly as it is.

    5.2.1: the former quarantine contract renamed an unreadable file
    to .corrupt.bak - even on --dry-run - and the run then wrote a store holding
    only the new rows, ids restarting at L1, exit 0, no warning. A UTF-8 BOM
    (PowerShell `Set-Content -Encoding utf8`) was enough to trigger it. A BOM is
    now simply accepted; the next write drops it. Repairing a really broken file
    is an owner step (/agentic-os:maintain Step 4), never a side effect of a
    wrap-up. `via` stays in the signature for call-site symmetry: reading needs
    no ownership, and this function no longer mutates anything.
    """
    path = os.path.join(mem, rel)
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise PlanError(f"{rel} is not valid JSON ({e}) - nothing was written; "
                        f"repair it or run /agentic-os:maintain (Step 4)")


# Every JSON store file an applier reads, with the top-level type the appliers
# expect. main() checks them all BEFORE the first write: the appliers run in
# sequence, so a problem found by a later applier would otherwise leave the
# iterations and decisions of the same plan already written. The candidate queue is
# frozen data since 6.0.0: preflight_readable checks it only for a plan that reads it.
STORE_JSON = {
    "working/current-session.json": dict,
    "context/decisions.json": list, "learnings/learnings.json": list,
    "identity/user-changelog.json": list,
    "context/open-tasks.json": list,
}


def _check_utf8(mem: str, rel: str) -> None:
    path = os.path.join(mem, rel)
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            fh.read()
    except UnicodeDecodeError as e:
        raise PlanError(f"{rel} is not UTF-8 ({e}) - nothing was written; repair the encoding")


def read_dirty_file(mem: str, name: str):
    """Strict read of one working/dirty-*.json: un-readable evidence stops the run -
    a marker written over a corrupt dirty file would destroy the only record that
    work was left un-consolidated (Codex review of 1e5c504)."""
    try:
        with open(os.path.join(mem, "working", name), encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise PlanError(
            f"working/{name} is unreadable ({e}); refusing to consolidate over "
            f"un-consolidated work - fix or remove the file and re-run") from e


def preflight_readable(mem: str, plan: dict | None = None, paths=None) -> None:
    """Everything this plan will read must be readable before the first byte is
    written (5.2.1 review): live stores incl. their top-level type, the archives of
    every family that gets a new id, the text files the plan appends to, and the
    dirty files a consolidating plan consumes. Only what the plan needs - a broken
    learnings archive must not block a summary-only run."""
    plan = plan or {}
    paths = _id_paths(mem, paths)
    missing = object()  # a file holding JSON null exists - it must not pass as "missing"
    checks = [(mem, rel, kind) for rel, kind in STORE_JSON.items()]
    if plan_reads_queue(plan):
        checks.append((paths.root, paths.queue, list))
    if paths.central and plan_touches_identity(plan):
        # P2: the central changelog is read instead of the project's; a broken one stops the run here (no silent
        # fallback to the project files). 6.0.2: the central queue only for a plan that reads it - user_md_supersede
        # looks up a legacy line's new id there (_migrated_id); user_md_retire never reads it.
        checks.append((paths.root, paths.changelog, list))
        if plan.get("user_md_supersede"):
            checks.append((paths.root, paths.queue, list))
    for root, rel, kind in checks:
        data = load_json(root, rel, missing)
        if data is not missing and not isinstance(data, kind):
            raise PlanError(f"{rel} holds a JSON {type(data).__name__} at top level, expected "
                            f"a {kind.__name__} - nothing was written; repair it or run "
                            f"/agentic-os:maintain (Step 4)")
    spec = plan.get("open_tasks") or {}
    if plan.get("iterations"):
        _check_utf8(mem, "iterations/iteration-log.md")
    if plan.get("decisions"):
        archived_rows(mem, "context/decisions.json")
    if plan.get("learnings") or plan.get("principles") or plan.get("principle_retire"):
        archived_rows(mem, "learnings/learnings.json")
    if spec.get("add"):
        archived_rows(mem, "context/open-tasks.json")
    if plan_touches_identity(plan):  # same condition, and a malformed corrections section reaches its validator
        _check_utf8(paths.root, paths.md)
    if plan.get("soul_candidates"):
        _check_utf8(mem, "identity/soul-candidates.md")
    if plan.get("consolidate"):
        work = os.path.join(mem, "working")
        if os.path.isdir(work):
            for name in sorted(os.listdir(work)):
                if name.startswith("dirty-") and name.endswith(".json"):
                    read_dirty_file(mem, name)


def archived_rows(mem: str, rel: str) -> list:
    """Rows of the archive siblings of a store file - used ONLY to reserve ids.

    maintain moved rows to `{stem}-archive-*.json` (also `{stem}-archive.json` and
    the misnamed `{name}-archive-*.json`). Re-issuing an archived id makes two
    records share one id as soon as the archive is restored, and the Atlas rebuild
    aborts on duplicate ids. An unreadable archive raises: then the ids cannot be
    guaranteed unique.
    """
    folder, name = os.path.split(os.path.join(mem, rel))
    stem = os.path.splitext(name)[0]
    rows: list = []
    if not os.path.isdir(folder):
        return rows
    for fn in sorted(os.listdir(folder)):
        if fn == name or not fn.endswith(".json"):
            continue
        if not (fn.startswith(stem + "-archive") or fn.startswith(name + "-archive")):
            continue
        try:
            with open(os.path.join(folder, fn), encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            raise PlanError(f"archive {fn} is unreadable ({e}) - cannot reserve its ids")
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), [])
        if isinstance(data, list):
            rows.extend(r for r in data if isinstance(r, dict))
    return rows


def write_atomic(mem: str, rel: str, text: str, dry: bool, touched: list,
                 via: str | None = None) -> None:
    path = _p(mem, rel, via)
    touched.append(rel)
    if dry:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(mem: str, rel: str, data, dry: bool, touched: list,
               via: str | None = None) -> None:
    write_atomic(mem, rel, json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                 dry, touched, via)


def next_id(rows, prefix_arg: str, pad: int = 0, reserved=()) -> str:
    """Continue the id sequence that is ACTUALLY on disk.

    The arguments are only a fallback for an empty store. The real files drifted
    away from their documented templates long ago (drift audit 2026-07-27:
    decisions.json carries "D-008" where the template promised "D{n}"). Assuming the template
    would silently fork the sequence into two parallel id families, so the shape
    is derived from the data: pick the most common prefix, continue its highest
    number, keep its zero padding. A single foreign id (patterns.json holds one
    "G-pattern-005" among "P0nn") loses the vote instead of hijacking the format.
    """
    pat = re.compile(r"^(.*?)(\d+)$")
    groups: dict = {}
    for r in rows:
        m = pat.match(str(r.get("id", "")))
        if not m:
            continue
        digits = m.group(2)
        g = groups.setdefault(m.group(1), {"count": 0, "hi": 0, "pad": 0})
        g["count"] += 1
        g["hi"] = max(g["hi"], int(digits))
        g["pad"] = max(g["pad"], len(digits) if len(digits) > 1 else 0)
    if not groups:
        prefix, hi = prefix_arg, 0
    else:
        # Tie-break on the caller's canonical prefix: with one "D-001" and one
        # "G-900" the counts are equal and the higher number would win, handing
        # the sequence to the outlier - the exact opposite of the promise
        # (Codex review of 1e5c504).
        prefix = max(groups, key=lambda k: (groups[k]["count"], k == prefix_arg, groups[k]["hi"]))
        pad, hi = groups[prefix]["pad"], groups[prefix]["hi"]
    # Reserved rows (archives) only raise the number inside the chosen family -
    # they never vote on the family itself, so an archive full of an older id
    # style ("E1".."E25") cannot fork the live sequence ("err-0nn").
    for r in reserved:
        m = pat.match(str(r.get("id", "")))
        if m and m.group(1) == prefix:
            hi = max(hi, int(m.group(2)))
    n = hi + 1
    return f"{prefix}{n:0{pad}d}" if pad else f"{prefix}{n}"


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


# ------------------------------------------------------- mojibake (DCO #9393)
# UTF-8 text that was read as cp1252 ("Fünf" -> "FÃ¼nf") is the one text damage the
# stores actually showed. Detection and repair are deterministic, so the correction
# path can be fed by a script instead of by retyped text.
# Code points a cp1252 decode produces for the continuation bytes 0x80..0xBF (written as numbers:
# the characters themselves are invisible or look like noise in an editor).
_CONT_CODES = (list(range(0x80, 0xC0)) + [0x152, 0x153, 0x160, 0x161, 0x178, 0x17D, 0x17E, 0x192, 0x2C6, 0x2DC,
                0x2013, 0x2014, 0x2018, 0x2019, 0x201A, 0x201C, 0x201D, 0x201E, 0x2020, 0x2021, 0x2022,
                0x2026, 0x2030, 0x2039, 0x203A, 0x20AC, 0x2122])
_MOJI_RUN = re.compile("[" + chr(0xC2) + "-" + chr(0xF4) + "][" + "".join(re.escape(chr(c)) for c in _CONT_CODES) + "]{1,3}")


def _cp1252_bytes(text: str) -> bytes:
    out = bytearray()
    for ch in text:
        try:
            out += ch.encode("cp1252")
        except UnicodeEncodeError:
            if ord(ch) >= 256:
                raise
            out.append(ord(ch))  # the five bytes cp1252 leaves undefined (0x81 ...)
    return bytes(out)


def repair_mojibake(text: str) -> str:
    """Undo UTF-8-read-as-cp1252 run by run; undamaged text is a fixpoint."""
    def fix(m):
        run = m.group(0)
        for k in range(len(run), 0, -1):  # longest decodable prefix, rest stays as it is
            try:
                return _cp1252_bytes(run[:k]).decode("utf-8") + run[k:]
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
        return run
    return _MOJI_RUN.sub(fix, text)


def looks_mojibake(text) -> bool:
    return isinstance(text, str) and repair_mojibake(text) != text


def _is_iso_date(value) -> bool:
    try:
        _dt.date.fromisoformat(str(value)[:10])
        return True
    except ValueError:
        return False


def field_errors(row: dict) -> list:
    """Shape rules for a learning row this script WRITES (5.3.0).

    Only written or changed rows are checked; the legacy store is reported by
    --lint and never blocks - four stores hold None or float importance today,
    and a whole-store gate would lock every one of them out of wrap-up.
    """
    errs = []
    imp = row.get("importance")
    if isinstance(imp, bool) or not isinstance(imp, int) or not 1 <= imp <= 5:
        errs.append(f"importance {imp!r} is not an int 1..5")
    if not str(row.get("text") or "").strip():
        errs.append("empty text")
    if "date" in row and not _is_iso_date(row.get("date")):
        errs.append(f"date {row.get('date')!r} is not ISO")
    tags = row.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        errs.append("tags is not a list of strings")
    der = row.get("derived_from", [])
    if not isinstance(der, list) or not all(isinstance(d, str) for d in der):
        errs.append("derived_from is not a list of strings")
    elif len(der) > DERIVED_MAX:
        errs.append(f"derived_from has {len(der)} entries (max {DERIVED_MAX})")
    return errs


def supersede_errors(row: dict, by_id: dict) -> list:
    """superseded_by must name a real successor or carry a proof prefix (D-021),
    and following the chain must never come back to the row itself."""
    sup = row.get("superseded_by")
    if sup in (None, ""):
        return []
    sup = str(sup)
    if sup.startswith(SUPERSEDE_PREFIXES):
        return []
    if sup not in by_id:
        return [f"superseded_by {sup} names no known entry and carries no proof prefix"]
    seen, cur = {str(row.get("id"))}, sup
    while cur and cur in by_id:
        if cur in seen:
            return [f"superseded_by chain from {row.get('id')} is a cycle"]
        seen.add(cur)
        nxt = by_id[cur].get("superseded_by")
        cur = str(nxt) if nxt and not str(nxt).startswith(SUPERSEDE_PREFIXES) else None
    return []


def pointer_errors(ptr: dict, by_id: dict, anchors: dict) -> list:
    """--lint for a live pointer (P3-A): what the condense run must not make worse."""
    errs = []
    if not split_anchor(ptr.get("anchor"))[1]:
        errs.append("pointer: anchor without fragment")
    for m in (ptr.get("derived_from") or []):
        row = by_id.get(m) if isinstance(m, str) else None
        if not isinstance(m, str) or not _LOCAL_MEMBER.match(m):
            errs.append(f"pointer: member {m!r} is not a local id")
        elif row is None:
            errs.append(f"pointer: member {m} is not in this store")
        elif row.get("superseded_by"):
            errs.append(f"pointer: member {m} is not live")
        elif row.get("kind") == "principle":
            errs.append(f"pointer: member {m} is itself a pointer")
    twins = [i for i in anchors.get(_anchor_key(ptr.get("anchor")), []) if i != str(ptr.get("id"))]
    if twins:
        errs.append(f"pointer: anchor shared with {', '.join(twins)}")
    return errs


def lint_learnings(mem: str) -> list:
    """Every live row that breaks the write rules - a report, never a gate."""
    rows = load_json(mem, "learnings/learnings.json", [])
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    anchors: dict = {}
    for r in rows:
        if isinstance(r, dict) and r.get("kind") == "principle" and not r.get("superseded_by"):
            anchors.setdefault(_anchor_key(r.get("anchor")), []).append(str(r.get("id")))
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict):
            out.append({"id": None, "errors": ["row is not an object"]})
            continue
        errs = field_errors(r) + supersede_errors(r, by_id)
        if r.get("kind") == "principle" and not r.get("superseded_by"):
            errs += pointer_errors(r, by_id, anchors)
        if str(r.get("id")) in seen:
            errs.append("duplicate id")
        seen.add(str(r.get("id")))
        if errs:
            out.append({"id": r.get("id"), "errors": errs})
    return out


# ------------------------------------------------------------------- steps

def validate_plan(mem, plan, paths=None):
    """Reject EVERY detectable plan error before the first byte is written.

    Originally this only checked `supersedes`. That left the other required
    fields to fail inside their applier - so a plan whose learnings were broken
    still wrote its iteration log first and exited 2 half-applied (Codex review
    of 1e5c504). Anything checkable without touching disk belongs here.
    """
    if "restore" in plan:  # first of all: the section is gone, whatever else the plan holds
        raise PlanError("plan section 'restore' was removed in 6.0.0 - nothing was written")
    for it in (plan.get("iterations") or []):
        if not (it.get("title") or "").strip():
            raise PlanError("iteration without 'title'")
    if plan.get("date") is not None and not (
            isinstance(plan["date"], str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", plan["date"])
            and _is_iso_date(plan["date"])):
        # Every applier stamps this date; a bad one used to surface only in the
        # learnings applier, after the iteration log was written (Codex 5.3.0).
        raise PlanError(f"plan date {plan['date']!r} is not YYYY-MM-DD")
    live_ids = None
    for lrn in (plan.get("learnings") or []):
        if not (lrn.get("text") or "").strip():
            raise PlanError("learning without 'text'")
        # 5.3.0: strict shape before the first byte. A "5" or a 0 used to be
        # coerced and written; a None crashed after the iteration log was written.
        probe = {"text": lrn.get("text"), "importance": lrn.get("importance", 3),
                 "tags": lrn.get("tags", []), "derived_from": lrn.get("derived_from", [])}
        errs = field_errors({k: ([] if v is None and k in ("tags", "derived_from") else v)
                             for k, v in probe.items()})
        if errs:
            raise PlanError(f"learning '{str(lrn.get('text'))[:40]}': {'; '.join(errs)}")
        if "rule_class" in lrn and not isinstance(lrn["rule_class"], bool):
            raise PlanError(f"learning '{str(lrn.get('text'))[:40]}': rule_class must be a JSON bool")
        if lrn.get("duplicate_of"):
            if live_ids is None:
                live_ids = {str(r.get("id")) for r in load_json(mem, "learnings/learnings.json", [])
                            if isinstance(r, dict)}
            if str(lrn["duplicate_of"]) not in live_ids:
                raise PlanError(f"duplicate_of points at unknown learning {lrn['duplicate_of']}")
    for soul in (plan.get("soul_candidates") or []):
        if not (soul.get("proposal") or "").strip():
            raise PlanError("soul candidate without 'proposal'")
    for task in ((plan.get("open_tasks") or {}).get("add") or []):
        if not (task.get("title") or "").strip():
            raise PlanError("open task without 'title'")
    validate_task_verdicts(mem, plan)

    validate_principles(mem, plan)
    validate_principle_retire(mem, plan)
    validate_learning_updates(mem, plan)
    validate_bridge_decisions(mem, plan)
    validate_corrections(mem, plan, paths)
    validate_rule_gate(mem, plan)
    validate_user_md_supersede(mem, plan, paths)
    validate_user_md_retire(mem, plan, paths)
    validate_identity_expire(plan)

    sups = [d.get("supersedes") for d in (plan.get("decisions") or []) if d.get("supersedes")]
    titles = [(d.get("title") or "").strip() for d in (plan.get("decisions") or [])]
    for i, title in enumerate(titles):
        if not title:
            raise PlanError("decision without 'title'")
    if sups:
        known = {str(r.get("id")) for r
                 in load_json(mem, "context/decisions.json", [], via="decisions")}
        for sup in sups:
            if str(sup) not in known:
                raise PlanError(f"supersedes points at unknown decision {sup}")


def iteration_header(it, date) -> str:
    """The dedup key. Compared as a whole line, never as a substring - otherwise
    'Fix' matches inside 'Fix extended' and swallows a real second iteration."""
    title = (it.get("title") or "").strip()
    if not title:
        raise PlanError("iteration without 'title'")
    if it.get("recovered_from"):
        title += f" (recovered from session {it['recovered_from']})"
    return f"## {date} — {it.get('type', 'feature')}: {title}\n"


def render_iteration(it, date):
    """Render ONE iteration block in the shape the log actually uses.

    Not the shape iteration-logger's template described ("## Iteration #{n} —
    {date} {HH:MM}" plus "### Details"/"### Learnings" subsections): that
    template was never followed on disk. Every run re-invented the format from
    the surrounding entries, so it is pinned here once and for all.
    """
    out = [iteration_header(it, date).rstrip("\n")]

    def field(label, value):
        if value:
            out.append(f"- **{label}:** {value}")

    field("Type", it.get("type", "feature"))
    field("Tags", ", ".join(it.get("tags") or []))
    field("Files changed", ", ".join(it.get("files_changed") or []))
    field("Summary", it.get("summary"))
    if it.get("confidence"):
        out.append(f"- **Confidence:** {int(it['confidence'])}/5")
    field("Tests", it.get("tests"))
    field("Learnings", it.get("learnings"))
    field("Commits", it.get("commits"))
    return "\n".join(out) + "\n"


def apply_iterations(mem, plan, date, dry, touched, tally):
    """Step 1.5 session-harvest without the iteration-logger body injection.

    Judgment (what counts as ONE iteration - distinct approaches, not file
    saves) stays with the model and arrives in the plan. Everything below is
    mechanical: the header dedup, markdown rendering, working-memory bookkeeping.
    An iteration's `errors` are ignored since 6.0.0 (errors.json is frozen data;
    `ignored_sections` counts them).
    """
    items = plan.get("iterations") or []
    if not items:
        return
    log = ""
    log_path = os.path.join(mem, "iterations/iteration-log.md")
    if os.path.exists(log_path):
        log = open(log_path, encoding="utf-8").read()
    if not log.strip():
        log = "# Iteration Log\n"

    session = load_json(mem, "working/current-session.json",
                        {"errors_this_session": [], "learnings_draft": []}, via="iterations")
    blocks = []
    for it in items:
        # Dedup on the whole header line: a re-run of the same plan writes nothing.
        header = iteration_header(it, date)
        if header in log or any(b.startswith(header) for b in blocks):
            tally["iterations_skipped_duplicate"] += 1
            continue
        blocks.append(render_iteration(it, date))
        tally["iterations_logged"] += 1

    if blocks:
        write_atomic(mem, "iterations/iteration-log.md",
                     log.rstrip() + "\n\n" + "\n".join(blocks), dry, touched, via="iterations")
        session.setdefault("learnings_draft", [])
        write_json(mem, "working/current-session.json", session, dry, touched, via="iterations")


def ignored_sections(plan) -> list:
    """Old plan sections that 6.0.0 ignores instead of refusing: `user_candidates` (the identity harvest) and
    `errors` inside an iteration (the error log). Only a section that carries something counts: an empty list was
    nothing to ignore. Sorted, without duplicates. (`identity` is the judge plan's name for the harvest;
    wrapup_core.py counts it, it never reaches this script.)"""
    found = set()
    if plan.get("user_candidates"):
        found.add("user_candidates")
    its = plan.get("iterations")
    if isinstance(its, list) and any(isinstance(it, dict) and it.get("errors") for it in its):
        found.add("errors")
    return sorted(found)


def ignored_status_line(sections):
    """The German report line for ignored old sections; None when nothing was ignored."""
    return f"Ignoriert (6.0.0): {', '.join(sections)}" if sections else None


def apply_decisions(mem, plan, date, dry, touched, tally):
    """Step 4.5 decision-scan without the context-keeper body injection.

    Judgment (is this a decision of record at all?) stays with the model.
    Mechanical here: id continuation, the append-only rule, and the supersede
    flip - old records are never deleted or rewritten, only their status moves.
    """
    items = plan.get("decisions") or []
    if not items:
        return
    rows = load_json(mem, "context/decisions.json", [], via="decisions")
    archive = archived_rows(mem, "context/decisions.json")
    by_id = {str(r.get("id")): r for r in rows}
    # Identity is (title, supersedes), not title alone. Title-only dedup
    # discarded a legitimate replacement that reused its predecessor's title and
    # left the old record active (Codex review of 1e5c504); dropping the check
    # for superseding decisions instead made them non-idempotent - a re-run
    # appended the same decision again (caught by the smoke run against a copy
    # of the real store).
    seen = {(norm(r.get("title")), str(r.get("supersedes") or "")) for r in rows}

    for it in items:
        title = (it.get("title") or "").strip()
        sup = it.get("supersedes")
        key = (norm(title), str(sup or ""))
        if key in seen:
            tally["decisions_skipped_duplicate"] += 1
            continue
        seen.add(key)
        entry = {
            "id": next_id(rows, "D-", pad=3, reserved=archive),
            "date": date,
            "type": it.get("type", "architecture-decision"),
            "title": title,
            "status": "active",
            "context": it.get("context", ""),
            "options_considered": list(it.get("options_considered") or []),
            "decision": it.get("decision", ""),
            "consequences": it.get("consequences", ""),
            "supersedes": it.get("supersedes"),
            "tags": list(it.get("tags") or []),
        }
        if sup:
            # validate_plan() already proved the target exists.
            by_id[str(sup)]["status"] = "superseded"
            tally["decisions_superseded"] += 1
        rows.append(entry)
        by_id[entry["id"]] = entry
        tally["decisions_added"] += 1
        tally["decision_ids"].append(entry["id"])

    write_json(mem, "context/decisions.json", rows, dry, touched, via="decisions")


def _near(text, rows, lo, hi=1.01):
    """Live rows whose token Jaccard to `text` lies in [lo, hi), best first."""
    hits = []
    for r in rows:
        score = _jaccard(text, r.get("text", ""))
        if lo <= score < hi:
            hits.append((score, r))
    hits.sort(key=lambda x: -x[0])
    return hits


LEARNING_MIN_IMPORTANCE = 3


def apply_learnings(mem, plan, date, dry, touched, tally):
    items = plan.get("learnings") or []
    rows = load_json(mem, "learnings/learnings.json", [])
    archive = archived_rows(mem, "learnings/learnings.json") if items else []
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    seen = {norm(r.get("text")) for r in rows}
    added, refreshed = [], False
    for it in items:
        text = (it.get("text") or "").strip()
        if not text:
            raise PlanError("learning without 'text'")
        imp = it.get("importance", 3)
        if (isinstance(imp, int) and not isinstance(imp, bool) and imp < LEARNING_MIN_IMPORTANCE
                and it.get("rule_class") is not True
                and not (RULE_TAGS & {str(t).lower() for t in (it.get("tags") or [])})):
            # 5.11.0 (owner go 2026-11-03): workflow notes and trivia (1-2) are no longer stored - 859 learnings in
            # October, a session sees 7-21 of them. Rule-class learnings go to their gate whatever the importance.
            tally["learnings_skipped_low_importance"] += 1
            continue
        # Step 3a in code: the model's verdict on a near duplicate it was shown
        # (duplicate_of), else exact text, else Jaccard >= DUP_MIN.
        twin = by_id.get(str(it.get("duplicate_of") or ""))
        if twin is None and norm(text) in seen:
            twin = next((r for r in rows if norm(r.get("text")) == norm(text)), None)
        if twin is None:
            close = _near(text, rows, DUP_MIN)
            twin = close[0][1] if close else None
        if twin is not None or norm(text) in seen:
            if twin is not None and twin.get("last_relevant") != date:
                twin["last_relevant"] = date
                refreshed = True
            tally["learnings_skipped_duplicate"] += 1
            continue
        near = _near(text, rows, NEAR_MIN, DUP_MIN)[:NEAR_TOP]
        if near:
            tally["near_duplicates"][text[:60]] = [
                {"id": r.get("id"), "score": round(sc, 2), "text": str(r.get("text", ""))[:200]}
                for sc, r in near]
        seen.add(norm(text))
        entry = {
            "id": next_id(rows + added, "L", reserved=archive),
            "date": date,
            "text": text,
            "importance": it.get("importance", 3),  # shape checked in validate_plan
            "tags": list(it.get("tags") or []),
            "layer": "short-term",
            "superseded_by": None,
            "last_relevant": date,
            "derived_from": list(it.get("derived_from") or []),
            "review_after": (
                _dt.date.fromisoformat(date) + _dt.timedelta(days=REVIEW_AFTER_DAYS)
            ).isoformat(),
        }
        # Optional short form the projections (MEMORY.md / AGENTS.md) show instead of
        # cutting the full text at 150 chars. Additive: written only when supplied.
        summary = " ".join(str(it.get("summary") or "").split())
        if summary:
            entry["summary"] = summary
            if len(summary) > SUMMARY_MAX:
                tally["warnings"].append(
                    f"{entry['id']}: summary {len(summary)} Zeichen > {SUMMARY_MAX} — die Projektion kuerzt sie")
        # Step 3d.1: derived from importance alone. Plan-supplied bridge_status
        # is deliberately dropped - a verdict exists only via the plan section
        # `bridge_decisions`, which demands a reason per entry (5.7.0).
        if entry["importance"] >= 4:
            entry["bridge_status"] = "candidate"
        # Mixed form (F4): the agent's own judgment (`rule_class: true`) or a rule tag
        # puts the learning into the gate - candidate whatever its importance, hidden
        # from Step 3d, approved only via rule_explanations + rule_releases.
        if it.get("rule_class") is True or RULE_TAGS & {str(t).lower() for t in entry["tags"]}:
            entry["rule_class"] = True
            entry["release"] = {"status": "needs_explanation"}
            entry["bridge_status"] = "candidate"
        if looks_mojibake(text):
            tally["warnings"].append(f"{entry['id']}: text looks like Mojibake (UTF-8 read as cp1252) - "
                                     f"fix it through the 'corrections' section")
        added.append(entry)
    if added or refreshed:
        rows.extend(added)
        write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
        tally["learnings_added"] = len(added)
        tally["learning_ids"] = [e["id"] for e in added]
        if added:
            render_learnings_md(mem, rows, dry, touched)
    # Store-wide, not session-scoped: earlier undecided candidates must keep
    # reaching Step 3d.2. Pre-3d entries lack the field (never backfilled) and
    # are invisible here by design.
    refresh_queues(rows, tally)


def open_bridge_candidates(rows):
    """Live rows still waiting for a Step 3d verdict. A superseded candidate is
    not decidable (bridge_decisions refuses it), so listing it would ask forever."""
    return [r["id"] for r in rows if isinstance(r, dict) and r.get("bridge_status") == "candidate"
            and not r.get("superseded_by") and not is_rule_class(r)]


def refresh_queues(rows, tally):
    """The two open queues after a store write: bridge candidates the agent decides
    (Step 3d) and rule-class learnings waiting in the gate (Step 3f)."""
    tally["bridge_candidates"] = open_bridge_candidates(rows)
    tally["rule_class_open"] = rule_class_open(rows)


# Step 3d (5.7.0, Owner-Entscheid 2026-10-16): the bridge gate is delegated - the
# agent pre-assesses, decides and reports one reason per entry. Only these states
# are decidable: `retired` belongs to the Codex ingest, a principle pointer to
# the Pflegelauf (/agentic-os:maintain), a superseded row to its successor.
BRIDGE_DECIDABLE = ("candidate", "approved", "rejected")
BRIDGE_VERDICTS = ("approved", "rejected")
BRIDGE_DECIDERS = ("agent", "owner")

# P1/B2 (owner request 2026-10-27: plain-language explanations were missing): every proposal the
# owner is shown carries `plain` - plain German, no jargon, what changes concretely. The technical
# wording stays next to it and is what gets written into the file; `plain` is the explanation.
PLAIN_MAX = 600


def clean_plain(value, what: str) -> str:
    """The plain-language text of an owner-facing proposal: a non-empty string of at most PLAIN_MAX
    characters once whitespace is collapsed. Returns the collapsed text, or raises PlanError."""
    if not isinstance(value, str) or not value.strip():
        raise PlanError(f"{what}: 'plain' is required (plain German for the owner, no jargon, "
                        f"what changes concretely)")
    text = " ".join(value.split())
    if len(text) > PLAIN_MAX:
        raise PlanError(f"{what}: 'plain' has {len(text)} characters (max {PLAIN_MAX})")
    return text


def validate_bridge_decisions(mem, plan):
    """Shape and target of every verdict, before the first byte (one bad entry
    rejects the whole plan, like a dangling `supersedes`)."""
    if "bridge_decisions" not in plan:
        return
    items = plan["bridge_decisions"]
    if not isinstance(items, list):
        raise PlanError("bridge_decisions must be a list")
    if not items:
        return
    live = {str(r.get("id")): r for r in load_json(mem, "learnings/learnings.json", [])
            if isinstance(r, dict)}
    seen = set()
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("bridge decision is not an object")
        lid = str(it.get("id") or "").strip()
        if it.get("status") not in BRIDGE_VERDICTS:
            raise PlanError(f"bridge decision {lid}: status must be one of {BRIDGE_VERDICTS}, "
                            f"got {it.get('status')!r}")
        note = it.get("note")
        if not isinstance(note, str) or not note.strip():
            raise PlanError(f"bridge decision {lid}: 'note' (the reason) is required")
        clean_plain(it.get("plain"), f"bridge decision {lid}")
        if it.get("by", "agent") not in BRIDGE_DECIDERS:
            raise PlanError(f"bridge decision {lid}: 'by' must be one of {BRIDGE_DECIDERS}")
        if lid in seen:
            raise PlanError(f"bridge decision {lid} appears twice")
        seen.add(lid)
        row = live.get(lid)
        if row is None:
            raise PlanError(f"bridge decision points at unknown learning {lid!r}")
        if row.get("kind") == "principle":
            raise PlanError(f"{lid} is a principle pointer - its bridge state belongs to the Pflegelauf (/agentic-os:maintain)")
        if row.get("superseded_by"):
            raise PlanError(f"{lid} is superseded by {row['superseded_by']} - decide the successor")
        rel = row.get("release") or {}
        if is_rule_class(row) and it["status"] == "approved" and rel.get("status") != "released":
            raise PlanError(f"{lid} is a rule-class learning - approval only via 'rule_releases' "
                            f"(second-model explanation, then the owner)")
        if (is_rule_class(row) and it.get("by", "agent") != "owner"
                and rel.get("status") == "rejected" and rel.get("rejected_by") == "owner"):
            raise PlanError(f"{lid}: the owner has rejected this rule-class learning - only the owner "
                            f"changes that verdict ('by': 'owner')")
        if row.get("bridge_status") not in BRIDGE_DECIDABLE:
            raise PlanError(f"{lid} is not a bridge candidate (bridge_status "
                            f"{row.get('bridge_status')!r})")


def apply_bridge_decisions(mem, plan, date, dry, touched, tally):
    """Plan section `bridge_decisions` (Step 3d.4): sets bridge_status and the
    reason `bridge_note` = "<date> <by>: <note>" on the object. Same verdict,
    decider and reason again changes nothing - also on a later day, so the
    original decision date survives (Codex F1); a new reason for the same verdict
    is written but does not count as a status change (no projection needed)."""
    items = plan.get("bridge_decisions") or []
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    dirty = False
    for it in items:
        row = by_id[str(it["id"]).strip()]
        status = it["status"]
        reason = f"{it.get('by', 'agent')}: {' '.join(it['note'].split())}"
        same_reason = str(row.get("bridge_note") or "").split(" ", 1)[-1] == reason
        plain = clean_plain(it.get("plain"), f"bridge decision {row.get('id')}")
        if row.get("bridge_status") != status:
            tally["bridge_status_changed"] += 1
        if row.get("bridge_status") != status or not same_reason:
            row["bridge_status"], row["bridge_note"] = status, f"{date} {reason}"
            dirty = True
        if row.get("bridge_plain") != plain:  # P1: the owner-facing text lives in its own field
            row["bridge_plain"] = plain       # (bridge_note keeps its '<date> <by>: <note>' shape - review_sweep reads it)
            dirty = True
        # A rejection closes an OPEN release gate only. Once the owner released the rule, the
        # bridge verdict is about the projection alone (e.g. already distributed via regel_sync);
        # withdrawing the release itself goes through 'rule_releases' (DCO #10166).
        if is_rule_class(row) and status == "rejected" and (row.get("release") or {}).get("status", "needs_explanation") in RELEASE_OPEN:
            row["release"] = dict(row.get("release") or {}, status="rejected", rejected_by=it.get("by", "agent"),
                                  rejected_at=date)
            dirty = True
        tally[f"bridge_{status}"].append(str(row["id"]))
    if dirty:
        write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
    refresh_queues(rows, tally)


# Corrections (DCO #9393): the one sanctioned way to change the TEXT of an existing
# row. The wrap-up path only ever adds rows, so a wrong title or a damaged learning
# text had no writer at all and the stores were repaired by hand - which the
# applier-ownership rule above forbids. A correction keeps the old text on the row
# (`corrections[]`: who, when, why, what it was), so nothing is lost and a wrong
# correction can be undone from the store itself.
CORRECTION_DECIDERS = ("agent", "owner")
CORRECTION_SECTIONS = ("tasks", "learnings", "decisions", "user_md", "profile_candidates")
# Queue fields an encoding repair may touch (DCO #10173). Everything else on a candidate stays out of reach.
CANDIDATE_CORRECTABLE = ("observation", "evidence")
# Decision fields a correction may rewrite (DCO #10057). `options_considered` is nested
# (list of {option, pros[], cons[]}); it may only change its strings, never its shape.
DECISION_TEXT_FIELDS = ("title", "context", "decision", "consequences")
DECISION_CORRECTABLE = DECISION_TEXT_FIELDS + ("options_considered",)
# Below this similarity a "correction" is a different statement, and a different
# statement is a new learning that supersedes the old one - not a rewrite in place.
CORRECTION_SIMILARITY_MIN = 0.6


def _unique_row(rows, rid, what):
    hits = [r for r in rows if isinstance(r, dict) and str(r.get("id")) == rid]
    if not hits:
        raise PlanError(f"correction points at unknown {what} {rid!r}")
    if len(hits) > 1:
        raise PlanError(f"correction id {rid!r} is ambiguous ({len(hits)} {what}s share it) - not guessing")
    return hits[0]


def _correction_common(it, kind, seen):
    if not isinstance(it, dict):
        raise PlanError(f"correction ({kind}) is not an object")
    rid = str(it.get("id") or "").strip()
    if not rid:
        raise PlanError(f"correction ({kind}) without 'id'")
    reason = it.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise PlanError(f"correction {rid}: 'reason' is required")
    if it.get("by", "agent") not in CORRECTION_DECIDERS:
        raise PlanError(f"correction {rid}: 'by' must be one of {CORRECTION_DECIDERS}")
    if (kind, rid) in seen:
        raise PlanError(f"correction {rid} appears twice")
    seen.add((kind, rid))
    return rid


def validate_corrections(mem, plan, paths=None):
    """Every detectable error before the first byte, like the other sections."""
    if "corrections" not in plan:
        return
    spec = plan["corrections"]
    if not isinstance(spec, dict) or not set(spec) <= set(CORRECTION_SECTIONS):
        raise PlanError("corrections must be an object with 'tasks', 'learnings', 'decisions' "
                        "and/or 'user_md'")
    for key in CORRECTION_SECTIONS:
        if not isinstance(spec.get(key, []), list):
            raise PlanError(f"corrections.{key} must be a list")
    seen: set = set()
    tasks = spec.get("tasks") or []
    if tasks:
        rows = load_json(mem, "context/open-tasks.json", [])
        for it in tasks:
            rid = _correction_common(it, "task", seen)
            row = _unique_row(rows, rid, "task")
            title = " ".join(str(it.get("title") or "").split())
            if not title:
                raise PlanError(f"correction {rid}: empty 'title'")
            if title == " ".join(str(row.get("title") or "").split()):
                continue  # already corrected: a re-run changes nothing
            if any(r is not row and r.get("status") != "closed" and norm(r.get("title")) == norm(title)
                   for r in rows if isinstance(r, dict)):
                raise PlanError(f"correction {rid}: title equals another open task")
    lrns = spec.get("learnings") or []
    if lrns:
        rows = load_json(mem, "learnings/learnings.json", [])
        for it in lrns:
            rid = _correction_common(it, "learning", seen)
            row = _unique_row(rows, rid, "learning")
            if row.get("kind") == "principle":
                raise PlanError(f"{rid} is a principle pointer - its wording is set by the 'principles' section")
            for field in ("text", "summary"):
                if field not in it:
                    continue
                new = it[field]
                if not isinstance(new, str) or not new.strip():
                    raise PlanError(f"correction {rid}: '{field}' must be a non-empty string")
                old = row.get(field)
                if old is None and field == "text":
                    raise PlanError(f"correction {rid}: row has no text")
                if old is not None and norm(new) != norm(old):
                    ratio = difflib.SequenceMatcher(None, norm(old), norm(new)).ratio()
                    if ratio < CORRECTION_SIMILARITY_MIN:
                        raise PlanError(
                            f"correction {rid}: new {field} is a different statement (similarity {ratio:.2f} < "
                            f"{CORRECTION_SIMILARITY_MIN}) - write a new learning and supersede this one")
            if "text" not in it and "summary" not in it:
                raise PlanError(f"correction {rid}: needs 'text' and/or 'summary'")
    decs = spec.get("decisions") or []
    if decs:
        rows = load_json(mem, "context/decisions.json", [], via="decisions")
        for it in decs:
            rid = _correction_common(it, "decision", seen)
            row = _unique_row(rows, rid, "decision")
            extra = set(it) - {"id", "reason", "by"} - set(DECISION_CORRECTABLE)
            if extra:
                raise PlanError(f"correction {rid}: field(s) {sorted(extra)} cannot be corrected - "
                                f"only {list(DECISION_CORRECTABLE)} (a status change is a new decision)")
            if not set(it) & set(DECISION_CORRECTABLE):
                raise PlanError(f"correction {rid}: needs at least one of {list(DECISION_CORRECTABLE)}")
            for field in DECISION_TEXT_FIELDS:
                if field not in it:
                    continue
                new, old = it[field], row.get(field)
                if not isinstance(new, str) or not new.strip():
                    raise PlanError(f"correction {rid}: '{field}' must be a non-empty string")
                if not isinstance(old, str):
                    raise PlanError(f"correction {rid}: the decision has no text in '{field}'")
                _check_similar(rid, field, old, new)
            if "options_considered" in it:
                _check_same_shape(rid, "options_considered", row.get("options_considered"), it["options_considered"])
    lines = spec.get("user_md") or []
    if lines:
        text = _read_user_md_raw(mem, paths=paths)
        have = [ln.rstrip("\r\n") for ln in text.splitlines(keepends=True)]
        for it in lines:
            if not isinstance(it, dict):
                raise PlanError("correction (user_md) is not an object")
            old, new = it.get("old"), it.get("new")
            if not isinstance(old, str) or not old.strip() or not isinstance(new, str) or not new.strip():
                raise PlanError("correction (user_md): 'old' and 'new' must be non-empty strings")
            tag = old[:40]
            reason = it.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                raise PlanError(f"correction user_md {tag!r}: 'reason' is required")
            if it.get("by", "agent") not in CORRECTION_DECIDERS:
                raise PlanError(f"correction user_md {tag!r}: 'by' must be one of {CORRECTION_DECIDERS}")
            if ("user_md", old) in seen:
                raise PlanError(f"correction user_md {tag!r} appears twice")
            seen.add(("user_md", old))
            if "\n" in old or "\n" in new or "\r" in old or "\r" in new:
                raise PlanError(f"correction user_md {tag!r}: one line per correction")
            # Identity text has its own gate (user_md_supersede / user_md_retire with a verified quote). The correction
            # path is NOT a way around it: it may repair the encoding of a line, never reword it.
            if new != repair_mojibake(old):
                raise PlanError(f"correction user_md {tag!r}: 'new' is not the encoding repair of 'old' - "
                                f"user.md changes its wording only through user_md_supersede (wrap-up Step 6.3b)")
            if have.count(old) > 1:
                raise PlanError(f"correction user_md {tag!r}: the line occurs {have.count(old)} times - not guessing")
            if have.count(old) == 0 and have.count(new) == 0:
                raise PlanError(f"correction user_md {tag!r}: no such line in user.md")
    cands = spec.get("profile_candidates") or []
    if cands:
        queue = _id_paths(mem, paths)
        rows = load_json(queue.root, queue.queue, [])
        for it in cands:
            rid = _correction_common(it, "profile_candidate", seen)
            row = _unique_row(rows, rid, "profile candidate")
            if "corrections" in row and not isinstance(row["corrections"], list):
                raise PlanError(f"correction {rid}: the stored 'corrections' is no list - repair the row first")
            extra = set(it) - set(CANDIDATE_CORRECTABLE) - {"id", "reason", "by"}
            fields = [f for f in CANDIDATE_CORRECTABLE if f in it]
            if extra or not fields:
                raise PlanError(f"correction {rid}: only {CANDIDATE_CORRECTABLE} may change, got {sorted(extra) or 'nothing'}")
            for field in fields:
                # same limit as user_md: an encoding repair, never a rewording (the queue is frozen data since 6.0.0)
                if it[field] != row.get(field) and it[field] != _repair_deep(row.get(field)):
                    raise PlanError(f"correction {rid}: '{field}' is not the encoding repair of the stored text")


def _check_similar(rid, field, old, new):
    """Same statement, repaired - or it is a new decision/learning, not a correction."""
    if norm(new) != norm(old):
        ratio = difflib.SequenceMatcher(None, norm(old), norm(new)).ratio()
        if ratio < CORRECTION_SIMILARITY_MIN:
            raise PlanError(f"correction {rid}: new {field} is a different statement (similarity {ratio:.2f} < "
                            f"{CORRECTION_SIMILARITY_MIN}) - record a new entry and supersede this one")


def _check_same_shape(rid, path, old, new):
    """`new` keeps the structure of `old` (lists same length, dicts same keys); only the
    strings inside may change, and each by a repair, not a rewrite."""
    if isinstance(old, str):
        if not isinstance(new, str) or not new.strip():
            raise PlanError(f"correction {rid}: {path} must stay a non-empty string")
        _check_similar(rid, path, old, new)
    elif isinstance(old, list):
        if not isinstance(new, list) or len(new) != len(old):
            raise PlanError(f"correction {rid}: {path} must keep its {len(old)} entries")
        for i, (o, n) in enumerate(zip(old, new)):
            _check_same_shape(rid, f"{path}[{i}]", o, n)
    elif isinstance(old, dict):
        if not isinstance(new, dict) or set(new) != set(old):
            raise PlanError(f"correction {rid}: {path} must keep its keys {sorted(old)}")
        for k in old:
            _check_same_shape(rid, f"{path}.{k}", old[k], new[k])
    elif new != old:
        raise PlanError(f"correction {rid}: {path} is not text and must stay {old!r}")


def _id_paths(mem, paths):
    """The identity files of this run: the given IdentityPaths, else the project's own (legacy) files."""
    return paths if paths is not None else identity_store.legacy_paths(mem)


def _origin(mem):
    """Central mode: where a row comes from - the project folder of this run's store (identity_store.project_key);
    `id` is the row's old project id, set only by the migration."""
    return {"projekt": identity_store.project_key(mem, os.path.expanduser("~")), "id": None}


def _migrated_id(mem, paths, line_id):
    """The central id (PCn) the migration gave this project's candidate `line_id` (UCn), via `origin` on the
    central queue row; None when there is none or more than one (no guessing by queue order). Only used to name
    it in a warning (T-050)."""
    want = {"projekt": _origin(mem)["projekt"], "id": line_id}
    hits = {str(row["id"]) for row in load_json(paths.root, paths.queue, [], via="identity")
            if isinstance(row, dict) and row.get("origin") == want and row.get("id")}
    return hits.pop() if len(hits) == 1 else None


def _legacy_contents(mem):
    """Lines of the project's own user.md, [] when it is missing or unreadable (only used to explain a skip)."""
    own = identity_store.legacy_paths(mem)
    try:
        return [c for c, _eol in split_user_md(_read_user_md_raw(mem, "user_md_supersede", own))]
    except PlanError:
        return []


def plan_touches_identity(plan) -> bool:
    """True when the plan writes the profile, its changelog or its queue (the central lock is needed)."""
    plan = plan or {}
    corr = plan.get("corrections")
    return bool(plan.get("user_md_supersede") or plan.get("user_md_retire") or plan.get("identity_expire")
                or ((corr.get("user_md") or corr.get("profile_candidates")) if isinstance(corr, dict) else corr))


def plan_reads_queue(plan) -> bool:
    """True when the plan reads the candidate queue: `identity_expire` or `corrections.profile_candidates`."""
    plan = plan or {}
    corr = plan.get("corrections")
    return bool("identity_expire" in plan or (isinstance(corr, dict) and corr.get("profile_candidates")))


def _read_user_md_raw(mem, what="correction (user_md)", paths=None):
    paths = _id_paths(mem, paths)
    path = os.path.join(paths.root, paths.md)
    if not os.path.isfile(path):
        raise PlanError(f"{what}: {paths.md} does not exist")
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            return fh.read()
    except UnicodeDecodeError as e:
        raise PlanError(f"{paths.md} is not UTF-8 ({e}) - nothing was written; repair the encoding")


def _stamp_correction(row, field, old, date, it, session_id):
    row.setdefault("corrections", []).append({
        "date": date, "by": it.get("by", "agent"), "session": session_id or None, "field": field,
        "reason": " ".join(str(it["reason"]).split()), "was": old})


def apply_corrections(mem, plan, date, dry, touched, tally, session_id="", paths=None):
    spec = plan.get("corrections") or {}
    tasks, lrns = spec.get("tasks") or [], spec.get("learnings") or []
    decs, lines = spec.get("decisions") or [], spec.get("user_md") or []
    cands = spec.get("profile_candidates") or []
    if not tasks and not lrns and not decs and not lines and not cands:
        return
    if tasks:
        rows = load_json(mem, "context/open-tasks.json", [])
        changed = False
        for it in tasks:
            row = _unique_row(rows, str(it["id"]).strip(), "task")
            title = " ".join(str(it["title"]).split())
            if title == " ".join(str(row.get("title") or "").split()):
                tally["corrections_skipped_unchanged"] += 1
                continue
            if looks_mojibake(title):
                tally["warnings"].append(f"{row.get('id')}: corrected title still looks like Mojibake")
            _stamp_correction(row, "title", row.get("title"), date, it, session_id)
            row["title"], row["updated"] = title, date
            tally["tasks_retitled"] += 1
            tally["correction_ids"].append(str(row.get("id")))
            if row.get("status") in ("open", "blocked"):
                tally["corrections_projection_needed"] = True
            changed = True
        if changed:
            write_json(mem, "context/open-tasks.json", rows, dry, touched)
    if lrns:
        rows = load_json(mem, "learnings/learnings.json", [])
        changed = False
        for it in lrns:
            row = _unique_row(rows, str(it["id"]).strip(), "learning")
            row_changed = False
            for field in ("text", "summary"):
                if field not in it:
                    continue
                new = it[field].strip() if field == "text" else " ".join(it[field].split())
                if new == (row.get(field) or "").strip():
                    continue
                if looks_mojibake(new):
                    tally["warnings"].append(f"{row.get('id')}: corrected {field} still looks like Mojibake")
                _stamp_correction(row, field, row.get(field), date, it, session_id)
                row[field] = new
                row_changed = True
            if not row_changed:
                tally["corrections_skipped_unchanged"] += 1
                continue
            if row.get("rule_class") and isinstance(row.get("release"), dict):
                # A rule's wording changed after it was explained or released: the
                # explanation no longer describes the text, so the gate starts again.
                if row["release"].get("status") in ("explained", "released"):
                    row["release"] = {"status": "needs_explanation", "reset_by_correction": date}
                    if row.get("bridge_status") == "approved":
                        row["bridge_status"] = "candidate"
                        row["bridge_note"] = f"{date} {it.get('by', 'agent')}: Regeltext korrigiert, Freigabe neu noetig"
                        tally["bridge_status_changed"] += 1
                    tally["warnings"].append(f"{row.get('id')}: rule-class text corrected - release reset")
            tally["learnings_corrected"] += 1
            tally["correction_ids"].append(str(row.get("id")))
            if row.get("bridge_status") == "approved":
                tally["corrections_projection_needed"] = True
            changed = True
        if changed:
            write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
            render_learnings_md(mem, rows, dry, touched)
            refresh_queues(rows, tally)
    if decs:
        rows = load_json(mem, "context/decisions.json", [], via="decisions")
        changed = False
        for it in decs:
            row = _unique_row(rows, str(it["id"]).strip(), "decision")
            row_changed = False
            for field in DECISION_CORRECTABLE:
                if field not in it:
                    continue
                new = it[field].strip() if isinstance(it[field], str) else it[field]
                cur = row.get(field)
                if new == (cur.strip() if isinstance(cur, str) else cur):
                    continue
                if _contains_mojibake(new):
                    tally["warnings"].append(f"{row.get('id')}: corrected {field} still looks like Mojibake")
                _stamp_correction(row, field, row.get(field), date, it, session_id)
                row[field] = new
                row_changed = True
            if not row_changed:
                tally["corrections_skipped_unchanged"] += 1
                continue
            if row.get("wiki_ref") or row.get("promoted_at"):
                tally["warnings"].append(f"{row.get('id')}: already promoted to the wiki "
                                         f"({row.get('wiki_ref') or 'wiki_ref missing'}) - the wiki copy is not repaired here")
            tally["decisions_corrected"] += 1
            tally["correction_ids"].append(str(row.get("id")))
            changed = True
        if changed:
            write_json(mem, "context/decisions.json", rows, dry, touched, via="decisions")
    if lines:
        paths = _id_paths(mem, paths)
        text = _read_user_md_raw(mem, paths=paths)
        parts = text.splitlines(keepends=True)
        stripped = [p.rstrip("\r\n") for p in parts]
        now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
        entries = []
        for it in lines:
            old, new = it["old"], it["new"]
            if old not in stripped or old == new:
                tally["corrections_skipped_unchanged"] += 1   # already repaired: a re-run changes nothing
                continue
            if looks_mojibake(new):
                tally["warnings"].append(f"user.md: corrected line still looks like Mojibake: {new[:40]}")
            i = stripped.index(old)
            parts[i] = new + parts[i][len(old):]
            stripped[i] = new
            entries.append({"ts": now, "field": "user.md/encoding-correction", "old_value": old, "new_value": new,
                            "reason": " ".join(str(it["reason"]).split()), "by": it.get("by", "agent")})
            if paths.central:
                entries[-1]["origin"] = _origin(mem)
            tally["user_lines_corrected"] += 1
        if entries:
            # audit entry BEFORE the edit - the changelog-first contract
            changelog = load_json(paths.root, paths.changelog, [])
            write_json(paths.root, paths.changelog, changelog + entries, dry, touched, via="identity")
            write_atomic(paths.root, paths.md, "".join(parts), dry, touched, via="identity")
    if cands:
        paths = _id_paths(mem, paths)
        rows = load_json(paths.root, paths.queue, [])
        changed = False
        for it in cands:
            row = _unique_row(rows, str(it["id"]).strip(), "profile candidate")
            row_changed = False
            for field in CANDIDATE_CORRECTABLE:
                if field in it and it[field] != row.get(field):
                    _stamp_correction(row, field, row.get(field), date, it, session_id)
                    row[field] = it[field]
                    row_changed = True
            if not row_changed:
                tally["corrections_skipped_unchanged"] += 1
                continue
            tally["candidates_corrected"] += 1
            tally["correction_ids"].append(str(row.get("id")))
            changed = True
        if changed:
            write_json(paths.root, paths.queue, rows, dry, touched, via="identity")


def _contains_mojibake(value) -> bool:
    if isinstance(value, str):
        return looks_mojibake(value)
    if isinstance(value, list):
        return any(_contains_mojibake(v) for v in value)
    if isinstance(value, dict):
        return any(_contains_mojibake(v) for v in value.values())
    return False


def _repair_deep(value):
    if isinstance(value, str):
        return repair_mojibake(value)
    if isinstance(value, list):
        return [_repair_deep(v) for v in value]
    if isinstance(value, dict):
        return {k: _repair_deep(v) for k, v in value.items()}
    return value


def propose_encoding_corrections(mem, identity_store_arg=None):
    """Read-only: the correction plan that repairs every row whose text, summary or
    title was read as cp1252. Rows already clean are not listed, so applying the
    result and asking again yields an empty plan."""
    out = {"tasks": [], "learnings": [], "decisions": [], "user_md": [], "profile_candidates": []}
    why = "Encoding-Reparatur: UTF-8 war als cp1252 gelesen (Mojibake), Zeichen rueckuebersetzt"
    for r in load_json(mem, "context/open-tasks.json", []):
        if isinstance(r, dict) and looks_mojibake(r.get("title")):
            out["tasks"].append({"id": r.get("id"), "title": repair_mojibake(r["title"]), "reason": why})
    for r in load_json(mem, "learnings/learnings.json", []):
        if not isinstance(r, dict) or r.get("kind") == "principle":
            continue
        item = {"id": r.get("id")}
        for field in ("text", "summary"):
            if looks_mojibake(r.get(field)):
                item[field] = repair_mojibake(r[field])
        if len(item) > 1:
            item["reason"] = why
            out["learnings"].append(item)
    for r in load_json(mem, "context/decisions.json", [], via="decisions"):
        if not isinstance(r, dict):
            continue
        item = {"id": r.get("id")}
        for field in DECISION_CORRECTABLE:
            if _contains_mojibake(r.get(field)):
                item[field] = _repair_deep(r[field])
        if len(item) > 1:
            item["reason"] = why
            out["decisions"].append(item)
    try:
        # read only, like stage 0: the active central profile when there is one, else the project's own file (R3)
        store, _source = identity_store.resolve_store(identity_store_arg, os.environ)
        own = (identity_store.central_paths(store) if identity_store.central_active(store)
               else identity_store.legacy_paths(mem))
        for r in load_json(own.root, own.queue, []):
            if not isinstance(r, dict):
                continue
            item = {"id": r.get("id")}
            for field in CANDIDATE_CORRECTABLE:
                if _contains_mojibake(r.get(field)):
                    item[field] = _repair_deep(r[field])
            if len(item) > 1:
                item["reason"] = why
                out["profile_candidates"].append(item)
        user_text = _read_user_md_raw(mem, paths=own) if os.path.isfile(os.path.join(own.root, own.md)) else ""
    except PlanError:
        user_text = ""   # not UTF-8: --lint / maintain Step 4 report that, the proposal stays read-only
    for line in user_text.splitlines():
        if looks_mojibake(line):
            out["user_md"].append({"old": line, "new": repair_mojibake(line), "reason": why})
    return {"corrections": out}


# ----------------------------------------------- user_md_supersede (P1 / B2)
# A profile line can be REPLACED. Until now user.md only grew: a promoted line stayed even when the
# owner had since said the opposite, and `corrections.user_md` may only repair the encoding. A
# supersede is the regular way to resolve such a contradiction: the old wording survives in
# user-changelog.json (written FIRST), the file changes by exactly one line.
#
# Contract (all checked before the first byte of the run is written):
#   - exactly one target per entry: `match` (the exact line text) or `line_id` (the candidate id the
#     line cites, "(UC12, date)"); zero or several hits reject the plan - the script never guesses
#   - `new_text` is one bullet line (no line separator of any kind), `reason`, `plain` (owner-facing,
#     <= 600 chars) and `quote` (the user's literal words) are required
#   - a placeholder, a heading or the preamble (everything before the first '## ') is never a target;
#     `trust_source` must be conversation; two entries with the same target or the same new_text reject the plan
#   - the quote must be VERIFIED against the session transcript (identity_quote.py); an entry whose quote is not
#     is skipped (nothing written for it, warning + tally), the rest of the plan runs
#   - the file is rewritten LOSSLESSLY: every byte except the target line stays - CRLF, BOM, the
#     preamble, the section order (a parse-and-render round trip cannot promise any of that)
#   - repeatable: when the old line is gone but `new_text` stands exactly once, the entry counts as
#     applied (`supersede_skipped_unchanged`); with `line_id` the audit log must also hold an entry for that
#     id and text (the new line no longer cites the id); after a crash between the changelog entry and
#     the file the rerun does not write the entry twice
_BULLET_LINE = re.compile(r"- \S")
_LINE_ID = re.compile(r"[A-Za-z]{1,6}\d{1,6}")
# Everything str.splitlines() ends a line at: CR, LF, VT, FF, FS, GS, RS, NEL, LS, PS. A new_text holding one of them
# would turn one profile line into two for every reader that splits lines the Unicode way.
LINE_SEPARATORS = "".join(map(chr, (0x0D, 0x0A, 0x0B, 0x0C, 0x1C, 0x1D, 0x1E, 0x85, 0x2028, 0x2029)))
BOM = chr(0xFEFF)


def split_user_md(text: str) -> list:
    """[(content, eol)] with ''.join(content + eol) == text. Only '\\n' ends a line; a CR before it
    belongs to the line ending, so CRLF, LF and a last line without any ending all survive."""
    parts = text.split("\n")
    out = []
    for i, p in enumerate(parts):
        last = i == len(parts) - 1
        if p.endswith("\r"):
            out.append((p[:-1], "\r" + ("" if last else "\n")))
        else:
            out.append((p, "" if last else "\n"))
    return out


def _first_section_line(contents) -> int:
    """Index of the first '## ' heading (a BOM in front of it is ignored); everything before is the preamble."""
    for i, c in enumerate(contents):
        if c.lstrip(BOM).startswith("## "):
            return i
    return len(contents)


def _supersede_logged(changelog, line_id, new_text) -> bool:
    """True when the audit log proves that a supersede of `line_id` to `new_text` already ran."""
    return any(isinstance(e, dict) and e.get("field") == "user.md/supersede" and e.get("candidate_id") == line_id
               and e.get("new_value") == new_text for e in changelog)


def resolve_user_md_supersede(mem, items, paths=None):
    """Validate every entry against the file as it stands and resolve its target line.
    Returns (resolved, skipped, legacy_only): `resolved` = [{index, old, new, item, line_id, tag, quote}] for the
    lines that would change, `skipped` = entries that are already applied, `legacy_only` = (tag, new id) of entries
    whose target stands only in the project's user.md while the central profile is active (P2: skipped with a
    warning); `new id` is the PCn the migration gave a UCn line_id of this project, None for a match entry or
    when the queue has no such origin (T-050).
    Raises PlanError on the first problem.
    The quote is only checked for its FORM here (a non-empty string); whether it is true is decided at apply time."""
    if not isinstance(items, list):
        raise PlanError("user_md_supersede must be a list")
    if not items:
        return [], 0, []
    paths = _id_paths(mem, paths)
    text = _read_user_md_raw(mem, "user_md_supersede", paths)
    contents = [c for c, _eol in split_user_md(text)]
    first_h2 = _first_section_line(contents)
    changelog = None  # read only when a line_id entry finds no line (rerun proof)
    resolved, skipped, taken, seen_new, seen_target = [], 0, set(), set(), set()
    legacy_only, legacy = [], None
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("user_md_supersede entry is not an object")
        has_match, has_id = it.get("match") is not None, it.get("line_id") is not None
        if has_match == has_id:
            raise PlanError("user_md_supersede entry needs exactly one of 'match' or 'line_id'")
        tag = str(it.get("match") if has_match else it.get("line_id"))[:40]
        new = it.get("new_text")
        if not isinstance(new, str) or not new.strip():
            raise PlanError(f"user_md_supersede {tag!r}: 'new_text' is required")
        if any(ch in new for ch in LINE_SEPARATORS):
            raise PlanError(f"user_md_supersede {tag!r}: 'new_text' must be one line")
        if not _BULLET_LINE.match(new):
            raise PlanError(f"user_md_supersede {tag!r}: 'new_text' must be a bullet line ('- ...')")
        if is_placeholder_line(new):
            raise PlanError(f"user_md_supersede {tag!r}: 'new_text' is a placeholder")
        reason = it.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise PlanError(f"user_md_supersede {tag!r}: 'reason' is required")
        clean_plain(it.get("plain"), f"user_md_supersede {tag!r}")
        if not _clean_quote(it.get("quote")):
            # D7: replacing a profile line needs the user's own words. A missing quote is a form error; a quote
            # that cannot be verified later only skips this entry.
            raise PlanError(f"user_md_supersede {tag!r}: 'quote' is required (the user's literal words that justify "
                            f"the change, as a string)")
        if it.get("by", "agent") not in CORRECTION_DECIDERS:
            raise PlanError(f"user_md_supersede {tag!r}: 'by' must be one of {CORRECTION_DECIDERS}")
        if it.get("trust_source", "conversation") != "conversation":
            # Same boundary as Step 6.1: profile text may only originate from the user's own conversation.
            raise PlanError(f"user_md_supersede {tag!r}: trust_source must be 'conversation' "
                            f"(memory-poisoning defense), got {it.get('trust_source')!r}")
        if new in seen_new:
            raise PlanError(f"user_md_supersede {tag!r}: 'new_text' is the same as in another entry of this plan "
                            f"(two entries would leave the same line twice)")
        seen_new.add(new)
        line_id = None
        if has_match:
            old = it["match"]
            if not isinstance(old, str) or not old.strip() or "\n" in old or "\r" in old:
                raise PlanError(f"user_md_supersede {tag!r}: 'match' must be one non-empty line")
            target = ("match", old)
        else:
            line_id = it["line_id"]
            if not isinstance(line_id, str) or not _LINE_ID.fullmatch(line_id):
                raise PlanError(f"user_md_supersede: invalid line_id {line_id!r} (expected a candidate id like UC12)")
            target = ("line_id", line_id)
        if target in seen_target:
            raise PlanError(f"user_md_supersede {tag!r}: targets the same line twice")
        seen_target.add(target)
        if has_match:
            hits = [i for i, c in enumerate(contents) if c == old]
        else:
            cite = re.compile(r"[\[(]\s*" + re.escape(line_id) + r"\s*[,\])]")
            hits = [i for i, c in enumerate(contents) if cite.search(c)]
        if len(hits) > 1:
            raise PlanError(f"user_md_supersede {tag!r}: the target occurs {len(hits)} times - not guessing")
        if not hits:
            if has_match:
                applied = contents.count(new) == 1  # the old line is gone and the new one stands once
            else:
                # the new line no longer cites the id, so only the audit log can prove an earlier run (D6)
                if changelog is None:
                    changelog = load_json(paths.root, paths.changelog, [])
                applied = new in contents and _supersede_logged(changelog, line_id, new)
            if applied:
                skipped += 1  # applied by an earlier run
                continue
            if paths.central:
                if legacy is None:
                    legacy = _legacy_contents(mem)
                if (old in legacy) if has_match else any(cite.search(c) for c in legacy):
                    # the model still saw the old project file; not an error of the plan
                    legacy_only.append((tag, None if has_match else _migrated_id(mem, paths, line_id)))
                    continue
            raise PlanError(f"user_md_supersede {tag!r}: no such line in {os.path.basename(paths.md)}")
        idx = hits[0]
        if idx in taken:
            raise PlanError(f"user_md_supersede {tag!r}: targets the same line twice")
        taken.add(idx)  # before the no-op skip: an unchanged entry still claims its line (Codex round 2, P1-B2-R2-05)
        if idx < first_h2:
            raise PlanError(f"user_md_supersede {tag!r}: the target lies in the preamble (before the first '## ' heading) - "
                            f"only a bullet line inside a section can be replaced")
        old = contents[idx]
        if old == new:
            skipped += 1
            continue
        if not _BULLET_LINE.match(old):
            raise PlanError(f"user_md_supersede {tag!r}: the target is not a bullet line (heading, preamble or text)")
        if is_placeholder_line(old):
            raise PlanError(f"user_md_supersede {tag!r}: the target is a placeholder line")
        if new in contents:
            raise PlanError(f"user_md_supersede {tag!r}: 'new_text' already stands in {os.path.basename(paths.md)} "
                            f"as another line")
        resolved.append({"index": idx, "old": old, "new": new, "item": it, "line_id": line_id, "tag": tag,
                         "quote": _clean_quote(it.get("quote"))})
    return resolved, skipped, legacy_only


def validate_user_md_supersede(mem, plan, paths=None):
    if "user_md_supersede" in plan:
        resolve_user_md_supersede(mem, plan["user_md_supersede"], paths)


def apply_user_md_supersede(mem, plan, date, dry, touched, tally, session_id="", transcript=None, paths=None):
    """Plan section `user_md_supersede`: the audit entry goes into user-changelog.json FIRST, then the
    file is rewritten with exactly the target lines replaced (see the contract above).

    D7: an entry is applied only when its `quote` is verified against the session transcript
    (scripts/identity_quote.py). An entry whose quote is not verified is skipped - nothing
    is written for it, a warning and `tally.supersede_skipped_unverified` say so - and the rest of the plan runs."""
    items = plan.get("user_md_supersede") or []
    if not items:
        return
    paths = _id_paths(mem, paths)
    resolved, skipped, legacy_only = resolve_user_md_supersede(mem, items, paths)
    tally["supersede_skipped_unchanged"] += skipped
    for tag, new_id in legacy_only:
        tally["supersede_skipped_legacy"] += 1
        hint = (f"; the migration moved it to profile.md as {new_id} - send the entry again with line_id {new_id}"
                if new_id else "")
        tally["warnings"].append(f"user_md_supersede {tag!r}: line not in profile.md - it stands only in the "
                                 f"project's user.md, which the central profile replaces; entry skipped, nothing "
                                 f"written for it{hint}")
    if not resolved:
        return
    verdicts, reasons = _verify_identity_quotes([r["quote"] for r in resolved], session_id, transcript, tally)
    kept = []
    for r in resolved:
        if verdicts.get(r["quote"]) is True:
            kept.append(r)
            if not _quote_related(r["quote"], r["new"]):
                tally["quote_unrelated"].append("supersede:" + r["tag"])
                tally["warnings"].append(f"user_md_supersede {r['tag']!r}: the verified quote shares no content word with "
                                         f"new_text - check that it really supports the change")
            if _polarity_differs(r["quote"], r["new"]):
                tally["quote_polarity"].append("supersede:" + r["tag"])  # calibration data only, no warning (noise)
        else:
            why = reasons.get(r["quote"]) or ("not verified" if verdicts.get(r["quote"]) is False else "no transcript")
            tally["supersede_skipped_unverified"] += 1
            tally["warnings"].append(f"user_md_supersede {r['tag']!r}: quote not verified ({why}) - entry skipped, "
                                     f"nothing written for it")
    resolved = kept
    if not resolved:
        return
    lines = split_user_md(_read_user_md_raw(mem, "user_md_supersede", paths))
    changelog = load_json(paths.root, paths.changelog, [])
    # A previous run may have died between the changelog write and the file write: its entries are the
    # tail of the log. Do not write them a second time.
    recent = [(e.get("field"), e.get("old_value"), e.get("new_value"), e.get("reason"), e.get("plain"), e.get("by"))
              for e in changelog[-len(resolved):] if isinstance(e, dict)]
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    entries = []
    for r in resolved:
        it = r["item"]
        entry = {"ts": now, "field": "user.md/supersede", "old_value": r["old"], "new_value": r["new"],
                 "reason": " ".join(it["reason"].split()), "plain": clean_plain(it["plain"], "user_md_supersede"),
                 "quote": r["quote"], "quote_verified": True,
                 "by": it.get("by", "agent"), "session": session_id or None}
        if r["line_id"]:
            entry["candidate_id"] = r["line_id"]
        if paths.central:
            entry["origin"] = _origin(mem)
        key = (entry["field"], entry["old_value"], entry["new_value"], entry["reason"], entry["plain"], entry["by"])
        if key not in recent:
            entries.append(entry)
        lines[r["index"]] = (r["new"], lines[r["index"]][1])
        if looks_mojibake(r["new"]):
            tally["warnings"].append(f"user.md: superseded line still looks like Mojibake: {r['new'][:40]}")
        tally["user_lines_superseded"] += 1
    if entries:
        # audit entry BEFORE the edit - the changelog-first contract
        write_json(paths.root, paths.changelog, changelog + entries, dry, touched, via="identity")
    write_atomic(paths.root, paths.md, "".join(c + eol for c, eol in lines), dry, touched, via="identity")


# Release 5.11.0 (owner go 2026-11-03): identity slimmed down.
# `identity_expire`: one-off observations that nobody named again are marked "expired" - never deleted.
# `user_md_retire`: remove one profile line losslessly - the old text goes into the changelog FIRST, a verified
# quote of the user is required (like user_md_supersede).
EXPIRE_MIN_DAYS = 14
EXPIRE_MAX_DAYS = 3650


def validate_identity_expire(plan):
    if "identity_expire" not in plan:
        return
    it = plan["identity_expire"]
    if not isinstance(it, dict):
        raise PlanError("identity_expire must be an object {older_than_days, reason}")
    days = it.get("older_than_days")
    if not isinstance(days, int) or isinstance(days, bool) or not EXPIRE_MIN_DAYS <= days <= EXPIRE_MAX_DAYS:
        # the upper bound keeps the date arithmetic of the applier possible (Codex 5.11 V1-02: OverflowError after writes)
        raise PlanError(f"identity_expire: 'older_than_days' must be an integer {EXPIRE_MIN_DAYS}..{EXPIRE_MAX_DAYS}, "
                        f"got {days!r}")
    if not isinstance(it.get("reason"), str) or not it["reason"].strip():
        raise PlanError("identity_expire: 'reason' is required")
    try:
        _expire_cutoff(plan.get("date") or _dt.date.today().isoformat(), days)
    except OverflowError:   # a date near year 1 used to raise after the first writes (DCO #10282)
        raise PlanError(f"identity_expire: {days} days before plan date {plan.get('date')!r} is no date") from None


def _expire_cutoff(date, days):
    return _dt.date.fromisoformat(date) - _dt.timedelta(days=int(days))


def apply_identity_expire(mem, plan, date, dry, touched, tally, paths=None):
    it = plan.get("identity_expire")
    if not it:
        return
    paths = _id_paths(mem, paths)
    queue = load_json(paths.root, paths.queue, [])
    cutoff = _expire_cutoff(date, it["older_than_days"])
    reason = " ".join(it["reason"].split())
    for c in queue:
        if not isinstance(c, dict) or c.get("status") not in PLAN_CANDIDATE_STATUSES:
            continue
        try:
            occ = int(c.get("occurrences", 1))
            seen = _dt.date.fromisoformat(str(c.get("last_seen") or c.get("first_seen") or "")[:10])
        except (TypeError, ValueError):
            continue  # no readable date or count: never expire on a guess
        if occ <= 1 and seen < cutoff:
            c.update(expired_from=c["status"], status="expired", expired_at=date, expired_reason=reason)
            tally["candidates_expired"] += 1
            tally["candidates_expired_ids"].append(str(c.get("id")))
    if tally["candidates_expired"]:
        write_json(paths.root, paths.queue, queue, dry, touched, via="identity")
    tally["queue_open"] = sum(1 for c in queue if isinstance(c, dict) and c.get("status") not in ("promoted", "expired"))


def _retire_logged(changelog, line_id, old) -> bool:
    for e in changelog or []:
        if isinstance(e, dict) and e.get("field") == "user.md/retire":
            if (line_id and e.get("candidate_id") == line_id) or (old is not None and e.get("old_value") == old):
                return True
    return False


def resolve_user_md_retire(mem, items, paths=None):
    """(resolved, skipped, legacy_only) for plan section `user_md_retire`; every form error raises PlanError
    before the first byte. Same targeting rules as user_md_supersede (exactly one of match | line_id, one line,
    a bullet inside a section, no placeholder)."""
    if not isinstance(items, list):
        raise PlanError("user_md_retire must be a list")
    if not items:
        return [], 0, []
    paths = _id_paths(mem, paths)
    contents = [c for c, _eol in split_user_md(_read_user_md_raw(mem, "user_md_retire", paths))]
    first_h2 = _first_section_line(contents)
    changelog = None
    resolved, skipped, taken, legacy_only, legacy = [], 0, set(), [], None
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("user_md_retire entry is not an object")
        has_match, has_id = it.get("match") is not None, it.get("line_id") is not None
        if has_match == has_id:
            raise PlanError("user_md_retire entry needs exactly one of 'match' or 'line_id'")
        tag = str(it.get("match") if has_match else it.get("line_id"))[:40]
        if not isinstance(it.get("reason"), str) or not it["reason"].strip():
            raise PlanError(f"user_md_retire {tag!r}: 'reason' is required")
        clean_plain(it.get("plain"), f"user_md_retire {tag!r}")
        if not _clean_quote(it.get("quote")):
            raise PlanError(f"user_md_retire {tag!r}: 'quote' is required (the user's literal words)")
        if it.get("by", "agent") not in CORRECTION_DECIDERS:
            raise PlanError(f"user_md_retire {tag!r}: 'by' must be one of {CORRECTION_DECIDERS}")
        if it.get("trust_source", "conversation") != "conversation":
            raise PlanError(f"user_md_retire {tag!r}: trust_source must be 'conversation', got {it.get('trust_source')!r}")
        line_id, old = None, None
        if has_match:
            old = it["match"]
            if not isinstance(old, str) or not old.strip() or "\n" in old or "\r" in old:
                raise PlanError(f"user_md_retire {tag!r}: 'match' must be one non-empty line")
            hits = [i for i, c in enumerate(contents) if c == old]
        else:
            line_id = it["line_id"]
            if not isinstance(line_id, str) or not _LINE_ID.fullmatch(line_id):
                raise PlanError(f"user_md_retire: invalid line_id {line_id!r}")
            cite = re.compile(r"[\[(]\s*" + re.escape(line_id) + r"\s*[,\])]")
            hits = [i for i, c in enumerate(contents) if cite.search(c)]
        if len(hits) > 1:
            raise PlanError(f"user_md_retire {tag!r}: the target occurs {len(hits)} times - not guessing")
        if not hits:
            if changelog is None:
                changelog = load_json(paths.root, paths.changelog, [])
            if _retire_logged(changelog, line_id, old):
                skipped += 1
                continue
            if paths.central:
                if legacy is None:
                    legacy = _legacy_contents(mem)
                if (old in legacy) if has_match else any(cite.search(c) for c in legacy):
                    legacy_only.append(tag)
                    continue
            raise PlanError(f"user_md_retire {tag!r}: no such line in {os.path.basename(paths.md)}")
        idx = hits[0]
        if idx in taken:
            raise PlanError(f"user_md_retire {tag!r}: targets the same line twice")
        taken.add(idx)
        if idx < first_h2:
            raise PlanError(f"user_md_retire {tag!r}: the target lies in the preamble (before the first '## ' heading)")
        target = contents[idx]
        if not _BULLET_LINE.match(target):
            raise PlanError(f"user_md_retire {tag!r}: the target is not a bullet line (heading, preamble or text)")
        if is_placeholder_line(target):
            raise PlanError(f"user_md_retire {tag!r}: the target is a placeholder line")
        cited = _CITED_AT_END.search(target) or _CITED_ID.search(target)
        resolved.append({"index": idx, "old": target, "item": it, "tag": tag, "quote": _clean_quote(it.get("quote")),
                         "line_id": line_id or (cited.group(1) if cited else None)})
    return resolved, skipped, legacy_only


def validate_user_md_retire(mem, plan, paths=None):
    if "user_md_retire" not in plan:
        return
    corr = plan.get("corrections")
    if plan.get("user_md_supersede") or (isinstance(corr, dict) and corr.get("user_md")):
        # Both are checked against the file as it is now; the earlier writer would change the retire target and the
        # plan would fail half-applied (Codex 5.11 V1-01). One writer on the profile per plan.
        raise PlanError("user_md_retire cannot share a plan with user_md_supersede or corrections.user_md - "
                        "send them as separate calls")
    resolve_user_md_retire(mem, plan["user_md_retire"], paths)


def apply_user_md_retire(mem, plan, date, dry, touched, tally, session_id="", transcript=None, paths=None):
    items = plan.get("user_md_retire") or []
    if not items:
        return
    paths = _id_paths(mem, paths)
    resolved, skipped, legacy_only = resolve_user_md_retire(mem, items, paths)
    tally["retire_skipped_unchanged"] += skipped
    for tag in legacy_only:
        tally["retire_skipped_legacy"] += 1
        tally["warnings"].append(f"user_md_retire {tag!r}: line not in profile.md - entry skipped")
    if not resolved:
        return
    verdicts, reasons = _verify_identity_quotes([r["quote"] for r in resolved], session_id, transcript, tally)
    kept = []
    for r in resolved:
        if verdicts.get(r["quote"]) is True:
            kept.append(r)
        else:
            why = reasons.get(r["quote"]) or ("not verified" if verdicts.get(r["quote"]) is False else "no transcript")
            tally["retire_skipped_unverified"] += 1
            tally["warnings"].append(f"user_md_retire {r['tag']!r}: quote not verified ({why}) - entry skipped, "
                                     f"nothing written for it")
    if not kept:
        return
    lines = split_user_md(_read_user_md_raw(mem, "user_md_retire", paths))
    changelog = load_json(paths.root, paths.changelog, [])
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    entries = []
    # Only the tail can hold the entries of a run that died between the changelog write and the file write - and only
    # from THIS session. An older retire of the same text, or one from another session, is history (the line came back
    # later) and gets its own new entry (Codex 5.11 V1-03). The run must END the log: any other entry after a retire
    # means the session went on, so that retire finished and is history too (DCO #10282).
    recent = []
    for e in reversed(changelog[-len(kept):]):
        if not (isinstance(e, dict) and session_id and e.get("session") == session_id
                and e.get("field") == "user.md/retire"):
            break
        recent.append(e)
    for r in kept:
        it = r["item"]
        entry = {"ts": now, "field": "user.md/retire", "old_value": r["old"], "new_value": None,
                 "reason": " ".join(it["reason"].split()), "plain": clean_plain(it["plain"], "user_md_retire"),
                 "quote": r["quote"], "quote_verified": True, "by": it.get("by", "agent"),
                 "session": session_id or None}
        if r["line_id"]:
            entry["candidate_id"] = r["line_id"]
        if paths.central:
            entry["origin"] = _origin(mem)
        if not _retire_logged(recent, None, r["old"]):
            entries.append(entry)
        tally["user_lines_retired"] += 1
    if entries:
        # audit entry BEFORE the edit - the same ordering contract as supersede
        write_json(paths.root, paths.changelog, changelog + entries, dry, touched, via="identity")
    drop = {r["index"] for r in kept}
    write_atomic(paths.root, paths.md, "".join(c + eol for i, (c, eol) in enumerate(lines) if i not in drop),
                 dry, touched, via="identity")


# Learnings mixed form (DCO #9869, owner decision F4 2026-10-22). A normal learning
# is curated by the agent alone (Step 3d). A RULE-CLASS learning - one that changes
# a rule or the constitution - is held back from both projections until
#   1. a second model has explained it in plain words (`rule_explanations`, the
#      Erklaerbogen), and
#   2. the owner has given his go in his own words (`rule_releases`, field
#      `owner_go`; owner decision F4 2026-11-15 replaced the former two sentences).
# No live model call: the script only marks, stores the explanation it is handed and
# checks the shape; who explains is the session's job (wrap-up Step 3f).
RULE_TAGS = {"regel", "regeln", "rule", "rules", "verfassung", "constitution"}
RELEASE_OPEN = ("needs_explanation", "explained")
EXPLAIN_VERDICTS = ("confirms", "contradicts", "unsure")
OWNER_GO_MAX = 400
OWNER_GO_MIN_WORDS = 3  # a bare "Go" or "Ja" is not "in his own words"
SHEET_COPY_MAX = 0.9


def is_rule_class(row) -> bool:
    return isinstance(row, dict) and row.get("rule_class") is True


def rule_class_open(rows):
    """Store-wide queue of rule-class learnings still in the gate."""
    out = {"needs_explanation": [], "explained": []}
    for r in rows:
        if is_rule_class(r) and not r.get("superseded_by"):
            st = (r.get("release") or {}).get("status", "needs_explanation")
            if st in out:
                out[st].append(str(r.get("id")))
    return out


def validate_rule_gate(mem, plan):
    exps, rels = plan.get("rule_explanations"), plan.get("rule_releases")
    for name, items in (("rule_explanations", exps), ("rule_releases", rels)):
        if items is not None and not isinstance(items, list):
            raise PlanError(f"{name} must be a list")
    if not exps and not rels:
        return
    live = {str(r.get("id")): r for r in load_json(mem, "learnings/learnings.json", []) if isinstance(r, dict)}
    seen = set()
    for it in (exps or []):
        if not isinstance(it, dict):
            raise PlanError("rule explanation is not an object")
        lid = str(it.get("id") or "").strip()
        row = live.get(lid)
        if row is None:
            raise PlanError(f"rule explanation points at unknown learning {lid!r}")
        if not is_rule_class(row) or row.get("superseded_by"):
            raise PlanError(f"{lid} is not a live rule-class learning")
        if (row.get("release") or {}).get("status") not in RELEASE_OPEN:
            raise PlanError(f"{lid}: release state is {(row.get('release') or {}).get('status')!r} - "
                            f"explain only while the gate is open")
        for field in ("explained_by", "risk"):
            if not isinstance(it.get(field), str) or not it[field].strip():
                raise PlanError(f"rule explanation {lid}: '{field}' is required")
        clean_plain(it.get("plain"), f"rule explanation {lid}")  # P1: same limits as every owner-facing proposal
        if it.get("verdict") not in EXPLAIN_VERDICTS:
            raise PlanError(f"rule explanation {lid}: 'verdict' must be one of {EXPLAIN_VERDICTS}")
        if "affects" in it and not (isinstance(it["affects"], list) and all(isinstance(a, str) for a in it["affects"])):
            raise PlanError(f"rule explanation {lid}: 'affects' must be a list of strings")
        if ("exp", lid) in seen:
            raise PlanError(f"rule explanation {lid} appears twice")
        seen.add(("exp", lid))
    for it in (rels or []):
        if not isinstance(it, dict):
            raise PlanError("rule release is not an object")
        lid = str(it.get("id") or "").strip()
        row = live.get(lid)
        if row is None:
            raise PlanError(f"rule release points at unknown learning {lid!r}")
        if not is_rule_class(row) or row.get("superseded_by"):
            raise PlanError(f"{lid} is not a live rule-class learning")
        if it.get("by") != "owner":
            raise PlanError(f"rule release {lid}: only the owner releases a rule-class learning ('by': 'owner') - "
                            f"a self-declaration the script cannot verify; write it only after the owner's own sentences")
        status = it.get("status", "released")
        if status not in ("released", "rejected"):
            raise PlanError(f"rule release {lid}: status must be 'released' or 'rejected'")
        if ("rel", lid) in seen:
            raise PlanError(f"rule release {lid} appears twice")
        seen.add(("rel", lid))
        if "two_sentences" in it:  # before the rejected branch: the old field is refused in every plan
            raise PlanError(f"rule release {lid}: 'two_sentences' was replaced by 'owner_go' "
                            f"(F4 since 2026-11-15: the owner's go in his own words, verbatim)")
        if status == "rejected":
            continue
        rel = row.get("release") or {}
        if rel.get("status") != "explained":
            raise PlanError(f"rule release {lid}: release state is {rel.get('status')!r} - the second "
                            f"model's explanation must be on file first")
        text = it.get("owner_go")
        if not isinstance(text, str) or not text.strip():
            raise PlanError(f"rule release {lid}: 'owner_go' (the owner's go in his own words) is required")
        # a word holds at least one letter or digit: "Go . ." is one word, not three
        if sum(1 for w in text.split() if any(ch.isalnum() for ch in w)) < OWNER_GO_MIN_WORDS:
            raise PlanError(f"rule release {lid}: 'owner_go' needs at least {OWNER_GO_MIN_WORDS} words of the "
                            f"owner's own - a bare go does not show he understood the rule")
        if len(text) > OWNER_GO_MAX:
            raise PlanError(f"rule release {lid}: 'owner_go' longer than {OWNER_GO_MAX} characters")
        for source in ((rel.get("sheet") or {}).get("plain"), row.get("text")):
            if source and difflib.SequenceMatcher(None, norm(text), norm(source)).ratio() >= SHEET_COPY_MAX:
                raise PlanError(f"rule release {lid}: 'owner_go' is a copy of the sheet or the rule - "
                                f"the point is that the owner says it in his own words")


def apply_rule_explanations(mem, plan, date, dry, touched, tally):
    items = plan.get("rule_explanations") or []
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    for it in items:
        row = by_id[str(it["id"]).strip()]
        sheet = {k: " ".join(str(it[k]).split()) for k in ("plain", "risk")}
        sheet["verdict"] = it["verdict"]
        for opt in ("why", "counter_note"):
            if isinstance(it.get(opt), str) and it[opt].strip():
                sheet[opt] = " ".join(it[opt].split())
        if it.get("affects"):
            sheet["affects"] = list(it["affects"])
        row["release"] = {"status": "explained", "explained_by": " ".join(it["explained_by"].split()),
                          "explained_at": date, "sheet": sheet}
        tally["rule_explained"].append(str(row["id"]))
    write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
    refresh_queues(rows, tally)


def apply_rule_releases(mem, plan, date, dry, touched, tally):
    items = plan.get("rule_releases") or []
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    for it in items:
        row = by_id[str(it["id"]).strip()]
        status = it.get("status", "released")
        before = row.get("bridge_status")
        rel = dict(row.get("release") or {})
        if status == "released":
            rel.update({"status": "released", "released_by": "owner", "released_at": date,
                        "owner_go": " ".join(it["owner_go"].split())})
            row["bridge_status"] = "approved"
            row["bridge_note"] = f"{date} owner: Regel-Freigabe per Go in eigenen Worten"
            tally["bridge_approved"].append(str(row["id"]))
        else:
            rel.update({"status": "rejected", "rejected_by": "owner", "rejected_at": date})
            row["bridge_status"] = "rejected"
            note = " ".join(str(it.get("note") or "").split()) or "keine Angabe"
            row["bridge_note"] = f"{date} owner: {note}"
            tally["bridge_rejected"].append(str(row["id"]))
        row["release"] = rel
        if before != row["bridge_status"]:
            tally["bridge_status_changed"] += 1
        tally["rule_released" if status == "released" else "rule_rejected"].append(str(row["id"]))
    write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
    refresh_queues(rows, tally)


# A member id is local (Lnn of THIS store) and must exist as a live learning. A
# qualified one ("dome-dynamics/L31", "native:<slug>/<file>:<sha8>") is evidence
# from elsewhere: there is no cross-repo lookup, so its rule_class / release state
# cannot be checked and the pointer would carry the rule past the gate. It is
# refused until such a lookup exists (DCO #10062 (1)).
_LOCAL_MEMBER = re.compile(r"^[A-Za-z-]*\d+$")


def _anchor_key(anchor):
    path, frag = split_anchor(anchor)
    return os.path.normcase(os.path.abspath(path)), frag.strip().lower()


# P3-A: a pointer names its rule with one `rid:<id>` tag (rule catalog id, e.g. rid:R25); a run that
# writes many pointers at once tags them `condense:<date>` so `principle_retire` can take the run back.
_RID = "rid:"
_CONDENSE = re.compile(r"^condense:\S+$")


def _rids(tags):
    return [t for t in (tags or []) if isinstance(t, str) and t.startswith(_RID)]


def _condense_tag(tags):
    return next((t for t in (tags or []) if isinstance(t, str) and _CONDENSE.match(t)), None)


def member_sha(row) -> str:
    """sha256 of a member's text, the content a pointer stands on. A plan built from an older state of
    the store carries it per member (`member_sha`), the applier compares it under the lock."""
    return hashlib.sha256(str((row or {}).get("text") or "").encode("utf-8")).hexdigest()


def held_rules():
    """-> (held rids, held anchor keys) from `held_rules` in ~/.claude/agentic-os.local.json: rules whose
    rule-class release is on hold (P3-A). Read at call time; each entry is a rule id (`R11` or `rid:R11`)
    or an anchor. A broken entry is ignored, never a crash - the list only ever refuses."""
    rids, anchors = set(), set()
    for h in (local_config().get("held_rules") or []):
        if not isinstance(h, str) or not h.strip():
            continue
        h = h.strip()
        if re.fullmatch(r"(rid:)?R\d+", h):
            rids.add(h if h.startswith(_RID) else _RID + h)
        else:
            anchors.add(_anchor_key(h))
    return rids, anchors


def validate_principles(mem, plan):
    """Pointer shape, before the first byte (D-021 (4)): the rule's wording lives at
    `anchor`, so an anchor that does not resolve TODAY is refused."""
    items = plan.get("principles") or []
    if not items:
        return
    if plan.get("principle_retire"):
        raise PlanError("'principles' and 'principle_retire' in one plan - send them as two plans "
                        "(retire first), each is checked against the store as it stands")
    # ids as the corrections applier resolves them (_correction_common strips them, Codex P3-A-04-R2-01)
    corrected = {str(c.get("id") or "").strip() for c in ((plan.get("corrections") or {}).get("learnings") or [])
                 if isinstance(c, dict)} if isinstance(plan.get("corrections"), dict) else set()
    live = {str(r.get("id")): r for r in load_json(mem, "learnings/learnings.json", [])
            if isinstance(r, dict)}
    existing = {_anchor_key(r.get("anchor")): list(r.get("derived_from") or []) for r in live.values()
                if r.get("kind") == "principle" and not r.get("superseded_by")}
    existing_rid = {_anchor_key(r.get("anchor")): (_rids(r.get("tags")) or [None])[0] for r in live.values()
                    if r.get("kind") == "principle" and not r.get("superseded_by")}
    held_rids, held_anchors = held_rules()
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("principle entry is not an object")
        if not str(it.get("summary") or "").strip():
            raise PlanError("principle without 'summary'")
        clean_plain(it.get("plain"), f"principle {str(it.get('anchor') or '')[:60]!r}")  # D11: shown on the card
        anchor = str(it.get("anchor") or "").strip()
        if not anchor:
            raise PlanError("principle without 'anchor'")
        if not anchor_ok(anchor):
            raise PlanError(f"principle anchor does not resolve: {anchor}")
        tags = it.get("tags", [])
        if tags is None:
            tags = []
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise PlanError(f"principle '{anchor}': tags is not a list of strings")
        rids = _rids(tags)
        if len(rids) > 1:
            raise PlanError(f"principle '{anchor}' names {len(rids)} rules ({', '.join(rids)}) - one rid: per pointer")
        key = _anchor_key(anchor)
        # the target pointer's own rid counts too: a card without rid: must not grow a held rule (P3-A-03)
        own = [existing_rid[key]] if existing_rid.get(key) else []
        held = [r for r in dict.fromkeys(rids + own) if r in held_rids] + (["anchor"] if key in held_anchors else [])
        if held:
            raise PlanError(f"principle '{anchor}' is on the hold list (held_rules in agentic-os.local.json: "
                            f"{', '.join(held)}) - its rule-class release is pending")
        if rids and existing_rid.get(key) and existing_rid[key] != rids[0]:
            # one anchor without fragment can carry several rules; a merge across rules would mix them
            raise PlanError(f"principle '{anchor}' ({rids[0]}) would merge into the pointer of {existing_rid[key]} "
                            f"on the same anchor - give the rule its own fragment (^r-...)")
        members = it.get("members")
        if not isinstance(members, list) or not members or not all(isinstance(m, str) for m in members):
            raise PlanError(f"principle '{anchor}' needs a non-empty list of member ids")
        if len(members) > DERIVED_MAX:
            raise PlanError(f"principle '{anchor}' has {len(members)} members (max {DERIVED_MAX})")
        for m in members:
            if not _LOCAL_MEMBER.match(m):
                raise PlanError(
                    f"principle member {m!r} is a qualified id (other store or native note) - the rule_class "
                    f"gate cannot be checked without a cross-repo lookup, so only local Lnn ids of this store "
                    f"are accepted as members; keep the cross-store evidence in the summary/anchor text instead")
            if m not in live:
                raise PlanError(f"principle member {m} is not a live learning of this store")
            if live[m].get("kind") == "principle":
                raise PlanError(f"principle member {m} is itself a pointer")
            if live[m].get("superseded_by"):
                raise PlanError(f"principle member {m} is superseded - point at its successor")
            if is_rule_class(live[m]) and (live[m].get("release") or {}).get("status") != "released":
                # the pointer is approved the moment it is written - it would carry the
                # rule past the gate (DCO #10057 (1)); the member needs the same gate first
                raise PlanError(
                    f"principle member {m} is a rule-class learning (release state "
                    f"{(live[m].get('release') or {}).get('status', 'needs_explanation')!r}) - it needs the "
                    f"gate first ('rule_explanations', then the owner's 'rule_releases')")
        shas = it.get("member_sha")
        if shas is not None:
            # P3-A: a plan built earlier stands on the members' text as it was then. Checked here, under
            # the store lock and before the first byte: one changed member rejects the whole plan.
            if not isinstance(shas, dict) or set(shas) != set(members):
                raise PlanError(f"principle '{anchor}': member_sha must name exactly its members")
            for m, want in shas.items():
                if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{12,64}", want):
                    raise PlanError(f"principle '{anchor}': member_sha of {m} is not a hex sha256 (>= 12 chars)")
                if not member_sha(live[m]).startswith(want):
                    raise PlanError(f"principle member {m} changed since the plan was built (member_sha) - "
                                    f"rebuild the plan from the current store")
        # The merge with an existing pointer is bounded HERE, before any applier
        # writes - not in apply_principles after the iteration log (Codex round 2).
        merged = list(dict.fromkeys(existing.get(key, []) + members))
        if len(merged) > DERIVED_MAX:
            raise PlanError(f"principle '{anchor}' would hold {len(merged)} members (max {DERIVED_MAX})")
        hit = [m for m in merged if m in corrected]
        if hit:
            # the correction runs first and can reset a rule-class release this check still saw (P3-A-04), for a
            # new member and for one the pointer already holds (R2-02); the pointer also stands on the members'
            # text - one plan for the text, the next for the pointer
            raise PlanError(f"principle '{anchor}': member {', '.join(hit)} is corrected in the same plan - send the "
                            f"correction first, the pointer in a second plan")
        existing[key] = merged
        if rids and not existing_rid.get(key):
            existing_rid[key] = rids[0]


def apply_principles(mem, plan, date, dry, touched, tally):
    """Plan section `principles` (5.4.0, D-021 (4)): one pointer row per rule.

    The pointer is a learning with kind "principle": summary (the rule, <= 150
    chars), anchor (where the wording lives), derived_from (the members, which
    stay byte-identical), importance = max of the local members, no
    review_after. The same anchor again merges members into the existing
    pointer instead of adding a row. Written only after the owner's gate
    (/agentic-os:maintain, the Pflegelauf) - wrap-up never emits this section.
    """
    items = plan.get("principles") or []
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    archive = archived_rows(mem, "learnings/learnings.json")
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    pointers = {_anchor_key(r.get("anchor")): r for r in rows
                if isinstance(r, dict) and r.get("kind") == "principle" and not r.get("superseded_by")}
    added, changed, unchanged = [], 0, 0
    for it in items:
        members = list(dict.fromkeys(it["members"]))
        summary = " ".join(str(it["summary"]).split())
        plain = clean_plain(it.get("plain"), f"principle {it['anchor']!r}")
        tags = list(dict.fromkeys(it.get("tags") or []))
        key = _anchor_key(it["anchor"])
        ptr = pointers.get(key)
        if ptr is not None:
            old_members, old_tags = list(ptr.get("derived_from") or []), list(ptr.get("tags") or [])
            merged = list(dict.fromkeys(old_members + members))
            if len(merged) > DERIVED_MAX:
                raise PlanError(f"pointer {ptr.get('id')} would hold {len(merged)} members (max {DERIVED_MAX})")
            new_tags = list(dict.fromkeys(old_tags + tags))
            imp = _pointer_importance(merged, by_id)
            if (merged == old_members and ptr.get("summary") == summary and ptr.get("plain") == plain
                    and new_tags == old_tags and ptr.get("importance") == imp):
                # P3-A: the same pointer sent again changes nothing - no last_relevant, no counter
                unchanged += 1
                continue
            # audit of every change to an existing pointer, so principle_retire can take a run back - also for one
            # created earlier in THIS plan: without it a second tag's merge would look like the creating tag (P3-A-01)
            ptr.setdefault("merges", []).append({
                "date": date, "tag": _condense_tag(tags),
                "added_members": [m for m in merged if m not in old_members],
                "old_summary": ptr.get("summary"), "old_plain": ptr.get("plain"),
                "old_tags": old_tags, "old_text": ptr.get("text")})
            if ptr not in added:
                changed += 1
            ptr["derived_from"], ptr["summary"], ptr["plain"], ptr["tags"] = merged, summary, plain, new_tags
            ptr["text"] = f"{summary} → {it['anchor']}"
            ptr["last_relevant"] = date
            ptr["importance"] = imp
        else:
            ptr = {"id": next_id(rows + added, "L", reserved=archive), "date": date, "kind": "principle",
                   "text": f"{summary} → {it['anchor']}", "summary": summary,
                   "anchor": str(it["anchor"]).strip(), "importance": _pointer_importance(members, by_id),
                   "plain": plain, "tags": tags, "layer": "long-term", "superseded_by": None,
                   "last_relevant": date, "derived_from": members, "bridge_status": "approved"}
            added.append(ptr)
            pointers[key] = ptr
        if len(summary) > SUMMARY_MAX:
            tally["warnings"].append(f"{ptr['id']}: summary {len(summary)} Zeichen > {SUMMARY_MAX}")
    tally["principles_added"] = len(added)
    tally["principles_updated"] = changed
    tally["principles_unchanged"] = unchanged
    tally["principle_ids"] = [str(p["id"]) for p in added]
    if not added and not changed:
        return  # idempotent: a plan that changes nothing writes nothing
    rows.extend(added)
    write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
    render_learnings_md(mem, rows, dry, touched)


def _pointer_importance(members, by_id):
    imps = [by_id[m].get("importance") for m in members if m in by_id]
    imps = [i for i in imps if isinstance(i, int) and not isinstance(i, bool) and 1 <= i <= 5]
    return max(imps) if imps else 3


def _retire_actions(rows, spec):
    """-> [(pointer, "retire" | "unmerge" | "skip")] for one principle_retire entry; PlanError when the
    entry cannot be taken back cleanly. By tag: a pointer CREATED under the tag is retired, a pointer the
    tag only merged into gets that merge undone (members, summary, plain, tags back), so a condense run
    leaves older pointers as they were. A newer merge under another tag on top blocks both - undo that first."""
    tag = spec.get("tag")
    out = []
    if spec.get("ids") is not None:
        by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
        for pid in spec["ids"]:
            row = by_id.get(pid)
            if row is None or row.get("kind") != "principle":
                raise PlanError(f"principle_retire: {pid} is not a pointer of this store")
            out.append((row, "skip" if row.get("superseded_by") else "retire"))
        return out
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") != "principle" or row.get("superseded_by"):
            continue
        merges = row.get("merges") or []
        hits = [i for i, m in enumerate(merges) if isinstance(m, dict) and m.get("tag") == tag]
        created = tag in ((merges[hits[0]].get("old_tags") or []) if hits else (row.get("tags") or []))
        if not hits and not created:
            continue
        first = 0 if created else hits[0]
        foreign = [m.get("tag") for m in merges[first:] if isinstance(m, dict) and m.get("tag") != tag]
        if foreign:
            raise PlanError(f"principle_retire {tag}: pointer {row.get('id')} has a newer change "
                            f"({foreign[-1] or 'without condense tag'}) - take that back first")
        out.append((row, "retire" if created else "unmerge"))
    return out


def validate_principle_retire(mem, plan):
    """Plan section `principle_retire` (P3-A): the way back for pointers, checked before the first byte."""
    items = plan.get("principle_retire")
    if items is None:
        return
    if not isinstance(items, list) or not items:
        raise PlanError("principle_retire must be a non-empty list")
    rows = load_json(mem, "learnings/learnings.json", [])
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("principle_retire entry is not an object")
        reason = " ".join(str(it.get("reason") or "").split()) if isinstance(it.get("reason"), str) else ""
        if not reason or len(reason) > 200:
            raise PlanError("principle_retire needs a 'reason' (1..200 characters)")
        has_ids, has_tag = it.get("ids") is not None, it.get("tag") is not None
        if has_ids == has_tag:
            raise PlanError("principle_retire takes either 'ids' or 'tag', not both and not neither")
        if has_ids and (not isinstance(it["ids"], list) or not it["ids"]
                        or not all(isinstance(i, str) and i for i in it["ids"])):
            raise PlanError("principle_retire 'ids' must be a non-empty list of pointer ids")
        if has_tag and not (isinstance(it["tag"], str) and _CONDENSE.match(it["tag"])):
            raise PlanError(f"principle_retire 'tag' must be a condense:<date> tag, got {it['tag']!r}")
        _retire_actions(rows, it)


def apply_principle_retire(mem, plan, date, dry, touched, tally):
    """Retire sets superseded_by = obsolete:<reason> (D-021: nothing is deleted, the members are plain
    learnings again); an unmerge restores the pointer as it stood before the tagged merge. A second run
    finds nothing live under the tag and changes nothing."""
    items = plan.get("principle_retire") or []
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    retired, unmerged, skipped = [], [], 0
    for it in items:
        reason = " ".join(str(it["reason"]).split())
        for row, action in _retire_actions(rows, it):
            if action == "skip":
                skipped += 1
            elif action == "retire":
                row["superseded_by"] = f"obsolete:{reason}"
                retired.append(str(row.get("id")))
            else:
                merges = row["merges"]
                cut = next(i for i, m in enumerate(merges) if isinstance(m, dict) and m.get("tag") == it["tag"])
                first, removed = merges[cut], {m for x in merges[cut:] for m in (x.get("added_members") or [])}
                row["derived_from"] = [m for m in (row.get("derived_from") or []) if m not in removed]
                for field in ("summary", "plain", "tags", "text"):
                    if first.get(f"old_{field}") is None:
                        row.pop(field, None)   # a legacy pointer had no such field
                    else:
                        row[field] = first[f"old_{field}"]
                row["importance"] = _pointer_importance(row["derived_from"], by_id)
                row["merges"] = merges[:cut]
                row.setdefault("unmerges", []).append({"date": date, "tag": it["tag"], "reason": reason,
                                                       "removed_members": sorted(removed)})
                unmerged.append(str(row.get("id")))
    tally["principles_retired"], tally["principles_unmerged"] = retired, unmerged
    tally["principle_retire_skipped"] = skipped
    if not retired and not unmerged:
        if not skipped:
            tally["warnings"].append("principle_retire: no live pointer matched - nothing to take back")
        return
    write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
    render_learnings_md(mem, rows, dry, touched)


# 6.0.0 Pflegelauf: the agent judges alone, so these refusals are the safety net. The section touches
# metadata only (superseded_by, review_after), never a row's text and never its existence (D-021).
LEARNING_UPDATE_FIELDS = {"id", "superseded_by", "review_after", "obsolete", "reason"}
LEARNING_UPDATE_MODES = ("superseded_by", "review_after", "obsolete")
LEARNING_UPDATE_REASON_MAX = 300
PFLEGELAUF_STAMP = "working/pflegelauf.json"


def _update_reason(it) -> str:
    reason = it.get("reason")
    return " ".join(reason.split()) if isinstance(reason, str) else ""


def validate_learning_updates(mem, plan):
    """Plan section `learning_updates` (6.0.0), checked before the first byte.

    Each entry names a local id, a reason (1..300 characters) and exactly one of
    `superseded_by` (a local id, or null to take a wrong verdict back),
    `review_after` (YYYY-MM-DD) and `obsolete: true` (verdict "gegenstandslos": the row
    describes something that is gone and nothing replaces it; written as
    `superseded_by = obsolete:pflegelauf-<date>`, refused on a row that is already
    superseded). `superseded_by` (set or cleared) and `obsolete` are refused on a
    rule-class learning, a pointer row and a member of a live pointer or of one the
    same plan writes - the run loosens no protection, those keep `principle_retire`
    and the rule-class gate; `review_after` is allowed on them (spec 5). A target must
    exist, differ from the id and be live, also after this plan (no chains, no pairs,
    not retired by the same plan's `principle_retire`), and must not be a pointer, a
    rejected or retired bridge entry or an unreleased rule-class learning. `obsolete` is refused on a source
    (`derived_from`) of a rule-class learning, of this plan's `learnings` or a live row (6.0.2).
    """
    if "pflegelauf_stamp" in plan and not isinstance(plan["pflegelauf_stamp"], bool):
        raise PlanError("pflegelauf_stamp must be a JSON bool")
    items = plan.get("learning_updates")
    if items is None:
        return
    if not isinstance(items, list):
        raise PlanError("learning_updates must be a list")
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    live = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    # principle_retire runs before this section: a pointer it retires is no live target any more
    retired = {str(r.get("id")) for spec in (plan.get("principle_retire") or [])
               for r, action in _retire_actions(rows, spec) if action == "retire"}
    members = {m for r in live.values() if r.get("kind") == "principle" and not r.get("superseded_by")
               for m in (r.get("derived_from") or []) if isinstance(m, str)}
    # a pointer of the same plan is written before this section runs: its members count as members already
    members |= {m for p in (plan.get("principles") or []) if isinstance(p, dict)
                for m in (p.get("members") or []) if isinstance(m, str)}
    # a row some other row is superseded by is that row's live successor: hiding it (superseded_by or obsolete)
    # would leave the other row pointing at nothing live - also across chunks (Codex 25.11.). Rows this plan
    # re-points or clears (superseded_by in the same plan) are left out: that frees their old successor. A review
    # date or 'obsolete' on such a row keeps its pointer, so it still counts.
    planned = {str(it.get("id")).strip() for it in items
               if isinstance(it, dict) and isinstance(it.get("id"), str) and "superseded_by" in it}
    incoming = {}
    for r in live.values():
        succ = r.get("superseded_by")
        if isinstance(succ, str) and str(r.get("id")) not in planned:
            incoming.setdefault(succ, []).append(str(r.get("id")))
    # 6.0.2 (Task-10a review): the source of a rule-class learning (derived_from) stays visible while the rule waits
    # in or has passed the rule gate - a rule proposal of the same plan and a live rule-class row of an earlier chunk
    rule_sources = {}
    for r in [*(x for x in live.values() if not x.get("superseded_by")),
              *(x for x in (plan.get("learnings") or []) if isinstance(x, dict))]:
        if _rule_like(r):
            for m in (r.get("derived_from") or []):
                if isinstance(m, str):
                    rule_sources.setdefault(m.strip(), str(r.get("id") or "Regelvorschlag dieses Plans"))
    seen, targets, obsoleted = set(), {}, set()
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("learning update is not an object")
        extra = sorted(set(it) - LEARNING_UPDATE_FIELDS)
        if extra:
            raise PlanError(f"learning update {it.get('id')!r}: unknown field(s) {', '.join(extra)} - the section "
                            f"sets superseded_by, review_after or obsolete, never the text")
        lid = it.get("id")
        if not isinstance(lid, str) or not _LOCAL_MEMBER.match(lid.strip()):
            raise PlanError(f"learning update id {lid!r} is not a local id of this store (Lnn); qualified ids "
                            f"(other store, native note) are refused")
        lid = lid.strip()
        row = live.get(lid)
        if row is None:
            raise PlanError(f"learning update points at unknown learning {lid}")
        if lid in seen:
            raise PlanError(f"learning update {lid} appears twice")
        seen.add(lid)
        reason = _update_reason(it)
        if not reason or len(reason) > LEARNING_UPDATE_REASON_MAX:
            raise PlanError(f"learning update {lid} needs a 'reason' (1..{LEARNING_UPDATE_REASON_MAX} characters)")
        if sum(k in it for k in LEARNING_UPDATE_MODES) != 1:
            raise PlanError(f"learning update {lid} takes exactly one of 'superseded_by', 'review_after' and "
                            f"'obsolete'")
        if "obsolete" in it and it["obsolete"] is not True:
            raise PlanError(f"learning update {lid}: obsolete must be true (JSON bool) - to take 'gegenstandslos' "
                            f"back, set superseded_by to null")
        if not isinstance(row.get("update_log", []), list):
            raise PlanError(f"learning update {lid}: the row's update_log is not a list - repair the row first")
        if "review_after" in it:
            when = it["review_after"]
            if not (isinstance(when, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", when) and _is_iso_date(when)):
                raise PlanError(f"learning update {lid}: review_after {when!r} is not YYYY-MM-DD")
            continue
        # the protections hold for superseded_by, set or cleared, and for obsolete (review_after above is allowed,
        # spec 5)
        if _rule_like(row):
            raise PlanError(f"learning update {lid}: superseded_by of a rule-class learning (flag or rule tag) "
                            f"changes only through the rule-class gate, never in the maintenance run")
        if row.get("kind") == "principle":
            raise PlanError(f"learning update {lid}: a pointer row is taken back only via 'principle_retire'")
        if lid in members:
            raise PlanError(f"learning update {lid}: member of a rule pointer - take the pointer back first "
                            f"('principle_retire')")
        if lid in incoming and not ("superseded_by" in it and it["superseded_by"] is None):
            raise PlanError(f"learning update {lid}: it is the live successor of {', '.join(sorted(incoming[lid]))} - "
                            f"re-point that row first (same plan or earlier), or judge {lid} 'bleibt'")
        if "obsolete" in it:
            # R24: an approved feedback row is an owner correction shown in MEMORY.md - without a successor
            # nothing would carry its content any more (doppelt/überholt with a successor stay allowed)
            if row.get("kind") == "feedback" and row.get("bridge_status") == "approved":
                raise PlanError(f"learning update {lid}: 'gegenstandslos' on approved feedback (an owner correction) "
                                f"is refused - only doppelt/überholt with a live successor")
            if row.get("superseded_by"):
                raise PlanError(f"learning update {lid}: already superseded by {row['superseded_by']} - "
                                f"'gegenstandslos' is for a live row only")
            if lid in rule_sources:
                raise PlanError(f"learning update {lid}: source (derived_from) of the rule-class learning "
                                f"{rule_sources[lid]} - 'gegenstandslos' would hide the rule's evidence; judge "
                                f"{lid} 'bleibt' or take the rule back through the rule gate")
            obsoleted.add(lid)
            continue
        target = it["superseded_by"]
        if target is None:
            continue  # take a wrong verdict back
        if not isinstance(target, str) or not _LOCAL_MEMBER.match(target.strip()):
            raise PlanError(f"learning update {lid}: superseded_by {target!r} must be a local id of this store "
                            f"or null")
        target = target.strip()
        if target == lid:
            raise PlanError(f"learning update {lid}: superseded by itself")
        if target not in live:
            raise PlanError(f"learning update {lid}: superseded_by points at unknown learning {target}")
        trow = live[target]
        if target in retired:
            raise PlanError(f"learning update {lid}: target {target} is retired by principle_retire in the same plan")
        if trow.get("kind") == "principle":
            raise PlanError(f"learning update {lid}: target {target} is a rule pointer - a learning joins a pointer "
                            f"as a member ('principles'), it is not superseded by it")
        if trow.get("bridge_status") in ("rejected", "retired"):
            raise PlanError(f"learning update {lid}: target {target} has bridge_status {trow['bridge_status']!r} - "
                            f"point at a live successor")
        if (row.get("kind") == "feedback" and row.get("bridge_status") == "approved"
                and not (trow.get("kind") == "feedback" and trow.get("bridge_status") == "approved")):
            # MEMORY.md shows approved feedback only: any other successor would drop the owner correction there
            raise PlanError(f"learning update {lid}: approved feedback (an owner correction) is superseded only by "
                            f"approved feedback - {target} is not; judge {lid} 'bleibt'")
        if _rule_like(trow) and (trow.get("release") or {}).get("status") != "released":
            raise PlanError(f"learning update {lid}: target {target} is an unreleased rule-class learning (release "
                            f"state {(trow.get('release') or {}).get('status', 'needs_explanation')!r}) - it needs "
                            f"the gate first")
        if trow.get("superseded_by"):
            raise PlanError(f"learning update {lid}: target {target} is itself superseded - point at the live "
                            f"successor (no chains)")
        targets[lid] = target
    for lid, target in targets.items():
        if target in obsoleted:
            raise PlanError(f"learning update {lid}: target {target} is declared obsolete by the same plan - point "
                            f"at a live successor")
        if targets.get(target) == lid:
            raise PlanError(f"learning updates {lid} -> {target} and {target} -> {lid} supersede each other")
        if target in targets:
            raise PlanError(f"learning update {lid}: target {target} is superseded by the same plan - point at "
                            f"the live successor (no chains)")


def _rule_like(row) -> bool:
    """A rule learning for the maintenance run's protections: the flag, or a rule tag on a legacy row written
    before the 5.8.0 gate set the flag on write (plan schema: rule_class = flag or tag)."""
    return bool(row.get("rule_class")) or bool(RULE_TAGS & {str(t).lower() for t in (row.get("tags") or [])})


def apply_learning_updates(mem, plan, date, dry, touched, tally):
    """Sets the field, appends {date, reason, by: pflegelauf, field, old, new} to the row's update_log. An
    entry that would change nothing (same value, or null on a live row) writes nothing and logs nothing."""
    items = plan.get("learning_updates") or []
    if not items:
        return
    rows = load_json(mem, "learnings/learnings.json", [])
    by_id = {str(r.get("id")): r for r in rows if isinstance(r, dict)}
    counts = tally["learning_updates"]
    for it in items:
        row = by_id[it["id"].strip()]
        if "review_after" in it:
            field, value, kind = "review_after", it["review_after"], "review_after"
            unchanged = row.get(field) == value
        elif "obsolete" in it:
            # the validation admits live rows only, so this always changes the row
            field, value, kind = "superseded_by", f"obsolete:pflegelauf-{date}", "obsolete"
            unchanged = False
        else:
            value = it["superseded_by"].strip() if isinstance(it["superseded_by"], str) else None
            field, kind = "superseded_by", ("superseded" if value else "cleared")
            unchanged = row.get(field) == value if value else not row.get(field)
        if unchanged:
            tally["learning_updates_unchanged"] += 1
            continue
        old = row.get(field)
        row[field] = value
        # field/old/new: the log alone is enough to take one verdict back (final review I3)
        row.setdefault("update_log", []).append({"date": date, "reason": _update_reason(it), "by": "pflegelauf",
                                                 "field": field, "old": old, "new": value})
        counts[kind] += 1
    if not any(counts.values()):
        return
    write_json(mem, "learnings/learnings.json", rows, dry, touched, via="learnings")
    render_learnings_md(mem, rows, dry, touched)


# 6.0.2: the stamp counts parsed learning rows (learning_count.py, the trigger's count too - L154). STAMP_COUNT marks
# such a stamp; a stamp without it was counted over every '"id"' text hit before 6.0.2.
STAMP_COUNT = 2


def write_pflegelauf_stamp(mem, plan, date, dry, touched, tally):
    """`pflegelauf_stamp: true` -> working/pflegelauf.json = {date, id_keys, zaehlung}. id_keys = the learnings in
    learnings.json, as it stands after this run's writes, dated before the run's start date (`date`), counted by
    learning_count.py like the trigger. 6.0.2 (Codex): a learning another session writes while a run of several days
    is open is dated on or after the start date, so the next trigger counts it as new instead of hiding it in the
    base. A row without a readable date stays in the base (counted as new it would come back after every run). An
    unreadable file gives 0: the trigger then counts every learning as new (early rather than silent)."""
    if plan.get("pflegelauf_stamp") is not True:
        return
    path = os.path.join(mem, "learnings", "learnings.json")
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    stamp = {"date": date, "id_keys": learning_count.count(text, before=date) or 0, "zaehlung": STAMP_COUNT}
    tally["pflegelauf_stamp"] = stamp
    write_json(mem, PFLEGELAUF_STAMP, stamp, dry, touched, via="learning_updates")


def render_importance(value) -> int:
    """Bucket for learnings.md. Legacy rows hold None or a 0..1 float (23 rows in
    four stores); int(None) crashed the render and int(0.7) == 0 hid the row."""
    if isinstance(value, bool):
        return 3
    if isinstance(value, float) and 0 < value <= 1:
        return max(1, min(5, int(value * 5 + 0.5)))
    try:
        return max(1, min(5, int(value)))
    except (TypeError, ValueError):
        return 3


LEARNINGS_MD_HEADER = "*Auto-generated from learnings.json — do not edit directly.*"


def render_learnings_md(mem, rows, dry, touched):
    """learnings.md is a pure projection of learnings.json - fully deterministic.
    The header marks the file as generated (never edited by hand)."""
    out = ["# Learnings", "", LEARNINGS_MD_HEADER, ""]
    for imp in (5, 4, 3, 2, 1):
        bucket = [r for r in rows if render_importance(r.get("importance", 3)) == imp and not r.get("superseded_by")]
        if not bucket:
            continue
        out.append(f"## Importance {imp}")
        out.append("")
        for r in sorted(bucket, key=lambda x: str(x.get("date", "")), reverse=True):
            tags = " ".join(f"#{t}" for t in (r.get("tags") or []))
            out.append(f"- **{r.get('id')}** ({r.get('date')}) {r.get('text')}" + (f"  {tags}" if tags else ""))
        out.append("")
    write_atomic(mem, "learnings/learnings.md", "\n".join(out).rstrip() + "\n", dry, touched)


# The statuses identity_expire may mark as expired (one-off observations of the old harvest).
PLAN_CANDIDATE_STATUSES = ("observed", "inferred")


def _clean_quote(value) -> str:
    """The quote as stored and looked up: one line, whitespace collapsed. Empty = no quote."""
    return " ".join(value.split()) if isinstance(value, str) else ""


def _verify_identity_quotes(quotes, session_id, transcript, tally):
    """Verdicts for the quotes of user_md_supersede and user_md_retire: {quote: True | False | "kein_transkript"}
    and {quote: reason}. Fills the tally fields both appliers share: the transcript used, the warnings, a refused
    --transcript override (D3) and a session mismatch (D2)."""
    verdicts, info = identity_quote.verify_quotes(quotes, session_id, transcript)
    if info["transcript"]:
        tally["quote_transcript"] = info["transcript"]
    for w in info["warnings"]:
        if w not in tally["warnings"]:
            tally["warnings"].append(w)
    if info.get("override_rejected"):
        tally["transcript_override_rejected"] = True
    if info.get("session_mismatch"):
        tally["session_binding_mismatch"] = True
    return verdicts, info["reasons"]


# Function words that carry no claim. A quote and a statement "share a content word" only through words that are
# not in this list (D5/D7 round 2); it is a lexical hint for the owner, not a proof of meaning.
_STOP_WORDS = frozenset("""
dass nicht kein keine keinen keinem keiner keines ohne immer wenn dann aber auch oder eine einen einer einem eines
sind sein wird werden wurde habe haben hatte bitte mach machen macht gerne gern mein meine meinen dies diese dieser
dieses diesem noch nach jetzt sehr mehr schon doch wieder will wollen soll sollen kann koennen muss muessen hier dort
alle allen alles etwas nichts ganz sowie damit dabei davon dafuer ueber fuer unter sich ihre ihnen dich mich unser
that this with have will from your what when they them then than there here been does just also only very more some
into over like make should would could about always never want need please okay
""".split())


_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _fold(text) -> str:
    """Word comparison form: NFC, case-folded, umlauts written out (a-umlaut = ae, o-umlaut = oe, u-umlaut = ue, sharp s = ss),
    so 'ausführliche' and 'ausfuehrliche' are one word (R2 round 3). Invisible characters left after NFC (format
    characters such as zero-width space and soft hyphen, combining marks such as a variation selector) go, so they
    cannot split a word inside it (rounds 5 and 6)."""
    text = unicodedata.normalize("NFC", str(text or ""))
    return "".join(ch for ch in text if unicodedata.category(ch) not in _INVISIBLE).casefold().translate(_UMLAUTS)


_INVISIBLE = ("Cf", "Mn")


def _content_words(text):
    return [w for w in re.findall(r"[^\W_]{4,}", _fold(text)) if w not in _STOP_WORDS and not w.isdigit()]


def _words_related(a, b) -> bool:
    """Same word, or the same stem: a common prefix of at least 4 characters that covers 80% of the shorter word
    (kurz/kurzen, Antwort/Antworten, ausfuehrlich/ausfuehrliche)."""
    if a == b:
        return True
    p = len(os.path.commonprefix([a, b]))
    return p >= 4 and p >= 0.8 * min(len(a), len(b))


def _quote_related(quote, text) -> bool:
    """True when the quote and the statement it is meant to support share at least one content word (D5/D7 round 2).
    A statement without any content word gives nothing to compare and counts as related. The check is a lexical
    hint: it does not change a verdict, it makes a quote that has nothing to do with the claim visible."""
    target = _content_words(_CITATION_SUFFIX.sub("", str(text or "")))
    if not target:
        return True
    return any(_words_related(q, t) for q in _content_words(quote) for t in target)


def _polarity_differs(quote, text) -> bool:
    """True when one of the two carries a negation word and the other none ("keine langen Antworten" cannot support
    "Mag lange Antworten", nor the reverse; R3 round 3). Like _quote_related a lexical hint: it does not change a
    verdict, it makes a quote that says the opposite of the statement visible."""
    return identity_quote.has_negation(quote) != identity_quote.has_negation(_CITATION_SUFFIX.sub("", str(text or "")))


def _norm_tokens(text):
    return set(re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower()).split())


def _jaccard(a, b):
    ta, tb = _norm_tokens(a), _norm_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


_CITATION_SUFFIX = re.compile(r"\s*[\[(]\s*(?:UC|PC)\d+\s*,[^\])]*[\])]\s*$")


_CITED_ID = re.compile(r"[\[(]\s*([A-Za-z]{1,6}\d{1,6})\s*[,\])]")
# The citation "(UC3, 2026-07-01)" at the END of the line (optionally followed by further notes): a bracket in the
# middle of the line ("Nutzt Python (py3, uv) ...") is no citation (Pruefer Runde 3, N6). user_md_retire records the
# id the removed line cited.
_CITED_AT_END = re.compile(r"[\[(]\s*([A-Za-z]{1,6}\d{1,6})\s*,[^\[\]()]*[\])]\s*(?:[\[(][^\[\]()]*[\])]\s*)*$")


def apply_soul_candidates(mem, plan, date, dry, touched, tally):
    items = plan.get("soul_candidates") or []
    if not items:
        return
    path = os.path.join(mem, "identity/soul-candidates.md")
    existing = open(path, encoding="utf-8").read() if os.path.exists(path) else "# Soul Candidates\n"
    block = []
    for it in items:
        proposal = (it.get("proposal") or "").strip()
        if not proposal:
            raise PlanError("soul candidate without 'proposal'")
        if it.get("trust_source", "conversation") != "conversation":
            # Step 6.1 trust boundary, now enforced here too (DCO #10148): a proposal for the agent's identity may
            # only come from the user's own conversation, never from a file or tool output (memory poisoning)
            tally["soul_rejected_trust"] += 1
            continue
        if norm(proposal) in norm(existing):
            tally["soul_skipped_duplicate"] += 1
            continue
        ev = "; ".join(it.get("evidence") or [])
        block.append(f"\n## {date} — {proposal}\n\n- **Evidence:** {ev or 'n/a'}\n")
        tally["soul_candidates_added"] += 1
    if block:
        # the init stub "*Keine offenen Kandidaten.*" is wrong as soon as one candidate stands below it (DCO #10148:
        # 6 stores, bootstrap reported "none open")
        existing = re.sub(r"(?m)^\*Keine offenen Kandidaten\.\*[ \t]*(?:\n|\Z)(?:[ \t]*\n)?", "", existing)
        write_atomic(mem, "identity/soul-candidates.md",
                     existing.rstrip() + "\n" + "".join(block), dry, touched)


def task_verdicts(plan):
    """-> (close {id: reason or None}, keep {id: reason}). `close` takes plain ids or {"id", "reason"}."""
    spec = plan.get("open_tasks") or {}
    close = {(t.get("id") if isinstance(t, dict) else t): (t.get("reason") if isinstance(t, dict) else None)
             for t in spec.get("close") or []}
    return close, {t.get("id"): t.get("reason") for t in spec.get("keep") or []}


def validate_task_verdicts(mem, plan):
    """Pflegelauf verdicts on open tasks: a reason is part of the verdict, refused before the first byte."""
    spec = plan.get("open_tasks") or {}
    for key in ("close", "keep"):
        for t in spec.get(key) or []:
            if key == "close" and isinstance(t, str):
                continue
            if not (isinstance(t, dict) and isinstance(t.get("id"), str) and isinstance(t.get("reason"), str)
                    and t["reason"].strip()):
                raise PlanError(f"open_tasks.{key}: {t!r} needs an 'id' and a 'reason'")
    if not spec.get("keep"):
        return
    close, keep = task_verdicts(plan)
    if set(close) & set(keep):
        raise PlanError(f"open_tasks: {sorted(set(close) & set(keep))} in close and keep")
    live = {r.get("id") for r in load_json(mem, "context/open-tasks.json", [])
            if isinstance(r, dict) and r.get("status") not in CLOSED_TASK_STATUSES}
    unknown = sorted(set(keep) - live)
    if unknown:
        raise PlanError(f"open_tasks.keep: {unknown} not found among the open tasks")


def apply_open_tasks(mem, plan, date, dry, touched, tally):
    spec = plan.get("open_tasks") or {}
    add = spec.get("add") or []
    close, keep = task_verdicts(plan)
    if not add and not close and not keep:
        return
    rows = load_json(mem, "context/open-tasks.json", [])
    archive = archived_rows(mem, "context/open-tasks.json") if add else []
    # Snapshot BEFORE applying closes: a plan that closes T-n and re-adds the
    # same title in one pass is contradictory - treat it as a duplicate rather
    # than silently creating a second row. Re-opening a task closed in an
    # EARLIER run still works, because it is not in this snapshot.
    open_titles = {norm(r.get("title")) for r in rows if r.get("status") != "closed"}
    for r in rows:
        if r.get("id") in close and r.get("status") != "closed":
            r["status"] = "closed"
            r["updated"] = date
            r["resolution"] = (close[r["id"]] or "resolved in wrap-up").strip()
            tally["tasks_closed"] += 1
        elif r.get("id") in keep:  # still valid: the date moves, the reason stays readable on the row
            verdict = {"date": date, "reason": keep[r["id"]].strip()}
            earlier = r["kept"] if isinstance(r.get("kept"), list) else []
            if verdict not in earlier:  # the same plan applied twice changes nothing
                r["updated"], r["kept"] = date, [*earlier, verdict]
                tally["tasks_kept"] += 1
    for t in add:
        title = (t.get("title") or "").strip()
        if not title:
            raise PlanError("open task without 'title'")
        if norm(title) in open_titles:
            tally["tasks_skipped_duplicate"] += 1
            continue
        open_titles.add(norm(title))
        if looks_mojibake(title):
            tally["warnings"].append(f"task title {title[:40]!r} looks like Mojibake (UTF-8 read as cp1252)")
        rows.append({
            "id": next_id(rows, "T-", pad=3, reserved=archive),
            "title": title,
            "status": "open",
            "created": date,
            "updated": date,
            "resolution": None,
            "source": t.get("source", "wrap-up"),
            "cross_project": bool(t.get("cross_project", False)),
        })
        tally["tasks_added"] += 1
    write_json(mem, "context/open-tasks.json", rows, dry, touched)


DEFAULT_CENTRAL_DIR = os.path.join(os.path.expanduser("~"), "AI")


def is_central_store(mem, central_dir):
    """True when this store's session-summary.md IS the central handoff (the AI workspace)."""
    try:
        own = os.path.normcase(os.path.realpath(os.path.join(mem, "session-summary.md")))
        central = os.path.normcase(os.path.realpath(os.path.join(central_dir, ".agent-memory", "session-summary.md")))
    except (OSError, ValueError):
        return False
    return own == central


def agent_label(agents):
    labels = {"codex": "Codex", "claude": "Claude Code", "claude-code": "Claude Code"}
    return " + ".join(sorted({labels[str(a)] for a in agents if str(a) in labels})) or "Unbekannt"


def apply_session_summary(mem, plan, dry, touched, tally, central_dir=DEFAULT_CENTRAL_DIR):
    s = plan.get("session_summary")
    if not s:
        return
    if is_central_store(mem, central_dir):
        # DCO #9433: overwriting here dropped every other project's handoff block
        # (2026-09-24). The block arrives via the prepend path (Step 7.6a / write_central).
        tally["warnings"].append("session-summary.md not written: this store's summary is the central handoff "
                                 "(prepend via Step 7.6a / write_central instead)")
        return
    st = s.get("statistics") or {}
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    out = [
        "# Last Session", "",
        f"*Date: {now}*", f"*Agent: {agent_label(s.get('source_agents') or [])}*", "",
        "## What Was Done", "",
    ]
    out += [f"- {x}" for x in (s.get("what_was_done") or [])[:10]] or ["- (nothing recorded)"]
    out += ["", "## Open Items", ""]
    out += [f"- {x}" for x in (s.get("open_items") or [])] or ["- none"]
    out += ["", "## Next Steps", ""]
    out += [f"{i}. {x}" for i, x in enumerate((s.get("next_steps") or [])[:3], 1)] or ["1. none"]
    out += ["", "## Statistics", "",
            f"- Iterations: {st.get('iterations', 0)}"]  # 6.0.0: no error count, errors.json is frozen data
    warn = s.get("warnings") or []
    if warn:
        out += ["", "## Active Warnings", ""] + [f"- {x}" for x in warn]
    if s.get("handoff"):
        h = s["handoff"]
        out += ["", "## Handoff Context", "",
                f"- **Active task**: {h.get('active_task', '')}",
                f"- **Current state**: {h.get('current_state', '')}",
                f"- **Open questions**: {h.get('open_questions', '')}"]
    body = "\n".join(out).rstrip() + "\n"
    n = len(body.splitlines())
    if n > SUMMARY_MAX_LINES and not s.get("handoff"):
        tally["warnings"].append(f"session-summary.md is {n} lines (contract: max {SUMMARY_MAX_LINES})")
    write_atomic(mem, "session-summary.md", body, dry, touched)
    tally["session_summary_lines"] = n


CONSOLIDATION_MODES = ("wrap-up", "headless")


def apply_consolidation(mem, plan, session_id, dry, touched, tally, by="wrap-up"):
    """Step 9.5 - runs LAST and only when everything above succeeded.

    `by` names who consolidated: "wrap-up" (the skill, with judge) or "headless"
    (wrapup_core's night run, no judge). Stamping "wrap-up" for both made a
    mechanically harvested session indistinguishable from a judged one
    (Lebenszyklus Phase 2).
    """
    if by not in CONSOLIDATION_MODES:
        raise PlanError(f"unknown consolidation mode {by!r} (allowed: {', '.join(CONSOLIDATION_MODES)})")
    if not plan.get("consolidate"):
        return
    work = os.path.join(mem, "working")
    dirty_files, sessions, seen_files = [], [], 0
    if os.path.isdir(work):
        for name in sorted(os.listdir(work)):
            if not (name.startswith("dirty-") and name.endswith(".json")):
                continue
            d = read_dirty_file(mem, name)  # strict: see read_dirty_file
            if not isinstance(d, dict) or not d.get("dirty"):
                continue
            dirty_files.append((name, d))
            sessions.append(d.get("session_id", name))
            marker_files = d.get("touched_files")
            seen_files += len(marker_files) if isinstance(marker_files, list) else 0  # a broken field type never breaks the run

    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")

    # Dirty flags FIRST, marker LAST. The marker is the claim "everything below
    # is consolidated"; publishing it before the flags meant an IO failure while
    # resetting them left exit 2 WITH a marker - the exact inversion of the
    # Step 9.5 rule-5 contract.
    for name, d in dirty_files:
        d["dirty"] = False
        d["consolidated_at"] = now
        d["consolidated_by"] = by
        d["last_consolidated_at"] = now
        d["last_consolidated_by"] = by
        d["writes_since_consolidation"] = 0
        # D-024: a judged wrap-up harvests its OWN conversation only; the other dirty
        # sessions it consolidates stay pending until an E7 rule closes them.
        if by == "wrap-up" and session_id and d.get("session_id") == session_id:
            d["harvest"] = harvest_state.make_closure(d, "wrap-up", "wrap-up", now)
        write_json(mem, f"working/{name}", d, dry, touched)
    tally["dirty_files_consolidated"] = len(dirty_files)
    tally["touched_files_seen"] = seen_files

    write_json(mem, "consolidation-marker.json", {
        "last_wrapup": now,
        "mode": by,
        "consolidated_sessions": sessions or ([session_id] if session_id else []),
        # Measured first, plan-declared only as a fallback for runs whose
        # iterations were logged elsewhere (see verify-subagent-tallies).
        "iterations_logged": tally["iterations_logged"] or int(plan.get("iterations_logged", 0)),
        "learnings_added": tally["learnings_added"],
        "touched_files_seen": seen_files,
    }, dry, touched)


# -------------------------------------------------------------------- tally


def new_tally() -> dict:
    """The measured counters of one run, all at zero. One home for the field list: main() uses it and so can
    a test that calls an applier in-process."""
    return {
        "iterations_logged": 0, "iterations_skipped_duplicate": 0, "ignored_sections": [],
        "decisions_added": 0, "decisions_superseded": 0,
        "decisions_skipped_duplicate": 0, "decision_ids": [],
        "learnings_added": 0, "learnings_skipped_duplicate": 0, "learnings_skipped_low_importance": 0, "learning_ids": [],
        "near_duplicates": {}, "bridge_candidates": [],
        "bridge_approved": [], "bridge_rejected": [], "bridge_status_changed": 0,
        "rule_class_open": None, "rule_explained": [], "rule_released": [], "rule_rejected": [],
        "tasks_retitled": 0, "learnings_corrected": 0, "corrections_skipped_unchanged": 0,
        "decisions_corrected": 0, "user_lines_corrected": 0, "candidates_corrected": 0,
        "correction_ids": [], "corrections_projection_needed": False,
        "principles_added": 0, "principles_updated": 0, "principles_unchanged": 0, "principle_ids": [],
        "principles_retired": [], "principles_unmerged": [], "principle_retire_skipped": 0,
        "learning_updates": {"superseded": 0, "cleared": 0, "review_after": 0, "obsolete": 0},
        "learning_updates_unchanged": 0, "pflegelauf_stamp": None,
        "quote_transcript": None,
        "user_lines_superseded": 0, "supersede_skipped_unchanged": 0, "supersede_skipped_legacy": 0,
        "user_lines_retired": 0, "retire_skipped_unchanged": 0, "retire_skipped_unverified": 0, "retire_skipped_legacy": 0,
        "candidates_expired": 0, "candidates_expired_ids": [],
        "identity_target": "project", "central_path": None, "queue_open": 0,
        "soul_candidates_added": 0, "soul_skipped_duplicate": 0, "soul_rejected_trust": 0,
        "tasks_added": 0, "tasks_closed": 0, "tasks_kept": 0, "tasks_skipped_duplicate": 0,
        "session_summary_lines": 0, "dirty_files_consolidated": 0,
        "touched_files_seen": 0, "warnings": [],
        "transcript_override_rejected": False, "session_binding_mismatch": False,
        "supersede_skipped_unverified": 0, "quote_unrelated": [], "quote_polarity": [],
    }


# -------------------------------------------------------------------- main

def main() -> int:
    # Windows default stdout is cp1252; the report lines carry non-ASCII text.
    # Without this the whole run dies AFTER the files were written.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except (AttributeError, OSError, ValueError):
        pass

    ap = argparse.ArgumentParser(description="Apply a wrap-up write plan in one pass.")
    ap.add_argument("mem", nargs="?", default=".agent-memory")
    ap.add_argument("--session-id", default=None)
    ap.add_argument("--plan", default="-", help="plan JSON file, '-' for stdin")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--render-learnings", action="store_true",
                    help="only regenerate learnings.md from learnings.json (no plan, no marker)")
    ap.add_argument("--propose-encoding-corrections", action="store_true",
                    help="print the corrections plan that repairs Mojibake in tasks, learnings, decisions and user.md lines (read-only)")
    ap.add_argument("--snapshot", action="store_true",
                    help="byte copy of the store (store_snapshot.py) under the lock, after the plan check and "
                         "before the first write; not on --dry-run")
    ap.add_argument("--lint", action="store_true",
                    help="report live learning rows that break the write rules (read-only)")
    ap.add_argument("--lock-timeout", type=float, default=store_lock.TIMEOUT_SECONDS,
                    help="seconds to wait for working/store.lock")
    ap.add_argument("--transcript", default=None,
                    help="transcript file the quotes (user_md_supersede, user_md_retire) are checked against. Accepted "
                         "only as <HOME>/.claude/projects/<dir>/<session-id>.jsonl, otherwise refused (default: the "
                         "session's own transcript there, resolved at call time; read-only)")
    ap.add_argument("--identity-store", default=None,
                    help="central identity store (P2); else $AGENTIC_OS_IDENTITY_STORE, else ~/.agent-memory. It is "
                         "used only when its identity/profile.md exists, otherwise the project files stay the target")
    ap.add_argument("--central-dir", default=DEFAULT_CENTRAL_DIR,
                    help="central handoff dir; a store whose summary IS <dir>/.agent-memory/session-summary.md "
                         "never overwrites it (DCO #9433)")
    args = ap.parse_args()

    if not os.path.isdir(args.mem):
        print(json.dumps({"ok": False, "error": f"memory dir not found: {args.mem}"}))
        return 1

    if args.lint:
        try:
            found = lint_learnings(args.mem)
        except PlanError as e:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            return 2
        print(json.dumps({"ok": True, "count": len(found), "lint": found}, ensure_ascii=False, indent=2))
        return 0

    if args.propose_encoding_corrections:
        try:
            print(json.dumps(propose_encoding_corrections(args.mem, args.identity_store), ensure_ascii=False, indent=2))
        except PlanError as e:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            return 2
        return 0

    if args.render_learnings:
        # Strict read: unlike load_json (missing -> default), a render-only run must
        # never project an empty store over a real one - a missing file is an error too.
        touched: list = []
        guard = (contextlib.nullcontext() if args.dry_run
                 else store_lock.store_lock(args.mem, timeout=args.lock_timeout))
        try:
            with guard:  # a write like any other (Codex 5.3.0)
                with open(os.path.join(args.mem, "learnings", "learnings.json"), encoding="utf-8-sig") as fh:
                    rows = json.load(fh)
                if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                    raise PlanError("learnings.json is not a JSON list of objects")
                render_learnings_md(args.mem, rows, args.dry_run, touched)
        except (PlanError, OSError, ValueError) as e:
            print(json.dumps({"ok": False, "error": f"render failed: {e}"}, ensure_ascii=False))
            return 2
        print(json.dumps({"ok": True, "dry_run": args.dry_run, "files_written": touched},
                         ensure_ascii=False))
        return 0

    try:
        raw = sys.stdin.read() if args.plan == "-" else open(args.plan, encoding="utf-8").read()
        plan = json.loads(raw)
        if not isinstance(plan, dict):
            raise PlanError("plan must be a JSON object")
    except (json.JSONDecodeError, OSError) as e:
        print(json.dumps({"ok": False, "error": f"unreadable plan: {e}"}))
        return 2

    date = plan.get("date") or _dt.date.today().isoformat()
    # the flag wins, an explicitly empty one too: it counts nothing, the plan's id does not step in (Codex round 2, R2-06)
    session_id = args.session_id if args.session_id is not None else plan.get("session_id", "")

    tally = new_tally()
    tally["ignored_sections"] = ignored_sections(plan)  # 6.0.0: counted, never refused, nothing written for them
    touched: list = []
    snapshot = None
    try:
        paths = identity_store.select_paths(args.mem, args.identity_store, os.environ)
    except identity_store.GuardError as e:
        if plan_touches_identity(plan):
            print(json.dumps({"ok": False, "error": f"plan rejected: {e}", "files_written": [],
                              "note": "consolidation marker NOT written - dirty state stays honest"}, ensure_ascii=False))
            return 2
        # a plan that writes no identity data (iterations, decisions, ...) runs; the guard only protects the profile
        paths = identity_store.legacy_paths(args.mem)
    if paths.central:
        tally["identity_target"], tally["central_path"] = "central", paths.root

    # One store lock from the first read to the last write (5.3.0): without it a
    # wrap-up and the nightly run lose each other's rows.
    # A dry run only reads and takes no lock.
    guard = (contextlib.nullcontext() if args.dry_run
             else store_lock.store_lock(args.mem, timeout=args.lock_timeout))
    # P2: the central profile has its own lock, taken AFTER the project lock (never the other way round) and only
    # when this run writes identity data into it - an iterations-only plan never waits for another project.
    central_guard = (store_lock.store_lock(paths.root, timeout=args.lock_timeout, lock_rel=identity_store.PROFILE_LOCK)
                     if paths.central and not args.dry_run and plan_touches_identity(plan)
                     else contextlib.nullcontext())
    try:
        with guard, central_guard:
            preflight_readable(args.mem, plan, paths)  # before the FIRST write, not per applier
            validate_plan(args.mem, plan, paths)
            if args.snapshot and not args.dry_run:
                # P3-A: under the lock, so the copy is the state the plan was checked against
                snapshot = store_snapshot.take(args.mem)["snapshot"]
            apply_iterations(args.mem, plan, date, args.dry_run, touched, tally)
            apply_decisions(args.mem, plan, date, args.dry_run, touched, tally)
            # BEFORE corrections: the only other writer of user.md in the same plan, and the
            # check above resolved the target lines against the file as it stands now.
            apply_user_md_supersede(args.mem, plan, date, args.dry_run, touched, tally, session_id, args.transcript,
                                    paths=paths)
            apply_corrections(args.mem, plan, date, args.dry_run, touched, tally, session_id, paths=paths)
            apply_learnings(args.mem, plan, date, args.dry_run, touched, tally)
            apply_principle_retire(args.mem, plan, date, args.dry_run, touched, tally)
            apply_principles(args.mem, plan, date, args.dry_run, touched, tally)
            apply_learning_updates(args.mem, plan, date, args.dry_run, touched, tally)
            apply_bridge_decisions(args.mem, plan, date, args.dry_run, touched, tally)
            apply_rule_explanations(args.mem, plan, date, args.dry_run, touched, tally)
            apply_rule_releases(args.mem, plan, date, args.dry_run, touched, tally)
            apply_user_md_retire(args.mem, plan, date, args.dry_run, touched, tally, session_id, args.transcript,
                                 paths=paths)
            apply_identity_expire(args.mem, plan, date, args.dry_run, touched, tally, paths=paths)
            if paths.md in touched or paths.queue in touched:
                # P2: the briefing shows the most confirmed profile lines, never the oldest ones (DCO #10148)
                identity_briefing.write_projection(paths, args.dry_run, touched)
            apply_soul_candidates(args.mem, plan, date, args.dry_run, touched, tally)
            apply_open_tasks(args.mem, plan, date, args.dry_run, touched, tally)
            apply_session_summary(args.mem, plan, args.dry_run, touched, tally, args.central_dir)
            # after every learnings.json writer: id_keys is counted on the file as it finally stands
            write_pflegelauf_stamp(args.mem, plan, date, args.dry_run, touched, tally)
            # LAST: marker only after everything else succeeded (Step 9.5 rule 5)
            apply_consolidation(args.mem, plan, session_id, args.dry_run, touched, tally)
    except (PlanError, OSError, ValueError) as e:
        # All mean the same thing to the caller: the run stopped before
        # consolidation, so the marker is absent and the dirty flags still say
        # "un-consolidated". Reported as JSON so a harness can branch on it
        # instead of parsing a traceback (ValueError: a decode or shape error the
        # preflight did not foresee).
        kind = ("plan rejected" if isinstance(e, PlanError)
                else "io error" if isinstance(e, OSError) else "unreadable input")
        print(json.dumps({"ok": False, "error": f"{kind}: {e}", "files_written": touched,
                          "note": "consolidation marker NOT written - dirty state stays honest"},
                         ensure_ascii=False))
        return 2

    if tally["rule_class_open"] is None:
        tally["rule_class_open"] = rule_class_open(load_json(args.mem, "learnings/learnings.json", []))
    result = {
        "ok": True,
        "dry_run": args.dry_run,
        "date": date,
        "session_id": session_id,
        "files_written": touched,
        # Step 3a: live learnings close to a planned one, for the model's verdict.
        "near_duplicates": tally.pop("near_duplicates"),
        "tally": tally,
    }
    if tally["ignored_sections"]:
        result["ignored_status_line"] = ignored_status_line(tally["ignored_sections"])
    if snapshot:
        result["snapshot"] = snapshot
    queue = tally["rule_class_open"]
    if queue["needs_explanation"] or queue["explained"] or any(
            k in plan for k in ("rule_explanations", "rule_releases")):
        # Step 3f: the measured line for the report, like the bridge line.
        result["rule_class_status_line"] = (
            f"Regel-Learnings: {len(queue['needs_explanation'])} warten auf die Zweitmodell-Erklärung "
            f"({', '.join(queue['needs_explanation']) or '-'}), {len(queue['explained'])} auf die "
            f"Owner-Freigabe ({', '.join(queue['explained']) or '-'}); "
            f"erklärt {len(tally['rule_explained'])}, freigegeben {len(tally['rule_released'])}, "
            f"abgelehnt {len(tally['rule_rejected'])}")
    if "bridge_decisions" in plan:
        # Step 3d.4: the measured line for the mandatory report.
        result["bridge_status_line"] = (
            f"Bridge: {len(tally['bridge_approved'])} approved, {len(tally['bridge_rejected'])} rejected, "
            f"{tally['bridge_status_changed']} geaendert; offen: {len(tally['bridge_candidates'])}")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

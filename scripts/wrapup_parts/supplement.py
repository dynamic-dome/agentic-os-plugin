"""Headless runs supplement a judged summary, they never replace it (V1, 2026-12-30).

A headless run (night run, PreCompact hook) knows commits and touched files, not what they mean. Until 6.2.4 it
rewrote session-summary.md, the central handoff block and the board section on every run - also when all it had
was "Uncommitted changes (n files)". Measured 2026-12-30: all five central blocks were headless, four without content.

Rules, shared by all three targets:
  - only uncommitted files harvested -> an existing summary, the handoff and the board stay untouched
  - commits harvested, judged text present -> the text stays, the commits go into ONE automatic section at its end
  - commits harvested, nothing judged present -> the headless text is written as before
"""
from __future__ import annotations

import re

from .harvest import TYPE_BY_PREFIX

LOCAL_HEAD = "## Since Then (automatic)"
CENTRAL_HEAD = "## Seitdem (automatisch)"
HEADLESS_LINE = "- Headless konsolidiert"      # first words of wrapup_core.HEADLESS_WARNING as rendered bullet
MAX_BULLETS = 10
AUTO_BULLET_RE = re.compile(rf"^- (?:{'|'.join(sorted(set(TYPE_BY_PREFIX.values())))}): ")  # wrapup_core._done_lines: "- <iteration type>: <title>"
STAMP_RE = re.compile(r"^\*Stand: [^*]*\*$")
STUB = ("# Last Session", "*First session — system freshly initialized.*", "## Next Steps",
        "1. Review project context", "2. Start first coding iteration")  # mem-schema.sh, a new store
BOARD_AUTO = "automatisch konsolidiert"
BOARD_SUFFIX_RE = re.compile(r" \(seitdem automatisch: [^()]*\)$")


def commits_only(iterations):
    """The iterations a commit backs; the rest are touched, uncommitted files (harvest: recovered_from)."""
    return [it for it in iterations if not it.get("recovered_from")]


def summary_source(text):
    """Who wrote session-summary.md: 'none' | 'headless' | 'supplemented' | 'judged'."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    if tuple(ln for ln in lines if ln) in ((), STUB):
        return "none"
    if LOCAL_HEAD in lines:
        return "supplemented"
    return "headless" if any(ln.startswith(HEADLESS_LINE) for ln in lines) else "judged"


def block_is_judged(block):
    """A central handoff block names its writer in the agent line: '(headless)' = no judge."""
    agent = next((ln for ln in (block or "").splitlines() if ln.startswith("*Agent:")), "")
    return bool((block or "").strip()) and "(headless)" not in agent


def supplement(text, head, bullets, now):
    """`text` plus one automatic section at its end. Only the lines this function wrote itself (stamp, commit
    bullets) are rewritten; anything somebody added below them moves up into the text and is never dropped."""
    lines = text.rstrip().splitlines()
    old = []
    if head in lines:
        start = lines.index(head)
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        section = lines[start + 1:end]
        stamp = next((i for i, ln in enumerate(section) if STAMP_RE.match(ln)), -1)
        stop = stamp + 1  # our own bullets are the unbroken run right below the stamp
        while 0 <= stamp and stop < len(section) and AUTO_BULLET_RE.match(section[stop]):
            stop += 1
        old = section[stamp + 1:stop]
        by_hand = section[:max(stamp, 0)] + section[stop:]
        while by_hand and not by_hand[0].strip():
            by_hand.pop(0)
        lines = lines[:start] + by_hand + lines[end:]
    merged = [b for b in old if b not in bullets] + list(bullets)
    body = "\n".join(lines).rstrip()
    return "\n".join([body, "", head, "", f"*Stand: {now}*", *merged[-MAX_BULLETS:]]) + "\n"


def central_block(own, fresh, project, bullets, now):
    """This project's new handoff block. `own`: its current blocks, newest first (aliases included)."""
    judged = next((b for b in own if block_is_judged(b)), None)
    if judged is None:
        return fresh
    _, _, rest = judged.partition("\n")  # a demoted heading becomes the top one again
    if not any(ln.startswith("*Projekt:") for ln in rest.splitlines()):
        rest = f"\n*Projekt: {project}*\n{rest}"  # the demoted heading held the only name
    return supplement(f"# Letzte Session\n{rest}", CENTRAL_HEAD, bullets, now)


def board_section(old, fresh, n_commits):
    """A judged `old` section with only its Updated and Repo lines renewed; `fresh` when there is none."""
    lines = (old or "").rstrip().splitlines()
    while lines and lines[-1].strip() in ("", "---"):
        lines.pop()
    if not any(ln.strip() for ln in lines[1:]) or any(ln.startswith(f"- State: {BOARD_AUTO}") for ln in lines):
        return fresh
    renewed = {k: next(ln for ln in fresh.splitlines() if ln.startswith(k)) for k in ("*Updated:", "- Repo:")}
    out = []
    for ln in lines:
        key = next((k for k in renewed if ln.startswith(k)), None)
        if key:
            ln = renewed[key]
        elif ln.startswith("- State: "):
            ln = BOARD_SUFFIX_RE.sub("", ln) + f" (seitdem automatisch: {n_commits} Commit-Einträge)"
        out.append(ln)
    return "\n".join(out) + "\n\n---\n"

#!/usr/bin/env bash
# session-start.sh must deliver its briefing where the MODEL sees it.
#
# Measured 2026-09-08 (Claude Code 2.1.263, transcript 15c40732): a SessionStart
# hook that returns {"systemMessage": ...} lands in the transcript as
# `hook_system_message` and is shown to the USER only — the model context never
# contains it. Only `hookSpecificOutput.additionalContext` is injected
# (`hook_additional_context`). The briefing, its "Next steps" and the RECOVERY
# line were therefore invisible to the agent for months.
#
# This test pins: (1) the additionalContext contract, (2) the iteration counter
# against the on-disk log format (`## {date} — {type}: {title}`, 4.18.0) — the
# old `^## Iteration` grep counted 0 on every real store, (3) next steps from the
# SSoT context/open-tasks.json (open/blocked only, max 3) instead of a regex over
# session-summary.md, (4) the mechanical RECOVERY line, (5) the root open-tasks
# drift warning (formerly a SessionEnd prompt-hook promise), (6) the slash-path
# hint — `/agentic-os:wrap-up` applies the skill's `model:` frontmatter, the
# Skill tool does not (4 transcripts, 2.1.263).
set -uo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
MEM="$TMP/proj/.agent-memory"
mkdir -p "$MEM/context" "$MEM/iterations" "$MEM/patterns" "$MEM/identity" "$MEM/working"
FAIL=0
pass() { echo "  PASS: $1"; }
fail() { echo "  FAIL: $1"; FAIL=1; }

cat > "$MEM/session-summary.md" <<'EOF'
# Last Session

*Date: 2026-09-01 10:00*
*Agent: Claude Code*

## What Was Done

- Something

## Next Steps

1. STALE-FROM-SUMMARY should not be the source
EOF
cat > "$MEM/iterations/iteration-log.md" <<'EOF'
# Iteration Log

## 2026-09-01 — feature: first thing
- **Type:** feature

## 2026-09-02 — bugfix: second thing
- **Type:** bugfix

## Iteration #3: legacy header format
- legacy
EOF
echo '[{"id":"err-001"},{"id":"err-002"}]' > "$MEM/iterations/errors.json"
echo '[{"id":"P001"}]' > "$MEM/patterns/patterns.json"
cat > "$MEM/context/open-tasks.json" <<'EOF'
[
  {"id": "T-001", "title": "Done task must not appear", "status": "done"},
  {"id": "T-002", "title": "First open task — Ümlaut", "status": "open"},
  {"id": "T-003", "title": "Blocked task", "status": "blocked"},
  {"id": "T-004", "title": "Second open task", "status": "open"},
  {"id": "T-005", "title": "Fourth candidate beyond cap", "status": "open"}
]
EOF
printf '# Agent Identity\n\n- Language: de\n' > "$MEM/identity/soul.md"
# Un-consolidated session: dirty flag older than 30 minutes -> RECOVERY line.
printf '{"session_id": "deadbeef-1", "dirty": true, "write_count": 3, "touched_files": ["a.py"]}\n' > "$MEM/working/dirty-deadbeef-1.json"
touch -d '-2 hours' "$MEM/working/dirty-deadbeef-1.json"
# Not counted: clean, too young, wrap-up's own tail writes (<=5 after the marker).
printf '{"session_id": "deadbeef-2", "dirty": false, "write_count": 9}\n' > "$MEM/working/dirty-deadbeef-2.json"
touch -d '-2 hours' "$MEM/working/dirty-deadbeef-2.json"
printf '{"session_id": "deadbeef-3", "dirty": true, "write_count": 1}\n' > "$MEM/working/dirty-deadbeef-3.json"
printf '{"session_id": "deadbeef-4", "dirty": true, "last_consolidated_at": "2026-09-01T10:00:00", "writes_since_consolidation": 2}\n' > "$MEM/working/dirty-deadbeef-4.json"
touch -d '-2 hours' "$MEM/working/dirty-deadbeef-4.json"
# Counted: the same few writes after a HEADLESS stamp are real work (night run has no tail).
printf '{"session_id": "deadbeef-5", "dirty": true, "last_consolidated_at": "2026-09-01T10:00:00", "last_consolidated_by": "headless", "writes_since_consolidation": 2}\n' > "$MEM/working/dirty-deadbeef-5.json"
touch -d '-2 hours' "$MEM/working/dirty-deadbeef-5.json"
# Root-level open-tasks drift (canonical location is context/).
echo '[]' > "$MEM/open-tasks.json"

cd "$TMP/proj"
OUT=$(echo '{"session_id":"t"}' | CLAUDE_PROJECT_DIR="$TMP/proj" bash "$DIR/scripts/session-start.sh" 2>"$TMP/err.txt")
RC=$?
[ "$RC" -eq 0 ] && pass "exit 0 (fail-soft)" || fail "exit $RC: $(cat "$TMP/err.txt")"

CTX=$(printf '%s' "$OUT" | PYTHONIOENCODING=utf-8 python -c "
import sys, json
d = json.loads(sys.stdin.read())
assert 'systemMessage' not in d, 'systemMessage is user-only, model never sees it'
h = d['hookSpecificOutput']
assert h['hookEventName'] == 'SessionStart', h
print(h['additionalContext'])
" 2>"$TMP/py.txt")
if [ -n "$CTX" ]; then
  pass "contract: hookSpecificOutput.additionalContext (no systemMessage)"
else
  fail "contract: $(cat "$TMP/py.txt") — raw: $(printf '%s' "$OUT" | head -c 300)"
fi

echo "$CTX" | grep -q "3 iterations" && pass "stats: counts on-disk log format (2 dated + 1 legacy = 3)" || fail "stats: iteration count wrong: $(echo "$CTX" | grep -o '[0-9]* iterations')"
# 6.0.0: errors.json is frozen data (the fixture above still holds 2 entries) - no "n errors" fragment any more
echo "$CTX" | grep -qE "[0-9]+ errors" && fail "stats: errors fragment still shown: $(echo "$CTX" | grep -oE '[0-9]+ errors' | head -1)" \
  || pass "stats: no errors count (errors.json is not counted since 6.0.0)"
# 6.0.0: the pattern mechanics are gone (the fixture above still holds patterns.json) - no "n patterns" fragment
echo "$CTX" | grep -qE "[0-9]+ patterns" && fail "stats: patterns fragment still shown: $(echo "$CTX" | grep -oE '[0-9]+ patterns' | head -1)" \
  || pass "stats: no patterns count (patterns.json is not counted since 6.0.0)"
echo "$CTX" | grep -q "T-002" && echo "$CTX" | grep -q "T-003" && echo "$CTX" | grep -q "T-004" && pass "next steps: open/blocked tasks from open-tasks.json" || fail "next steps: T-002/T-003/T-004 missing"
echo "$CTX" | grep -q "T-001" && fail "next steps: done task T-001 leaked" || pass "next steps: done tasks excluded"
echo "$CTX" | grep -q "T-005" && fail "next steps: cap of 3 not applied (T-005 shown)" || pass "next steps: capped at 3"
echo "$CTX" | grep -q "STALE-FROM-SUMMARY" && fail "next steps: still sourced from session-summary.md regex" || pass "next steps: SSoT is open-tasks.json, not the summary"
echo "$CTX" | grep -q "4 open" && pass "next steps: total open/blocked count shown" || fail "next steps: total count missing"
echo "$CTX" | grep -q "RECOVERY" && pass "recovery: stale dirty file flagged" || fail "recovery: RECOVERY line missing"
echo "$CTX" | grep -q "RECOVERY: 2 unkonsolidierte" && pass "recovery: counts only stale dirty work (clean, young, tail writes skipped; headless has no tail)" || fail "recovery: wrong count: $(echo "$CTX" | grep -o 'RECOVERY: [0-9]*')"
echo "$CTX" | grep -qi "root drift" && pass "drift: root open-tasks.json flagged" || fail "drift: root open-tasks.json not flagged"
echo "$CTX" | grep -q "First open task — Ümlaut" && ! echo "$CTX" | grep -q "Ã" && pass "utf8: non-ASCII survives (no cp1252 mojibake)" || fail "utf8: mojibake in briefing: $(echo "$CTX" | grep -o '.\{0,20\}Ã.\{0,20\}' | head -1)"
echo "$CTX" | grep -q "/agentic-os:wrap-up" && pass "hint: slash-path for wrap-up (model frontmatter applies only there)" || fail "hint: /agentic-os:wrap-up missing"

# DCO #9711: blocked first, then newest updated (else created) - the oldest task must not lead.
# DCO #8966: a marker younger than 30 min counts once it has provably ended (harvest_state.is_quiet).
MEM2="$TMP/proj2/.agent-memory"
mkdir -p "$MEM2/context" "$MEM2/working"
cat > "$MEM2/context/open-tasks.json" <<'EOF'
[
  {"id": "T-OLD", "title": "oldest", "status": "open", "updated": "2026-07-06"},
  {"id": "T-NEW", "title": "newest", "status": "open", "created": "2026-10-01", "updated": "2026-10-11"},
  {"id": "T-MID", "title": "middle", "status": "open", "created": "2026-09-01"},
  {"id": "T-BLK", "title": "blocked", "status": "blocked", "updated": "2026-08-01"}
]
EOF
iso() { python -c "import datetime,sys; print((datetime.datetime.now().astimezone() - datetime.timedelta(minutes=int(sys.argv[1]))).isoformat(timespec='seconds'))" "$1"; }
W2="$MEM2/working"
TR="$TMP/resumed.jsonl"; echo '{}' > "$TR"
TRW=$(cygpath -m "$TR" 2>/dev/null || printf '%s' "$TR")  # a marker holds a native path
# counted: ended after its last activity
printf '{"session_id": "e1", "dirty": true, "updated": "%s", "session_end": {"ended_at": "%s"}}\n' "$(iso 10)" "$(iso 5)" > "$W2/dirty-e1.json"
# counted: fresh mtime (a stale stamp rewrote it) but 13 h without activity
printf '{"session_id": "e2", "dirty": true, "updated": "%s"}\n' "$(iso 780)" > "$W2/dirty-e2.json"
# not counted: wrote again after an earlier session_end (running)
printf '{"session_id": "e3", "dirty": true, "updated": "%s", "session_end": {"ended_at": "%s"}}\n' "$(iso 1)" "$(iso 10)" > "$W2/dirty-e3.json"
# not counted: resumed - its transcript was written 20 min after the end
printf '{"session_id": "e4", "dirty": true, "updated": "%s", "session_end": {"ended_at": "%s"}, "transcript_path": "%s"}\n' "$(iso 25)" "$(iso 20)" "$TRW" > "$W2/dirty-e4.json"
# not counted: ended, but only a judged wrap-up's tail writes
printf '{"session_id": "e5", "dirty": true, "updated": "%s", "session_end": {"ended_at": "%s"}, "last_consolidated_at": "%s", "last_consolidated_by": "wrap-up", "writes_since_consolidation": 2}\n' "$(iso 10)" "$(iso 5)" "$(iso 15)" > "$W2/dirty-e5.json"
# not counted: young, no end, recent activity (a parallel session)
printf '{"session_id": "e6", "dirty": true, "updated": "%s"}\n' "$(iso 2)" > "$W2/dirty-e6.json"
mkdir -p "$TMP/proj2" && cd "$TMP/proj2"
CTX2=$(echo '{"session_id":"t2"}' | CLAUDE_PROJECT_DIR="$TMP/proj2" bash "$DIR/scripts/session-start.sh" 2>/dev/null | PYTHONIOENCODING=utf-8 python -c "import sys,json; print(json.loads(sys.stdin.read())['hookSpecificOutput']['additionalContext'])" 2>/dev/null)
echo "$CTX2" | grep -q "Next steps: 4 open — T-BLK \[blocked\]: blocked; T-NEW: newest; T-MID: middle" \
  && pass "next steps: blocked first, then newest updated/created (oldest not leading)" \
  || fail "next steps order: $(echo "$CTX2" | grep -o 'Next steps: [^|]*')"
echo "$CTX2" | grep -q "RECOVERY: 2 unkonsolidierte" \
  && pass "recovery: young markers count once ended (session_end / 12 h quiet); running, resumed, tail, parallel do not" \
  || fail "recovery young: $(echo "$CTX2" | grep -o 'RECOVERY: [0-9]*' || echo 'no RECOVERY line')"

# DCO #9695 (Pruefer AOS-2): open-tasks.json with a UTF-8 BOM (PowerShell 5.1 Set-Content) still yields next steps.
mkdir -p "$TMP/bom/.agent-memory/context" && cd "$TMP/bom"
printf '\xef\xbb\xbf[{"id": "T-BOM", "title": "BOM task", "status": "open"}]\n' > "$TMP/bom/.agent-memory/context/open-tasks.json"
CTX3=$(echo '{}' | CLAUDE_PROJECT_DIR="$TMP/bom" bash "$DIR/scripts/session-start.sh" 2>/dev/null | PYTHONIOENCODING=utf-8 python -c "import sys,json; print(json.loads(sys.stdin.read())['hookSpecificOutput']['additionalContext'])" 2>/dev/null)
echo "$CTX3" | grep -q "T-BOM" && pass "next steps: BOM open-tasks.json is read" || fail "next steps: BOM open-tasks.json ignored"

# Interpreter choice: on Windows `python3` is often only a launcher of the Python manager. With a redirected
# LOCALAPPDATA (plugin eval) it downloads and registers a runtime, so the hook must not call it while a plain
# `python` exists. Elsewhere python3 stays first: `python` can be missing or Python 2.
REAL_PY=$(command -v python || command -v python3)
make_py() {  # make_py <dir> <name> <log>: a wrapper that logs its name, then runs the real interpreter
  mkdir -p "$1"
  printf '#!/bin/bash\necho %s >> "%s"\nexec "%s" "$@"\n' "$2" "$3" "$REAL_PY" > "$1/$2"
  chmod +x "$1/$2"
}
mkdir -p "$TMP/pysel/.agent-memory/context" && cd "$TMP/pysel"
echo '[{"id": "T-PY", "title": "interpreter", "status": "open"}]' > "$TMP/pysel/.agent-memory/context/open-tasks.json"
PYLOG="$TMP/py-both.log"
make_py "$TMP/bin-both" python "$PYLOG"
make_py "$TMP/bin-both" python3 "$PYLOG"
echo '{}' | PATH="$TMP/bin-both:$PATH" CLAUDE_PROJECT_DIR="$TMP/pysel" "$BASH" "$DIR/scripts/session-start.sh" > /dev/null 2>&1
USED=$(sort -u "$PYLOG" 2>/dev/null | tr '\n' ' ')
case "$OSTYPE" in
  msys*|cygwin*)
    grep -qx python "$PYLOG" 2>/dev/null && ! grep -qx python3 "$PYLOG" 2>/dev/null \
      && pass "interpreter: Windows uses python, never the python3 launcher" \
      || fail "interpreter on Windows: used $USED" ;;
  *)
    [ "$(head -1 "$PYLOG" 2>/dev/null)" = python3 ] \
      && pass "interpreter: python3 stays first outside Windows" \
      || fail "interpreter outside Windows: used $USED" ;;
esac

# Only one interpreter on PATH: the hook still finds it and still briefs. Needs a PATH that keeps the shell
# tools without any python, which a Linux /usr/bin does not allow.
NOPY=""
OLD_IFS=$IFS; IFS=:
for d in $PATH; do
  [ -e "$d/python" ] || [ -e "$d/python.exe" ] || [ -e "$d/python3" ] || [ -e "$d/python3.exe" ] || NOPY="$NOPY:$d"
done
IFS=$OLD_IFS
if PATH="${NOPY#:}" command -v sed > /dev/null 2>&1; then
  for only in python python3; do
    PYLOG="$TMP/py-$only.log"
    make_py "$TMP/bin-$only" "$only" "$PYLOG"
    CTX4=$(echo '{}' | PATH="$TMP/bin-$only$NOPY" CLAUDE_PROJECT_DIR="$TMP/pysel" "$BASH" "$DIR/scripts/session-start.sh" 2>/dev/null)
    printf '%s' "$CTX4" | grep -q 'T-PY' && grep -qx "$only" "$PYLOG" 2>/dev/null \
      && pass "interpreter: only $only on PATH still briefs" \
      || fail "interpreter: only $only on PATH, no briefing"
  done
else
  echo "  SKIP: interpreter fallback needs shell tools outside the python directories"
fi

# Memory search hint: Grep does not see a git-ignored store. Measured 2026-11-07: a fact that stood only in the store
# was found in 5 of 10 runs. The hint is true only for an ignored store and stays out of the compact status block.
hint_context() {  # hint_context <dir>: the additionalContext of a session started in <dir>
  (cd "$1" && echo '{}' | CLAUDE_PROJECT_DIR="$1" bash "$DIR/scripts/session-start.sh" 2>/dev/null) \
    | PYTHONIOENCODING=utf-8 python -c "import sys,json; print(json.loads(sys.stdin.read())['hookSpecificOutput']['additionalContext'])" 2>/dev/null
}
for kind in gitignore exclude tracked plain; do
  H="$TMP/hint-$kind"
  mkdir -p "$H/.agent-memory/context"
  echo '[]' > "$H/.agent-memory/context/open-tasks.json"
  [ "$kind" = plain ] || git -C "$H" init -q
  [ "$kind" = gitignore ] && echo '.agent-memory/' > "$H/.gitignore"
  [ "$kind" = exclude ] && echo '.agent-memory/' >> "$H/.git/info/exclude"
  [ "$kind" = tracked ] && git -C "$H" add .agent-memory
  CTX5=$(hint_context "$H")
  [ "$kind" = tracked ] && [ -z "$(git -C "$H" ls-files .agent-memory)" ] && fail "memory search hint: tracked fixture tracks nothing"
  case "$kind" in
    gitignore|exclude)
      printf '%s' "$CTX5" | sed -n '/^Then answer the user/,$p' | grep -q 'Memory search:' \
        && pass "memory search hint: $kind store gets it after the status block" \
        || fail "memory search hint: missing for a $kind store"
      printf '%s' "$CTX5" | sed '/^Then answer the user/,$d' | grep -q 'Memory search:' \
        && fail "memory search hint: inside the status block ($kind)" \
        || pass "memory search hint: status block stays compact ($kind)" ;;
    *)
      printf '%s' "$CTX5" | grep -q 'Memory search:' \
        && fail "memory search hint: a $kind store is visible to Grep, the hint would be false" \
        || pass "memory search hint: none for a $kind store" ;;
  esac
done

# T-088 (REGELKREISE L1): the briefing names commits made after the last summary, inside the compact block.
R="$TMP/reentry"
mkdir -p "$R/.agent-memory/context"
printf '# Last Session\n\n*Date: 2026-01-01 10:00*\n*Agent: Claude Code*\n' > "$R/.agent-memory/session-summary.md"
echo '[{"id": "T-009", "title": "reentry", "status": "open"}]' > "$R/.agent-memory/context/open-tasks.json"
git -C "$R" init -q && echo x > "$R/x.txt" && git -C "$R" add x.txt \
  && git -C "$R" -c user.name=t -c user.email=t@t commit -q -m "fix: T-009 erledigt"
CTX6=$(hint_context "$R")
printf '%s' "$CTX6" | sed -n '/^---$/,/^---$/p' | grep -qxF "Stand-Abgleich: 1 Commits seit der letzten Zusammenfassung (2026-01-01 10:00); offen, aber in Commits genannt: T-009" \
  && pass "reentry: compact block has an OWN line naming commits since the summary and open tasks they mention" \
  || fail "reentry: Stand-Abgleich line missing: $(printf '%s' "$CTX6" | head -8)"
# 6.2.3: an outdated project-context.md gets its own line in the compact block, next to the Stand-Abgleich.
printf '%s' "$CTX6" | grep -q "KONTEXT VERALTET" && fail "context: fresh project-context.md is called outdated" \
  || pass "context: no warning for a fresh project-context.md"
printf '# Project Context\n\n*Last updated: 2020-01-01*\n\n- **Language:** Old\n' > "$R/.agent-memory/context/project-context.md"
BLOCK6=$(hint_context "$R" | sed -n '/^---$/,/^---$/p')
if printf '%s' "$BLOCK6" | grep -q "^KONTEXT VERALTET: project-context.md ist vom 2020-01-01" \
  && printf '%s' "$BLOCK6" | grep -q "^Stand-Abgleich: "; then
  pass "context: outdated project-context.md is warned about on its own line"
else
  fail "context: warning missing: $BLOCK6"
fi
# 6.2.4: a hook that is already late (SECONDS preset instead of a real delay) skips the optional check, not the briefing
LATE=$(cd "$R" && CLAUDE_PROJECT_DIR="$R" bash -c 'SECONDS=9; . "$1"' late "$DIR/scripts/session-start.sh" < /dev/null 2>/dev/null)
if printf '%s' "$LATE" | grep -q "AGENTIC OS SESSION BRIEFING" && ! printf '%s' "$LATE" | grep -q "Stand-Abgleich: "; then
  pass "late hook: briefing without the optional Stand-Abgleich"
else
  fail "late hook: $(printf '%s' "$LATE" | head -c 300)"
fi
echo "$CTX" | grep -q "Stand-Abgleich" && fail "reentry: line shown without a git repo" || pass "reentry: no line without a git repo"

# 6.0.0: threshold lines live in the start briefing only; each output line of memory-thresholds.sh is its own line.
echo "$CTX" | grep -q "PFLEGELAUF:" && fail "pflegelauf: line shown for a store without learnings" || pass "pflegelauf: no line for a store without learnings"
P="$TMP/pfl"
mkdir -p "$P/.agent-memory/context" "$P/.agent-memory/learnings" "$P/.agent-memory/iterations"
echo '[]' > "$P/.agent-memory/context/open-tasks.json"
python -c "import json; print(json.dumps([{'id': 'L%d' % i} for i in range(1, 32)]))" > "$P/.agent-memory/learnings/learnings.json"
{ echo "# Iteration Log"; for i in $(seq 1 101); do echo "## 2026-01-01 — fix: n$i"; done; } > "$P/.agent-memory/iterations/iteration-log.md"
git -C "$P" init -q
CTX7=$(hint_context "$P")
printf '%s' "$CTX7" | sed -n '/^---$/,/^---$/p' | grep -qxF "PFLEGELAUF: 31 Learnings, noch kein Pflegelauf → /agentic-os:maintain"   && pass "pflegelauf: own line in the compact block" || fail "pflegelauf: line missing: $(printf '%s' "$CTX7" | head -8)"
printf '%s' "$CTX7" | sed -n '/^---$/,/^---$/p' | grep -q "^THRESHOLD: iteration-log.md has 101 entries"   && pass "thresholds: a THRESHOLD line is its own briefing line" || fail "thresholds: THRESHOLD line missing: $(printf '%s' "$CTX7" | head -8)"
# a stamp at today's count silences the trigger
mkdir -p "$P/.agent-memory/working"
printf '{"date": "2026-11-01", "id_keys": 31}\n' > "$P/.agent-memory/working/pflegelauf.json"
hint_context "$P" | grep -q "PFLEGELAUF:" && fail "pflegelauf: stamp at today's count still triggers" || pass "pflegelauf: stamp at today's count silences the line"
# fail-soft: a missing bash for the threshold helper must never break the hook
NOBASH="$TMP/nothr"; mkdir -p "$NOBASH/scripts"
cp "$DIR"/scripts/*.sh "$DIR"/scripts/*.py "$DIR"/scripts/soul-template.txt "$NOBASH/scripts/" 2>/dev/null
echo 'exit 7' > "$NOBASH/scripts/memory-thresholds.sh"
OUT8=$(cd "$P" && echo '{}' | CLAUDE_PROJECT_DIR="$P" bash "$NOBASH/scripts/session-start.sh" 2>/dev/null); RC8=$?
[ "$RC8" -eq 0 ] && printf '%s' "$OUT8" | grep -q '"additionalContext"'   && pass "pflegelauf: a failing threshold script leaves the hook intact (exit 0, JSON out)" || fail "pflegelauf: failing threshold script broke the hook (rc=$RC8)"

# Fresh init path still works and still uses the same contract.
mkdir -p "$TMP/fresh" && cd "$TMP/fresh" && git init -q   # 5.13.0: a folder without git no longer auto-inits
OUT2=$(echo '{}' | CLAUDE_PROJECT_DIR="$TMP/fresh" bash "$DIR/scripts/session-start.sh" 2>/dev/null)
printf '%s' "$OUT2" | grep -q '"additionalContext"' && [ -d "$TMP/fresh/.agent-memory" ] && pass "fresh init: store created + additionalContext" || fail "fresh init: broken"

rm -rf "$TMP"
exit $FAIL

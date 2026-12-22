#!/bin/bash
# Agentic OS — SessionStart Hook (v4)
# Auto-Init + Context Injection + Dirty-Recovery-Check. Platform: Windows (Git Bash) + Linux/Mac.
# Output: JSON with systemMessage for Claude.

# No set -euo pipefail — we want to continue even if files are missing
set +e

# T-24: Unter Codex laeuft dieses Skript aus dem Codex-Plugin-Cache
# (~/.codex/plugins/cache/...) — dann NICHT den Claude-Pfad (Auto-Init etc.)
# fahren, sondern das schmale Codex-Briefing (kein Auto-Init, fail-soft).
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
case "$(printf '%s' "$SELF_DIR" | tr '\\' '/' | tr '[:upper:]' '[:lower:]')" in
  *"/.codex/"*)
    exec bash "$SELF_DIR/codex-session-briefing.sh"
    ;;
esac

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-.}"
MEMORY_DIR="$PROJECT_DIR/.agent-memory"

# Guard (memory hub, hygiene 2026-09): never init a store inside a store.
case "$PROJECT_DIR" in
  */.agent-memory|*/.agent-memory/*)
    echo "[Agentic OS] cwd is inside .agent-memory — skipping auto-init (start the session from the project root)."
    exit 0 ;;
esac

# ============================================================
# PHASE 0: Load the schema Single Source of Truth (scripts/mem-schema.sh)
# ============================================================
# Sourced ONCE here; used for BOTH fresh init (Phase 1) and backfill (Phase 2),
# so a missing file can never reappear inline. NEVER inline the file list anywhere.
SCHEMA_SH="$(dirname "${BASH_SOURCE[0]}")/mem-schema.sh"
SCHEMA_OK=false
if [ -f "$SCHEMA_SH" ]; then
  # shellcheck source=mem-schema.sh
  source "$SCHEMA_SH" && SCHEMA_OK=true
fi
if [ "$SCHEMA_OK" != true ]; then
  # Loud failure: the schema file is the contract for the whole memory system.
  # Do not silently half-create — tell the user and still let the session start.
  echo "[Agentic OS] WARNING: scripts/mem-schema.sh missing or unreadable — memory auto-init/backfill skipped. Run /agentic-os:init to repair." >&2
fi

# ============================================================
# PHASE 1: Auto-Init (if .agent-memory/ does not exist)
# ============================================================

# Guard (DCO #9680): the Windows system directory is never a project. Started in
# C:\Windows\system32 the hook used to claim "initialized" for a store it could not write.
# Normalised for comparison: forward slashes, lower case, drive form c:/..., no trailing
# slash - so C:\Windows\..., C:/Windows/... and /c/Windows/... all match. Only the Windows
# directory itself (WINDIR / SystemRoot / SYSTEMROOT, fallback C:\Windows), nothing wider.
_norm_path() {
  local p r
  p="$(printf '%s' "$1" | tr '\\' '/')"
  r="$(cd "$p" 2>/dev/null && (pwd -W 2>/dev/null || pwd -P))"
  [ -n "$r" ] && p="$r"
  printf '%s' "$p" | tr '\\' '/' | tr 'A-Z' 'a-z' \
    | sed -E 's#^/cygdrive/([a-z])(/|$)#\1:/#; s#^/([a-z])(/|$)#\1:/#; s#/+$##'
}
is_windows_system_dir() {
  local proj w wins=""
  proj="$(_norm_path "$1")"
  for w in "${WINDIR:-}" "${SystemRoot:-}" "${SYSTEMROOT:-}"; do
    [ -n "$w" ] && wins="$wins$(_norm_path "$w")"$'\n'
  done
  [ -z "$wins" ] && wins="c:/windows"
  while IFS= read -r w; do
    case "$w" in */*) ;; *) continue ;; esac   # empty or a bare drive would match everything
    case "$proj" in "$w"|"$w"/*) return 0 ;; esac
  done <<< "$wins"
  return 1
}
if [ ! -d "$MEMORY_DIR" ] && is_windows_system_dir "$PROJECT_DIR"; then
  echo "[Agentic OS] $PROJECT_DIR is inside the Windows system directory - skipping auto-init (open a real project folder; nothing was created)."
  exit 0
fi

# Guard (V7, 2026-09-09): a subdirectory of a git repo is not a project root -
# 25+ stub stores grew in scratch/proof/work dirs.
# Guard (5.13.0, F22): a folder without git gets no store of its own either - the hook would start one
# in any directory a session happens to open in. /agentic-os:init is the explicit way, and the plugin
# option auto_init_non_git (env CLAUDE_PLUGIN_OPTION_AUTO_INIT_NON_GIT; true|1|yes, because the export
# format of a boolean option is only proven by a real run) restores the old behaviour. Only a MISSING
# store is judged here: an existing one is served as before.
if [ ! -d "$MEMORY_DIR" ]; then
  GIT_TOP="$(git -C "$PROJECT_DIR" rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -n "$GIT_TOP" ]; then
    HERE="$(cd "$PROJECT_DIR" 2>/dev/null && (pwd -W 2>/dev/null || pwd -P))"
    if [ "$(printf '%s' "$GIT_TOP" | tr 'A-Z' 'a-z')" != "$(printf '%s' "$HERE" | tr 'A-Z' 'a-z')" ]; then
      if [ -d "$GIT_TOP/.agent-memory" ]; then
        # The repo root already has the store: serve it (briefing, recovery) instead of
        # creating a second one here. Plain echo is not allowed - the hook emits JSON.
        STORE_NOTE="[Agentic OS] Session started in $PROJECT_DIR; briefing served from the repo-root store $GIT_TOP/.agent-memory."
        PROJECT_DIR="$GIT_TOP"
        MEMORY_DIR="$GIT_TOP/.agent-memory"
      else
        echo "[Agentic OS] $PROJECT_DIR is a subdirectory of git repo $GIT_TOP - skipping auto-init (start from the repo root or run /agentic-os:init here)."
        exit 0
      fi
    fi
  else
    case "$(printf '%s' "${CLAUDE_PLUGIN_OPTION_AUTO_INIT_NON_GIT:-}" | tr 'A-Z' 'a-z')" in
      true|1|yes) ;;
      *)
        echo "[Agentic OS] no git repo here - skipping auto-init (run /agentic-os:init to create a store)."
        exit 0 ;;
    esac
  fi
fi

if [ ! -d "$MEMORY_DIR" ] && [ "$SCHEMA_OK" = true ]; then
  create_memory_structure "$MEMORY_DIR"
  # Fresh store only (never in the Phase 2 backfill): keep it out of `git status` via the local exclude.
  exclude_store_from_git "$PROJECT_DIR"

  # project-context.md is hook-specific (inline stack auto-detect, no LLM/user).
  # Deliberately NOT in mem-schema.sh — /init writes it differently (LLM + confirm).
  PROJECT_NAME=$(basename "$PROJECT_DIR")
  LANG=""
  FRAMEWORK=""
  PKG_MGR=""

  [ -f "$PROJECT_DIR/package.json" ] && LANG="JavaScript/TypeScript"
  [ -f "$PROJECT_DIR/pyproject.toml" ] || [ -f "$PROJECT_DIR/requirements.txt" ] && LANG="Python"
  [ -f "$PROJECT_DIR/Cargo.toml" ] && LANG="Rust"
  [ -f "$PROJECT_DIR/go.mod" ] && LANG="Go"
  [ -f "$PROJECT_DIR/pom.xml" ] && LANG="Java"

  if [ -f "$PROJECT_DIR/package.json" ]; then
    # Framework detection from package.json
    grep -q '"next"' "$PROJECT_DIR/package.json" 2>/dev/null && FRAMEWORK="Next.js"
    grep -q '"react"' "$PROJECT_DIR/package.json" 2>/dev/null && [ -z "$FRAMEWORK" ] && FRAMEWORK="React"
    grep -q '"vue"' "$PROJECT_DIR/package.json" 2>/dev/null && FRAMEWORK="Vue"
    grep -q '"express"' "$PROJECT_DIR/package.json" 2>/dev/null && FRAMEWORK="Express"
    grep -q '"fastify"' "$PROJECT_DIR/package.json" 2>/dev/null && FRAMEWORK="Fastify"
  fi

  for pm_lock in "bun.lockb:Bun" "pnpm-lock.yaml:pnpm" "yarn.lock:Yarn" "package-lock.json:npm" "poetry.lock:Poetry" "Pipfile.lock:Pipenv"; do
    file="${pm_lock%%:*}"
    name="${pm_lock##*:}"
    if [ -f "$PROJECT_DIR/$file" ]; then
      PKG_MGR="$name"
      break
    fi
  done

  # Full 7-section layout — matches context-keeper's structure so a later
  # context-keeper run refines this cache instead of reshaping it (no format drift).
  cat > "$MEMORY_DIR/context/project-context.md" << EOFILE
# Project Context

*Last updated: $(date +%Y-%m-%d 2>/dev/null || echo unknown)*
*Source: docs/ (PROJECT.md, ARCHITECTURE.md) once they exist. This file is a cache.*

## Project
${PROJECT_NAME} — (one-line description: to be documented)

## Tech Stack
- **Language:** ${LANG:-unknown}
- **Framework:** ${FRAMEWORK:-none detected}
- **Package Manager:** ${PKG_MGR:-none detected}

## Architecture
- (To be documented — run /agentic-os:init or context-keeper to distill from docs/)

## Key Dependencies
| Package | Version | Purpose |
|---------|---------|---------|
| (none recorded) | | |

## Constraints
- (To be documented)

## Current Status
- **Phase:** fresh initialization
- **Priority:** review project context

## Open Questions
- (none yet)
EOFILE

  # Verify what was written (DCO #9680): mkdir/redirect failures above are swallowed (set +e), so
  # success is only claimed when the directory, every SSoT dir/file (JSON arrays + init files) and project-context.md
  # really exist. The check list comes from mem-schema.sh, never from a copy here.
  INIT_MISSING=""
  [ -d "$MEMORY_DIR" ] || INIT_MISSING=".agent-memory"
  if [ -z "$INIT_MISSING" ]; then
    for d in "${MEM_DIRS[@]}"; do
      [ -d "$MEMORY_DIR/$d" ] || { INIT_MISSING="$d/"; break; }
    done
  fi
  if [ -z "$INIT_MISSING" ]; then
    for f in "${MEM_JSON_ARRAY[@]}" "${MEM_INIT_FILES[@]}" context/project-context.md; do
      [ -s "$MEMORY_DIR/$f" ] || { INIT_MISSING="$f"; break; }
    done
  fi
  if [ -z "$INIT_MISSING" ]; then
    INIT_MSG="[Agentic OS] Memory system initialized for '${PROJECT_NAME}'. Stack: ${LANG:-?} + ${FRAMEWORK:-?}. Please review .agent-memory/context/project-context.md."
  else
    # The JSON emitter below turns every literal backslash-n into a newline, so a Windows path
    # with a folder starting with "n" would break the warning across lines: forward slashes only.
    INIT_WARN_DIR="$(printf '%s' "$MEMORY_DIR" | tr '\\' '/')"
    INIT_WARN_NAME="$(printf '%s' "$PROJECT_NAME" | tr '\\' '/')"
    INIT_WARN="[Agentic OS] WARNING: auto-init failed for '${INIT_WARN_NAME}' - ${INIT_WARN_DIR} is incomplete (missing: ${INIT_MISSING}). No memory store is active; run /agentic-os:init from a writable project root."
  fi
fi

# ============================================================
# PHASE 2: Load context and output as systemMessage
# ============================================================

context="${STORE_NOTE:+$STORE_NOTE\n}"

# Git-State
if command -v git &> /dev/null && git rev-parse --git-dir > /dev/null 2>&1; then
  BRANCH=$(git branch --show-current 2>/dev/null || echo "detached")
  context="Branch: $BRANCH"

  STAGED=$(git diff --cached --stat 2>/dev/null | tail -1)
  [ -n "$STAGED" ] && context="$context | Staged: $STAGED"

  UNSTAGED=$(git diff --stat 2>/dev/null | tail -1)
  [ -n "$UNSTAGED" ] && context="$context | Unstaged: $UNSTAGED"
fi

# Load memory context
if [ -d "$MEMORY_DIR" ]; then
  # ============================================================
  # PHASE 2: Backfill — converge an existing (possibly incomplete) memory dir
  #          to the FULL schema. Reuses the SAME SSoT as init (idempotent: only
  #          absent files are created), so older/partial dirs heal completely —
  #          not just the three files that were hand-listed before (L4 fix).
  # ============================================================
  if [ "$SCHEMA_OK" = true ]; then
    create_memory_structure "$MEMORY_DIR"
  fi
  # project-context.md is outside the SSoT (needs stack detection). Backfill a stub
  # if it is missing, so bootstrap's health check never warns on a half-built dir.
  if [ ! -f "$MEMORY_DIR/context/project-context.md" ]; then
    mkdir -p "$MEMORY_DIR/context"
    printf '# Project Context\n\n## Project\n- **Name:** %s\n\n## Architecture\n- (To be documented — run /agentic-os:init for stack auto-detection)\n\n## Current Status\n- (backfilled stub)\n' "$(basename "$PROJECT_DIR")" > "$MEMORY_DIR/context/project-context.md"
  fi

  # Session summary (first 10 lines)
  if [ -f "$MEMORY_DIR/session-summary.md" ]; then
    SUMMARY=$(head -10 "$MEMORY_DIR/session-summary.md" 2>/dev/null | tr '\n' ' ' | sed 's/  */ /g' || true)
    [ -n "$SUMMARY" ] && context="$context\nLast session: $SUMMARY"
  fi

  # Soul: the first 5 OWN lines. Lines of the init template (scripts/soul-template.txt, current and earlier
  # versions) say nothing about this agent and are filtered out (DCO #10148) - a template-only soul.md gives no
  # Identity line at all.
  if [ -f "$MEMORY_DIR/identity/soul.md" ]; then
    SOUL_TPL="$(dirname "${BASH_SOURCE[0]}")/soul-template.txt"
    if [ -f "$SOUL_TPL" ]; then
      SOUL=$(tr -d '\r' < "$MEMORY_DIR/identity/soul.md" 2>/dev/null | grep -E "^- " \
        | grep -vxF -f <(tr -d '\r' < "$SOUL_TPL" | grep -E "^- ") | head -5 | tr '\n' ' ' || true)
    else
      SOUL=$(grep -E "^- " "$MEMORY_DIR/identity/soul.md" 2>/dev/null | head -5 | tr '\n' ' ' || true)
    fi
    [ -n "$SOUL" ] && context="$context\nIdentity: $SOUL"
  fi

  # User profile — primes the agent to NOTICE preference deltas mid-session; without this,
  # identity growth relies entirely on end-of-session recall (the weakest context point).
  # P2: the projection scripts/identity_briefing.py writes (most confirmed lines first, no
  # placeholders, length-capped) - from the central profile when it is active (profile.md
  # exists; the migration writes it last), else from the project; without a projection the
  # first 4 real bullets of the project's user.md. Read only - the hook never writes identity.
  ID_STORE="${AGENTIC_OS_IDENTITY_STORE:-$HOME/.agent-memory}"
  USER_PROFILE=""
  if [ -f "$ID_STORE/identity/profile.md" ] && [ -f "$ID_STORE/identity/profile-briefing.txt" ]; then
    USER_PROFILE=$(head -6 "$ID_STORE/identity/profile-briefing.txt" 2>/dev/null | tr -d '\r' | tr '\n' ' ' || true)
  elif [ -f "$MEMORY_DIR/identity/briefing-lines.txt" ]; then
    USER_PROFILE=$(head -6 "$MEMORY_DIR/identity/briefing-lines.txt" 2>/dev/null | tr -d '\r' | tr '\n' ' ' || true)
  elif [ -f "$MEMORY_DIR/identity/user.md" ]; then
    USER_PROFILE=$(grep -E "^- " "$MEMORY_DIR/identity/user.md" 2>/dev/null \
      | grep -vE "^- \((Will be populated|Recorded when|Weiteres wird|Wird erst nach)" | head -4 | tr '\n' ' ' || true)
  fi
  [ -n "$USER_PROFILE" ] && context="$context\nUser: $USER_PROFILE"

  # Project context (language + framework)
  if [ -f "$MEMORY_DIR/context/project-context.md" ]; then
    STACK=$(grep -E "Language:|Framework:|Package Manager:" "$MEMORY_DIR/context/project-context.md" 2>/dev/null | tr '\n' ' ' || true)
    [ -n "$STACK" ] && context="$context\nStack: $STACK"
  fi

  # Statistics. Iteration headers are counted in the on-disk format
  # `## {date} — {type}: {title}` (4.18.0) AND the legacy `## Iteration #n`; the old
  # `^## Iteration`-only grep reported 0 on every real store. errors.json is frozen
  # data since 6.0.0 (nothing writes it), so it is not counted any more.
  ITER_COUNT=$(grep -E -c '^## ([0-9]{4}-[0-9]{2}-[0-9]{2}|Iteration)' "$MEMORY_DIR/iterations/iteration-log.md" 2>/dev/null | tr -d '[:space:]')
  ITER_COUNT="${ITER_COUNT:-0}"
  context="$context | Stats: ${ITER_COUNT} iter"

  # Grep does not see a git-ignored store, only an explicit path does: a fact that stood only in the store
  # was found in 5 of 10 runs (eval 2026-11-07). Said only when true, and outside the compact status block.
  if git -C "$(dirname "$MEMORY_DIR")" check-ignore -q .agent-memory 2>/dev/null; then
    context="$context\nMemory search: .agent-memory/ is git-ignored, so Grep finds it only with an explicit path. Before you debug an error or change a design, search it for earlier attempts and decisions: context/decisions.json, learnings/learnings.json, iterations/iteration-log.md."
  fi

  # Env-Vars setzen
  if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
    echo "export AGENTIC_OS_ACTIVE=true" >> "$CLAUDE_ENV_FILE"
    printf 'export AGENTIC_OS_MEMORY_DIR=%q\n' "$MEMORY_DIR" >> "$CLAUDE_ENV_FILE"
  fi
fi

# Prepend init message if freshly initialized
if [ -n "${INIT_MSG:-}" ]; then
  context="$INIT_MSG\n\n$context"
elif [ -n "${INIT_WARN:-}" ]; then
  context="$INIT_WARN\n\n$context"
fi

# Session briefing. Next steps come from the SSoT context/open-tasks.json
# (open/blocked only, max 3, plus the total) — never from a regex over
# session-summary.md, whose "Next Steps" is only a rendering of that file.
# Fail-soft: no python or unreadable JSON -> fall back to the summary section.
BRIEFING=""
# 6.0.0: the threshold helper (THRESHOLD: and PFLEGELAUF: lines, collected further down) starts NOW, in the
# background, so its ~0.5 s of process spawns on Windows overlap with the python steps below. Read only.
THRESH_TMP=""
THRESH_PID=""
if [ -d "$MEMORY_DIR" ] && [ -f "$SELF_DIR/memory-thresholds.sh" ]; then
  THRESH_TMP=$(mktemp 2>/dev/null) || THRESH_TMP=""
  if [ -n "$THRESH_TMP" ]; then
    if command -v timeout > /dev/null 2>&1; then
      timeout 8 bash "$SELF_DIR/memory-thresholds.sh" "$MEMORY_DIR" > "$THRESH_TMP" 2>/dev/null < /dev/null &
    else
      bash "$SELF_DIR/memory-thresholds.sh" "$MEMORY_DIR" > "$THRESH_TMP" 2>/dev/null < /dev/null &
    fi
    THRESH_PID=$!
  fi
fi
# On Windows python comes first: python3 is often only a launcher of the Python manager, which
# downloads and registers a runtime when LOCALAPPDATA is redirected (plugin eval). Elsewhere
# python3 stays first, python can be missing or Python 2.
PY=""
case "$OSTYPE" in
  msys*|cygwin*) PY_ORDER="python python3" ;;
  *) PY_ORDER="python3 python" ;;
esac
for PY_CANDIDATE in $PY_ORDER; do
  if command -v "$PY_CANDIDATE" > /dev/null 2>&1; then
    PY="$PY_CANDIDATE"
    break
  fi
done
NEXT_STEPS=""
if [ -n "$PY" ] && [ -f "$MEMORY_DIR/context/open-tasks.json" ]; then
  NEXT_STEPS=$("$PY" - "$MEMORY_DIR/context/open-tasks.json" 2>/dev/null <<'PYEOF'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:  # BOM-tolerant (#9695)
        data = json.load(f)
except Exception:
    sys.exit(0)
tasks = data.get("tasks", data) if isinstance(data, dict) else data
rows = [t for t in tasks if isinstance(t, dict) and t.get("status") in ("open", "blocked")]
if not rows:
    sys.exit(0)
# Blocked first, then the most recently touched (updated, else created): ascending order let
# the oldest task lead the briefing for months (DCO #9711; same rule in preprocess_state).
rows.sort(key=lambda t: str(t.get("updated") or t.get("created") or ""), reverse=True)
rows.sort(key=lambda t: 0 if t.get("status") == "blocked" else 1)
parts = []
for t in rows[:3]:
    title = str(t.get("title", "")).replace("\n", " ")
    if len(title) > 90:
        title = title[:87] + "..."
    flag = " [blocked]" if t.get("status") == "blocked" else ""
    parts.append(f"{t.get('id', '?')}{flag}: {title}")
out = f"{len(rows)} open — " + "; ".join(parts)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
print(out)
PYEOF
)
fi
if [ -z "$NEXT_STEPS" ] && [ -f "$MEMORY_DIR/session-summary.md" ]; then
  NEXT_STEPS=$(sed -n '/## Next Steps/,/^## /{ /^## Next Steps/d; /^## /d; p; }' "$MEMORY_DIR/session-summary.md" 2>/dev/null | head -5 | tr '\n' ' ' || true)
fi
[ -n "$NEXT_STEPS" ] && BRIEFING="Next steps: $NEXT_STEPS"

# Active warnings still come from the summary (wrap-up renders them there).
if [ -f "$MEMORY_DIR/session-summary.md" ]; then
  WARNINGS=$(sed -n '/## Active Warnings/,/^## /{ /^## Active Warnings/d; /^## /d; /^$/d; p; }' "$MEMORY_DIR/session-summary.md" 2>/dev/null | head -3 | tr '\n' ' ' || true)
  [ -n "$WARNINGS" ] && BRIEFING="${BRIEFING:+$BRIEFING | }Warnings: $WARNINGS"
fi

# Root open-tasks drift: canonical location is context/. This used to be a promise
# of the SessionEnd prompt hook, which could not act on it (SessionEnd hooks take
# no further actions). Surface it here; wrap-up / /agentic-os:maintain merge it.
if [ -f "$MEMORY_DIR/open-tasks.json" ]; then
  BRIEFING="${BRIEFING:+$BRIEFING | }DRIFT: stray .agent-memory/open-tasks.json at root (root drift) — merge into context/open-tasks.json and delete the root copy"
fi

# Central handoff head (cross-project, read-only): which project was worked on
# last and when. Missing file -> skip silently.
CENTRAL_HANDOFF="${AGENTIC_OS_CENTRAL_HANDOFF:-$HOME/AI/.agent-memory/session-summary.md}"
HANDOFF_LINE=""
if [ -f "$CENTRAL_HANDOFF" ]; then
  HANDOFF_LINE=$(head -6 "$CENTRAL_HANDOFF" 2>/dev/null | grep -E '^\*(Datum|Date|Projekt|Project|Agent):' | sed 's/^\*//; s/\*$//' | tr '\n' ' ' | sed 's/  */ /g')
fi

# Mechanical recovery check (dirty-tracker): un-consolidated sessions.
# Only files older than 30 min count — younger dirty files are most likely a
# parallel session running RIGHT NOW, never flag those. while-read (not an
# unquoted for-loop): the FULL path includes $MEMORY_DIR, which may contain
# spaces even though the dirty-<sid>.json filename itself never does.
# ONE grep -l over all old markers instead of a grep per file: DCO keeps ~140
# markers, the per-file loop cost 3.5 s of the 15 s hook budget (2026-10-11).
# A marker younger than 30 min counts too once it has provably ended: a session_end block at
# or after its last activity (transcript not resumed), or 12 h without activity - a stale or
# harvest stamp refreshes the mtime, not the activity (DCO #8966; harvest_state.is_quiet, the
# same rule the night run defers by). Fail-soft: no python -> the 30-min rule alone.
# Only file NAMES go through stdin: Git-Bash converts POSIX paths in arguments for a native
# python, never inside piped text (/c/... or /tmp/... would not open on Windows).
ended_young() {
  [ -n "$PY" ] && [ -f "$SELF_DIR/harvest_state.py" ] || return 0
  local work="$MEMORY_DIR/working" names
  names=$(find "$work" -name 'dirty-*.json' -mmin -30 -exec grep -l '"dirty": true' {} + 2>/dev/null | sed 's#.*/##')
  [ -n "$names" ] || return 0
  printf '%s\n' "$names" | "$PY" -c '
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import harvest_state as hs
now = time.time()
for line in sys.stdin:
    name = line.strip()
    try:
        with open(os.path.join(sys.argv[2], name), encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        continue
    if isinstance(d, dict) and d.get("dirty") and hs.is_quiet(d, now, hs.transcript_mtime(d)):
        print(name)
' "$SELF_DIR" "$work" 2>/dev/null | while IFS= read -r n; do printf '%s\n' "$work/${n%$'\r'}"; done
}
DIRTY_COUNT=0
if [ -d "$MEMORY_DIR/working" ]; then
  while IFS= read -r df; do
    [ -n "$df" ] || continue
    # Tail-write downgrade: writes_since_consolidation exists only after a
    # consolidation (hook preserves the fact on re-dirty). <=5 writes since
    # = wrap-up's own post-marker writes, not a crashed session. Guard: only
    # skip when the consolidation FACT (last_consolidated_at) is also present —
    # a lone counter in a hand-edited/corrupt state must not swallow recovery.
    # The model-side bootstrap (recovery-detect rule 4b) re-checks with full
    # JSON semantics + marker membership and still surfaces a one-line note.
    # Never after a headless stamp: the night run writes outside any hooked
    # session, so every write after it is real work (same rule as wrapup_core).
    if grep -q '"last_consolidated_at": "' "$df" 2>/dev/null \
       && ! grep -q '"last_consolidated_by": "headless"' "$df" 2>/dev/null; then
      WSC=$(sed -n 's/.*"writes_since_consolidation": *\([0-9][0-9]*\).*/\1/p' "$df" 2>/dev/null | head -1)
      if [ -n "$WSC" ] && [ "$WSC" -le 5 ]; then continue; fi
    fi
    DIRTY_COUNT=$((DIRTY_COUNT + 1))
  done < <(find "$MEMORY_DIR/working" -name 'dirty-*.json' -mmin +30 -exec grep -l '"dirty": true' {} + 2>/dev/null; ended_young)
fi
if [ "$DIRTY_COUNT" -gt 0 ]; then
  RECOVERY_LINE="RECOVERY: ${DIRTY_COUNT} unkonsolidierte Session(s) erkannt — wrap-up ausfuehren (harvestet aus touched_files + git)"
  BRIEFING="${BRIEFING:+$BRIEFING | }$RECOVERY_LINE"
fi

# Instruction to Claude: compact briefing in chat.
# Build the optional lines as plain shell statements FIRST. Embedding $(...) with
# escaped quotes inside the assigned double-quoted string left the test operands
# effectively unquoted at subshell-eval time → "[: too many arguments" whenever
# BRIEFING held pipes/spaces ("| Open: ... | Warnings: ..."). Plain statements fix it.
AOS_STATE="Agentic OS active"
[ -n "${INIT_WARN:-}" ] && AOS_STATE="Agentic OS NOT active (auto-init failed)"
INIT_LINE=""
[ -n "${INIT_MSG:-}" ] && INIT_LINE="Newly initialized!"
[ -n "${INIT_WARN:-}" ] && INIT_LINE="WARNING: auto-init failed - no memory store was created (details below)."
BRIEF_LINE=""
[ -n "${BRIEFING:-}" ] && BRIEF_LINE="$BRIEFING"
# Stand-Abgleich (T-088, REGELKREISE L1): commits since the summary's date line and open tasks they
# name - the summary may be older than the repo. Read-only, exit always 0, empty when nothing differs.
# Own line in the compact block; called here because $PY is only known after the next-steps block.
# 6.2.3: a second line warns about an outdated project-context.md (its stack is quoted above).
# It may take 5 s, the whole hook has 15: when slow git calls above already used 8, the briefing matters more.
if [ "$SECONDS" -lt 8 ] && [ -n "$PY" ] && [ -f "$SELF_DIR/reentry_check.py" ] && [ -d "$MEMORY_DIR" ]; then
  while IFS= read -r REENTRY_LINE; do
    case "$REENTRY_LINE" in
      "Stand-Abgleich: "*|"KONTEXT VERALTET: "*) BRIEF_LINE="${BRIEF_LINE:+$BRIEF_LINE\n}$REENTRY_LINE" ;;
    esac
  done < <("$PY" "$SELF_DIR/reentry_check.py" "$MEMORY_DIR" "$PROJECT_DIR" 2>/dev/null | tr -d '\r')
fi
# 6.0.0: scaling signals (THRESHOLD: lines) and the Pflegelauf trigger (PFLEGELAUF: line) live in the start
# briefing only; wrap-up no longer prints them. Only for the store being briefed (started above). Each output line
# of memory-thresholds.sh becomes its own briefing line. Fail-soft: no script, a failing or hanging helper
# (its exit code is ignored, 10 = exceeded is the normal case) never breaks the hook.
if [ -n "$THRESH_PID" ]; then
  wait "$THRESH_PID" 2>/dev/null
  while IFS= read -r THRESH_LINE; do
    THRESH_LINE="$(printf '%s' "$THRESH_LINE" | tr -d '\r')"
    case "$THRESH_LINE" in
      "THRESHOLD: "*|"PFLEGELAUF: "*) BRIEF_LINE="${BRIEF_LINE:+$BRIEF_LINE\n}$THRESH_LINE" ;;
    esac
  done < "$THRESH_TMP"
fi
[ -n "$THRESH_TMP" ] && rm -f "$THRESH_TMP"
# Join the two optional lines with a \n separator only when BOTH are present,
# so they never run together as "Newly initialized!Next steps...".
OPT_LINES="$INIT_LINE"
if [ -n "$INIT_LINE" ] && [ -n "$BRIEF_LINE" ]; then
  OPT_LINES="${INIT_LINE}\n${BRIEF_LINE}"
elif [ -n "$BRIEF_LINE" ]; then
  OPT_LINES="$BRIEF_LINE"
fi
HANDOFF_BLOCK=""
[ -n "$HANDOFF_LINE" ] && HANDOFF_BLOCK="Central handoff: ${HANDOFF_LINE}\n"
context="[AGENTIC OS SESSION BRIEFING] Begin your FIRST response with this compact block (adapt, do not dump files):\n---\n${AOS_STATE} | Branch: ${BRANCH:-?} | ${ITER_COUNT:-0} iterations\n${OPT_LINES}\n---\nThen answer the user. Full briefing on request: /agentic-os:session-bootstrap. To end the session use the slash command /agentic-os:wrap-up (the slash path applies the skill's cheaper model class; invoking it via the Skill tool keeps the session model — measured 2.1.263).\n\n${HANDOFF_BLOCK}$context"

# Output contract: hookSpecificOutput.additionalContext. A top-level
# "systemMessage" is shown to the USER only — the model context never contains
# it (measured 2026-09-08, Claude Code 2.1.263: transcript records it as
# hook_system_message, while additionalContext arrives as hook_additional_context).
# The briefing was invisible to the agent for months because of this field name.
if [ -n "$PY" ]; then
  # The template joins lines with a literal two-character "\n"; turn them into real
  # newlines so the model reads a block, not backslash-n soup (the old systemMessage
  # shipped them literally). stdout is forced to UTF-8: on Windows python defaults to
  # cp1252 and the em-dashes in this text would raise UnicodeEncodeError (err-008).
  printf '%s' "$context" | "$PY" -c "import sys,json; sys.stdin.reconfigure(encoding='utf-8', errors='replace'); sys.stdout.reconfigure(encoding='utf-8', errors='replace'); print(json.dumps({'continue': True, 'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': sys.stdin.read().replace('\\\\n', '\n')}}, ensure_ascii=False))"
else
  # Fallback: simple escaping
  safe=$(printf '%s' "$context" | sed 's/\\/\\\\/g; s/"/\\"/g; s/\t/\\t/g' | tr '\n' ' ')
  cat << EOJSON
{
  "continue": true,
  "hookSpecificOutput": {
    "hookEventName": "SessionStart",
    "additionalContext": "$safe"
  }
}
EOJSON
fi

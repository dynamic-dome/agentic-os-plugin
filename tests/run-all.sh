#!/usr/bin/env bash
# Runs all plugin validation tests.
# Exit codes: 0 = all pass, 1 = any failures, 2 = refused (real home, see the lock below)
#
# Groups run in parallel (6.2.3), each in its own home below the redirected one, output in the order of the
# list. AGENTIC_OS_TEST_JOBS sets the number (run-isolated.py --jobs N; 1 = one after another).
#
# Run it isolated: python tests/run-isolated.py (redirected HOME, before/after check of the stores).

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# Lock against a run in the real home (5.13.0): the tests can touch the stores of the home they run in.
# tests/run-isolated.py redirects HOME and sets AGENTIC_OS_TEST_HOME=1; without that variable this script
# refuses, whatever the home looks like (6.2.4: a home without .claude/projects can still hold real stores,
# e.g. with Codex only). `--check-home` checks only the lock (exit 0 or 2) and starts no tests.
if [ "${AGENTIC_OS_TEST_HOME:-}" != 1 ]; then
    echo "REFUSED: no isolated test home (HOME=${HOME:-})." >&2
    echo "A test run against the real home can touch the real stores." >&2
    echo "Run the suite isolated instead: python tests/run-isolated.py" >&2
    exit 2
fi
[ "${1:-}" = "--check-home" ] && exit 0

# The marker alone does not clean the environment: inherited session variables point to real files (a hook
# under test appends to CLAUDE_ENV_FILE). run-isolated.py drops them too; here it also holds for a direct start.
for NAME in $(compgen -v | grep -E '^(CLAUDE_|AGENTIC_OS_)') BASH_ENV ENV; do
    case "$NAME" in
        AGENTIC_OS_TEST_HOME|AGENTIC_OS_TEST_JOBS) ;;
        AGENTIC_OS_SNAPSHOT_DIR|AGENTIC_OS_IDENTITY_STORE) ;;   # set per group below
        *) unset "$NAME" ;;
    esac
done

# --- job pool -----------------------------------------------------------------------------------
# Default: half the cores, at most 6, so a run never takes the whole machine.
JOBS="${AGENTIC_OS_TEST_JOBS:-}"
if [ -z "$JOBS" ]; then
    CORES="$( (nproc || getconf _NPROCESSORS_ONLN) 2>/dev/null | head -1)"
    JOBS=$(( ${CORES:-2} / 2 ))
    [ "$JOBS" -gt 6 ] && JOBS=6
    [ "$JOBS" -lt 1 ] && JOBS=1
fi
case "$JOBS" in *[!0-9]*|0) echo "AGENTIC_OS_TEST_JOBS must be a positive number: $JOBS" >&2; exit 2 ;; esac

PY_BIN=""
command -v python3 > /dev/null 2>&1 && PY_BIN="python3"
[ -z "$PY_BIN" ] && command -v python > /dev/null 2>&1 && PY_BIN="python"
[ -z "$PY_BIN" ] && { echo "python not found: most test groups need it" >&2; exit 2; }

OUT_DIR="$(mktemp -d)" || exit 2
trap 'rm -rf "$OUT_DIR"' EXIT
TOTAL=0     # groups started
PRINTED=0   # groups printed
TOTAL_ERRORS=0
LABELS=()

native() { if command -v cygpath > /dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi; }

# run_group <nr> <sh|py> <script>: runs in a background subshell; <nr>.rc appears only after the test ended.
run_group() {
    local nr="$1" kind="$2" script="$SCRIPT_DIR/$3" t0=$SECONDS rc home
    home="$HOME/g$nr"
    mkdir -p "$home/snapshots" || return 1
    export HOME="$home" USERPROFILE
    USERPROFILE="$(native "$home")"
    [ -n "${AGENTIC_OS_SNAPSHOT_DIR:-}" ] && AGENTIC_OS_SNAPSHOT_DIR="$(native "$home/snapshots")"
    [ -n "${AGENTIC_OS_IDENTITY_STORE:-}" ] && AGENTIC_OS_IDENTITY_STORE="$(native "$home/identity-store")"
    if [ "$kind" = sh ]; then
        bash "$script"; rc=$?
    else
        "$PY_BIN" "$script"; rc=$?
    fi
    echo "$((SECONDS - t0))" > "$OUT_DIR/$nr.sec"
    echo "$rc" > "$OUT_DIR/$nr.rc"
}

# print_group <nr>: a group without a result file (killed, home not creatable) counts as failed.
print_group() {
    local nr="$1" label="${LABELS[$1]}" rc sec
    rc="$(cat "$OUT_DIR/$nr.rc" 2>/dev/null)"
    sec="$(cat "$OUT_DIR/$nr.sec" 2>/dev/null)"
    printf '>>> Running %s...\n' "$label"   # no echo: the release export counts the group lines, not this one
    cat "$OUT_DIR/$nr.out" 2>/dev/null
    case "$rc" in
        0) echo ">>> $label: ALL PASSED (${sec}s)" ;;
        *) echo ">>> $label: FAILURES DETECTED (exit ${rc:-none})"; TOTAL_ERRORS=$((TOTAL_ERRORS + 1)) ;;
    esac
    echo ""
}

print_finished() {
    while [ "$PRINTED" -lt "$TOTAL" ] && [ -s "$OUT_DIR/$PRINTED.rc" ]; do
        print_group "$PRINTED"
        PRINTED=$((PRINTED + 1))
    done
}

# group <sh|py> <script> <label>: starts the group as soon as a slot is free.
group() {
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do
        print_finished
        sleep 0.2
    done
    LABELS[$TOTAL]="$3"
    run_group "$TOTAL" "$1" "$2" > "$OUT_DIR/$TOTAL.out" 2>&1 < /dev/null &
    TOTAL=$((TOTAL + 1))
}

echo "========================================"
echo "  Agentic-OS Plugin Test Suite ($JOBS parallel)"
echo "========================================"
echo ""

# The four longest groups come first (measured 6.2.3), so none of them starts last and stretches the run.
# Run wrap-up judge path tests (T-028b: pre, plan path, followup)
group py "test-wrapup-judge.py" "Wrapup-judge tests"
# Run session-start nested-store guard tests (memory hub, hygiene 2026-09)
group sh "test-session-start-nested-guard.sh" "Session-start nested-store guard tests"
# Run headless wrap-up core tests (T-028: harvest, handoff, wikinote, apply --headless)
group py "test-wrapup-core.py" "Wrapup-core tests"
# Run session-start briefing contract tests (4.21.0: additionalContext, counters, tasks SSoT)
group sh "test-session-start-briefing.sh" "Session-start briefing tests"
# Run plugin structure validation
group sh "validate-plugin.sh" "Plugin validation"
# Run skill validation
group sh "validate-skills.sh" "Skill validation"
# Run PostToolUse dirty-tracker tests (python; try python3 first, then python)
group py "test-posttooluse-dirty-tracker.py" "PostToolUse dirty-tracker tests"
# Run dirty-marker GC tests (python; try python3 first, then python)
group py "test-gc-dirty-markers.py" "Dirty-marker GC tests"
# Run harvest-state tests (Lebenszyklus Phase 2 Teil 2, D-024: harvest state in the dirty marker)
group py "test-harvest-state.py" "Harvest-state tests"
# Run native-memory audit tests (T-36: read-only store audit)
group py "test-native-memory-audit.py" "Native-memory audit tests"
# Run learnings schema-fields contract test (v4.4.0: derived_from + review_after)
group py "test-learnings-schema-fields.py" "Learnings schema-fields contract"
# Python unit tests + quality-signal contract test removed in v4.0.0
# (tools/ watermark pipeline and quality-gate skill deleted)
# Run wrap-up long-term memory contract test
group sh "test-wrap-up-long-term-memory-contract.sh" "Wrap-up long-term memory contract"
# Run obsidian-sync decision promotion contract test (v4.5.0)
group sh "test-obsidian-sync-decision-promotion.sh" "Obsidian-sync decision promotion contract"
# Run stage-0 preprocess-state tests (v4.7.0)
group py "test-preprocess-state.py" "Preprocess-state tests"
# Run apply_wrapup batch-writer tests
group py "test-apply-wrapup.py" "Apply-wrapup tests"
# Run identity-quality tests (P1/B2: quote duty for confirmed, user_md_supersede, plain duty)
group py "test-identity-b2.py" "Identity-quality tests"
# Run central-profile tests (P2 Release A: central path, guards, central lock, central mode, briefing)
group py "test-identity-central.py" "Central-profile tests"
# Run release 5.11.0 tests (learning threshold, identity_expire, user_md_retire)
group py "test-release-511.py" "Release-5.11 tests"
# Run write-basis tests (5.3.0: store lock, row validation, dedup in code, snapshot; the restore path is gone since 6.0.0)
group py "test-write-basis.py" "Write-basis tests"
# Run condensation tests (5.4.0: principle pointers, MEMORY.md block first, lifecycle propose)
group py "test-principles.py" "Principles tests"
# Run Pflegelauf write-path tests (6.0.0: learning_updates section, working/pflegelauf.json stamp)
group py "test-learning-updates.py" "learning_updates tests"
# Run correction-path tests (5.8.0, DCO #9393)
group py "test-corrections.py" "Corrections tests"
# Run rule-class release tests (5.8.0, DCO #9869, F4)
group py "test-rule-release.py" "Rule-release tests"
# Run isolated-home helper tests (P0: test subprocesses never see the real home)
group py "test-isolated-home.py" "Isolated-home helper tests"
# Run measured session-cost tests (4.17.0: measurement replaces estimates)
group py "test-measure-session-cost.py" "Measure-session-cost tests"
# Run handoff write-guard tests (T-19)
group py "test-handoff-write-guard.py" "Handoff write-guard tests"
# Run bridge projection tests (T-14)
group py "test-bridge-projection.py" "Bridge projection tests"
# Run model-routing SSoT tests (v4.7.0)
group sh "test-model-routing.sh" "Model-routing SSoT tests"
# Run codex-session-briefing tests (v4.9.0: T-24 Codex-Session-Lifecycle)
group sh "test-codex-session-briefing.sh" "Codex-session-briefing tests"
# Run codex-memory ingest tests (memory hub E1)
group py "test-ingest-codex-memory.py" "Codex-memory ingest tests"
# Run memory index projection tests (memory hub E2)
group py "test-memory-index-projection.py" "Memory index projection tests"
# Run review sweep tests (memory hub decay report, Phase 4)
group py "test-review-sweep.py" "Review sweep tests"
# Run reentry check tests (Stand-Abgleich briefing vs git, T-088)
group py "test-reentry-check.py" "Reentry check tests"
# Run stale-task tests (candidates and verdicts of the Pflegelauf for open tasks)
group py "test-stale-tasks.py" "Stale-tasks tests"
# Run session-start identity tests (P2: User line from the profile projection, central before project)
group sh "test-session-start-identity.sh" "Session-start identity tests"
# Run memory-thresholds tests (5.2.1: thresholds only report, D-021)
group sh "test-memory-thresholds.sh" "Memory-thresholds tests"
# Run skill-redesign eval harness (T-35: Schicht 1 signals + gate-linkage)
group sh "eval/run-eval.sh" "Skill-redesign eval harness"
# Run real-home lock and isolated-runner tests (5.13.0)
group sh "test-run-isolated.sh" "Run-isolated tests"
# Run codex-hook-trust tests (6.2.3: default events from hooks.json, a missing hook is an error)
group py "test-codex-hook-trust.py" "Codex-hook-trust tests"

while [ -n "$(jobs -rp)" ]; do
    print_finished
    sleep 0.2
done
wait
while [ "$PRINTED" -lt "$TOTAL" ]; do
    print_group "$PRINTED"
    PRINTED=$((PRINTED + 1))
done

echo "========================================"
if [ "$TOTAL_ERRORS" -eq 0 ]; then
    echo "  ALL TEST SUITES PASSED"
else
    echo "  $TOTAL_ERRORS TEST SUITE(S) FAILED"
fi
echo "========================================"

[ "$TOTAL_ERRORS" -eq 0 ] && exit 0 || exit 1

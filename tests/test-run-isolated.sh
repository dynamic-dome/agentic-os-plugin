#!/usr/bin/env bash
# Tests for the real-home lock in run-all.sh and for tests/run-isolated.py (5.13.0).
# The lock refuses a run against a home that holds Claude Code session data unless the isolated runner
# set AGENTIC_OS_TEST_HOME. Every case uses `--check-home` (lock check only, no tests are started), so
# this test can never start the suite recursively.
# Exit codes: 0 = all pass, 1 = any failure

set -uo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAILED=0

pass() { echo "  PASS: $1"; }
fail() { echo "  FAIL: $1"; FAILED=1; }

PY_BIN=""
command -v python3 > /dev/null 2>&1 && PY_BIN="python3"
[ -z "$PY_BIN" ] && command -v python > /dev/null 2>&1 && PY_BIN="python"
if [ -z "$PY_BIN" ]; then
    echo "  FAIL: no python found"
    exit 1
fi

# run-all.sh --check-home with a given HOME; stdout+stderr in $OUT, exit code in $RC.
# `timeout` keeps a missing lock from turning into a long run; where it is missing (macOS) the run is unlimited.
limit() { if command -v timeout > /dev/null 2>&1; then timeout "$@"; else shift; "$@"; fi; }
check_home() {
    local home="$1"; shift
    OUT="$(limit "${CHECK_HOME_TIMEOUT:-60}" env -u AGENTIC_OS_TEST_HOME "$@" HOME="$home" USERPROFILE="$home" \
        bash "$DIR/tests/run-all.sh" --check-home 2>&1)"
    RC=$?
}

echo "== real-home lock in run-all.sh =="

mkdir -p "$TMP/fakehome/.claude/projects" "$TMP/cleanhome"

check_home "$TMP/fakehome"
if [ "$RC" -eq 2 ] && echo "$OUT" | grep -q "run-isolated.py"; then
    pass "home with .claude/projects and no AGENTIC_OS_TEST_HOME: exit 2 naming run-isolated.py"
else
    fail "expected exit 2 naming run-isolated.py, got exit $RC: $(echo "$OUT" | head -3)"
fi

check_home "$TMP/fakehome" AGENTIC_OS_TEST_HOME=1
if [ "$RC" -eq 0 ]; then
    pass "AGENTIC_OS_TEST_HOME=1 lets the same home pass (exit 0)"
else
    fail "AGENTIC_OS_TEST_HOME=1 should pass, got exit $RC: $(echo "$OUT" | head -3)"
fi

check_home "$TMP/cleanhome"
if [ "$RC" -eq 2 ] && echo "$OUT" | grep -q "run-isolated.py"; then
    pass "home without .claude/projects and no variable: exit 2 as well (it may hold real stores)"
else
    fail "home without .claude/projects should be refused, got exit $RC: $(echo "$OUT" | head -3)"
fi

check_home "$TMP/fakehome" AGENTIC_OS_TEST_HOME=
if [ "$RC" -eq 2 ]; then
    pass "empty AGENTIC_OS_TEST_HOME does not count (exit 2)"
else
    fail "empty AGENTIC_OS_TEST_HOME should still lock, got exit $RC"
fi

check_home "$TMP/fakehome" AGENTIC_OS_TEST_HOME=0
if [ "$RC" -eq 2 ]; then
    pass "AGENTIC_OS_TEST_HOME=0 does not count (exit 2)"
else
    fail "AGENTIC_OS_TEST_HOME=0 should still lock, got exit $RC"
fi

echo "== group list and job pool in run-all.sh (6.2.3) =="

# Every test file is started exactly once: a wrong script name behind a label would otherwise report green
# groups for tests that never ran.
LISTED="$(sed -n 's/^group [a-z]* "\([^"]*\)".*/\1/p' "$DIR/tests/run-all.sh" | sort)"
ON_DISK="$( (cd "$DIR/tests" && ls test-*.py test-*.sh validate-*.sh; echo eval/run-eval.sh) | sort)"
if [ "$LISTED" = "$ON_DISK" ]; then
    pass "run-all.sh lists every test script exactly once ($(echo "$LISTED" | wc -l | tr -d ' '))"
else
    fail "run-all.sh list differs from tests/: $(diff <(echo "$LISTED") <(echo "$ON_DISK") | head -5 | tr '\n' ' ')"
fi
if grep -qE '^group (py "[^"]*\.sh"|sh "[^"]*\.py")' "$DIR/tests/run-all.sh"; then
    fail "a group names the wrong interpreter for its script"
else
    pass "every group uses the interpreter of its script"
fi

# The pool itself, on a copy of run-all.sh with four small groups in a throwaway folder.
POOL="$TMP/pool"
mkdir -p "$POOL/tests" "$TMP/poolhome"
for n in 1 2 3; do printf 'echo "home=$HOME"\nsleep 1\nexit 0\n' > "$POOL/tests/ok$n.sh"; done
printf 'echo "reason of the failure"\nexit 7\n' > "$POOL/tests/bad.sh"
printf 'kill -9 $PPID\nsleep 1\n' > "$POOL/tests/killed.sh"
pool() {  # pool <jobs> <group lines>: output in $OUT, exit in $RC
    awk -v g="$2" '/^group /{ if (!d) { print g; d=1 } next } { print }' "$DIR/tests/run-all.sh" > "$POOL/tests/run-all.sh"
    OUT="$(limit 90 env AGENTIC_OS_TEST_JOBS="$1" AGENTIC_OS_TEST_HOME=1 HOME="$TMP/poolhome" \
        USERPROFILE="$TMP/poolhome" POOL_DIR="$POOL" bash "$POOL/tests/run-all.sh" 2>&1)"
    RC=$?
}
OK3='group sh "ok1.sh" "One"\ngroup sh "ok2.sh" "Two"\ngroup sh "ok3.sh" "Three"'
pool 3 "$OK3"
if [ "$RC" -eq 0 ] && [ "$(echo "$OUT" | grep '^>>> Running' | tr -d '\n')" = ">>> Running One...>>> Running Two...>>> Running Three..." ]; then
    pass "parallel groups: exit 0, output in list order"
else
    fail "parallel groups: exit $RC, $(echo "$OUT" | tail -5)"
fi
[ "$(echo "$OUT" | grep '^home=' | sort -u | wc -l | tr -d ' ')" = 3 ] \
    && pass "every group has its own home" || fail "groups share a home: $(echo "$OUT" | grep '^home=')"
pool 2 "$OK3"'\ngroup sh "bad.sh" "Bad"'
if [ "$RC" -eq 1 ] && echo "$OUT" | grep -q "^>>> Bad: FAILURES DETECTED (exit 7)" \
    && echo "$OUT" | grep -q "reason of the failure" && echo "$OUT" | grep -q "1 TEST SUITE(S) FAILED"; then
    pass "one failing group: exit 1, named, with its output"
else
    fail "failing group not reported: exit $RC, $(echo "$OUT" | tail -5)"
fi
pool 2 'group sh "killed.sh" "Killed"\ngroup sh "ok1.sh" "One"'
if [ "$RC" -eq 1 ] && echo "$OUT" | grep -q "^>>> Killed: FAILURES DETECTED (exit none)" \
    && echo "$OUT" | grep -q "^>>> One: ALL PASSED"; then
    pass "a killed group counts as failed, the run goes on"
else
    fail "killed group not reported: exit $RC, $(echo "$OUT" | tail -5)"
fi

printf 'echo "vars=[${CLAUDE_ENV_FILE:-}][${CLAUDE_FOO:-}][${AGENTIC_OS_CENTRAL_HANDOFF:-}][${AGENTIC_OS_MEMORY_DIR:-}]"\n' > "$POOL/tests/vars.sh"
export CLAUDE_ENV_FILE="$TMP/real-env" CLAUDE_FOO=x AGENTIC_OS_CENTRAL_HANDOFF="$TMP/real" AGENTIC_OS_MEMORY_DIR="$TMP/real"
pool 1 'group sh "vars.sh" "Vars"'
unset CLAUDE_ENV_FILE CLAUDE_FOO AGENTIC_OS_CENTRAL_HANDOFF AGENTIC_OS_MEMORY_DIR
if [ "$RC" -eq 0 ] && echo "$OUT" | grep -qxF "vars=[][][][]"; then
    pass "direct start: inherited session variables do not reach the groups"
else
    fail "session variables reach the groups: exit $RC, $(echo "$OUT" | grep vars=)"
fi

# Parallel for real, and never more than asked for. pair1 and pair2 each wait until the other one has started, so
# they pass only side by side; every group notes how many are active. No timing comparison involved.
cat > "$TMP/active.sh" <<'EOF'
enter() { mkdir -p "$POOL_DIR/active/$1"; ls "$POOL_DIR/active" | wc -l >> "$POOL_DIR/seen"; }
leave() { ls "$POOL_DIR/active" | wc -l >> "$POOL_DIR/seen"; rmdir "$POOL_DIR/active/$1"; }
EOF
for n in 1 2; do
    cat > "$POOL/tests/pair$n.sh" <<EOF
. "$TMP/active.sh"; enter p$n; : > "\$POOL_DIR/ready$n"
i=0; while [ ! -e "\$POOL_DIR/ready$((3 - n))" ]; do i=\$((i + 1)); [ \$i -gt 100 ] && { leave p$n; exit 9; }; sleep 0.2; done
sleep 1; leave p$n
EOF
done
for n in 1 2 3; do printf '. "%s"; enter s%s; sleep 1; leave s%s\n' "$TMP/active.sh" "$n" "$n" > "$POOL/tests/solo$n.sh"; done
most() { sort -n "$POOL/seen" | tail -1 | tr -d ' '; }
SOLO='group sh "solo1.sh" "S1"\ngroup sh "solo2.sh" "S2"\ngroup sh "solo3.sh" "S3"'
rm -f "$POOL/seen"
pool 2 'group sh "pair1.sh" "P1"\ngroup sh "pair2.sh" "P2"\n'"$SOLO"
if [ "$RC" -eq 0 ] && [ "$(most)" = 2 ]; then
    pass "2 jobs: two groups run side by side, never three"
else
    fail "2 jobs: exit $RC, most active $(most), $(echo "$OUT" | tail -5)"
fi
rm -f "$POOL/seen"
pool 1 "$SOLO"
if [ "$RC" -eq 0 ] && [ "$(most)" = 1 ]; then
    pass "1 job: one group after another"
else
    fail "1 job: exit $RC, most active $(most), $(echo "$OUT" | tail -5)"
fi

echo "== tests/run-isolated.py =="

# Probe scripts: print what a test would see.
cat > "$TMP/probe-env.py" <<'EOF'
import os, sys
print("PROBE_HOME=" + os.path.expanduser("~"))
print("PROBE_FLAG=" + os.environ.get("AGENTIC_OS_TEST_HOME", ""))
print("PROBE_CLAUDE=" + ",".join(sorted(k for k in os.environ if k.upper().startswith("CLAUDE_"))))
print("PROBE_BASH=" + os.environ.get("PROBE_SENTINEL", "gone"))
sys.exit(0)
EOF
cat > "$TMP/probe-fail.py" <<'EOF'
import sys
sys.exit(3)
EOF
cat > "$TMP/probe-sh.sh" <<'EOF'
#!/usr/bin/env bash
echo "SH_HOME=$HOME"
exit 0
EOF
cat > "$TMP/probe-leak.py" <<'EOF'
import os
with open(os.path.join(os.environ["PROBE_GUARD"], "leak.txt"), "w", encoding="utf-8") as fh:
    fh.write("leak\n")
EOF
mkdir -p "$TMP/guard"
echo "alt" > "$TMP/guard/alt.txt"

OUT="$(CLAUDE_CODE_SESSION_ID=abc CLAUDE_FOO=1 PROBE_SENTINEL=seen \
    "$PY_BIN" "$DIR/tests/run-isolated.py" "$TMP/probe-env.py" 2>&1)"
RC=$?
LAST="$(echo "$OUT" | tail -2 | tr -d '\r')"
if [ "$RC" -eq 0 ] && [ "$LAST" = "$(printf 'EXIT 0\nABWEICHUNGEN 0')" ]; then
    pass "passing script: exit 0, output ends with EXIT 0 / ABWEICHUNGEN 0"
else
    fail "passing script: exit $RC, tail: $LAST"
fi
echo "$OUT" | tr -d '\r' | grep -q "^PROBE_FLAG=1$" && pass "script sees AGENTIC_OS_TEST_HOME=1" \
    || fail "script does not see AGENTIC_OS_TEST_HOME=1"
echo "$OUT" | tr -d '\r' | grep -q "^PROBE_CLAUDE=$" && pass "no CLAUDE_* variable reaches the script" \
    || fail "CLAUDE_* leaked: $(echo "$OUT" | grep PROBE_CLAUDE)"
echo "$OUT" | tr -d '\r' | grep -q "^PROBE_BASH=seen$" && pass "unrelated variables are kept" \
    || fail "unrelated variable was dropped"
SEEN_HOME="$(echo "$OUT" | tr -d '\r' | sed -n 's/^PROBE_HOME=//p')"
if echo "$SEEN_HOME" | grep -q "aos-testhome-"; then
    pass "script runs under a fresh aos-testhome-* home ($SEEN_HOME)"
else
    fail "script home is not a fresh test home: $SEEN_HOME"
fi
if [ -n "$SEEN_HOME" ] && [ ! -d "$SEEN_HOME" ]; then
    pass "temp home is removed after the run"
else
    fail "temp home was not removed: $SEEN_HOME"
fi

OUT="$("$PY_BIN" "$DIR/tests/run-isolated.py" "$TMP/probe-fail.py" 2>&1)"
RC=$?
LAST="$(echo "$OUT" | tail -2 | tr -d '\r')"
if [ "$RC" -ne 0 ] && [ "$LAST" = "$(printf 'EXIT 3\nABWEICHUNGEN 0')" ]; then
    pass "failing script: nonzero exit, output ends with EXIT 3"
else
    fail "failing script: exit $RC, tail: $LAST"
fi

OUT="$("$PY_BIN" "$DIR/tests/run-isolated.py" "$TMP/probe-sh.sh" 2>&1)"
RC=$?
if [ "$RC" -eq 0 ] && echo "$OUT" | tr -d '\r' | grep -q "^SH_HOME=.*aos-testhome-"; then
    pass ".sh script runs through bash under the fresh home"
else
    fail ".sh script: exit $RC: $(echo "$OUT" | head -3)"
fi

# Deviations are listed and counted, but they do not change the exit code (parallel sessions make noise).
GUARD_WIN="$(cd "$TMP/guard" && pwd -W 2>/dev/null || pwd)"
OUT="$(PROBE_GUARD="$GUARD_WIN" "$PY_BIN" "$DIR/tests/run-isolated.py" --guard "$GUARD_WIN" \
    "$TMP/probe-leak.py" 2>&1)"
RC=$?
LAST="$(echo "$OUT" | tail -2 | tr -d '\r')"
if [ "$RC" -eq 0 ] && [ "$LAST" = "$(printf 'EXIT 0\nABWEICHUNGEN 1')" ] && echo "$OUT" | grep -q "leak.txt"; then
    pass "a write into a guarded folder is listed (leak.txt) and counted, exit stays 0"
else
    fail "guard deviation: exit $RC, tail: $LAST"
fi
rm -f "$TMP/guard/leak.txt"

OUT="$(PROBE_GUARD="$GUARD_WIN" "$PY_BIN" "$DIR/tests/run-isolated.py" --guard "$GUARD_WIN" \
    "$TMP/probe-env.py" 2>&1)"
LAST="$(echo "$OUT" | tail -1 | tr -d '\r')"
[ "$LAST" = "ABWEICHUNGEN 0" ] && pass "unchanged guarded folder: ABWEICHUNGEN 0" \
    || fail "unchanged guard should give ABWEICHUNGEN 0, got: $LAST"

# V-05: a test process that cannot start (explicit --bash path that does not exist) is exit 2 with a readable
# message, and the store comparison plus the EXIT / ABWEICHUNGEN lines still run.
OUT="$("$PY_BIN" "$DIR/tests/run-isolated.py" --bash "$TMP/no-such-bash" "$TMP/probe-sh.sh" 2>&1)"
RC=$?
NORM="$(echo "$OUT" | tr -d '\r')"
if [ "$RC" -eq 2 ] && echo "$NORM" | grep -q "^EXIT 2$" && echo "$NORM" | grep -Eq "^ABWEICHUNGEN [0-9]+$"; then
    pass "unstartable test process: exit 2, EXIT 2 and ABWEICHUNGEN lines still printed"
else
    fail "unstartable test process: exit $RC, tail: $(echo "$NORM" | tail -3)"
fi
if echo "$NORM" | grep -q "Testprozess nicht startbar" && ! echo "$NORM" | grep -q "Traceback"; then
    pass "unstartable test process: readable message, no traceback"
else
    fail "unstartable test process: message missing or traceback: $(echo "$NORM" | head -4)"
fi

echo ""
if [ "$FAILED" -eq 0 ]; then
    echo "run-isolated tests: ALL PASSED"
    exit 0
fi
echo "run-isolated tests: FAILURES DETECTED"
exit 1

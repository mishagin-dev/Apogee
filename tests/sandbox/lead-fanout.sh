#!/usr/bin/env bash
#
# lead-fanout.sh — one measured run of how widely the apogee:lead skill fans out to subagents.
#
# Builds a throwaway project (make-project.sh), then makes headless `claude -p` calls:
#   wave1          the task, to its natural end; its session is the base for both forks below
#   wave2-control  wave 2 on a fork of the wave 1 session, without compaction (control arm)
#   compact        /compact on a second fork of the wave 1 session
#   wave2-compact  wave 2 on the compacted fork
# The project tree is snapshotted after wave 1 and restored before the compact fork, so both
# wave 2 calls start from the same files. A wave 2 call is stopped once a worker has been
# dispatched and the turn ended (count-fanout.py --dispatched): only the dispatch is measured.
# Each call's stream-json output is kept under the run directory; count-fanout.py turns the
# streams into the metrics. This starts paid sessions.
#
# Usage: bash tests/sandbox/lead-fanout.sh <model> <task> <label> [--auto]
#   model   value for claude --model (opus, fable, or a full model id)
#   task    A or B  (tests/sandbox/fanout-tasks/<task>1.txt and <task>2.txt)
#   label   run label, e.g. 1
#   --auto  send wave 1 without the /apogee:lead prefix (checks the automatic trigger)
# Environment:
#   LEAD_FANOUT_OUT              output root (default <repo>/.scratch/lead-stand)
#   LEAD_FANOUT_PERMISSION_MODE  claude --permission-mode (default auto)
#   LEAD_FANOUT_BG_WAIT_MS       CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS for the calls (default 1800000)
#   LEAD_FANOUT_WAVE2_MAX_S      seconds before a wave 2 call is stopped without a dispatch (default 1200)
#   LEAD_FANOUT_PLUGIN_DIR       plugin under test (default <repo>/plugins/apogee); another checkout's
#                                plugin lets two versions of the text run side by side
#   KEEP_SANDBOX=1               keep the throwaway project
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

usage() {
    cat >&2 <<'USAGE'
Usage: bash tests/sandbox/lead-fanout.sh <model> <task> <label> [--auto]
  model   value for claude --model (opus, fable, or a full model id)
  task    A or B  (tests/sandbox/fanout-tasks/<task>1.txt and <task>2.txt)
  label   run label, e.g. 1
  --auto  send wave 1 without the /apogee:lead prefix (checks the automatic trigger)
Environment:
  LEAD_FANOUT_OUT              output root (default <repo>/.scratch/lead-stand)
  LEAD_FANOUT_PERMISSION_MODE  claude --permission-mode (default auto)
  LEAD_FANOUT_BG_WAIT_MS       CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS for the calls (default 1800000)
  LEAD_FANOUT_WAVE2_MAX_S      seconds before a wave 2 call is stopped without a dispatch (default 1200)
  LEAD_FANOUT_PLUGIN_DIR       plugin under test (default <repo>/plugins/apogee)
  KEEP_SANDBOX=1               keep the throwaway project
USAGE
    exit 2
}

fail() {
    echo "lead-fanout: $*" >&2
    exit 1
}

AUTO=false
case $# in
    3) ;;
    4) [ "$4" = "--auto" ] || usage; AUTO=true ;;
    *) usage ;;
esac
MODEL="$1"
TASK="$2"
LABEL="$3"

TASK1_FILE="$REPO/tests/sandbox/fanout-tasks/${TASK}1.txt"
TASK2_FILE="$REPO/tests/sandbox/fanout-tasks/${TASK}2.txt"
[ -f "$TASK1_FILE" ] || fail "missing task file $TASK1_FILE"
[ -f "$TASK2_FILE" ] || fail "missing task file $TASK2_FILE"
for bin in claude jq python3; do
    command -v "$bin" >/dev/null 2>&1 || fail "missing: $bin"
done

PERMISSION_MODE="${LEAD_FANOUT_PERMISSION_MODE:-auto}"
WAVE2_MAX_S="${LEAD_FANOUT_WAVE2_MAX_S:-1200}"
PLUGIN_DIR="${LEAD_FANOUT_PLUGIN_DIR:-$REPO/plugins/apogee}"
[ -f "$PLUGIN_DIR/.claude-plugin/plugin.json" ] || fail "no plugin at $PLUGIN_DIR"
PLUGIN_DIR="$(cd "$PLUGIN_DIR" && pwd)"
export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="${LEAD_FANOUT_BG_WAIT_MS:-1800000}"

OUT_ROOT="${LEAD_FANOUT_OUT:-$REPO/.scratch/lead-stand}"
case "$OUT_ROOT" in
    /*) ;;
    *) OUT_ROOT="$PWD/$OUT_ROOT" ;;
esac
RUN_NAME="$(printf '%s' "$MODEL" | tr -c 'A-Za-z0-9._-' '-')-${TASK}-${LABEL}"
if [ "$AUTO" = true ]; then
    RUN_NAME="${RUN_NAME}-auto"
fi
OUT="$OUT_ROOT/$RUN_NAME"
[ ! -e "$OUT/wave1.jsonl" ] || fail "refusing to overwrite $OUT/wave1.jsonl"

# The sandbox lives in the system temp dir, not under the repository: Claude Code loads CLAUDE.md
# from every parent directory, so a sandbox below the repo would inherit the toolkit's own
# instructions and skew the run.
ROOT="$(mktemp -d)"
CALL_PID=""
# An interrupted run must not leave a paid session behind: stop the call in flight first.
cleanup() {
    if [ -n "$CALL_PID" ]; then
        kill -TERM "$CALL_PID" 2>/dev/null || true
    fi
    if [ "${KEEP_SANDBOX:-}" != 1 ]; then
        rm -rf "$ROOT"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
mkdir -p "$OUT"

PROJECT="$(bash "$REPO/tests/sandbox/make-project.sh" "$ROOT" | tail -n 1)"
cd "$PROJECT"
# A running fsmonitor daemon leaves a socket in .git that the snapshot copy cannot take.
git config core.fsmonitor false
git fsmonitor--daemon stop >/dev/null 2>&1 || true
TASK_LC="$(printf '%s' "$TASK" | tr 'A-Z' 'a-z')"
git flow feature start "fanout-${TASK_LC}" >/dev/null 2>&1 || fail "git flow feature start failed in $PROJECT"

# A slash command takes the rest of its line as arguments, so each task file becomes one line.
one_line() {
    tr '\n' ' ' < "$1" | sed 's/ *$//'
}
PREAMBLE='The work branch is already open; skip /apogee:prime (the project docs are stubs).'
WAVE1_TEXT="$PREAMBLE $(one_line "$TASK1_FILE")"
if [ "$AUTO" = true ]; then
    WAVE1_PROMPT="$WAVE1_TEXT"
else
    WAVE1_PROMPT="/apogee:lead $WAVE1_TEXT"
fi
WAVE2_PROMPT="$(one_line "$TASK2_FILE")"

CALL_EXIT=""
CALL_START=""
CALL_END=""
CALL_STOPPED=""
SESSION_ID=""
COMPACT_SESSION_ID=""
# Per call: <PREFIX>_EXIT, _START, _END, _STOPPED (bash 3.2 has no associative arrays).
W1_EXIT="" W1_START="" W1_END="" W1_STOPPED=""
WC_EXIT="" WC_START="" WC_END="" WC_STOPPED=""
CP_EXIT="" CP_START="" CP_END="" CP_STOPPED=""
W2C_EXIT="" W2C_START="" W2C_END="" W2C_STOPPED=""

# run_call <name> <prompt> <session id or ""> <fork 0|1> <stop at dispatch 0|1>
# Streams to $OUT/<name>.jsonl and records exit code, times and why a stopped call ended.
run_call() {
    local name="$1" prompt="$2" session="$3" fork="$4" stop_at_dispatch="$5"
    local args=(-p "$prompt")
    if [ -n "$session" ]; then
        args+=(--resume "$session")
    fi
    if [ "$fork" = 1 ]; then
        args+=(--fork-session)
    fi
    CALL_STOPPED=""
    CALL_START="$(date +%s)"
    claude "${args[@]}" \
        --plugin-dir "$PLUGIN_DIR" \
        --model "$MODEL" \
        --output-format stream-json --verbose \
        --permission-mode "$PERMISSION_MODE" \
        < /dev/null > "$OUT/$name.jsonl" 2> "$OUT/$name.stderr" &
    local pid=$!
    CALL_PID="$pid"
    if [ "$stop_at_dispatch" = 1 ]; then
        local waited=0
        while kill -0 "$pid" 2>/dev/null; do
            if python3 "$REPO/tests/sandbox/count-fanout.py" --dispatched "$OUT/$name.jsonl"; then
                CALL_STOPPED=dispatched
                break
            fi
            if [ "$waited" -ge "$WAVE2_MAX_S" ]; then
                CALL_STOPPED=timeout
                break
            fi
            sleep 2
            waited=$((waited + 2))
        done
        if [ -z "$CALL_STOPPED" ]; then
            CALL_STOPPED=exited
        else
            kill -TERM "$pid" 2>/dev/null || true
        fi
    fi
    # A terminated or failed call is recorded, not fatal.
    set +e
    wait "$pid"
    CALL_EXIT=$?
    set -e
    CALL_PID=""
    CALL_END="$(date +%s)"
}

# record <PREFIX>: copy the CALL_* variables of the call that just ran.
record() {
    printf -v "${1}_EXIT" '%s' "$CALL_EXIT"
    printf -v "${1}_START" '%s' "$CALL_START"
    printf -v "${1}_END" '%s' "$CALL_END"
    printf -v "${1}_STOPPED" '%s' "$CALL_STOPPED"
}

# first_session_id <stream file>: the session id of the first init event, empty when there is none.
first_session_id() {
    jq -rn 'first(inputs | select(.type == "system" and .subtype == "init") | .session_id) // empty' \
        "$1" 2>/dev/null || true
}

# call_json <PREFIX> <with stopped 0|1>: one entry of meta.json "calls".
call_json() {
    local e="${1}_EXIT" s="${1}_START" x="${1}_END" p="${1}_STOPPED"
    jq -n --arg e "${!e}" --arg s "${!s}" --arg x "${!x}" --arg p "${!p}" --arg with "$2" '
        def num: if . == "" then null else tonumber end;
        {exit: ($e | num), started: ($s | num), ended: ($x | num),
         stopped: (if $p == "" then null else $p end)}
        | if $with == "1" then . else del(.stopped) end'
}

write_meta() {
    local dirty=false
    if [ -n "$(git -C "$PLUGIN_DIR" status --porcelain -- .)" ]; then
        dirty=true
    fi
    jq -n \
        --arg model "$MODEL" --arg task "$TASK" --arg label "$LABEL" \
        --argjson auto "$AUTO" --arg permission_mode "$PERMISSION_MODE" \
        --arg repo_commit "$(git -C "$PLUGIN_DIR" rev-parse --short HEAD)" \
        --argjson repo_dirty "$dirty" --arg plugin_dir "$PLUGIN_DIR" \
        --arg plugin_version "$(jq -r .version "$PLUGIN_DIR/.claude-plugin/plugin.json")" \
        --arg session_id "$SESSION_ID" --arg compact_session_id "$COMPACT_SESSION_ID" \
        --arg sandbox "$ROOT" \
        --argjson wave1 "$(call_json W1 0)" --argjson wave2_control "$(call_json WC 1)" \
        --argjson compact "$(call_json CP 0)" --argjson wave2_compact "$(call_json W2C 1)" '
        def id: if . == "" then null else . end;
        {model: $model, task: $task, label: $label, auto: $auto,
         permission_mode: $permission_mode, repo_commit: $repo_commit, repo_dirty: $repo_dirty,
         plugin_version: $plugin_version, plugin_dir: $plugin_dir, session_id: ($session_id | id),
         compact_session_id: ($compact_session_id | id), sandbox: $sandbox,
         calls: {wave1: $wave1, wave2_control: $wave2_control, compact: $compact,
                 wave2_compact: $wave2_compact}}' > "$OUT/meta.json"
}

run_call wave1 "$WAVE1_PROMPT" "" 0 0
record W1
SESSION_ID="$(first_session_id "$OUT/wave1.jsonl")"
if [ "$W1_EXIT" -ne 0 ] || [ -z "$SESSION_ID" ]; then
    write_meta
    fail "wave 1 failed (exit $W1_EXIT, session id '${SESSION_ID:-none}'); see $OUT/wave1.stderr"
fi

cp -R "$PROJECT" "$ROOT/snapshot"

run_call wave2-control "$WAVE2_PROMPT" "$SESSION_ID" 1 1
record WC

cd "$ROOT"
rm -rf "$PROJECT"
cp -R "$ROOT/snapshot" "$PROJECT"
cd "$PROJECT"

run_call compact "/compact" "$SESSION_ID" 1 0
record CP
COMPACT_SESSION_ID="$(first_session_id "$OUT/compact.jsonl")"

# Without a compact boundary the fork was not compacted, and its wave 2 would be counted as if
# it had been.
if [ -n "$COMPACT_SESSION_ID" ] && [ "$CP_EXIT" -eq 0 ] \
    && grep -q '"compact_boundary"' "$OUT/compact.jsonl"; then
    run_call wave2-compact "$WAVE2_PROMPT" "$COMPACT_SESSION_ID" 0 1
    record W2C
else
    W2C_STOPPED=not_run
fi

write_meta
python3 "$REPO/tests/sandbox/count-fanout.py" "$OUT" | tee "$OUT/summary.txt"
echo "$OUT"

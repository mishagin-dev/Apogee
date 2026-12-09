#!/usr/bin/env bash
#
# qa-smoke.sh — smoke test of the apogee:qa skill's scripts against a fixture with planted bugs.
#
# Usage: bash tests/sandbox/qa-smoke.sh --cli
#        bash tests/sandbox/qa-smoke.sh --web
#        bash tests/sandbox/qa-smoke.sh --explore <model>
#
#   --cli      free, no network: replays the fixture's steps files through apogee-qa and checks the
#              verdicts and the sandbox; part of scripts/validate.sh. Needs python3 and jq.
#   --web      by hand: starts the fixture server, runs `apogee-qa sweep` on it and compares the
#              result with expected.json. Needs Playwright resolvable from the repo; without it the
#              sweep answers `not-covered`, which is printed as NOT COVERED and is not a pass.
#   --explore  by hand, PAID: one headless `claude -p "/apogee:qa explore quick"` session in a
#              throwaway project built from the fixture. Never part of validate.sh. It prints what
#              the run left behind without judging it, and how many testers ended BLOCKED or
#              INCOMPLETE. The project is made outside the repo (a session inside it would load
#              the toolkit's own CLAUDE.md) and kept; the result goes to
#              <repo>/.scratch/qa-explore/<timestamp>/.
#
# Output: `ok   <name>` or `FAIL <name>` per check; exit 1 on any failure, 2 on bad usage.
# Environment (--explore):
#   QA_SMOKE_PERMISSION_MODE  claude --permission-mode (default auto)
#   QA_SMOKE_BG_WAIT_MS       CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS for the call (default 1800000)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FIXTURE="$REPO/tests/sandbox/qa-fixture"
FIXTURE_REL="tests/sandbox/qa-fixture"
EXPECTED="$FIXTURE/expected.json"
PLUGIN_DIR="$REPO/plugins/apogee"
QA="$PLUGIN_DIR/skills/qa/scripts/apogee-qa"

usage() {
    cat >&2 <<'USAGE'
Usage: bash tests/sandbox/qa-smoke.sh --cli
       bash tests/sandbox/qa-smoke.sh --web
       bash tests/sandbox/qa-smoke.sh --explore <model>
USAGE
    exit 2
}

MODE="${1:-}"
case "$MODE" in
    --cli | --web) [ $# -eq 1 ] || usage ;;
    --explore) [ $# -eq 2 ] || usage ;;
    *) usage ;;
esac

cd "$REPO"
for bin in python3 jq; do
    command -v "$bin" >/dev/null 2>&1 || { echo "qa-smoke: missing: $bin" >&2; exit 1; }
done

SCRATCH=""
SERVER_PID=""
FAILS=0

cleanup() {
    if [ -n "$SERVER_PID" ]; then
        kill "$SERVER_PID" 2>/dev/null || true
    fi
    if [ -n "$SCRATCH" ]; then
        rm -rf "$SCRATCH"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

if [ "$MODE" != "--explore" ]; then
    mkdir -p "$REPO/.scratch"
    SCRATCH="$(mktemp -d "$REPO/.scratch/qa-smoke.XXXXXX")"
fi

pass() {
    echo "ok   $1"
}

fail() {
    echo "FAIL $1"
    FAILS=$((FAILS + 1))
}

run_cli() {
    local rows name steps word code box out status first
    rows="$(jq -r '.cli[] | [.name, .steps, .word, (.exit | tostring)] | @tsv' "$EXPECTED")"
    while IFS=$'\t' read -r name steps word code; do
        box="$SCRATCH/box-${steps%.steps.jsonl}"
        status=0
        out="$("$QA" replay "$FIXTURE/steps/$steps" --sandbox "$box" 2>&1)" || status=$?
        first="${out%% *}"
        first="${first%:}"
        if [ "$first" = "$word" ] && [ "$status" -eq "$code" ]; then
            pass "replay $name: $word, exit $code"
        else
            fail "replay $name: got '$out', exit $status; want $word, exit $code"
        fi
    done <<< "$rows"

    if [ -f "$SCRATCH/box-crash-empty/work/empty.txt" ]; then
        pass "sandbox keeps the program's files under <dir>/work"
    else
        fail "sandbox keeps the program's files under <dir>/work: no empty.txt in $SCRATCH/box-crash-empty/work"
    fi

    status=0
    out="$("$QA" sandbox "$SCRATCH/box-sum" -- "$FIXTURE_REL/tool.py" sum 2 3 2>&1)" || status=$?
    if [ "$out" = "5" ] && [ "$status" -eq 0 ]; then
        pass "sandbox runs tool.py sum 2 3 and prints 5"
    else
        fail "sandbox runs tool.py sum 2 3: got '$out', exit $status"
    fi
}

run_web() {
    local sweep="$SCRATCH/sweep.json" kept="$REPO/.scratch/qa-smoke-sweep.json"
    local port="" waited=0 status=0 hits path key count

    python3 "$FIXTURE/server.py" 0 > "$SCRATCH/server.out" 2> "$SCRATCH/server.err" &
    SERVER_PID=$!
    while [ -z "$port" ] && [ "$waited" -lt 50 ]; do
        port="$(sed -n '1s/^PORT //p' "$SCRATCH/server.out")"
        [ -n "$port" ] || { sleep 0.1; waited=$((waited + 1)); }
    done
    if [ -z "$port" ]; then
        fail "fixture server started: no PORT line; see $SCRATCH/server.err"
        return
    fi

    "$QA" sweep --start "http://127.0.0.1:$port/" --project "$REPO" > "$sweep" 2> "$SCRATCH/sweep.err" || status=$?
    if [ "$status" -ne 0 ]; then
        fail "sweep exited $status: $(tail -n 3 "$SCRATCH/sweep.err")"
        return
    fi

    if [ "$(jq -r .status "$sweep")" = "not-covered" ]; then
        echo "NOT COVERED: $(jq -r .reason "$sweep")"
        return
    fi
    cp "$sweep" "$kept"
    echo "sweep result saved to $kept"

    if python3 "$FIXTURE/compare.py" "$sweep" "$EXPECTED"; then
        pass "sweep result matches expected.json"
    else
        fail "sweep result matches expected.json"
    fi

    hits="$(curl -s "http://127.0.0.1:$port/__hits")"
    for path in $(jq -r '.web.never_requested[]' "$EXPECTED"); do
        key="${path#/}"
        count="$(jq -r --arg k "$key" '.[$k]' <<< "$hits")"
        if [ "$count" = "0" ]; then
            pass "$path was never requested"
        else
            fail "$path was requested $count time(s)"
        fi
    done
}

run_explore() {
    local model="$1"
    local permission_mode="${QA_SMOKE_PERMISSION_MODE:-auto}"
    local stamp run project status=0 reports=0 findings stopped cost name keyword rows f

    for bin in claude git; do
        command -v "$bin" >/dev/null 2>&1 || { echo "qa-smoke: missing: $bin" >&2; exit 1; }
    done
    [ -f "$PLUGIN_DIR/.claude-plugin/plugin.json" ] || { echo "qa-smoke: no plugin at $PLUGIN_DIR" >&2; exit 1; }
    export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="${QA_SMOKE_BG_WAIT_MS:-1800000}"

    echo "WARNING: --explore starts a paid headless Claude session (model $model) and can cost several dollars."

    stamp="$(date +%Y%m%d-%H%M%S)"
    run="$REPO/.scratch/qa-explore/$stamp"
    project="$(mktemp -d "${TMPDIR:-/tmp}/apogee-qa-explore.XXXXXX")/project"
    mkdir -p "$run" "$project/qa-fixture" "$project/docs/apogee/qa" "$project/.claude"
    cp "$FIXTURE/server.py" "$FIXTURE/tool.py" "$project/qa-fixture/"
    cp "$FIXTURE/config.md" "$project/docs/apogee/qa/config.md"
    cat > "$project/docs/apogee/README.md" <<'README'
# docs/apogee

- `qa/config.md`: how the fixture app starts and what to test; read by `/apogee:qa`.
README
    printf '{"enabledPlugins": {"apogee@apogee": false}}\n' > "$project/.claude/settings.json"
    git -C "$project" init -q -b main
    git -C "$project" add -A
    git -C "$project" -c user.email=qa-smoke@example.com -c user.name="QA smoke" -c commit.gpgsign=false \
        commit -q -m "chore: Fixture project"

    (
        cd "$project"
        claude -p "/apogee:qa explore quick" \
            --model "$model" \
            --plugin-dir "$PLUGIN_DIR" \
            --output-format json \
            --permission-mode "$permission_mode" \
            < /dev/null > "$run/result.json" 2> "$run/stderr.txt"
    ) || status=$?

    : > "$run/reports.txt"
    for f in "$project"/docs/apogee/qa/runs/*/report.md; do
        if [ -e "$f" ]; then
            reports=$((reports + 1))
            cat "$f" >> "$run/reports.txt"
        fi
    done
    findings="$(find "$project/docs/apogee/qa/runs" -path '*/findings/F-*.md' 2>/dev/null | wc -l | tr -d ' ')" || true

    echo "claude exit status: $status"
    echo "project: $project"
    echo "result: $run/result.json"
    if [ "$reports" -gt 0 ]; then
        echo "report.md: present ($reports)"
    else
        echo "report.md: absent"
    fi
    echo "findings/F-*.md files: ${findings:-0}"
    echo "planted bugs mentioned in the report:"
    rows="$(jq -r '[.web.planted[], .cli[]] | .[] | select(.keyword) | [.name, .keyword] | @tsv' "$EXPECTED")"
    while IFS=$'\t' read -r name keyword; do
        if grep -qiF -e "$keyword" "$run/reports.txt"; then
            echo "  yes  $name"
        else
            echo "  no   $name"
        fi
    done <<< "$rows"
    stopped="$(grep -cE 'BLOCKED|INCOMPLETE' "$run/reports.txt")" || true
    echo "report lines with BLOCKED or INCOMPLETE: ${stopped:-0}"
    cost="$(jq -r '.total_cost_usd // "unknown"' "$run/result.json" 2>/dev/null)" || cost="unknown"
    echo "cost (USD): $cost"
}

case "$MODE" in
    --cli) run_cli ;;
    --web) run_web ;;
    --explore) run_explore "$2" ;;
esac

[ "$FAILS" -eq 0 ] || exit 1

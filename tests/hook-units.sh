#!/usr/bin/env bash
# Unit checks for small hooks and scripts without a --test mode of their own:
# check-message.sh under /bin/bash (3.2 on macOS), plan-approved's directive,
# and br-prime's removal of the upstream "stage .beads" line.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLUGIN="${REPO_ROOT}/plugins/apogee"
fails=0
pass() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }

# check-message.sh must work under the system bash, which has no mapfile on macOS.
CHECK="${PLUGIN}/skills/git-commit/scripts/check-message.sh"
if printf 'docs: Fix the guide\n\nWhy it changed.\n' | /bin/bash "$CHECK" >/dev/null 2>&1; then
  pass "check-message accepts a valid message under /bin/bash"
else
  fail "check-message rejects a valid message under /bin/bash"
fi
if printf 'no type here\n' | /bin/bash "$CHECK" >/dev/null 2>&1; then
  fail "check-message accepts a subject without a type"
else
  pass "check-message rejects a subject without a type"
fi

# plan-approved: rejection words in free text must not count as a rejection.
PLAN_HOOK="${PLUGIN}/hooks/core/plan-approved.py"
if python3 - "$PLAN_HOOK" <<'EOF'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("gate", sys.argv[1])
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
cases = [
    ({"plan": "Reject invalid tokens", "filePath": "/p/cancel-jobs.md"}, True),
    ({"plan": "x", "error": "User rejected the plan"}, False),
    (None, True),
    ("plain string", False),
]
bad = [c for c, want in cases if gate._plan_approved(c) != want]
sys.exit(1 if bad else 0)
EOF
then
  pass "plan-approved reads only status fields"
else
  fail "plan-approved approval cases"
fi

# plan-approved: the mode question in any Apogee project, br commands only with .beads/.
# Under /tmp, not $TMPDIR: the "plain" case needs a cwd with no Apogee project above it.
PLAN_SANDBOX="$(mktemp -d /tmp/apogee-plan.XXXXXX)"
trap 'rm -rf "$PLAN_SANDBOX"' EXIT
mkdir -p "$PLAN_SANDBOX/apogee/docs/apogee" "$PLAN_SANDBOX/beads/.beads" "$PLAN_SANDBOX/plain"
plan_out() {
  python3 -c 'import json, sys; print(json.dumps({"cwd": sys.argv[1], "tool_response": {"plan": "x"}}))' "$1" \
    | python3 "$PLAN_HOOK"
}
out="$(plan_out "$PLAN_SANDBOX/apogee")"
if printf '%s' "$out" | grep -q 'AskUserQuestion' && ! printf '%s' "$out" | grep -q 'br create'; then
  pass "plan-approved asks the mode question in an Apogee project without br"
else
  fail "plan-approved output in an Apogee project without br"
fi
if [ "$(printf '%s' "$out" | grep -o 'Gives:' | wc -l)" -eq 4 ] \
  && [ "$(printf '%s' "$out" | grep -o 'Costs:' | wc -l)" -eq 4 ] \
  && ! printf '%s' "$out" | grep -q 'Fable session' \
  && printf '%s' "$out" | grep -q 'two or more units' \
  && ! printf '%s' "$out" | grep -q 'two files'; then
  pass "plan-approved describes all four options and recommends by the plan's shape"
else
  fail "plan-approved option descriptions or recommendation rule"
fi
out="$(plan_out "$PLAN_SANDBOX/beads")"
if printf '%s' "$out" | grep -q 'AskUserQuestion' && printf '%s' "$out" | grep -q 'br create'; then
  pass "plan-approved records in br and asks in a beads project"
else
  fail "plan-approved output in a beads project"
fi
if printf '%s' "$out" | grep -q 'br dep add <laterEpic> <earlierEpic>' && printf '%s' "$out" | grep -q -- '-p 1'; then
  pass "plan-approved records the epics of a milestone plan in order"
else
  fail "plan-approved milestone plan recording"
fi
if printf '%s' "$out" | grep -q 'wave by wave'; then
  pass "plan-approved has a lead run a wave's epics at once"
else
  fail "plan-approved does not tell the lead to run waves"
fi
if ! printf '%s' "$out" | grep -q 'roadmap.py'; then
  pass "plan-approved says nothing of a roadmap the project lacks"
else
  fail "plan-approved names roadmap.py without a roadmap"
fi
mkdir -p "$PLAN_SANDBOX/beads/docs/apogee/roadmap"
: > "$PLAN_SANDBOX/beads/docs/apogee/roadmap/roadmap.md"
out="$(plan_out "$PLAN_SANDBOX/beads")"
link_path="$(printf '%s' "$out" | grep -o '[^"\\ ]*skills/roadmap/scripts/roadmap\.py' | head -n 1)"
if [ -n "$link_path" ] && [ -f "$link_path" ] && printf '%s' "$out" | grep -q 'link <item> --epic'; then
  pass "plan-approved links epics to the roadmap with the plugin's own script"
else
  fail "plan-approved roadmap link instruction ($link_path)"
fi
if [ -z "$(plan_out "$PLAN_SANDBOX/plain")" ]; then
  pass "plan-approved is silent outside an Apogee project"
else
  fail "plan-approved spoke outside an Apogee project"
fi
rm -rf "$PLAN_SANDBOX"

# session-start: the roadmap reminder reads the roadmap's frontmatter, and only there.
# The hook has no clock override, so the deadline is far in the past.
START_HOOK="${PLUGIN}/hooks/core/apogee-session-start.py"
ROADMAP_SANDBOX="$(mktemp -d /tmp/apogee-roadmap.XXXXXX)"
trap 'rm -rf "$ROADMAP_SANDBOX"' EXIT
mkdir -p "$ROADMAP_SANDBOX/late/docs/apogee/roadmap" "$ROADMAP_SANDBOX/ready/docs/apogee/roadmap" \
  "$ROADMAP_SANDBOX/none/docs/apogee"
printf -- '---\nproject: p\ntrack: main\ncurrent: M1\ndeadline: 2020-01-01\nready-since:\n---\n\n# Roadmap\n' \
  > "$ROADMAP_SANDBOX/late/docs/apogee/roadmap/roadmap.md"
printf -- '---\nproject: p\ntrack: main\ncurrent: M1\ndeadline: 2020-01-01\nready-since: 2020-01-02\n---\n\n# Roadmap\n\n## M1 Core: a user can do one thing\n- status: ready\n' \
  > "$ROADMAP_SANDBOX/ready/docs/apogee/roadmap/roadmap.md"
start_out() {
  python3 -c 'import json, sys; print(json.dumps({"cwd": sys.argv[1], "source": "startup"}))' "$1" \
    | python3 "$START_HOOK"
}
out="$(start_out "$ROADMAP_SANDBOX/late")"
if printf '%s' "$out" | grep -q 'past its deadline'; then
  pass "session-start reminds of a milestone past its deadline"
else
  fail "session-start roadmap reminder for a past deadline"
fi
out="$(start_out "$ROADMAP_SANDBOX/ready")"
if printf '%s' "$out" | grep -q 'ready to ship' && printf '%s' "$out" | grep -q '/apogee:roadmap check'; then
  pass "session-start names the check that records a release already made"
else
  fail "session-start ready reminder lacks /apogee:roadmap check"
fi
out="$(start_out "$ROADMAP_SANDBOX/none")"
if printf '%s' "$out" | grep -q 'Roadmap'; then
  fail "session-start mentions a roadmap in a project without one"
else
  pass "session-start is silent about the roadmap when there is none"
fi
rm -rf "$ROADMAP_SANDBOX"

# br-prime: the upstream guide's "stage .beads" line must not reach the agent.
if command -v br >/dev/null 2>&1; then
  SANDBOX="$(mktemp -d)"
  trap 'rm -rf "$SANDBOX" "$PLAN_SANDBOX"' EXIT
  mkdir -p "$SANDBOX/.beads"
  out="$(printf '{"cwd":"%s"}' "$SANDBOX" | bash "${PLUGIN}/hooks/br/br-prime.sh")"
  if printf '%s' "$out" | grep -qiE 'stage.*\.beads'; then
    fail "br-prime still injects the stage-.beads line"
  else
    pass "br-prime drops the stage-.beads line"
  fi
else
  echo "skip br not installed (br-prime)"
fi

[ "$fails" -eq 0 ]

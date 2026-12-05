#!/usr/bin/env bash
# Unit checks for small hooks and scripts without a --test mode of their own:
# check-message.sh under /bin/bash (3.2 on macOS), br-capture-gate's approval check,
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

# br-capture-gate: rejection words in free text must not count as a rejection.
if python3 - "${PLUGIN}/hooks/br/br-capture-gate.py" <<'EOF'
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
  pass "br-capture-gate reads only status fields"
else
  fail "br-capture-gate approval cases"
fi

# br-prime: the upstream guide's "stage .beads" line must not reach the agent.
if command -v br >/dev/null 2>&1; then
  SANDBOX="$(mktemp -d)"
  trap 'rm -rf "$SANDBOX"' EXIT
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

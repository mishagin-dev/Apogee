#!/usr/bin/env bash
# Tests of skills/roadmap/scripts/roadmap.py over tests/fixtures/roadmap: the clean pair lints
# clean, each other fixture breaks the rule its directory is named after (the part before a dot),
# and start/status/freeze work on a copy of the clean pair. Runs under /bin/bash (3.2 on macOS).
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/.." && pwd)
script="$repo_root/plugins/apogee/skills/roadmap/scripts/roadmap.py"
fixtures="$repo_root/tests/fixtures/roadmap"
sb=$(mktemp -d)
trap 'rm -rf "$sb"' EXIT

fail=0
out=""
rc=0

run() {  # run <command...>: sets out and rc without tripping set -e
  rc=0
  out=$("$@" 2>&1) || rc=$?
}

verdict() {  # verdict <label> <ok|bad>
  if [ "$2" = ok ]; then
    echo "ok   $1"
  else
    echo "FAIL $1"
    fail=1
  fi
}

expect_rc() {  # expect_rc <label> <exit code> <command...>
  local label=$1 want=$2
  shift 2
  run "$@"
  if [ "$rc" -eq "$want" ]; then verdict "$label" ok; else verdict "$label (exit $rc, wanted $want): $out" bad; fi
}

expect_line() {  # expect_line <label> <file> <exact line>
  if grep -qxF -- "$3" "$2"; then verdict "$1" ok; else verdict "$1 (no line '$3' in $(basename "$2"))" bad; fi
}

expect_rc "clean pair lints clean" 0 python3 "$script" lint "$fixtures/clean"
[ -z "$out" ] && verdict "clean pair prints nothing" ok || verdict "clean pair prints nothing: $out" bad

for dir in "$fixtures"/*/; do
  name=$(basename "$dir")
  case "$name" in clean|clean-*) continue ;; esac
  rule=${name%%.*}
  run python3 "$script" lint "$dir"
  if [ "$rc" -eq 1 ] && grep -q ": $rule: " <<<"$out"; then verdict "$name reports $rule" ok; else verdict "$name reports $rule (exit $rc): $out" bad; fi
done

work="$sb/work"
mkdir "$work"
cp "$fixtures/clean/analysis.md" "$fixtures/clean/roadmap.md" "$work/"
expect_rc "start M2 is refused while M1 is planned" 1 python3 "$script" start "$work" M2 --today 2026-12-14
cmp -s "$fixtures/clean/roadmap.md" "$work/roadmap.md" && verdict "a refused start writes nothing" ok || verdict "a refused start writes nothing" bad

expect_rc "start M1" 0 python3 "$script" start "$work" M1 --today 2026-12-14
expect_line "start sets status" "$work/roadmap.md" "- status: active"
expect_line "start sets started" "$work/roadmap.md" "- started: 2026-12-14"
expect_line "start sets deadline" "$work/roadmap.md" "- deadline: 2026-12-28"
expect_line "start sets the frontmatter deadline" "$work/roadmap.md" "deadline: 2026-12-28"
expect_line "start keeps the frontmatter current" "$work/roadmap.md" "current: M1"
grep -Eq '^- criteria-hash: [0-9a-f]{8}$' "$work/roadmap.md" && verdict "start sets criteria-hash" ok || verdict "start sets criteria-hash" bad
changed=$(diff "$fixtures/clean/roadmap.md" "$work/roadmap.md" | grep -c '^[<>]' || true)
[ "$changed" -eq 10 ] && verdict "start rewrites five lines only" ok || verdict "start rewrites five lines only ($changed diff lines)" bad
expect_rc "a started roadmap lints clean" 0 python3 "$script" lint "$work"
expect_rc "start M1 twice is refused" 1 python3 "$script" start "$work" M1 --today 2026-12-15

run python3 "$script" status "$work" --json --today 2026-12-17
summary=$(python3 -c 'import json, sys; d = json.loads(sys.stdin.read()); print(d["days_left"], d["frozen"])' <<<"$out")
[ "$summary" = "11 True" ] && verdict "status --json days_left and frozen" ok || verdict "status --json days_left and frozen ($summary)" bad
run python3 "$script" status "$work" --today 2026-12-17
[ "$out" = "M1 MVP: active, 11 days left, 5 must-haves and 3 criteria open" ] && verdict "status human line" ok || verdict "status human line: $out" bad

sed 's/returns 403/returns 404/' "$work/roadmap.md" > "$sb/edited.md"
mv "$sb/edited.md" "$work/roadmap.md"
run python3 "$script" lint "$work"
if [ "$rc" -eq 1 ] && grep -q ': criteria-frozen: ' <<<"$out"; then verdict "an edited criterion trips the freeze" ok; else verdict "an edited criterion trips the freeze (exit $rc): $out" bad; fi
awk '{ print } /^### Exceptions$/ && !done { print "- 2026-12-15 criterion reworded: the status code was wrong"; done = 1 }' "$work/roadmap.md" > "$sb/excused.md"
mv "$sb/excused.md" "$work/roadmap.md"
expect_rc "a dated Exceptions line clears the freeze" 0 python3 "$script" lint "$work"

russian="$sb/russian"
mkdir "$russian"
cp "$fixtures/clean-ru/analysis.md" "$fixtures/clean-ru/roadmap.md" "$russian/"
expect_rc "a roadmap with Russian text lints clean" 0 python3 "$script" lint "$russian"
expect_rc "start M1 with Russian text" 0 python3 "$script" start "$russian" M1 --today 2026-12-14
expect_rc "a started Russian roadmap lints clean" 0 python3 "$script" lint "$russian"
run python3 "$script" status "$russian" --today 2026-12-17
[ "$out" = "M1 Основа: active, 11 days left, 5 must-haves and 3 criteria open" ] && verdict "status prints a Cyrillic name" ok || verdict "status prints a Cyrillic name: $out" bad
run python3 "$script" status "$russian" --json --today 2026-12-17
grep -qF '"name": "Основа"' <<<"$out" && verdict "status --json keeps Cyrillic readable" ok || verdict "status --json keeps Cyrillic readable: $out" bad

blocked="$sb/blocked"
mkdir "$blocked"
cp "$fixtures/scope-size/analysis.md" "$fixtures/scope-size/roadmap.md" "$blocked/"
expect_rc "start is refused on a roadmap that does not lint" 1 python3 "$script" start "$blocked" M1 --today 2026-12-14
grep -q '^- status: planned$' "$blocked/roadmap.md" && verdict "a refused lint writes nothing" ok || verdict "a refused lint writes nothing" bad

track="$sb/track"
mkdir "$track"
cp "$fixtures/clean/analysis.md" "$track/analysis.md"
cp "$fixtures/clean/roadmap.md" "$track/roadmap-ios.md"
expect_rc "lint --track reads roadmap-<track>.md" 0 python3 "$script" lint "$track" --track ios
expect_rc "lint without the track has no roadmap.md" 2 python3 "$script" lint "$track"
expect_rc "lint of a missing directory" 2 python3 "$script" lint "$sb/nowhere"

exit "$fail"

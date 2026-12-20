#!/usr/bin/env bash
# Sandbox test for skills/start/scripts/zone-worktree.sh: a superproject with submodules a, b,
# x/c1 and x/c2, a zone opened on a and x, b read-only; the guard against a bare
# `git submodule update`; a concurrent pin on develop; close; the main checkout left clean. Then a
# repository without submodules, and one whose .gitmodules is empty: branch-only zones.
# Needs git-flow (AVH). Runs under /bin/bash (3.2 on macOS).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ZONE="${REPO_ROOT}/plugins/apogee/skills/start/scripts/zone-worktree.sh"
CHECK="${REPO_ROOT}/plugins/apogee/skills/git-commit/scripts/check-local-names.sh"
SANDBOX="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$SANDBOX"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t

fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

cd "$SANDBOX"
flow_init() { git -C "$1" flow init -d >/dev/null 2>&1; }
for r in a b c1 c2; do
  git init -q -b main "src-$r"
  git -C "src-$r" commit -q --allow-empty -m "init $r"
  flow_init "src-$r"
done
git init -q -b main super
git -C super commit -q --allow-empty -m init
flow_init super
(cd super
 git submodule add -q -b develop ../src-a a
 git submodule add -q -b develop ../src-b b
 git submodule add -q -b develop ../src-c1 x/c1
 git submodule add -q -b develop ../src-c2 x/c2
 git commit -q -m "add submodules")
for p in a b x/c1 x/c2; do
  git -C "super/$p" branch -q main origin/main   # a submodule clone has only develop locally
  flow_init "super/$p"
done
ROOT="$SANDBOX/super"
WT="$ROOT/worktrees/zone-test"

echo '/docs/apogee/' >> "$ROOT/.git/info/exclude"
mkdir -p "$ROOT/docs/apogee/research"
: > "$ROOT/docs/apogee/research/2026-01-01-zone-note.md"

refused() { # refused <label> <dir> <args...>: open/close exits non-zero
  local label=$1 dir=$2 rc=0; shift 2
  (cd "$dir" && /bin/bash "$ZONE" "$@") >/dev/null 2>&1 || rc=$?
  check "$label" '[ "$rc" -ne 0 ]'
}
refused "a mistyped --read path stops open" "$ROOT" open feature/typo a --read nosuch
check "  and leaves no worktree" '[ ! -e "$ROOT/worktrees/typo" ]'
git -C "$ROOT/b" config --unset gitflow.branch.develop
refused "open refuses a submodule without git-flow" "$ROOT" open feature/noflow b
git -C "$ROOT/b" config gitflow.branch.develop develop
refused "open refuses to run inside a submodule" "$ROOT/a" open feature/inside a
refused "close refuses the main checkout" "$ROOT" close

out=$(cd "$ROOT/a" && cd .. && CLAUDE_CODE_SESSION_ID=s1 /bin/bash "$ZONE" open feature/zone-test a x --read b)
check "open prints the worktree" '[ "$out" = "$WT" ]'
check "open records the owner session" \
  '[ "$(cat "$(git -C "$WT/a" rev-parse --absolute-git-dir)/apogee-owner")" = s1 ]'
check "superproject branch" '[ "$(git -C "$WT" branch --show-current)" = feature/zone-test ]'
check "a on the branch" '[ "$(git -C "$WT/a" branch --show-current)" = feature/zone-test ]'
check "x/c2 on the branch" '[ "$(git -C "$WT/x/c2" branch --show-current)" = feature/zone-test ]'
check "b detached at its pin" '[ "$(git -C "$WT/b" rev-parse HEAD)" = "$(git -C "$WT" rev-parse HEAD:b)" ] && [ -z "$(git -C "$WT/b" branch --show-current)" ]'
refused "open refuses an existing worktree" "$ROOT" open feature/zone-test a
check "main checkout untouched" '[ "$(git -C "$ROOT" branch --show-current)" = develop ] && [ "$(git -C "$ROOT/a" branch --show-current)" = develop ]'

git -C "$WT" submodule update --init --recursive >/dev/null 2>&1 || true
check "bare submodule update leaves a on its branch" '[ "$(git -C "$WT/a" branch --show-current)" = feature/zone-test ]'
check "main checkout's a still works" 'git -C "$ROOT/a" status --porcelain >/dev/null 2>&1'

git -C "$WT/a" commit -q --allow-empty -m "work in a"
git -C "$WT/x/c1" commit -q --allow-empty -m "work in c1"
git -C "$ROOT/b" commit -q --allow-empty -m "another session's b"
git -C "$ROOT" checkout -q -b feature/other-pin
git -C "$ROOT" add b
git -C "$ROOT" commit -q -m "pin b"
git -C "$ROOT" flow feature finish other-pin >/dev/null 2>&1

rc=0; printf 'fix: Follow 2026-01-01-zone-note\n' | (cd "$WT/a" && /bin/bash "$CHECK") >/dev/null 2>&1 || rc=$?
check "note names refused inside the zone" '[ "$rc" -ne 0 ]'

: > "$WT/a/scratch.txt"
refused "close stops on uncommitted changes in a zone submodule" "$WT" close
rm "$WT/a/scratch.txt"

mkdir -p "$WT/docs/apogee"
: > "$WT/docs/apogee/zone-only.md"
rc=0; (cd "$WT" && /bin/bash "$ZONE" close) >/dev/null 2>&1 || rc=$?
check "close stops on local-only files in the worktree" '[ "$rc" -ne 0 ] && [ -e "$WT/docs/apogee/zone-only.md" ]'
mv "$WT/docs/apogee/zone-only.md" "$ROOT/docs/apogee/zone-only.md"

printf '%s\n' /CLAUDE.md /.claude/ /node_modules/ >> "$ROOT/.git/info/exclude"
: > "$WT/CLAUDE.md"
rc=0; (cd "$WT" && /bin/bash "$ZONE" close) >/dev/null 2>&1 || rc=$?
check "close stops on a CLAUDE.md at the worktree root" '[ "$rc" -ne 0 ] && [ -e "$WT/CLAUDE.md" ]'
rm "$WT/CLAUDE.md"
# Dependencies ship files with the tooling's names; they are build output, removed with the worktree.
mkdir -p "$WT/node_modules/pkg/.claude" "$WT/node_modules/pkg/docs/apogee"
: > "$WT/node_modules/pkg/AGENTS.md"
: > "$WT/node_modules/pkg/.claude/settings.local.json"
: > "$WT/node_modules/pkg/docs/apogee/x.md"

rc=0; (cd "$WT" && /bin/bash "$ZONE" close) >/dev/null 2>"$SANDBOX/close.err" || rc=$?
[ "$rc" -eq 0 ] || sed 's/^/     close: /' "$SANDBOX/close.err"
check "close succeeds" '[ "$rc" -eq 0 ]'
check "worktree gone" '[ ! -e "$WT" ] && [ "$(git -C "$ROOT" worktree list | wc -l | tr -d " ")" = 1 ]'
check "a merged into its develop" 'git -C "$ROOT/a" log --format=%s develop | grep -qx "work in a"'
check "c2 branch without commits deleted" '! git -C "$ROOT/x/c2" rev-parse --verify -q refs/heads/feature/zone-test >/dev/null'
check "superproject branch pins a to develop" '[ "$(git -C "$ROOT" rev-parse feature/zone-test:a)" = "$(git -C "$ROOT/a" rev-parse develop)" ]'

(cd "$ROOT" && git flow feature finish zone-test >/dev/null 2>&1)
check "superproject finish leaves the main checkout clean" '[ -z "$(git -C "$ROOT" status --porcelain)" ]'
check "concurrent pin of b kept" '[ "$(git -C "$ROOT" rev-parse HEAD:b)" = "$(git -C "$ROOT/b" rev-parse develop)" ]'

out=$(cd "$ROOT" && /bin/bash "$ZONE" open feature/one a + bugfix/two b --read a)
check "one call opens several zones" \
  '[ "$out" = "$ROOT/worktrees/one
$ROOT/worktrees/two" ]'
check "  each on its own branch" '[ "$(git -C "$ROOT/worktrees/one/a" branch --show-current)" = feature/one ] && [ "$(git -C "$ROOT/worktrees/two/b" branch --show-current)" = bugfix/two ]'
rc=0; out=$(cd "$ROOT" && /bin/bash "$ZONE" open feature/three a + feature/four nosuch 2>/dev/null) || rc=$?
check "a failing zone stops the call after the ones before it" \
  '[ "$rc" -ne 0 ] && [ "$out" = "$ROOT/worktrees/three" ] && [ ! -e "$ROOT/worktrees/four" ]'
refused "an empty zone between separators is refused" "$ROOT" open feature/five a + + feature/six b
refused "a trailing + is refused" "$ROOT" open feature/seven a +
refused "a leading + is refused" "$ROOT" open + feature/eight a
check "  before any zone opens" \
  '[ ! -e "$ROOT/worktrees/five" ] && [ ! -e "$ROOT/worktrees/seven" ] && ! git -C "$ROOT" rev-parse --verify -q refs/heads/feature/five >/dev/null'

# A repository without submodules: zones are plain linked worktrees, one per branch.
git init -q -b main plain
git -C plain commit -q --allow-empty -m init
PLAIN="$SANDBOX/plain"
refused "a plain repository without git-flow is refused" "$PLAIN" open feature/p1
flow_init plain
refused "a plain repository takes no paths" "$PLAIN" open feature/p1 a
out=$(cd "$PLAIN" && /bin/bash "$ZONE" open feature/p1 + feature/p2)
check "plain: one call opens two branches side by side" \
  '[ "$out" = "$PLAIN/worktrees/p1
$PLAIN/worktrees/p2" ] && [ "$(git -C "$PLAIN/worktrees/p2" branch --show-current)" = feature/p2 ]'
git -C "$PLAIN/worktrees/p1" commit -q --allow-empty -m "work in p1"
rc=0; out=$(cd "$PLAIN/worktrees/p1" && /bin/bash "$ZONE" close 2>&1) || rc=$?
check "plain: close removes the worktree and prints the finish" \
  '[ "$rc" -eq 0 ] && [ ! -e "$PLAIN/worktrees/p1" ] && [ "$out" = "next, from $PLAIN: git flow feature finish p1" ]'
(cd "$PLAIN" && git flow feature finish p1 >/dev/null 2>&1)
check "plain: the finish merges into develop" 'git -C "$PLAIN" log --format=%s develop | grep -qx "work in p1"'
check "plain: a zone without submodules is still a zone" \
  'git -C "$PLAIN/worktrees/p2" config --worktree --get apogee.zone >/dev/null'
refused "plain: --read is refused" "$PLAIN" open feature/p3 --read x
: > "$PLAIN/.gitmodules"
out=$(cd "$PLAIN" && /bin/bash "$ZONE" open feature/p4 2>&1) || true
check "an empty .gitmodules counts as no submodules" '[ "$out" = "$PLAIN/worktrees/p4" ]'

[ "$fails" -eq 0 ]

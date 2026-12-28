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

# Nested submodules: a superproject with m, which holds deps/n, which holds deps/o. As with
# vendored C libraries, .gitmodules hides a dirty n from `status`; the pins are behind the tips,
# and the URLs are file:// so that --depth makes a shallow clone.
for r in o n m; do
  git init -q -b main "src-$r"
  git -C "src-$r" commit -q --allow-empty -m "init $r"
done
git -C src-n submodule add -q "file://$SANDBOX/src-o" deps/o 2>/dev/null
git -C src-n commit -q -m "add o"
git -C src-m submodule add -q "file://$SANDBOX/src-n" deps/n 2>/dev/null
git -C src-m config -f .gitmodules submodule.deps/n.ignore dirty
git -C src-m commit -q -a -m "add n"
flow_init src-m
git -C src-o commit -q --allow-empty -m "o moves on"
git -C src-n commit -q --allow-empty -m "n moves on"
git init -q -b main nsuper
git -C nsuper commit -q --allow-empty -m init
flow_init nsuper
git -C nsuper submodule add -q -b develop ../src-m m 2>/dev/null
git -C nsuper commit -q -m "add m"
git -C nsuper/m branch -q main origin/main
flow_init nsuper/m
git -C nsuper/m submodule update -q --init --recursive 2>/dev/null
NROOT="$SANDBOX/nsuper"
N="$NROOT/m/deps/n"
O="$N/deps/o"

nzone() { # nzone <slug>: a zone on m with one commit, so a merge would show
  (cd "$NROOT" && /bin/bash "$ZONE" open "feature/$1" m) >/dev/null
  NWT="$NROOT/worktrees/$1"
  git -C "$NWT/m" commit -q --allow-empty -m "work in $1"
}
as_clone() { git -C "$NWT/m" submodule update -q --init --recursive "$@" >/dev/null 2>&1; }
as_worktree() {
  git -C "$N" worktree add -q --detach "$NWT/m/deps/n" "$(git -C "$NWT/m" rev-parse HEAD:deps/n)"
  git -C "$O" worktree add -q --detach "$NWT/m/deps/n/deps/o" "$(git -C "$NWT/m/deps/n" rev-parse HEAD:deps/o)"
}
nclose() { # nclose <label>
  local rc=0
  (cd "$NWT" && /bin/bash "$ZONE" close) >/dev/null 2>"$SANDBOX/close.err" || rc=$?
  [ "$rc" -eq 0 ] || sed 's/^/     close: /' "$SANDBOX/close.err"
  check "$1" '[ "$rc" -eq 0 ] && [ ! -e "$NWT" ]'
}
# Not `git log | grep -q`: grep exits at the match, and pipefail then reports git's SIGPIPE.
merged() { [ -n "$(git -C "$NROOT/m" log --format=%h -F --grep="work in $1" develop)" ]; }
one_worktree() { [ "$(git -C "$1" worktree list | wc -l | tr -d " ")" = 1 ]; }
no_records() {
  check "  no worktree record left in m, n or o" \
    'one_worktree "$NROOT/m" && one_worktree "$N" && one_worktree "$O" && [ ! -e "$NROOT/.git/modules/m/worktrees" ]'
}
nrefused() { # nrefused <label> <message>: close stops, merges nothing and removes nothing
  local rc=0 slug=${NWT##*/} message=$2
  (cd "$NWT" && /bin/bash "$ZONE" close) >/dev/null 2>"$SANDBOX/close.err" || rc=$?
  check "$1" '[ "$rc" -ne 0 ] && grep -qF "$message" "$SANDBOX/close.err"'
  check "  nothing merged or removed" \
    '[ -e "$NWT/m/deps/n/.git" ] && [ "$(git -C "$NWT/m" branch --show-current)" = "feature/$slug" ] &&
     ! merged "$slug"'
}

nzone clone
as_clone
nclose "close takes down nested clones"
no_records
check "  the main checkout keeps its nested submodule registered" \
  '[ -n "$(git -C "$NROOT/m" config --get submodule.deps/n.url)" ] && [ -e "$O/.git" ]'
check "  and m is merged" 'merged clone'

nzone shallow
as_clone --depth 1
check "  (the nested clone is shallow)" '[ "$(git -C "$NWT/m/deps/n" rev-parse --is-shallow-repository)" = true ]'
nclose "close takes a shallow nested clone at a pin behind the tip"

nzone linked
as_worktree
nclose "close removes nested linked worktrees"
no_records

nzone dirty
as_worktree
: > "$NWT/m/deps/n/scratch.txt"
nrefused "close stops on an uncommitted change in a nested submodule" "uncommitted changes in m/deps/n"
rm "$NWT/m/deps/n/scratch.txt"
: > "$NWT/m/deps/n/deps/o/scratch.txt"
nrefused "  and one level deeper" "uncommitted changes in m/deps/n/deps/o"
rm "$NWT/m/deps/n/deps/o/scratch.txt"
nclose "  close succeeds once the files are gone"
no_records

nzone alone
as_worktree
pin=$(git -C "$NWT/m/deps/n" rev-parse HEAD)
git -C "$NWT/m/deps/n" commit -q --allow-empty -m "only here"
nrefused "close stops on a nested commit that exists nowhere else" "m/deps/n holds commits"
git -C "$NWT/m/deps/n" branch kept
git -C "$NWT/m/deps/n" checkout -q "$pin"
nclose "  a branch in the repository that outlives the zone is enough"
check "  and it survives" 'git -C "$N" log -1 --format=%s kept | grep -qx "only here"'
no_records

nzone cloned
as_clone
pin=$(git -C "$NWT/m/deps/n" rev-parse HEAD)
git -C "$NWT/m/deps/n" checkout -q -b local
git -C "$NWT/m/deps/n" commit -q --allow-empty -m "only in the clone"
git -C "$NWT/m/deps/n" checkout -q "$pin"
nrefused "close stops on a branch only a nested clone holds" "m/deps/n holds commits"
git -C "$NWT/m/deps/n" push -q origin local 2>/dev/null
nclose "  close succeeds once it is pushed"
no_records

nzone leftover
as_clone
git -C "$NWT/m/deps/n/deps/o" commit -q --allow-empty -m "stranded"
git -C "$NWT/m/deps/n/deps/o" branch stranded
git -C "$NWT/m/deps/n/deps/o" checkout -q HEAD~1
OGIT=$(git -C "$NWT/m/deps/n/deps/o" rev-parse --absolute-git-dir)
git -C "$NWT/m/deps/n" submodule --quiet deinit -f deps/o
rc=0; (cd "$NWT" && /bin/bash "$ZONE" close) >/dev/null 2>"$SANDBOX/close.err" || rc=$?
check "close stops on commits in a deinitialised nested clone" \
  '[ "$rc" -ne 0 ] && grep -qF "modules/deps/o holds commits" "$SANDBOX/close.err" && [ -e "$NWT/m/.git" ]'
git --git-dir="$OGIT" --work-tree=. push -q origin stranded 2>/dev/null
nclose "  close succeeds once they are pushed"
no_records

# A clone made inside a nested linked worktree lives under that worktree's git dir.
nzone mixed
git -C "$N" worktree add -q --detach "$NWT/m/deps/n" "$(git -C "$NWT/m" rev-parse HEAD:deps/n)"
git -C "$NWT/m/deps/n" submodule update -q --init >/dev/null 2>&1
NGIT=$(git -C "$N" rev-parse --absolute-git-dir)
OGIT=$(git -C "$NWT/m/deps/n/deps/o" rev-parse --absolute-git-dir)
check "  (the clone sits under the linked worktree's git dir)" \
  'case "$OGIT" in "$NGIT"/worktrees/*/modules/deps/o) true ;; *) false ;; esac'
git -C "$NWT/m/deps/n/deps/o" commit -q --allow-empty -m "stranded in a mixed zone"
git -C "$NWT/m/deps/n/deps/o" branch mixed
git -C "$NWT/m/deps/n/deps/o" checkout -q HEAD~1
nrefused "close stops on commits only a clone in a linked worktree holds" "m/deps/n/deps/o holds commits"
git -C "$NWT/m/deps/n" submodule --quiet deinit -f deps/o
nrefused "  and once that clone is deinitialised" "modules/deps/o holds commits"
git --git-dir="$OGIT" --work-tree=. push -q origin mixed 2>/dev/null
git -C "$NWT/m/deps/n" submodule update -q --init >/dev/null 2>&1
nclose "close takes down a clone inside a nested linked worktree"
no_records
check "  and no module directory of n's worktree is left" '[ ! -e "$NGIT/worktrees" ]'

nzone staged
as_clone
git -C "$NWT/m/deps/n" commit -q --allow-empty -m "staged as the new pin"
git -C "$NWT/m" commit -q -m "pin it" deps/n
nrefused "close stops on a nested commit that only the parent's new pin names" "m/deps/n holds commits"
git -C "$NWT/m/deps/n" push -q origin HEAD:refs/heads/new-pin 2>/dev/null
nclose "  close succeeds once it is pushed"
no_records
git -C "$NROOT/m" submodule update -q --recursive >/dev/null 2>&1

# The last two move m's pin, so no later zone can rely on the earlier one.
git -C src-n checkout -q -b side
git -C src-n commit -q --allow-empty -m "release"
git -C src-n tag release
git -C src-n checkout -q main
git -C src-n branch -q -D side

nzone tagged
as_clone
git -C "$NWT/m/deps/n" checkout -q release
git -C "$NWT/m" commit -q -m "pin the release tag" deps/n
check "  (the tagged pin is on no branch and not in the main checkout)" \
  '[ -z "$(git -C "$NWT/m/deps/n" branch -r --contains HEAD)" ] && ! git -C "$N" cat-file -e release^{commit} 2>/dev/null'
nclose "close takes a nested clone pinned at a tag-only commit"
no_records
git -C "$NROOT/m" submodule update -q --recursive >/dev/null 2>&1

nzone fetched
as_clone
sha=$(git -C "$N" commit-tree -p HEAD -m "only the main copy" "HEAD^{tree}")
git -C "$N" branch main-only "$sha"
git -C "$NWT/m/deps/n" fetch -q "$N" main-only
git -C "$NWT/m/deps/n" checkout -q "$sha"
git -C "$NWT/m" commit -q -m "pin the main copy's commit" deps/n
nclose "close takes a nested clone at a commit the main checkout's copy has"
no_records

[ "$fails" -eq 0 ]

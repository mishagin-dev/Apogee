#!/usr/bin/env bash
# Verdicts of skills/cleanup/scripts/inventory.sh on a sandbox superproject with a submodule
# and one worktree of each kind. Runs under /bin/bash to cover bash 3.2 on macOS.
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/.." && pwd)
inv="$repo_root/plugins/apogee/skills/cleanup/scripts/inventory.sh"
sb=$(mktemp -d)
trap 'rm -rf "$sb"' EXIT
sb=$(cd "$sb" && pwd -P)

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always
fail=0
check() {  # check <verdict> <path suffix> [<note fragment>]
  local line
  line=$(grep -F "	$sb/$2	" <<<"$out" || true)
  if [[ "$line" != "$1	"* || "$line" != *"${3:-}"* ]]; then
    echo "FAIL: $2: expected $1 ${3:+($3)}, got: ${line:-nothing}"; fail=1
  fi
}

cd "$sb"
git init -q -b develop sub && git -C sub commit -q --allow-empty -m s0
git init -q -b develop super && cd super
git commit -q --allow-empty -m p0
git submodule add -q ../sub core && git commit -q -m "add core"

# No linked worktrees at all: must not abort on empty arrays.
out=$(/bin/bash "$inv" --no-size "$sb/super") || { echo "FAIL: aborts with no worktrees"; fail=1; }

git worktree add -q --detach ../wt/clean
git -C ../wt/clean submodule update -q --init
git worktree add -q -b feature/dirty ../wt/dirty && echo x > ../wt/dirty/new.txt
git worktree add -q --detach ../wt/subahead
git -C ../wt/subahead submodule update -q --init
git -C ../wt/subahead/core commit -q --allow-empty -m lost
git -C core worktree add -q --detach ../../core-wt-ahead
git -C ../core-wt-ahead commit -q --allow-empty -m ahead
git worktree add -q --detach ../wt/gone && rm -rf ../wt/gone
git worktree add -q --detach ../wt/locked-gone && git worktree lock ../wt/locked-gone
mv ../wt/locked-gone ../wt/moved-away
printf '[package]\nname="c"\n' > core/Cargo.toml && mkdir core/target
mkdir -p worktrees/export/src worktrees/holder && git worktree add -q --detach worktrees/holder/inner
mkdir -p notes/target

# Back-date every index so only the activity case below counts as recent.
find "$sb" -name index -path '*.git*' -exec touch -t 202001010000 {} +
git worktree add -q --detach ../wt/active
# Owners: this session's own worktree, fresh index and all; a live and an idle other session.
mkdir -p "$sb/cfg/projects/p"
for w in mine other-live other-idle; do git worktree add -q --detach "../wt/$w"; done
git worktree add -q --detach ../wt/mine-busy
echo me    > "$(git -C ../wt/mine-busy rev-parse --absolute-git-dir)/apogee-owner"
echo 'x*'  > "$(git -C ../wt/active rev-parse --absolute-git-dir)/apogee-owner"
echo me    > "$(git -C ../wt/mine rev-parse --absolute-git-dir)/apogee-owner"
touch -t "$(date -v-30M +%Y%m%d%H%M 2>/dev/null || date -d '30 min ago' +%Y%m%d%H%M)" \
  "$(git -C ../wt/mine rev-parse --absolute-git-dir)/index"
echo alive > "$(git -C ../wt/other-live rev-parse --absolute-git-dir)/apogee-owner"
echo idle  > "$(git -C ../wt/other-idle rev-parse --absolute-git-dir)/apogee-owner"
touch "$sb/cfg/projects/p/alive.jsonl"
touch -t 202001010000 "$sb/cfg/projects/p/idle.jsonl" \
  "$(git -C ../wt/other-idle rev-parse --absolute-git-dir)/index"
export CLAUDE_CONFIG_DIR="$sb/cfg" CLAUDE_CODE_SESSION_ID=me

out=$(/bin/bash "$inv" --no-size "$sb/super/core")   # started from inside a submodule
check REMOVE wt/clean "clean, merged or pushed"
check KEEP wt/dirty "1 uncommitted"
check KEEP wt/subahead "core: 1 commit(s)"
check KEEP core-wt-ahead "1 commit(s) on no base branch"
check PRUNE wt/gone
check KEEP wt/locked-gone "locked"
check KEEP wt/active "active in the last"
check REMOVE wt/mine "this session"
check KEEP wt/mine-busy "active in the last 10 min"
check KEEP wt/active "active in the last 120 min"
check KEEP wt/other-live "session alive active"
check REMOVE wt/other-idle "owner idle"
check BUILD super/core/target
check STRAY super/worktrees/export "not a worktree"
grep -qF "$sb/super/worktrees/holder	" <<<"$out" && { echo "FAIL: a worktree's parent reported STRAY"; fail=1; }
grep -qF "$sb/super/notes/target" <<<"$out" && { echo "FAIL: notes/target reported as BUILD"; fail=1; }

[ "$fail" = 0 ] && echo "cleanup-inventory: ok"
exit "$fail"

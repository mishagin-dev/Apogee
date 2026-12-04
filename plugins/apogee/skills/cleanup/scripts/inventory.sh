#!/usr/bin/env bash
# Worktree inventory: read-only. Lists every linked worktree of a repository and of
# each of its submodules, with a verdict per entry. Deletes nothing.
#
# Usage: inventory.sh [--no-size] [<path inside the repo>]   (either order)
#
# Output, one line per entry, tab-separated:
#   VERDICT  SIZE  PATH  REF  NOTE
# VERDICT:
#   PRUNE    git still records a worktree whose directory is gone
#   REMOVE   clean, and every commit is on a base branch or a remote
#   KEEP     uncommitted changes, unpushed commits, locked, used in the last 2 hours, or
#            owned by another session that is still active
#   NESTED   a submodule worktree inside another listed worktree (goes with it)
#   ORPHAN   a directory in the repo whose .git file points at a gitdir that is gone
#   STRAY    a directory in <root>/worktrees/ that git knows nothing about (an exported tree,
#            scratch files): only rm deletes it
#   BUILD    a Rust target/ or Xcode DerivedData/ of the main checkout
#            (rebuildable, never removed by the skill unless asked)
#
# Owner: the session id an Apogee script or agent wrote to <worktree gitdir>/apogee-owner when
# it created the worktree. A worktree of the session running this scan ($CLAUDE_CODE_SESSION_ID)
# is noted "this session" and only activity in the last 10 minutes keeps it (a subagent shares
# the session id); one of another session
# is kept while that session's transcript was written in the last 2 hours.
#
# Exit 0 on success, 1 when the path is not inside a git repository.
# Runs on bash 3.2 (macOS /bin/bash): no empty-array expansion under set -u.
# No -e: a git call failing on one worktree must not end the scan; such a worktree is
# reported KEEP ("?" commits) instead.
set -uo pipefail

SIZE=1
ACTIVE_MIN=120
OWN_ACTIVE_MIN=10
START=$PWD
for arg in "$@"; do
  case "$arg" in
    --no-size) SIZE=0 ;;
    *) START=$arg ;;
  esac
done
# Keep 'git status' from rewriting the index, so this scan does not mark a worktree active.
export GIT_OPTIONAL_LOCKS=0
ME=${CLAUDE_CODE_SESSION_ID:-}
PROJECTS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects"

git -C "$START" rev-parse --git-dir >/dev/null 2>&1 || {
  echo "not inside a git repository: $START" >&2; exit 1; }
# Climb to the outermost superproject: from a submodule of a submodule, one step is not enough.
top=$(git -C "$START" rev-parse --show-toplevel)
while up=$(git -C "$top" rev-parse --show-superproject-working-tree 2>/dev/null) && [ -n "$up" ]; do
  top=$up
done
common=$(git -C "$top" rev-parse --path-format=absolute --git-common-dir)
root=$(dirname "$common")

size_of() {
  if [ "$SIZE" = 1 ] && [ -e "$1" ]; then du -sh "$1" 2>/dev/null | cut -f1; else echo "-"; fi
}

# Number of commits reachable from HEAD that no base branch and no remote holds; "?" on error.
unique_commits() {
  local wt=$1 b args="--remotes"
  for b in develop main master; do
    git -C "$wt" show-ref --verify --quiet "refs/heads/$b" && args="$args refs/heads/$b"
  done
  # shellcheck disable=SC2086
  git -C "$wt" rev-list --count HEAD --not $args 2>/dev/null || echo "?"
}

# Reasons a worktree must stay, separated by "; ". Empty means safe to remove.
# $1 = path, $2 = porcelain flags, $3 = label prefix for nested entries.
assess() {
  local path=$1 flags=$2 label=$3 out="" n index owner window
  add() { out="${out:+$out; }$label$1"; }
  n=$(git -C "$path" status --porcelain --ignore-submodules=none 2>/dev/null | wc -l | tr -d ' ')
  [ "$n" != 0 ] && add "$n uncommitted"
  n=$(unique_commits "$path")
  [ "$n" != 0 ] && add "$n commit(s) on no base branch or remote"
  case "$flags" in *locked*) add "locked" ;; esac
  owner=$(owner_of "$path") window=$ACTIVE_MIN
  if [ -n "$owner" ] && [ "$owner" = "$ME" ]; then
    # This session's own recent work is no reason to keep it, but a subagent (same session id)
    # may still be in it: only the last few minutes count.
    window=$OWN_ACTIVE_MIN
  elif [ -n "$owner" ] && [ -n "$(find "$PROJECTS" -maxdepth 2 -name "$owner.jsonl" \
      -mmin -"$ACTIVE_MIN" 2>/dev/null)" ]; then
    add "session ${owner:0:8} active in the last $ACTIVE_MIN min"
  fi
  # Someone may be working there: git touches the index on every status or commit.
  index=$(git -C "$path" rev-parse --path-format=absolute --git-path index 2>/dev/null)
  [ -n "$index" ] && [ -n "$(find "$index" -mmin -"$window" 2>/dev/null)" ] \
    && add "active in the last $window min"
  echo "$out"
}

# Session id recorded in the worktree's gitdir by whoever created it, or empty.
owner_of() {
  local gd id
  gd=$(git -C "$1" rev-parse --absolute-git-dir 2>/dev/null) || return 0
  [ -f "$gd/apogee-owner" ] || return 0
  id=$(head -n1 "$gd/apogee-owner" | tr -d '[:space:]')
  # A session id, nothing a find pattern could read as a glob.
  case "$id" in ""|*[!A-Za-z0-9-]*) ;; *) echo "$id" ;; esac
  return 0
}

# Every git common dir to inspect: the superproject, then each initialised submodule.
gitdirs=("$common")
while IFS= read -r sub; do
  [ -n "$sub" ] || continue
  gd=$(git -C "$root/$sub" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || continue
  gitdirs+=("$gd")
done < <(git -C "$root" submodule foreach --recursive --quiet 'echo "$displaypath"' 2>/dev/null)

# Linked worktrees, as parallel arrays. The first porcelain block of each gitdir is its
# main checkout and is skipped.
W_GD=() W_PATH=() W_REF=() W_FLAGS=()
for gd in "${gitdirs[@]}"; do
  first=1 path="" head="" ref="" flags=""
  while IFS= read -r line; do
    case "$line" in
      "worktree "*) path=${line#worktree } ;;
      "HEAD "*)     head=${line#HEAD } ;;
      "branch "*)   ref=${line#branch refs/heads/} ;;
      detached)     ref="detached@${head:0:7}" ;;
      prunable*)    flags="$flags prunable" ;;
      locked*)      flags="$flags locked" ;;
      "")
        if [ -n "$path" ] && [ "$first" = 0 ]; then
          W_GD+=("$gd"); W_PATH+=("$path"); W_REF+=("${ref:--}"); W_FLAGS+=("$flags")
        fi
        [ -n "$path" ] && first=0
        path="" head="" ref="" flags="" ;;
    esac
  done < <(git --git-dir="$gd" worktree list --porcelain 2>/dev/null; echo)
done
COUNT=${#W_PATH[@]}

# Index of the existing worktree that contains path $1, or empty.
parent_of() {
  local i other
  for ((i = 0; i < COUNT; i++)); do
    other=${W_PATH[$i]}
    [ "$other" != "$1" ] && [ -d "$other" ] && case "$1" in "$other"/*) echo "$i"; return ;; esac
  done
}

printf 'VERDICT\tSIZE\tPATH\tREF\tNOTE\n'
for ((i = 0; i < COUNT; i++)); do
  path=${W_PATH[$i]} ref=${W_REF[$i]} flags=${W_FLAGS[$i]}
  if [ ! -d "$path" ]; then
    case "$flags" in
      # git worktree prune never removes a locked record: often a volume not mounted.
      *locked*) printf 'KEEP\t-\t%s\t%s\tlocked, directory missing (unmounted?)\n' "$path" "$ref" ;;
      *) printf 'PRUNE\t-\t%s\t%s\tdirectory gone; record in %s\n' "$path" "$ref" "${W_GD[$i]}" ;;
    esac
    continue
  fi
  p=$(parent_of "$path")
  if [ -n "$p" ]; then
    printf 'NESTED\t-\t%s\t%s\tinside %s\n' "$path" "$ref" "${W_PATH[$p]}"; continue
  fi
  note=$(assess "$path" "$flags" "")
  # Submodules checked out inside this worktree: their own gitdirs, or linked worktrees of
  # the main checkout's submodule gitdirs. Either way they go with the directory.
  while IFS= read -r sp; do
    [ -n "$sp" ] || continue
    n=$(unique_commits "$path/$sp")
    [ "$n" != 0 ] && note="${note:+$note; }$sp: $n commit(s) on no base branch or remote"
  done < <(git -C "$path" submodule foreach --recursive --quiet 'echo "$displaypath"' 2>/dev/null)
  for ((j = 0; j < COUNT; j++)); do
    case "${W_PATH[$j]}" in "$path"/*)
      [ -d "${W_PATH[$j]}" ] || continue
      sub=$(assess "${W_PATH[$j]}" "${W_FLAGS[$j]}" "${W_PATH[$j]#"$path"/}: ")
      [ -n "$sub" ] && note="${note:+$note; }$sub" ;;
    esac
  done
  if [ -z "$note" ]; then verdict=REMOVE note="clean, merged or pushed"; else verdict=KEEP; fi
  owner=$(owner_of "$path")
  if [ -n "$owner" ] && [ "$owner" = "$ME" ]; then note="$note; this session"
  elif [ -n "$owner" ]; then
    case "$note" in *"session ${owner:0:8}"*) ;; *) note="$note; owner ${owner:0:8}" ;; esac
  fi
  printf '%s\t%s\t%s\t%s\t%s\n' "$verdict" "$(size_of "$path")" "$path" "$ref" "$note"
done

# Orphans: a .git file inside the repo whose gitdir is gone.
while IFS= read -r gitfile; do
  target=$(sed -n 's/^gitdir: //p' "$gitfile")
  [ -n "$target" ] || continue
  case "$target" in /*) ;; *) target="$(dirname "$gitfile")/$target" ;; esac
  [ -e "$target" ] && continue
  dir=$(dirname "$gitfile")
  printf 'ORPHAN\t%s\t%s\t-\tgitdir %s is gone\n' "$(size_of "$dir")" "$dir" "$target"
done < <(find "$root" -mindepth 2 -maxdepth 3 -name .git -type f \
           -not -path '*/target/*' -not -path '*/node_modules/*' 2>/dev/null)

# Strays: what sits in worktrees/ (the zone directory) without being a worktree or an orphan.
if [ -d "$root/worktrees" ]; then
  for dir in "$root"/worktrees/* "$root"/worktrees/.[!.]*; do
    [ -d "$dir" ] && [ ! -e "$dir/.git" ] || continue
    known=0
    for ((i = 0; i < COUNT; i++)); do
      case "${W_PATH[$i]}" in "$dir"|"$dir"/*) known=1; break ;; esac
    done
    [ "$known" = 0 ] || continue
    printf 'STRAY\t%s\t%s\t-\tnot a worktree; no git command removes it\n' "$(size_of "$dir")" "$dir"
  done
fi

# Build directories of the main checkout, recognised by their manifest, not by name alone.
while IFS= read -r d; do
  parent=$(dirname "$d")
  case "$(basename "$d")" in
    target) [ -f "$parent/Cargo.toml" ] || continue ;;
  esac
  [ -n "$(parent_of "$d")" ] && continue
  printf 'BUILD\t%s\t%s\t-\trebuildable; main checkout\n' "$(size_of "$d")" "$d"
done < <(find "$root" -maxdepth 4 -type d \( -name target -o -name DerivedData \) \
           -prune 2>/dev/null)
exit 0

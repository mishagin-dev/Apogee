#!/usr/bin/env bash
# Runs a command-line program inside a throwaway home, temp and working directory, so exploratory
# testing never touches the developer's real home or the project's working tree.
#
# Usage: cli-sandbox.sh <dir> -- <command> [args...]
#        cli-sandbox.sh --test
#
# <dir> is created if missing, with home/, tmp/ and work/ inside. The command runs with HOME,
# the XDG_* directories and TMPDIR inside <dir>, with <dir>/work as the current directory, and
# with stdin from /dev/null unless APOGEE_QA_STDIN names a file. The rest of the environment,
# PATH included, is kept. A first word containing a slash is resolved against the caller's
# current directory before the cd. Output passes through untouched and the script exits with
# the command's status (the command is exec'd).
#
# Exit: the command's status; 2 on bad usage or a refused <dir> (/, $HOME, the top level of a
# git work tree); 127 when the command is not found. This is an environment redirection, not
# a security boundary: a program that uses absolute paths can still write outside <dir>.
# Runs on bash 3.2 (macOS /bin/bash).
set -euo pipefail

SELF=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/$(basename "${BASH_SOURCE[0]}")

usage() {
  echo "usage: cli-sandbox.sh <dir> -- <command> [args...]" >&2
  exit 2
}

# Prints the physical path of an existing directory, or nothing.
real_dir() {
  (cd "$1" 2>/dev/null && pwd -P) || true
}

run_tests() {
  local scratch t fails=0
  # Outside any work tree: the installed plugin is not in a repository, and the caller's
  # directory may be anything.
  t=$(mktemp -d "${TMPDIR:-/tmp}/apogee-qa-sandbox-test.XXXXXX")
  t=$(real_dir "$t")
  TEST_DIR=$t
  trap 'rm -rf "$TEST_DIR"' EXIT
  unset APOGEE_QA_STDIN

  check() { # <name> <command...>
    local name=$1
    shift
    if "$@" >/dev/null 2>&1; then
      echo "ok   $name"
    else
      echo "FAIL $name"
      fails=$((fails + 1))
    fi
  }

  local box="$t/box"
  scratch="$t/out"
  mkdir -p "$scratch"

  "$SELF" "$box" -- env >"$scratch/env" 2>/dev/null
  "$SELF" "$box" -- pwd >"$scratch/pwd" 2>/dev/null
  check "HOME inside the sandbox" grep -qx "HOME=$box/home" "$scratch/env"
  check "XDG_CONFIG_HOME inside the sandbox" grep -qx "XDG_CONFIG_HOME=$box/home/.config" "$scratch/env"
  check "XDG_DATA_HOME inside the sandbox" grep -qx "XDG_DATA_HOME=$box/home/.local/share" "$scratch/env"
  check "XDG_CACHE_HOME inside the sandbox" grep -qx "XDG_CACHE_HOME=$box/home/.cache" "$scratch/env"
  check "XDG_STATE_HOME inside the sandbox" grep -qx "XDG_STATE_HOME=$box/home/.local/state" "$scratch/env"
  check "TMPDIR inside the sandbox" grep -qx "TMPDIR=$box/tmp" "$scratch/env"
  check "PATH is kept" grep -qx "PATH=$PATH" "$scratch/env"
  check "working directory is <dir>/work" grep -qx "$box/work" "$scratch/pwd"

  local probe='printf "out line\n"; printf "err line\n" >&2; printf "no newline"'
  sh -c "$probe" >"$scratch/direct.out" 2>"$scratch/direct.err"
  "$SELF" "$box" -- sh -c "$probe" >"$scratch/box.out" 2>"$scratch/box.err"
  check "stdout is byte-identical to a direct run" cmp "$scratch/direct.out" "$scratch/box.out"
  check "stderr is byte-identical to a direct run" cmp "$scratch/direct.err" "$scratch/box.err"

  local status=0
  "$SELF" "$box" -- sh -c 'exit 3' >/dev/null 2>&1 || status=$?
  check "exit status 3 comes back as 3" test "$status" -eq 3

  mkdir -p "$t/rel"
  printf '#!/bin/sh\necho relative-ok\n' >"$t/rel/script"
  chmod +x "$t/rel/script"
  (cd "$t/rel" && "$SELF" "$box" -- ./script) >"$scratch/rel" 2>/dev/null || true
  check "relative ./script path works" grep -qx relative-ok "$scratch/rel"

  status=0
  "$SELF" "$box" -- no-such-command-cli-sandbox >/dev/null 2>"$scratch/nf" || status=$?
  check "missing command exits 127 with one stderr line" test "$status" -eq 127 -a "$(wc -l <"$scratch/nf" | tr -d ' ')" -eq 1

  status=0
  "$SELF" "$box" >/dev/null 2>&1 || status=$?
  check "missing -- and command exits 2" test "$status" -eq 2

  printf 'from file' >"$t/stdin.txt"
  APOGEE_QA_STDIN="$t/stdin.txt" "$SELF" "$box" -- cat >"$scratch/stdin" 2>/dev/null || true
  check "APOGEE_QA_STDIN feeds stdin" grep -qx 'from file' "$scratch/stdin"
  (cd "$t" && APOGEE_QA_STDIN=stdin.txt "$SELF" "$box" -- cat) >"$scratch/stdin-rel" 2>/dev/null || true
  check "APOGEE_QA_STDIN may be a relative path" grep -qx 'from file' "$scratch/stdin-rel"
  "$SELF" "$box" -- cat >"$scratch/stdin-none" 2>/dev/null || true
  check "stdin is empty without APOGEE_QA_STDIN" test ! -s "$scratch/stdin-none"

  refused() { # <dir>: the script exits 2 and creates nothing
    local s=0
    "$SELF" "$1" -- true >/dev/null 2>&1 || s=$?
    test "$s" -eq 2
  }
  check "/ is refused" refused /
  mkdir -p "$t/fakehome"
  check "\$HOME is refused" env HOME="$t/fakehome" bash -c "\"$SELF\" \"$t/fakehome\" -- true; test \$? -eq 2"
  check "no directories created in a refused \$HOME" test ! -e "$t/fakehome/home"
  mkdir -p "$t/repo"
  git -C "$t/repo" init -q
  check "top level of a git work tree is refused" refused "$t/repo"

  if [ "$fails" -gt 0 ]; then
    exit 1
  fi
}

if [ "${1:-}" = "--test" ]; then
  run_tests
  exit 0
fi

[ $# -ge 3 ] && [ "$2" = "--" ] || usage

dir=$1
shift 2

mkdir -p "$dir"
sandbox=$(real_dir "$dir")
home_real=$(real_dir "${HOME:-/}")
top=$(git -C "$sandbox" rev-parse --show-toplevel 2>/dev/null || true)
[ -n "$top" ] && top=$(real_dir "$top")

if [ "$sandbox" = "/" ] || [ "$sandbox" = "$home_real" ] || [ "$sandbox" = "$top" ]; then
  echo "cli-sandbox: refusing $sandbox: it is the root, \$HOME or a git work tree top level" >&2
  exit 2
fi

mkdir -p "$sandbox/home" "$sandbox/tmp" "$sandbox/work"

cmd=$1
shift
case "$cmd" in
  */*)
    case "$cmd" in /*) ;; *) cmd=$PWD/$cmd ;; esac
    [ -e "$cmd" ] || { echo "cli-sandbox: command not found: $cmd" >&2; exit 127; }
    ;;
  *)
    type -P "$cmd" >/dev/null 2>&1 || { echo "cli-sandbox: command not found: $cmd" >&2; exit 127; }
    ;;
esac

stdin=/dev/null
if [ -n "${APOGEE_QA_STDIN:-}" ]; then
  case "$APOGEE_QA_STDIN" in /*) stdin=$APOGEE_QA_STDIN ;; *) stdin=$PWD/$APOGEE_QA_STDIN ;; esac
  [ -r "$stdin" ] || { echo "cli-sandbox: APOGEE_QA_STDIN is not a readable file: $stdin" >&2; exit 2; }
fi

export HOME="$sandbox/home"
export XDG_CONFIG_HOME="$sandbox/home/.config"
export XDG_DATA_HOME="$sandbox/home/.local/share"
export XDG_CACHE_HOME="$sandbox/home/.cache"
export XDG_STATE_HOME="$sandbox/home/.local/state"
export TMPDIR="$sandbox/tmp"

cd "$sandbox/work"
exec "$cmd" "$@" <"$stdin"

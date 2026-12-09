#!/usr/bin/env bash
# pw.sh: session wrapper around the Playwright CLI for the apogee:qa skill (`apogee-qa pw`).
#
# Usage: pw.sh detect
#        pw.sh open <session> <url> --out <dir> [--mobile | --device <name>] [--state <file>]
#                   [--headed] [--allow-host <host>]...
#        pw.sh run <session> <playwright cli args...>
#        pw.sh close <session>
#        pw.sh close-all
#        pw.sh --test
#
# Two binaries can drive a browser: the project's (`npx --no-install playwright cli`, the CLI
# exists from Playwright 1.59) and the global one (`playwright-cli`, package @playwright/cli).
# Sessions are scoped to the binary that opened them, so `open` records the choice in
# <root>/.playwright-cli/apogee-qa.sessions (root: the git top level, else $PWD) and `run`,
# `close` and `close-all` read it back. The registry line is
# `<session> TAB <project|global> TAB <comma-separated allow hosts>`.
#
# `open` refuses a URL that is not local (hostguard.py) before any Playwright call. `run` guards
# the URLs of `goto` and `tab-new` the same way and refuses the commands that change a session's
# lifecycle. Nothing is installed.
#
# Exit: the Playwright binary's status for the calls it makes; 1 for a refused URL or when no
# binary is found; 2 for bad usage, a refused command or an unknown session.
# Runs on bash 3.2 (macOS /bin/bash).
set -euo pipefail

export NO_UPDATE_NOTIFIER=1

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
SELF=$HERE/$(basename "${BASH_SOURCE[0]}")
ALNUM=abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789
REFUSED_COMMANDS=" open attach detach close close-all kill-all install install-browser delete-data "
GUARDED_COMMANDS=" goto tab-new "

BIN_CMD=()
BIN_KIND=none
BIN_VERSION=
REGISTRY=
T= # the --test directory; global so that the EXIT trap still sees it
REG_KIND=
REG_HOSTS=
URLS=()

usage() {
  [ $# -eq 0 ] || echo "pw.sh: $1" >&2
  cat >&2 <<'EOF'
usage: pw.sh detect
       pw.sh open <session> <url> --out <dir> [--mobile | --device <name>] [--state <file>]
                  [--headed] [--allow-host <host>]...
       pw.sh run <session> <playwright cli args...>
       pw.sh close <session>
       pw.sh close-all
EOF
  exit 2
}

check_session() {
  case "$1" in
    '' | [!$ALNUM]* | *[!$ALNUM._-]*) usage "invalid session name: $1" ;;
  esac
}

# Succeeds when version <major.minor.patch> is at least 1.<minor>.
at_least() {
  local major=${1%%.*} rest=${1#*.} minor
  minor=${rest%%.*}
  case "$major$minor" in '' | *[!0-9]*) return 1 ;; esac
  [ "$major" -gt 1 ] || [ "$minor" -ge "$2" ]
}

# Prints the project's Playwright version when its CLI works; fails otherwise. The probe starts
# no browser.
project_version() {
  local out
  npx --no-install playwright cli list --json >/dev/null 2>&1 || return 1
  out=$(npx --no-install playwright --version 2>/dev/null) || return 1
  printf '%s\n' "${out##* }"
}

global_version() {
  local out
  out=$(playwright-cli --version 2>/dev/null) || out=unknown
  printf '%s\n' "${out%%$'\n'*}"
}

lacks() {
  local list=
  at_least "$1" 62 || list="find, open --mobile, open --device, "
  at_least "$1" 64 || list="${list}set-color-scheme, set-reduced-motion, set-forced-colors, set-contrast, "
  printf '%s\n' "${list%, }"
}

# Sets BIN_KIND (project, global or none) and BIN_VERSION. One stderr line when the choice is
# a compromise or when nothing is found.
detect_binary() {
  local pv=
  BIN_KIND=none
  BIN_VERSION=
  pv=$(project_version) || pv=
  if [ -n "$pv" ] && at_least "$pv" 64; then
    BIN_KIND=project BIN_VERSION=$pv
  elif command -v playwright-cli >/dev/null 2>&1; then
    BIN_KIND=global BIN_VERSION=$(global_version)
  elif [ -n "$pv" ]; then
    BIN_KIND=project BIN_VERSION=$pv
    echo "pw.sh: project Playwright $pv lacks: $(lacks "$pv")" >&2
  else
    echo "pw.sh: no Playwright CLI: run 'npm install -D playwright@latest' in the project, or 'npm install -g @playwright/cli@latest'" >&2
  fi
}

set_bin_cmd() {
  case "$1" in
    project) BIN_CMD=(npx --no-install playwright cli) ;;
    global) BIN_CMD=(playwright-cli) ;;
    *) echo "pw.sh: unknown binary kind in the registry: $1" >&2; exit 2 ;;
  esac
}

init_registry() {
  local root
  root=$(git rev-parse --show-toplevel 2>/dev/null) || root=$PWD
  REGISTRY=$root/.playwright-cli/apogee-qa.sessions
}

registry_get() {
  [ -f "$REGISTRY" ] || return 0
  awk -F '\t' -v s="$1" '$1 == s { print; exit }' "$REGISTRY"
}

registry_load() {
  IFS=$'\t' read -r _ REG_KIND REG_HOSTS <<<"$1"
}

registry_drop() {
  [ -f "$REGISTRY" ] || return 0
  awk -F '\t' -v s="$1" '$1 != s' "$REGISTRY" >"$REGISTRY.tmp"
  mv "$REGISTRY.tmp" "$REGISTRY"
  [ -s "$REGISTRY" ] || rm -f "$REGISTRY"
}

registry_put() { # <session> <kind> <comma-separated hosts>
  registry_drop "$1"
  mkdir -p "$(dirname "$REGISTRY")"
  printf '%s\t%s\t%s\n' "$1" "$2" "$3" >>"$REGISTRY"
}

# Runs hostguard.py with the allow hosts of <csv> on the URLs; its refusal text goes to stderr.
guard() { # <csv> <url>...
  local csv=$1 hosts h args
  shift
  hosts=()
  args=()
  if [ -n "$csv" ]; then
    IFS=, read -ra hosts <<<"$csv"
  fi
  for h in ${hosts[@]+"${hosts[@]}"}; do
    args+=(--allow-host "$h")
  done
  python3 "$HERE/hostguard.py" ${args[@]+"${args[@]}"} "$@"
}

pw_call() { # <session> <output dir> <playwright args...>
  env PLAYWRIGHT_MCP_OUTPUT_DIR="$2" "${BIN_CMD[@]}" -s="$1" "${@:3}"
}

cmd_detect() {
  detect_binary
  echo "$BIN_KIND${BIN_VERSION:+ $BIN_VERSION}"
  [ "$BIN_KIND" != none ] || exit 1
}

cmd_open() {
  local session url out= state= device= mobile=0 headed=0 allow csv flags status=0
  [ $# -ge 2 ] || usage
  session=$1
  url=$2
  shift 2
  check_session "$session"
  allow=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --out | --state | --device | --allow-host)
        [ $# -ge 2 ] || usage "$1 needs a value"
        case "$1" in
          --out) out=$2 ;;
          --state) state=$2 ;;
          --device) device=$2 ;;
          --allow-host)
            case "$2" in '' | *[,[:space:]]*) usage "invalid host: $2" ;; esac
            allow+=("$2")
            ;;
        esac
        shift 2
        ;;
      --mobile) mobile=1; shift ;;
      --headed) headed=1; shift ;;
      *) usage "unknown option: $1" ;;
    esac
  done
  [ -n "$out" ] || usage "--out is required"
  [ "$mobile" -eq 0 ] || [ -z "$device" ] || usage "--mobile and --device exclude each other"
  [ -z "$state" ] || [ -f "$state" ] || usage "state file not found: $state"

  csv=$(IFS=,; printf '%s' "${allow[*]-}")
  guard "$csv" "$url" || exit $?
  detect_binary
  [ "$BIN_KIND" != none ] || exit 1
  set_bin_cmd "$BIN_KIND"
  init_registry

  mkdir -p "$out"
  out=$(cd "$out" && pwd -P)
  [ -z "$state" ] || state=$(cd "$(dirname "$state")" && pwd -P)/$(basename "$state")

  flags=()
  [ "$mobile" -eq 0 ] || flags+=(--mobile)
  [ -z "$device" ] || flags+=(--device "$device")
  [ "$headed" -eq 0 ] || flags+=(--headed)

  # Recorded before the first call: a browser that started and then failed must stay closable.
  registry_put "$session" "$BIN_KIND" "$csv"
  if [ -z "$state" ]; then
    pw_call "$session" "$out" open "$url" ${flags[@]+"${flags[@]}"} || status=$?
  else
    pw_call "$session" "$out" open ${flags[@]+"${flags[@]}"} || status=$?
    [ "$status" -ne 0 ] || pw_call "$session" "$out" state-load "$state" || status=$?
    [ "$status" -ne 0 ] || pw_call "$session" "$out" goto "$url" || status=$?
  fi
  if [ "$status" -ne 0 ]; then
    pw_call "$session" "$out" close >/dev/null 2>&1 || true
    registry_drop "$session"
    exit "$status"
  fi
}

# Fills URLS with the arguments after the command that are not options.
collect_urls() { # <args...>: the first non-option argument is the command
  local seen=0 a
  URLS=()
  for a in "$@"; do
    case "$a" in
      -*) ;;
      *)
        if [ "$seen" -eq 0 ]; then seen=1; else URLS+=("$a"); fi
        ;;
    esac
  done
}

cmd_run() {
  local session line command= a
  [ $# -ge 2 ] || usage
  session=$1
  shift
  check_session "$session"
  init_registry
  line=$(registry_get "$session")
  if [ -z "$line" ]; then
    echo "pw.sh: session $session was not opened through apogee-qa pw open" >&2
    exit 2
  fi
  registry_load "$line"
  # The command comes first: an option before it could take the next word as its value and hide
  # the real command from the checks below.
  command=$1
  case "$command" in
    -*) usage "the command comes first, its options after it: $command" ;;
  esac
  for a in "$@"; do
    case "$a" in
      -s | -s=* | --session | --session=*) usage "the session flag is set by the wrapper" ;;
    esac
  done
  case "$REFUSED_COMMANDS" in
    *" $command "*) usage "$command belongs to the session wrapper: use open, close or close-all" ;;
  esac
  case "$GUARDED_COMMANDS" in
    *" $command "*)
      collect_urls "$@"
      if [ ${#URLS[@]} -gt 0 ]; then
        guard "$REG_HOSTS" "${URLS[@]}" || exit $?
      fi
      ;;
  esac
  set_bin_cmd "$REG_KIND"
  exec "${BIN_CMD[@]}" -s="$session" "$@"
}

close_session() {
  local session=$1 line status=0
  line=$(registry_get "$session")
  if [ -z "$line" ]; then
    echo "pw.sh: session $session is not in the registry" >&2
    return 0
  fi
  registry_load "$line"
  set_bin_cmd "$REG_KIND"
  "${BIN_CMD[@]}" -s="$session" close || status=$?
  registry_drop "$session"
  return "$status"
}

cmd_close() {
  [ $# -eq 1 ] || usage
  check_session "$1"
  init_registry
  close_session "$1"
}

cmd_close_all() {
  local s
  [ $# -eq 0 ] || usage
  init_registry
  [ -f "$REGISTRY" ] || return 0
  for s in $(awk -F '\t' '{ print $1 }' "$REGISTRY"); do
    close_session "$s" || echo "pw.sh: closing session $s failed" >&2
  done
  rm -f "$REGISTRY"
}

write_fake() {
  cat >"$1" <<'EOF'
#!/bin/sh
tool=${0##*/}
{
  printf '%s' "$tool"
  for a in "$@"; do printf '\t%s' "$a"; done
  printf '\tOUT=%s\n' "${PLAYWRIGHT_MCP_OUTPUT_DIR:-}"
} >>"$FAKE_LOG"
if [ -n "${FAKE_FAIL_ON:-}" ]; then
  case " $* " in *" $FAKE_FAIL_ON "*) exit 3 ;; esac
fi
case "$tool" in
  npx)
    [ -n "${FAKE_PROJECT_VERSION:-}" ] || exit 1
    case "$*" in
      "--no-install playwright --version") echo "Version $FAKE_PROJECT_VERSION" ;;
      "--no-install playwright cli list --json") [ -n "${FAKE_PROJECT_CLI:-}" ] || exit 1; echo '[]' ;;
    esac
    ;;
  playwright-cli)
    [ "$*" != "--version" ] || echo "${FAKE_GLOBAL_VERSION:-0.1.25}"
    ;;
esac
EOF
  chmod +x "$1"
}

run_tests() {
  local REAL fails=0 n=0 PROJ LOG OUT ERR STATUS
  T=$(mktemp -d "${TMPDIR:-/tmp}/apogee-qa-pw-test.XXXXXX")
  trap 'rm -rf "$T"' EXIT
  REAL=$(cd "$T" && pwd -P)
  LOG=$T/calls.log
  write_fake "$T/fake.sh"
  unset FAKE_FAIL_ON FAKE_PROJECT_VERSION FAKE_PROJECT_CLI FAKE_GLOBAL_VERSION
  export FAKE_LOG=$LOG

  local name
  for name in none project global both; do
    mkdir "$T/path-$name"
    ln -s "$(command -v python3)" "$T/path-$name/python3"
  done
  ln -s ../fake.sh "$T/path-project/npx"
  ln -s ../fake.sh "$T/path-both/npx"
  ln -s ../fake.sh "$T/path-global/playwright-cli"
  ln -s ../fake.sh "$T/path-both/playwright-cli"

  check() { # <name> <command...>
    local label=$1
    shift
    if "$@"; then
      echo "ok   $label"
    else
      echo "FAIL $label"
      fails=$((fails + 1))
    fi
  }
  new_proj() {
    n=$((n + 1))
    mkdir "$T/p$n"
    PROJ=$(cd "$T/p$n" && pwd -P)
    : >"$LOG"
  }
  fakes() { # <project version or -> <1 when the project has the CLI>
    if [ "$1" = - ]; then unset FAKE_PROJECT_VERSION; else export FAKE_PROJECT_VERSION=$1; fi
    if [ "$2" = 1 ]; then export FAKE_PROJECT_CLI=1; else unset FAKE_PROJECT_CLI; fi
  }
  pw() { # <path name> <args...>: sets OUT, ERR and STATUS
    local p=$T/path-$1
    shift
    STATUS=0
    (cd "$PROJ" && env PATH="$p:/usr/bin:/bin" "$BASH" "$SELF" "$@") >"$T/out" 2>"$T/err" || STATUS=$?
    OUT=$(cat "$T/out")
    ERR=$(cat "$T/err")
  }
  calls() {
    tr '\t' ' ' <"$LOG" | grep -v -e ' list --json' -e ' --version' || true
  }
  last_call() {
    tail -n 1 "$LOG"
  }
  contains() { # <text> <fragment>
    case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac
  }
  registry() {
    cat "$PROJ/.playwright-cli/apogee-qa.sessions" 2>/dev/null || true
  }

  detect_case() { # <label> <path name> <project version> <cli> <stdout> <status> [stderr fragment]
    new_proj
    fakes "$3" "$4"
    export FAKE_GLOBAL_VERSION=0.1.25
    pw "$2" detect
    check "$1" test "$OUT|$STATUS" = "$5|$6"
    if [ $# -ge 7 ]; then
      check "$1: stderr names it" contains "$ERR" "$7"
    fi
  }
  detect_case "detect: project 1.65.2 wins over global" both 1.65.2 1 "project 1.65.2" 0
  detect_case "detect: project 1.63.0 plus global gives global" both 1.63.0 1 "global 0.1.25" 0
  detect_case "detect: project 1.63.0 alone, notes the set-* commands" project 1.63.0 1 "project 1.63.0" 0 "set-color-scheme"
  detect_case "detect: project 1.61.0 alone, notes find and --mobile" project 1.61.0 1 "project 1.61.0" 0 "find, open --mobile, open --device"
  detect_case "detect: project 1.58 without the CLI plus global gives global" both 1.58.0 0 "global 0.1.25" 0
  detect_case "detect: global only" global - 0 "global 0.1.25" 0
  detect_case "detect: nothing prints none and exits 1" none - 0 "none" 1 "npm install -D playwright@latest"
  detect_case "detect: nothing, stderr gives the global install" none - 0 "none" 1 "npm install -g @playwright/cli@latest"
  detect_case "detect: project 1.58 without the CLI alone is none" project 1.58.0 0 "none" 1

  new_proj
  fakes 1.65.2 1
  pw both open s1 https://example.com/ --out out
  check "open refuses a remote host with exit 1" test "$STATUS" -eq 1
  check "open refusal names the URL" contains "$ERR" "REFUSED https://example.com/"
  check "open refusal calls no binary" test ! -s "$LOG"
  check "open refusal writes no registry" test -z "$(registry)"

  pw both open s1 http://localhost:3000/ --out out
  check "open exits 0" test "$STATUS" -eq 0
  check "open passes the absolute output directory" test "$(calls)" = "npx --no-install playwright cli -s=s1 open http://localhost:3000/ OUT=$PROJ/out"
  check "open creates the output directory" test -d "$PROJ/out"
  check "open records the registry line" test "$(registry)" = "$(printf 's1\tproject\t')"

  new_proj
  fakes 1.65.2 1
  pw both open s1 https://example.com/ --out out --allow-host example.com --allow-host '*.example.org'
  check "open with --allow-host passes" test "$STATUS" -eq 0
  check "open records the allow hosts" test "$(registry)" = "$(printf 's1\tproject\texample.com,*.example.org')"
  pw both run s1 goto https://example.com/x
  check "run passes an allowed host of the session" test "$STATUS" -eq 0
  pw both run s1 goto https://other.com/
  check "run still refuses another host" test "$STATUS" -eq 1

  new_proj
  fakes 1.65.2 1
  pw both open s1 http://localhost:3000/ --out out --mobile --headed
  check "open --mobile --headed passes both flags" test "$(calls)" = "npx --no-install playwright cli -s=s1 open http://localhost:3000/ --mobile --headed OUT=$PROJ/out"
  pw both open s2 http://localhost:3000/ --out out --device "iPhone 15"
  check "open --device passes the name as one argument" test "$(last_call)" = "$(printf 'npx\t--no-install\tplaywright\tcli\t-s=s2\topen\thttp://localhost:3000/\t--device\tiPhone 15\tOUT=%s/out' "$PROJ")"
  : >"$LOG"
  pw both open s3 http://localhost:3000/ --out out --mobile --device "iPhone 15"
  check "open --mobile with --device exits 2" test "$STATUS" -eq 2
  check "open --mobile with --device calls nothing" test ! -s "$LOG"
  pw both open s3 http://localhost:3000/
  check "open without --out exits 2" test "$STATUS" -eq 2

  new_proj
  fakes 1.65.2 1
  pw both open s1 http://localhost:3000/ --out out --state missing.json
  check "open with a missing state file exits 2" test "$STATUS" -eq 2
  check "open with a missing state file calls nothing" test ! -s "$LOG"
  : >"$PROJ/auth.json"
  pw both open s1 http://localhost:3000/x --out out --state auth.json
  check "open with --state makes three calls in order" test "$(calls)" = "npx --no-install playwright cli -s=s1 open OUT=$PROJ/out
npx --no-install playwright cli -s=s1 state-load $PROJ/auth.json OUT=$PROJ/out
npx --no-install playwright cli -s=s1 goto http://localhost:3000/x OUT=$PROJ/out"
  check "open with --state records the line" test "$(registry)" = "$(printf 's1\tproject\t')"

  new_proj
  fakes 1.65.2 1
  : >"$PROJ/auth.json"
  FAKE_FAIL_ON=state-load pw both open s1 http://localhost:3000/ --out out --state auth.json
  check "a failing state-load exits with its status" test "$STATUS" -eq 3
  check "a failing state-load closes the session" contains "$(calls)" "-s=s1 close"
  check "a failing state-load drops the registry line" test -z "$(registry)"

  new_proj
  fakes 1.65.2 1
  FAKE_FAIL_ON=open pw both open s1 http://localhost:3000/ --out out
  check "a failing open exits with its status" test "$STATUS" -eq 3
  check "a failing open closes the session" contains "$(calls)" "-s=s1 close"
  check "a failing open drops the registry line" test -z "$(registry)"

  new_proj
  fakes 1.65.2 1
  pw both open s1 http://localhost:3000/ --out out
  : >"$LOG"
  pw both run s1 fill e3 'a b $(touch pwned)'
  check "run exits 0" test "$STATUS" -eq 0
  check "run keeps spaces and \$(...) untouched" test "$(last_call)" = "$(printf 'npx\t--no-install\tplaywright\tcli\t-s=s1\tfill\te3\ta b $(touch pwned)\tOUT=')"
  check "run did not run the substitution" test ! -e "$PROJ/pwned"
  check "run does not detect" test "$(wc -l <"$LOG" | tr -d ' ')" -eq 1

  new_proj
  fakes - 0
  pw global open g1 http://localhost:3000/ --out out
  check "open with only the global binary records global" test "$(registry)" = "$(printf 'g1\tglobal\t')"
  fakes 1.65.2 1
  pw both run g1 click e1
  check "run uses the global binary the session was opened with" test "$(last_call)" = "$(printf 'playwright-cli\t-s=g1\tclick\te1\tOUT=')"

  new_proj
  fakes 1.65.2 1
  pw both open s1 http://localhost:3000/ --out out
  : >"$LOG"
  for refused in close open attach detach close-all kill-all install install-browser delete-data; do
    pw both run s1 $refused
    check "run refuses $refused with exit 2" test "$STATUS" -eq 2
  done
  pw both run s1 --json close
  check "run refuses a command behind an option" test "$STATUS" -eq 2
  pw both run s1 --config c.json goto https://example.com
  check "run refuses an option before the command" test "$STATUS" -eq 2
  pw both run s1 -s=other snapshot
  check "run refuses a session flag" test "$STATUS" -eq 2
  check "run refusals call no binary" test ! -s "$LOG"

  pw both run s1 goto https://example.com
  check "run goto on a remote host exits 1" test "$STATUS" -eq 1
  pw both run s1 tab-new https://example.com
  check "run tab-new on a remote host exits 1" test "$STATUS" -eq 1
  check "run goto and tab-new refusals call no binary" test ! -s "$LOG"
  pw both run s1 goto http://localhost:3000/x
  check "run goto on a local host passes" test "$STATUS" -eq 0
  pw both run s1 fill e3 https://example.com
  check "run fill with a URL as text passes" test "$STATUS" -eq 0
  check "run fill passes the URL untouched" contains "$(last_call)" "$(printf 'fill\te3\thttps://example.com')"
  pw both run nope snapshot
  check "run on an unknown session exits 2" test "$STATUS" -eq 2
  check "run names the unknown session" contains "$ERR" "pw.sh: session nope was not opened through apogee-qa pw open"

  new_proj
  fakes 1.65.2 1
  pw both open s1 http://localhost:3000/ --out out
  pw both open s2 http://localhost:3000/ --out out
  pw both close s1
  check "close runs the binary's close" contains "$(calls)" "-s=s1 close"
  check "close removes only its line" test "$(registry)" = "$(printf 's2\tproject\t')"
  pw both close nope
  check "close of an unknown session exits 0" test "$STATUS" -eq 0
  check "close of an unknown session notes it on stderr" contains "$ERR" "nope"
  : >"$LOG"
  pw both close-all
  check "close-all exits 0" test "$STATUS" -eq 0
  check "close-all closes the remaining session" test "$(calls)" = "npx --no-install playwright cli -s=s2 close OUT="
  check "close-all removes the registry" test ! -e "$PROJ/.playwright-cli/apogee-qa.sessions"

  new_proj
  fakes 1.65.2 1
  pw both open s1 http://localhost:3000/ --out out
  pw both open s2 http://localhost:3000/ --out out
  : >"$LOG"
  pw both close-all
  check "close-all closes every session" test "$(calls | grep -c ' close ')" -eq 2

  new_proj
  pw both close-all
  check "close-all without a registry exits 0" test "$STATUS" -eq 0
  check "close-all without a registry calls nothing" test ! -s "$LOG"
  check "close-all without a registry creates nothing" test -z "$(ls -A "$PROJ")"

  new_proj
  git -C "$PROJ" init -q
  mkdir "$PROJ/sub"
  fakes 1.65.2 1
  (cd "$PROJ/sub" && env PATH="$T/path-both:/usr/bin:/bin" "$BASH" "$SELF" open s1 http://localhost:3000/ --out out) >/dev/null 2>&1 || true
  check "the registry sits at the git top level" test -f "$PROJ/.playwright-cli/apogee-qa.sessions"

  new_proj
  fakes 1.65.2 1
  for bad in '-x' 'a/b' '.hidden' 'a b' '../x'; do
    pw both open "$bad" http://localhost:3000/ --out out
    check "session name '$bad' exits 2" test "$STATUS" -eq 2
  done
  check "bad session names call no binary" test ! -s "$LOG"

  [ "$fails" -eq 0 ] || exit 1
}

[ $# -ge 1 ] || usage
cmd=$1
shift
case "$cmd" in
  --test) run_tests ;;
  detect) [ $# -eq 0 ] || usage; cmd_detect ;;
  open) cmd_open "$@" ;;
  run) cmd_run "$@" ;;
  close) cmd_close "$@" ;;
  close-all) cmd_close_all "$@" ;;
  *) usage ;;
esac

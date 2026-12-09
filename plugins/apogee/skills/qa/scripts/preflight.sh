#!/usr/bin/env bash
# preflight.sh: before a QA run starts its own dev server, find out who already holds the port.
#
# Usage: preflight.sh <url> <project-root>
#        preflight.sh --test
#
# Takes the TCP port from the URL (80 for http, 443 for https when it names none), finds the
# process listening on it and that process's working directory. Prints one line:
#   FREE                    nothing listens on the port
#   OURS <pid> <cwd>        the listener runs inside the project root (compared as real paths)
#   FOREIGN <pid> <cwd>     any other listener; <cwd> is "unknown" when it could not be read,
#                           and <pid> too when the port answers but lsof shows no listener
#                           (another user's process, a container's forwarded port)
# Exit 0 for all three, 2 for bad arguments, 127 when lsof is not installed.
set -euo pipefail

usage() {
  echo "Usage: preflight.sh <url> <project-root>" >&2
  exit 2
}

port_of() {
  local url=$1 scheme rest hostport port
  case "$url" in
    http://*) scheme=http ;;
    https://*) scheme=https ;;
    *) return 1 ;;
  esac
  rest=${url#*://}
  hostport=${rest%%[/?#]*}
  hostport=${hostport##*@}
  case "$hostport" in
    \[*\]) port= ;;
    \[*\]:*) port=${hostport##*]:} ;;
    *:*) port=${hostport##*:} ;;
    *) port= ;;
  esac
  if [ -z "$port" ]; then
    [ "$scheme" = http ] && port=80 || port=443
  fi
  case "$port" in
    '' | *[!0-9]*) return 1 ;;
  esac
  echo "$port"
}

real_dir() {
  (cd "$1" 2>/dev/null && pwd -P)
}

# True when something accepts a TCP connection on the loopback port.
port_answers() {
  local port=$1 host
  for host in 127.0.0.1 ::1; do
    if (exec 3<>"/dev/tcp/$host/$port") 2>/dev/null; then
      return 0
    fi
  done
  return 1
}

classify() {
  local port=$1 root=$2 pids pid cwd real
  pids=$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null || true)
  pid=${pids%%$'\n'*}
  if [ -z "$pid" ]; then
    # lsof lists only this user's processes: a port it calls free may still be taken.
    if port_answers "$port"; then
      echo "FOREIGN unknown unknown"
    else
      echo FREE
    fi
    return
  fi
  cwd=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1 || true)
  if [ -z "$cwd" ]; then
    echo "FOREIGN $pid unknown"
    return
  fi
  real=$(real_dir "$cwd" || echo "$cwd")
  root=${root%/}
  case "$real" in
    "$root" | "$root"/*) echo "OURS $pid $cwd" ;;
    *) echo "FOREIGN $pid $cwd" ;;
  esac
}

free_port() {
  python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

run_test() {
  local self here repo scratch ours other port server_pid="" out failed=0
  self=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/$(basename "${BASH_SOURCE[0]}")
  here=$(dirname "$self")
  repo=$(cd "$here/../../../../.." && pwd -P)
  scratch="$repo/.scratch"
  ours="$scratch/apogee-qa-preflight-ours"
  other="$scratch/apogee-qa-preflight-other"

  cleanup() {
    [ -z "$server_pid" ] || kill "$server_pid" 2>/dev/null || true
    rmdir "$ours" "$other" 2>/dev/null || true
  }
  trap cleanup EXIT

  expect() {
    local label=$1 want=$2 got=$3
    case "$got" in
      "$want"*) echo "ok   $label: $got" ;;
      *) echo "FAIL $label: got '$got', want '$want...'"; failed=1 ;;
    esac
  }

  port=$(free_port)
  expect "free port" FREE "$("$self" "http://localhost:$port/" "$repo")"

  mkdir -p "$scratch"
  mkdir "$ours" "$other"
  port=$(free_port)
  (cd "$ours" && exec python3 -m http.server "$port" --bind 127.0.0.1 >/dev/null 2>&1) &
  server_pid=$!
  local i
  for i in $(seq 1 50); do
    [ -n "$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null || true)" ] && break
    sleep 0.1
  done

  out=$("$self" "http://127.0.0.1:$port" "$ours")
  expect "listener inside the root" "OURS $server_pid " "$out"
  out=$("$self" "http://127.0.0.1:$port/path?q=1" "$other")
  expect "listener outside the root" "FOREIGN $server_pid " "$out"

  exit "$failed"
}

if [ "${1:-}" = --test ]; then
  command -v lsof >/dev/null 2>&1 || { echo "preflight.sh: lsof is not installed" >&2; exit 127; }
  run_test
fi

[ $# -eq 2 ] || usage
port=$(port_of "$1") || usage
[ -d "$2" ] || usage
command -v lsof >/dev/null 2>&1 || { echo "preflight.sh: lsof is not installed" >&2; exit 127; }
classify "$port" "$(real_dir "$2")"

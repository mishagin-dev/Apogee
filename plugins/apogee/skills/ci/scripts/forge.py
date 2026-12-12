#!/usr/bin/env python3
"""forge: read the CI of the project's forge, the same way on GitHub, GitLab, Gitea and Forgejo.

Usage: forge.py detect
       forge.py status [<ref>]
       forge.py wait <ref> [--timeout SECONDS] [--interval SECONDS] [--grace SECONDS]
       forge.py logs <run-id> [--lines N]
       forge.py --test

Run from inside the repository. Every command prints one JSON object and exits 0: what CI says
is in the fields, so a red CI is never mistaken for a broken script. A missing CLI, a missing
token or an unreachable host gives `"ok": false`, `"state": "unknown"` and a one-line `reason`.

  detect  the forge of the `origin` remote: known hosts by name, self-hosted ones by anonymous
          probes; the CI files present; whether the CLI or the token needed to read runs is there
  status  the runs for the commit <ref> points at (a branch, a tag or a SHA; HEAD by default),
          the latest per workflow and event, and their combined `state`:
          success | failure | pending | blocked | cancelled | none | unknown
  wait    polls `status` until the state is final or the timeout passes. `failure` returns at
          once; any other final state, and `none`, only after the grace period, since the runs
          of a push (a tag's release run among them) appear some seconds apart
  logs    the tail of the log of each failed job of a run

GitHub reads through `gh`, GitLab through `glab`, Gitea and Forgejo through their REST API with
FORGEJO_TOKEN or GITEA_TOKEN when set, anonymously otherwise. Nothing here writes to the forge.
Local settings, all optional: APOGEE_FORGE=<github|gitlab|gitea|forgejo> names the forge;
`git config apogee.forgeurl <url>` gives the web address when the remote's does not reach it (an
SSH alias, another port); `git config apogee.forge` caches a probed forge with its host.
Exit 2 only on bad usage.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

KNOWN_HOSTS = {
    "github.com": "github",
    "gitlab.com": "gitlab",
    "codeberg.org": "forgejo",
    "code.forgejo.org": "forgejo",
    "gitea.com": "gitea",
}
HOST_ALIASES = {"ssh.github.com": "github.com", "altssh.gitlab.com": "gitlab.com"}
FORGES = ("github", "gitlab", "gitea", "forgejo")
CI_PATHS = (".github/workflows", ".gitlab-ci.yml", ".gitea/workflows", ".forgejo/workflows")
TOKEN_VARS = {"forgejo": ("FORGEJO_TOKEN", "GITEA_TOKEN"), "gitea": ("GITEA_TOKEN", "FORGEJO_TOKEN")}
HTTP_TIMEOUT = 15
PROBE_TIMEOUT = 6
CLI_TIMEOUT = 120

# Each forge's run states mapped onto the shared set. A state not listed counts as pending:
# a new state name is far more often an intermediate one than a final one.
FINAL_STATES = ("success", "failure", "blocked", "cancelled")
ACTIONS_CONCLUSION = {
    "success": "success", "neutral": "success", "skipped": "success",
    "failure": "failure", "timed_out": "failure", "startup_failure": "failure",
    "cancelled": "cancelled", "stale": "cancelled", "action_required": "blocked",
}
GITLAB_STATUS = {
    "success": "success", "skipped": "success", "failed": "failure",
    "canceled": "cancelled", "canceling": "cancelled", "manual": "blocked",
}
FORGEJO_STATUS = {
    "success": "success", "skipped": "success", "failure": "failure",
    "cancelled": "cancelled", "blocked": "blocked",
}
COMMIT_STATUS = {
    "success": "success", "warning": "success", "skipped": "success",
    "failure": "failure", "error": "failure",
}


class ForgeError(Exception):
    """A read that could not be done: the reason goes into the JSON as is."""


# --- the repository -------------------------------------------------------------------------

def git(*args: str) -> Optional[str]:
    try:
        out = subprocess.run(["git", *args], capture_output=True, text=True, errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def parse_remote(url: str) -> Optional[Dict[str, str]]:
    """host, web base URL and repository path of a remote: https, http, ssh:// or `user@host:path`.

    An http(s) remote keeps its scheme and port in the base; an SSH one gets https on the
    default port, which is right for every hosted forge and most self-hosted ones.
    """
    url = url.strip()
    m = re.match(r"^([a-z][a-z0-9+.-]*)://(?:[^@/]+@)?([^/:]+)(?::(\d+))?/(.+)$", url)
    if m:
        scheme, host, port, path = m.group(1), m.group(2).lower(), m.group(3), m.group(4)
    else:
        m = re.match(r"^(?:[^@/]+@)?([^/:]+):(?!\d+/)(.+)$", url)
        if not m:
            return None
        scheme, host, port, path = "ssh", m.group(1).lower(), None, m.group(2)
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if "/" not in path:
        return None
    host = HOST_ALIASES.get(host, host)
    if scheme in ("http", "https"):
        base = f"{scheme}://{host}" + (f":{port}" if port else "")
    else:
        base = f"https://{host}"
    return {"host": host, "base": base, "repo": path}


def resolve_sha(ref: str) -> Optional[str]:
    for candidate in (ref, f"origin/{ref}"):
        sha = git("rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}")
        if sha:
            return sha
    return ref.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", ref) else None


def ci_files(root: str) -> List[str]:
    found = []
    for rel in CI_PATHS:
        path = os.path.join(root, rel)
        if os.path.isfile(path):
            found.append(rel)
        elif os.path.isdir(path):
            found += sorted(f"{rel}/{n}" for n in os.listdir(path) if n.endswith((".yml", ".yaml")))
    return found


def token_for(forge: str) -> Optional[str]:
    for var in TOKEN_VARS.get(forge, ()):
        if os.environ.get(var):
            return os.environ[var]
    return None


# --- detection ------------------------------------------------------------------------------

Probe = Callable[[str], Tuple[int, Dict[str, str], str]]


def http_probe(url: str) -> Tuple[int, Dict[str, str], str]:
    req = urllib.request.Request(url, headers={"User-Agent": "apogee-forge"})
    try:
        with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT) as resp:
            body = resp.read(4096).decode("utf-8", "replace")
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, body
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, ""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}, ""


def probe_forge(base: str, probe: Probe) -> Optional[str]:
    """The flavour of a self-hosted forge, from anonymous requests; None when nothing answers."""
    code, _, _ = probe(f"{base}/api/forgejo/v1/version")
    if code == 200:
        return "forgejo"
    code, _, body = probe(f"{base}/api/v1/version")
    if code == 200:
        try:
            version = str(json.loads(body).get("version", ""))
        except (ValueError, AttributeError):
            version = ""
        if version:
            return "forgejo" if "+gitea-" in version else "gitea"
    code, headers, _ = probe(f"{base}/api/v4/version")
    if "x-gitlab-meta" in headers or (code == 401 and "gitlab" in headers.get("www-authenticate", "").lower()):
        return "gitlab"
    code, _, body = probe(f"{base}/api/v3/meta")
    if code == 200 and "verifiable_password_authentication" in body:
        return "github"
    return None


def forge_of(host: str, base: str, probe: Probe, config: Callable[..., Optional[str]] = git) -> Optional[str]:
    env = os.environ.get("APOGEE_FORGE", "").strip().lower()
    if env in FORGES:
        return env
    if host in KNOWN_HOSTS:
        return KNOWN_HOSTS[host]
    cached = (config("config", "--get", "apogee.forge") or "").split()
    if len(cached) == 2 and cached[0] in FORGES and cached[1] == host:
        return cached[0]
    found = probe_forge(base, probe)
    if found:
        config("config", "apogee.forge", f"{found} {host}")
    return found


# --- what a forge answers, as shared runs ---------------------------------------------------

def run(rid: Any, name: str, state: str, url: str, key: str) -> Dict[str, Any]:
    return {"id": None if rid is None else str(rid), "name": name, "state": state, "url": url, "key": key}


def actions_state(status: str, conclusion: Optional[str]) -> str:
    """GitHub and Gitea: a run is `completed` with a conclusion, or still on its way."""
    if status == "completed":
        return ACTIONS_CONCLUSION.get(conclusion or "", "failure")
    return "blocked" if status == "waiting" else "pending"


def items(data: Any, key: Optional[str] = None) -> List[Dict[str, Any]]:
    """The list a forge returned, or under `key` of the object it returned; [] for anything else."""
    if key and isinstance(data, dict):
        data = data.get(key)
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def github_runs(data: Any) -> List[Dict[str, Any]]:
    out = []
    for it in items(data):
        name = it.get("workflowName") or it.get("name") or ""
        out.append(run(it.get("databaseId"), name, actions_state(it.get("status", ""), it.get("conclusion")),
                       it.get("url", ""), f"{name}/{it.get('event', '')}"))
    return out


def gitea_runs(data: Any) -> List[Dict[str, Any]]:
    out = []
    for it in items(data, "workflow_runs"):
        name = it.get("display_title") or it.get("path") or ""
        out.append(run(it.get("id"), name, actions_state(it.get("status", ""), it.get("conclusion")),
                       it.get("html_url", ""), f"{it.get('path', '')}/{it.get('event', '')}"))
    return out


def gitlab_runs(data: Any) -> List[Dict[str, Any]]:
    return [
        run(it.get("id"), f"pipeline {it.get('ref', '')} ({it.get('source', '')})",
            GITLAB_STATUS.get(it.get("status", ""), "pending"), it.get("web_url", ""),
            f"{it.get('ref', '')}/{it.get('source', '')}")
        for it in items(data)
    ]


def forgejo_runs(data: Any) -> List[Dict[str, Any]]:
    return [
        run(it.get("id"), it.get("workflow_id") or it.get("title") or "",
            FORGEJO_STATUS.get(it.get("status", ""), "pending"), it.get("html_url", ""),
            f"{it.get('workflow_id', '')}/{it.get('event', '')}")
        for it in items(data, "workflow_runs")
    ]


def commit_status_runs(data: Any) -> List[Dict[str, Any]]:
    """Commit statuses of Gitea and Forgejo: each one names its state in `status`, not `state`."""
    return [
        run(None, s.get("context", ""), COMMIT_STATUS.get(s.get("status") or s.get("state") or "", "pending"),
            s.get("target_url", ""), s.get("context", ""))
        for s in items(data, "statuses")
    ]


def latest(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One run per workflow and event: the forges list newest first, a rerun replaces the old."""
    seen, out = set(), []
    for r in runs:
        if r["key"] not in seen:
            seen.add(r["key"])
            out.append(r)
    return out


def combined(runs: List[Dict[str, Any]]) -> str:
    states = {r["state"] for r in runs}
    for state in ("failure", "pending", "blocked", "cancelled", "success"):
        if state in states:
            return state
    return "none"


# --- reading a forge ------------------------------------------------------------------------

def tool(cmd: List[str], name: str, host: str) -> str:
    if not shutil.which(cmd[0]):
        raise ForgeError(f"{name} not installed")
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=CLI_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ForgeError(f"{name} timed out") from None
    except OSError as err:
        raise ForgeError(f"{name}: {err}") from None
    if out.returncode != 0:
        msg = (out.stderr or out.stdout).strip().splitlines()
        text = msg[-1] if msg else f"exit {out.returncode}"
        if out.returncode == 4 or re.search(r"auth|log ?in|401|403", text, re.I):
            raise ForgeError(f"{name}: not authenticated for {host}")
        raise ForgeError(f"{name}: {text[:200]}")
    return out.stdout


def tool_json(cmd: List[str], name: str, host: str) -> Any:
    try:
        return json.loads(tool(cmd, name, host) or "null")
    except ValueError:
        raise ForgeError(f"{name}: unreadable JSON") from None


def api(base: str, path: str, forge: str, raw: bool = False) -> Any:
    headers = {"User-Agent": "apogee-forge", "Accept": "application/json"}
    tok = token_for(forge)
    if tok:
        headers["Authorization"] = f"token {tok}"
    req = urllib.request.Request(f"{base}/api/v1/{path}", headers=headers)
    where = path.split("?")[0]
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        if not tok and err.code in (401, 403, 404):
            raise ForgeError(f"{forge}: {err.code} on {where} without a token; set {TOKEN_VARS[forge][0]}") from None
        if err.code in (401, 403):
            raise ForgeError(f"{forge}: token refused ({err.code})") from None
        raise ForgeError(f"{forge}: HTTP {err.code} on {where}") from None
    except (urllib.error.URLError, OSError) as err:
        raise ForgeError(f"{forge}: {base} unreachable ({err})") from None
    if raw:
        return body
    try:
        return json.loads(body)
    except ValueError:
        raise ForgeError(f"{forge}: unreadable JSON from {where}") from None


def gh_repo(info: Dict[str, str]) -> str:
    return f"{info['host']}/{info['repo']}"


def read_runs(info: Dict[str, str], sha: str) -> List[Dict[str, Any]]:
    forge, host, base, repo = info["forge"], info["host"], info["base"], info["repo"]
    if forge == "github":
        return github_runs(tool_json(["gh", "run", "list", "-R", gh_repo(info), "--commit", sha, "--limit", "50",
                                      "--json", "databaseId,name,workflowName,status,conclusion,url,event"], "gh", host))
    if forge == "gitlab":
        return gitlab_runs(tool_json(["glab", "api", f"projects/:id/pipelines?sha={sha}&per_page=50"], "glab", host))
    runs_path = f"repos/{repo}/actions/runs?head_sha={sha}&limit=50"
    status_path = f"repos/{repo}/commits/{sha}/status"
    if forge == "forgejo":
        try:
            return forgejo_runs(api(base, runs_path, forge))
        except ForgeError:
            return commit_status_runs(api(base, status_path, forge))
    if token_for("gitea"):
        try:
            return gitea_runs(api(base, runs_path, forge))
        except ForgeError:
            pass
    return commit_status_runs(api(base, status_path, forge))


def tail(text: str, lines: int) -> str:
    return "\n".join(text.rstrip("\n").splitlines()[-lines:])


def read_logs(info: Dict[str, str], run_id: str, lines: int) -> List[Dict[str, Any]]:
    forge, host, base, repo = info["forge"], info["host"], info["base"], info["repo"]
    if forge == "github":
        data = tool_json(["gh", "run", "view", run_id, "-R", gh_repo(info), "--json", "jobs"], "gh", host)
        failed_jobs = [j for j in items(data, "jobs") if ACTIONS_CONCLUSION.get(j.get("conclusion") or "") == "failure"]
        return [{"id": str(j.get("databaseId")), "name": j.get("name", ""), "url": j.get("url", ""),
                 "log": tail(tool(["gh", "run", "view", "-R", gh_repo(info), "--job", str(j.get("databaseId")),
                                   "--log-failed"], "gh", host), lines)}
                for j in failed_jobs]
    if forge == "gitlab":
        jobs = items(tool_json(["glab", "api", f"projects/:id/pipelines/{run_id}/jobs?scope[]=failed&per_page=50"], "glab", host))
        return [{"id": str(j.get("id")), "name": j.get("name", ""), "url": j.get("web_url", ""),
                 "log": tail(tool(["glab", "api", f"projects/:id/jobs/{j.get('id')}/trace"], "glab", host), lines)}
                for j in jobs]
    data = api(base, f"repos/{repo}/actions/runs/{run_id}/jobs", forge)
    jobs = items(data, "jobs") or items(data)
    failed_jobs = [j for j in jobs if (j.get("conclusion") or j.get("status")) == "failure"]
    return [{"id": str(j.get("id")), "name": j.get("name", ""), "url": j.get("html_url", ""),
             "log": tail(api(base, f"repos/{repo}/actions/jobs/{j.get('id')}/logs", forge, raw=True), lines)}
            for j in failed_jobs]


# --- commands -------------------------------------------------------------------------------

def where() -> Dict[str, str]:
    url = git("remote", "get-url", "origin")
    if not url:
        raise ForgeError("no origin remote")
    info = parse_remote(url)
    if not info:
        raise ForgeError("origin URL not understood")
    override = (git("config", "--get", "apogee.forgeurl") or "").rstrip("/")
    if override:
        parsed = urllib.parse.urlparse(override)
        if not parsed.hostname:
            raise ForgeError("apogee.forgeurl is not a URL")
        info["base"], info["host"] = override, parsed.hostname.lower()
    forge = forge_of(info["host"], info["base"], http_probe)
    if not forge:
        raise ForgeError(f"forge of {info['host']} not recognised; set APOGEE_FORGE or apogee.forgeurl")
    info["forge"] = forge
    return info


def access(forge: str, host: str) -> Dict[str, Any]:
    if forge in ("github", "gitlab"):
        cli = "gh" if forge == "github" else "glab"
        if not shutil.which(cli):
            return {"reader": cli, "ready": False, "note": f"{cli} not installed"}
        try:
            ok = subprocess.run([cli, "auth", "status", "--hostname", host], capture_output=True,
                                timeout=30).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return {"reader": cli, "ready": False, "note": f"{cli} auth status did not answer"}
        return {"reader": cli, "ready": ok, "note": None if ok else f"{cli} auth login --hostname {host}"}
    tok = token_for(forge)
    return {"reader": "rest", "ready": True,
            "note": None if tok else f"anonymous: public repositories only; {TOKEN_VARS[forge][0]} for private ones"}


def base_fields(info: Dict[str, str]) -> Dict[str, Any]:
    return {"ok": True, "forge": info["forge"], "host": info["host"], "repo": info["repo"], "reason": None}


def failed(reason: str) -> Dict[str, Any]:
    return {"ok": False, "state": "unknown", "reason": reason}


def cmd_detect() -> Dict[str, Any]:
    info = where()
    root = git("rev-parse", "--show-toplevel") or "."
    return {**base_fields(info), "ci_files": ci_files(root), **access(info["forge"], info["host"])}


def cmd_status(ref: str) -> Dict[str, Any]:
    info = where()
    sha = resolve_sha(ref)
    if not sha:
        return {**base_fields(info), **failed(f"{ref} does not name a commit here"), "ref": ref}
    runs = latest(read_runs(info, sha))
    for r in runs:
        del r["key"]
    return {**base_fields(info), "ref": ref, "sha": sha, "state": combined(runs), "runs": runs}


# A read that fails for a reason a retry cannot change ends a wait at once; any other (a timeout,
# a TLS or connection error, a 5xx) is retried a few polls before the wait gives up.
LASTING_FAILURE = re.compile(r"not installed|not authenticated|token|not recognised|no origin|"
                             r"not understood|not a URL|does not name|internal error")
WAIT_RETRIES = 3


def cmd_wait(ref: str, timeout: int, interval: int, grace: int,
             status: Callable[[str], Dict[str, Any]] = cmd_status,
             sleep: Callable[[float], None] = time.sleep,
             clock: Callable[[], float] = time.monotonic) -> Dict[str, Any]:
    start, failures = clock(), 0
    while True:
        result = status(ref)
        elapsed = clock() - start
        state = result.get("state")
        settled = elapsed >= grace
        if not result.get("ok"):
            failures += 1
            if failures >= WAIT_RETRIES or LASTING_FAILURE.search(result.get("reason") or "") or elapsed >= timeout:
                return result
            sleep(interval)
            continue
        failures = 0
        if state == "failure" or (settled and (state in FINAL_STATES or state == "none")):
            return result
        if elapsed >= timeout:
            result["reason"] = f"still {state} after {timeout}s"
            return result
        sleep(interval)


def cmd_logs(run_id: str, lines: int) -> Dict[str, Any]:
    info = where()
    return {**base_fields(info), "run": run_id, "jobs": read_logs(info, run_id, lines)}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="forge.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect")
    s = sub.add_parser("status")
    s.add_argument("ref", nargs="?", default="HEAD")
    w = sub.add_parser("wait")
    w.add_argument("ref")
    # Under the 30-minute default limit of a background Bash job, with room for the last poll.
    w.add_argument("--timeout", type=int, default=1500)
    w.add_argument("--interval", type=int, default=20)
    w.add_argument("--grace", type=int, default=120)
    lg = sub.add_parser("logs")
    lg.add_argument("run")
    lg.add_argument("--lines", type=int, default=150)
    return p


def dispatch(args: argparse.Namespace) -> Dict[str, Any]:
    if args.cmd == "detect":
        return cmd_detect()
    if args.cmd == "status":
        return cmd_status(args.ref)
    if args.cmd == "wait":
        return cmd_wait(args.ref, args.timeout, args.interval, args.grace)
    return cmd_logs(args.run, args.lines)


def main(argv: List[str], run_command: Callable[[argparse.Namespace], Dict[str, Any]] = dispatch) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run_command(args)
    except ForgeError as err:
        result = failed(str(err))
    except Exception as err:  # the contract is one JSON line and exit 0, whatever broke inside
        result = failed(f"internal error: {type(err).__name__}: {err}")
    print(json.dumps(result, ensure_ascii=False))
    return 0


# --- self-test ------------------------------------------------------------------------------

def selftest() -> int:
    checks = 0

    def eq(got: Any, want: Any, what: str) -> None:
        nonlocal checks
        checks += 1
        if got != want:
            raise AssertionError(f"{what}: got {got!r}, want {want!r}")

    # Remotes.
    eq(parse_remote("git@github.com:me/app.git"), {"host": "github.com", "base": "https://github.com", "repo": "me/app"}, "scp remote")
    eq(parse_remote("https://gitlab.example.org/group/sub/app.git")["repo"], "group/sub/app", "nested group")
    eq(parse_remote("ssh://git@git.example.org:2222/me/app.git")["base"], "https://git.example.org", "ssh port is not the web port")
    eq(parse_remote("http://gitea.lan:3000/me/app.git")["base"], "http://gitea.lan:3000", "http with port")
    eq(parse_remote("ssh://git@ssh.github.com:443/me/app")["host"], "github.com", "github ssh alias")
    eq(parse_remote("https://user@codeberg.org/me/app")["host"], "codeberg.org", "https with user")
    eq(parse_remote("/srv/git/app.git"), None, "local path")

    # Probes and the per-host cache.
    def fake(answers: Dict[str, Tuple[int, Dict[str, str], str]]) -> Probe:
        return lambda url: answers.get(url, (404, {}, ""))

    b = "https://git.example.org"
    eq(probe_forge(b, fake({f"{b}/api/forgejo/v1/version": (200, {}, '{"version":"17.0.3"}')})), "forgejo", "forgejo probe")
    eq(probe_forge(b, fake({f"{b}/api/v1/version": (200, {}, '{"version":"28.0.1"}')})), "gitea", "gitea probe")
    eq(probe_forge(b, fake({f"{b}/api/v1/version": (200, {}, '{"version":"11.0.0+gitea-1.22.0"}')})), "forgejo", "forgejo by suffix")
    eq(probe_forge(b, fake({f"{b}/api/v4/version": (401, {"x-gitlab-meta": "{}"}, "")})), "gitlab", "gitlab probe")
    eq(probe_forge(b, fake({f"{b}/api/v3/meta": (200, {}, '{"verifiable_password_authentication":true}')})), "github", "ghes probe")
    eq(probe_forge(b, fake({})), None, "nothing answers")

    store: Dict[str, str] = {"apogee.forge": "gitlab old.example.org"}

    def config(*args: str) -> Optional[str]:
        if args[1] == "--get":
            return store.get(args[2])
        store[args[1]] = args[2]
        return ""

    gitea_probe = fake({f"{b}/api/v1/version": (200, {}, '{"version":"28.0.1"}')})
    saved_env = os.environ.pop("APOGEE_FORGE", None)
    try:
        eq(forge_of("git.example.org", b, gitea_probe, config), "gitea", "cache of another host is ignored")
        eq(store["apogee.forge"], "gitea git.example.org", "cache keeps the host")
        eq(forge_of("git.example.org", b, fake({}), config), "gitea", "cache of this host is used")
    finally:
        if saved_env is not None:
            os.environ["APOGEE_FORGE"] = saved_env

    # States.
    gh = github_runs([
        {"databaseId": 3, "workflowName": "CI", "status": "completed", "conclusion": "failure", "url": "u3", "event": "push"},
        {"databaseId": 2, "workflowName": "CI", "status": "completed", "conclusion": "success", "url": "u2", "event": "push"},
        {"databaseId": 1, "workflowName": "Release", "status": "in_progress", "conclusion": "", "url": "u1", "event": "push"},
    ])
    eq([r["id"] for r in latest(gh)], ["3", "1"], "latest run per workflow")
    eq(combined(latest(gh)), "failure", "failure wins")
    eq(combined(github_runs([{"databaseId": 1, "workflowName": "CI", "status": "queued"}])), "pending", "queued is pending")
    eq(combined(github_runs([{"databaseId": 1, "workflowName": "CI", "status": "waiting"}])), "blocked", "waiting for approval")
    eq(combined(github_runs([{"databaseId": 1, "workflowName": "CI", "status": "completed", "conclusion": "skipped"}])), "success", "skipped passes")
    eq(github_runs({"message": "not a list"}), [], "unexpected shape")
    eq(combined([]), "none", "no runs")

    gl = gitlab_runs([{"id": 9, "status": "manual", "ref": "1.2.0", "source": "push", "web_url": "w"},
                      {"id": 8, "status": "success", "ref": "develop", "source": "push", "web_url": "w"}])
    eq(combined(gl), "blocked", "gitlab manual blocks")
    eq(gitlab_runs([{"id": 1, "status": "waiting_for_resource"}])[0]["state"], "pending", "gitlab waiting")
    eq(gitlab_runs([{"id": 1, "status": "failed"}])[0]["state"], "failure", "gitlab failed")

    fj = forgejo_runs({"workflow_runs": [
        {"id": 204848, "status": "success", "workflow_id": "test.yml", "event": "push", "html_url": "h"},
        {"id": 204840, "status": "running", "workflow_id": "lint.yml", "event": "push", "html_url": "h"}], "total_count": 2})
    eq(combined(fj), "pending", "forgejo running")
    eq(gitea_runs({"workflow_runs": [{"id": 5, "status": "completed", "conclusion": "cancelled", "path": "ci.yml"}]})[0]["state"],
       "cancelled", "gitea cancelled")

    cs = commit_status_runs({"state": "failure", "statuses": [
        {"context": "ci / test (push)", "status": "error", "target_url": "t"},
        {"context": "ci / lint (push)", "status": "success", "target_url": "t"}]})
    eq(combined(cs), "failure", "commit status error fails")
    eq(commit_status_runs({"statuses": None}), [], "no statuses")
    eq(tail("a\nb\nc\n", 2), "b\nc", "tail")

    # Readers, with the forge calls replaced.
    calls: List[str] = []
    real = {name: globals()[name] for name in ("api", "tool", "tool_json")}

    def fake_api(base: str, path: str, forge: str, raw: bool = False) -> Any:
        calls.append(path)
        if "actions/runs?" in path:
            raise ForgeError("runs refused")
        if path.endswith("/status"):
            return {"statuses": [{"context": "ci", "status": "success"}]}
        if path.endswith("/jobs"):
            return [{"id": 1, "name": "test", "status": "failure"}, {"id": 2, "name": "lint", "status": "success"}]
        return "line 1\nline 2\nerror here\n"

    info = {"forge": "forgejo", "host": "git.example.org", "base": b, "repo": "me/app"}
    saved_tokens = {v: os.environ.pop(v) for v in ("FORGEJO_TOKEN", "GITEA_TOKEN") if v in os.environ}
    try:
        globals()["api"] = fake_api
        eq(combined(read_runs(info, "abc")), "success", "forgejo falls back to the commit status")
        calls.clear()
        eq(combined(read_runs({**info, "forge": "gitea"}, "abc")), "success", "gitea without a token")
        eq([c for c in calls if "actions/runs" in c], [], "gitea without a token skips the runs API")
        logs = read_logs(info, "7", 1)
        eq([(j["name"], j["log"]) for j in logs], [("test", "error here")], "failed jobs only, tailed")

        def fake_tool_json(cmd: List[str], name: str, host: str) -> Any:
            return {"jobs": [{"databaseId": 11, "name": "lint", "conclusion": "failure", "url": "l"},
                             {"databaseId": 12, "name": "test", "conclusion": "success", "url": "t"}]}

        globals()["tool_json"] = fake_tool_json
        globals()["tool"] = lambda cmd, name, host: f"log of job {cmd[cmd.index('--job') + 1]}\n"
        logs = read_logs({**info, "forge": "github", "host": "github.com"}, "5", 5)
        eq([(j["id"], j["log"]) for j in logs], [("11", "log of job 11")], "github logs per failed job")
    finally:
        globals().update(real)
        os.environ.update(saved_tokens)

    # wait.
    clock = iter([0, 10, 20, 130, 140]).__next__
    states = iter(["none", "pending", "success", "success"])
    got = cmd_wait("develop", 1500, 1, 120, lambda r: {"ok": True, "state": next(states)}, lambda s: None, clock)
    eq(got["state"], "success", "success counts after the grace period")
    clock = iter([0, 0, 15]).__next__
    states = iter(["pending", "failure"])
    got = cmd_wait("develop", 1500, 1, 120, lambda r: {"ok": True, "state": next(states)}, lambda s: None, clock)
    eq(got["state"], "failure", "failure returns at once")
    clock = iter([0, 0, 130]).__next__
    got = cmd_wait("develop", 1500, 1, 120, lambda r: {"ok": True, "state": "none"}, lambda s: None, clock)
    eq(got["state"], "none", "none after grace")
    clock = iter([0, 0, 50]).__next__
    got = cmd_wait("develop", 40, 1, 10, lambda r: {"ok": True, "state": "pending"}, lambda s: None, clock)
    eq((got["state"], bool(got["reason"])), ("pending", True), "wait timeout")
    got = cmd_wait("develop", 40, 1, 10, lambda r: failed("gh not installed"), lambda s: None, iter([0, 0]).__next__)
    eq((got["ok"], got["state"]), (False, "unknown"), "fail open")
    answers = iter([failed("gh: TLS handshake timeout"), {"ok": True, "state": "success"}])
    got = cmd_wait("develop", 1500, 1, 0, lambda r: next(answers), lambda s: None, iter([0, 1, 2]).__next__)
    eq(got["state"], "success", "a passing network error is retried")
    got = cmd_wait("develop", 1500, 1, 0, lambda r: failed("gitea: host unreachable"), lambda s: None,
                   iter(range(10)).__next__)
    eq(got["ok"], False, "a lasting network error ends the wait after its retries")

    # The contract: one JSON line and exit 0, even when something unexpected breaks.
    import contextlib
    import io

    def broken(args: argparse.Namespace) -> Dict[str, Any]:
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad byte")

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["status"], broken)
    printed = json.loads(out.getvalue())
    eq((code, printed["ok"], printed["state"]), (0, False, "unknown"), "unexpected error stays exit 0")

    print(f"forge.py: {checks} checks passed")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(selftest())
    sys.exit(main(sys.argv[1:]))

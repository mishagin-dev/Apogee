#!/usr/bin/env python3
"""forge: read the CI of the project's forge, the same way on GitHub, GitLab, Gitea and Forgejo.

Usage: forge.py detect [--probe]
       forge.py status [<ref>]
       forge.py wait <ref> [--timeout SECONDS] [--interval SECONDS] [--grace SECONDS]
       forge.py logs <run-id> [--lines N]
       forge.py --test

Run from inside the repository. Every command prints one JSON object and exits 0: what CI says
is in the fields, so a red CI is never mistaken for a broken script. A missing CLI, a missing
token or an unreachable host gives `"ok": false`, `"state": "unknown"` and a one-line `reason`.

  detect  the forge of the `origin` remote: known hosts by name, self-hosted ones by two
          anonymous probes (cached in `git config apogee.forge`; --probe ignores the cache);
          the CI files present; whether the CLI or the token needed to read runs is there
  status  the runs for the commit <ref> points at (a branch, a tag or a SHA), the latest per
          workflow, and their combined `state`:
          success | failure | pending | blocked | cancelled | none | unknown
  wait    polls `status` until the state is final or the timeout passes; `none` is final only
          after the grace period, since a run appears some seconds after the push
  logs    the tail of the log of each failed job of a run

GitHub reads through `gh`, GitLab through `glab`, Gitea and Forgejo through their REST API with
FORGEJO_TOKEN or GITEA_TOKEN when set, anonymously otherwise. Nothing here writes to the forge.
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
FORGES = ("github", "gitlab", "gitea", "forgejo")
CI_FILES = {
    "github": [".github/workflows"],
    "gitlab": [".gitlab-ci.yml"],
    "gitea": [".gitea/workflows", ".github/workflows"],
    "forgejo": [".forgejo/workflows", ".github/workflows"],
}
TOKEN_VARS = {"forgejo": ("FORGEJO_TOKEN", "GITEA_TOKEN"), "gitea": ("GITEA_TOKEN", "FORGEJO_TOKEN")}
HTTP_TIMEOUT = 15
PROBE_TIMEOUT = 6

# Each forge's run states mapped onto the shared set. A state not listed counts as pending:
# a new state name is far more often an intermediate one than a final one.
FINAL_STATES = ("success", "failure", "blocked", "cancelled")
GITHUB_CONCLUSION = {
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
        out = subprocess.run(["git", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def parse_remote(url: str) -> Optional[Tuple[str, str]]:
    """(host, path) of a remote URL: https, ssh://, or scp-like `user@host:path`."""
    url = url.strip()
    m = re.match(r"^[a-z][a-z0-9+.-]*://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+)$", url)
    if not m:
        m = re.match(r"^(?:[^@/]+@)?([^/:]+):(?!\d+/)(.+)$", url)
    if not m:
        return None
    path = m.group(2).strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return (m.group(1).lower(), path) if "/" in path else None


def resolve_sha(ref: str) -> Optional[str]:
    for candidate in (ref, f"origin/{ref}"):
        sha = git("rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}")
        if sha:
            return sha
    return ref.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", ref) else None


# --- detection ------------------------------------------------------------------------------

Probe = Callable[[str], Tuple[int, Dict[str, str], str]]


def http_probe(url: str) -> Tuple[int, Dict[str, str], str]:
    req = urllib.request.Request(url, headers={"User-Agent": "apogee-forge"})
    try:
        with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read(4096).decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, ""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}, ""


def probe_forge(host: str, probe: Probe) -> Optional[str]:
    """The flavour of a self-hosted forge, from anonymous requests; None when nothing answers."""
    base = f"https://{host}"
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


def forge_of(host: str, probe: Probe, use_cache: bool = True) -> Optional[str]:
    env = os.environ.get("APOGEE_FORGE", "").strip().lower()
    if env in FORGES:
        return env
    if host in KNOWN_HOSTS:
        return KNOWN_HOSTS[host]
    if use_cache:
        cached = (git("config", "--get", "apogee.forge") or "").lower()
        if cached in FORGES:
            return cached
    found = probe_forge(host, probe)
    if found:
        git("config", "apogee.forge", found)
    return found


def ci_files(root: str) -> List[str]:
    found = []
    for rel in sorted({p for paths in CI_FILES.values() for p in paths}):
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


# --- what a forge answers, as shared runs ---------------------------------------------------

def run(rid: Any, name: str, state: str, url: str, key: str) -> Dict[str, Any]:
    return {"id": None if rid is None else str(rid), "name": name, "state": state, "url": url, "key": key}


def github_runs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for it in items:
        if it.get("status") == "completed":
            state = GITHUB_CONCLUSION.get(it.get("conclusion") or "", "failure")
        else:
            state = "pending"
        name = it.get("workflowName") or it.get("name") or ""
        out.append(run(it.get("databaseId"), name, state, it.get("url", ""), f"{name}/{it.get('event', '')}"))
    return out


def gitlab_runs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        run(it.get("id"), f"pipeline {it.get('ref', '')} ({it.get('source', '')})",
            GITLAB_STATUS.get(it.get("status", ""), "pending"), it.get("web_url", ""),
            f"{it.get('ref', '')}/{it.get('source', '')}")
        for it in items
    ]


def gitea_runs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Gitea's Actions API is shaped like GitHub's REST: status plus conclusion."""
    out = []
    for it in items:
        if it.get("status") == "completed":
            state = GITHUB_CONCLUSION.get(it.get("conclusion") or "", "failure")
        else:
            state = "pending"
        name = it.get("display_title") or it.get("path") or ""
        key = f"{it.get('path', '')}/{it.get('event', '')}"
        out.append(run(it.get("id"), name, state, it.get("html_url", ""), key))
    return out


def forgejo_runs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for it in items:
        name = it.get("workflow_id") or it.get("title") or ""
        key = f"{it.get('workflow_id', '')}/{it.get('event', '')}"
        out.append(run(it.get("id"), name, FORGEJO_STATUS.get(it.get("status", ""), "pending"), it.get("html_url", ""), key))
    return out


def commit_status_runs(combined: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Commit statuses of Gitea and Forgejo: each one names its state in `status`, not `state`."""
    return [
        run(None, s.get("context", ""), COMMIT_STATUS.get(s.get("status") or s.get("state") or "", "pending"),
            s.get("target_url", ""), s.get("context", ""))
        for s in combined.get("statuses") or []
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
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise ForgeError(f"{name} timed out") from None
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


def api(host: str, path: str, forge: str, raw: bool = False) -> Any:
    headers = {"User-Agent": "apogee-forge", "Accept": "application/json"}
    tok = token_for(forge)
    if tok:
        headers["Authorization"] = f"token {tok}"
    req = urllib.request.Request(f"https://{host}/api/v1/{path}", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        if err.code in (401, 403) or (err.code == 404 and not tok):
            var = TOKEN_VARS[forge][0]
            raise ForgeError(f"{forge}: {err.code} without access, set {var}" if not tok else f"{forge}: token refused ({err.code})") from None
        raise ForgeError(f"{forge}: HTTP {err.code} on {path.split('?')[0]}") from None
    except (urllib.error.URLError, OSError) as err:
        raise ForgeError(f"{forge}: {host} unreachable ({err})") from None
    if raw:
        return body
    try:
        return json.loads(body)
    except ValueError:
        raise ForgeError(f"{forge}: unreadable JSON from {path.split('?')[0]}") from None


def read_runs(forge: str, host: str, repo: str, sha: str) -> List[Dict[str, Any]]:
    if forge == "github":
        items = tool_json(["gh", "run", "list", "-R", f"{host}/{repo}", "--commit", sha, "--limit", "50",
                           "--json", "databaseId,name,workflowName,status,conclusion,url,event"], "gh", host)
        return github_runs(items or [])
    if forge == "gitlab":
        items = tool_json(["glab", "api", f"projects/:id/pipelines?sha={sha}&per_page=50"], "glab", host)
        return gitlab_runs(items or [])
    if forge == "forgejo":
        try:
            data = api(host, f"repos/{repo}/actions/runs?head_sha={sha}&limit=50", forge)
            return forgejo_runs(data.get("workflow_runs") or [])
        except ForgeError:
            return commit_status_runs(api(host, f"repos/{repo}/commits/{sha}/status", forge))
    if token_for("gitea"):
        try:
            data = api(host, f"repos/{repo}/actions/runs?head_sha={sha}&limit=50", forge)
            return gitea_runs(data.get("workflow_runs") or [])
        except ForgeError:
            pass
    return commit_status_runs(api(host, f"repos/{repo}/commits/{sha}/status", forge))


def tail(text: str, lines: int) -> str:
    return "\n".join(text.rstrip("\n").splitlines()[-lines:])


def read_logs(forge: str, host: str, repo: str, run_id: str, lines: int) -> List[Dict[str, Any]]:
    if forge == "github":
        text = tool(["gh", "run", "view", run_id, "-R", f"{host}/{repo}", "--log-failed"], "gh", host)
        return [{"id": run_id, "name": "failed steps", "log": tail(text, lines)}]
    if forge == "gitlab":
        jobs = tool_json(["glab", "api", f"projects/:id/pipelines/{run_id}/jobs?scope[]=failed&per_page=50"], "glab", host) or []
        return [{"id": str(j.get("id")), "name": j.get("name", ""), "url": j.get("web_url", ""),
                 "log": tail(tool(["glab", "api", f"projects/:id/jobs/{j.get('id')}/trace"], "glab", host), lines)}
                for j in jobs]
    data = api(host, f"repos/{repo}/actions/runs/{run_id}/jobs", forge)
    jobs = data.get("jobs", []) if isinstance(data, dict) else data or []
    failed = [j for j in jobs if (j.get("conclusion") or j.get("status")) == "failure"]
    return [{"id": str(j.get("id")), "name": j.get("name", ""), "url": j.get("html_url", ""),
             "log": tail(api(host, f"repos/{repo}/actions/jobs/{j.get('id')}/logs", forge, raw=True), lines)}
            for j in failed]


# --- commands -------------------------------------------------------------------------------

def where(use_cache: bool = True) -> Dict[str, Any]:
    url = git("remote", "get-url", "origin")
    if not url:
        raise ForgeError("no origin remote")
    parsed = parse_remote(url)
    if not parsed:
        raise ForgeError("origin URL not understood")
    host, repo = parsed
    forge = forge_of(host, http_probe, use_cache)
    if not forge:
        raise ForgeError(f"forge of {host} not recognised; set APOGEE_FORGE")
    return {"forge": forge, "host": host, "repo": repo}


def access(forge: str, host: str) -> Dict[str, Any]:
    if forge in ("github", "gitlab"):
        cli = "gh" if forge == "github" else "glab"
        if not shutil.which(cli):
            return {"reader": cli, "ready": False, "note": f"{cli} not installed"}
        out = subprocess.run([cli, "auth", "status", "--hostname", host], capture_output=True, text=True)
        ok = out.returncode == 0
        return {"reader": cli, "ready": ok, "note": None if ok else f"{cli} auth login --hostname {host}"}
    tok = token_for(forge)
    return {"reader": "rest", "ready": True,
            "note": None if tok else f"anonymous: public repositories only; {TOKEN_VARS[forge][0]} for private ones"}


def base(info: Dict[str, Any]) -> Dict[str, Any]:
    return {"ok": True, "forge": info["forge"], "host": info["host"], "repo": info["repo"], "reason": None}


def failed(reason: str, **extra: Any) -> Dict[str, Any]:
    return {"ok": False, "state": "unknown", "reason": reason, **extra}


def cmd_detect(probe_again: bool) -> Dict[str, Any]:
    info = where(use_cache=not probe_again)
    root = git("rev-parse", "--show-toplevel") or "."
    return {**base(info), "ci_files": ci_files(root), **access(info["forge"], info["host"])}


def cmd_status(ref: str) -> Dict[str, Any]:
    info = where()
    sha = resolve_sha(ref)
    if not sha:
        return {**base(info), **failed(f"{ref} does not name a commit here"), "ref": ref}
    runs = latest(read_runs(info["forge"], info["host"], info["repo"], sha))
    for r in runs:
        del r["key"]
    return {**base(info), "ref": ref, "sha": sha, "state": combined(runs), "runs": runs}


def cmd_wait(ref: str, timeout: int, interval: int, grace: int,
             status: Callable[[str], Dict[str, Any]] = cmd_status,
             sleep: Callable[[float], None] = time.sleep,
             clock: Callable[[], float] = time.monotonic) -> Dict[str, Any]:
    start = clock()
    while True:
        result = status(ref)
        elapsed = clock() - start
        state = result.get("state")
        if not result.get("ok") or state in FINAL_STATES or (state == "none" and elapsed >= grace):
            return result
        if elapsed >= timeout:
            result["reason"] = f"still {state} after {timeout}s"
            return result
        sleep(interval)


def cmd_logs(run_id: str, lines: int) -> Dict[str, Any]:
    info = where()
    return {**base(info), "run": run_id, "jobs": read_logs(info["forge"], info["host"], info["repo"], run_id, lines)}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="forge.py", add_help=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("detect")
    d.add_argument("--probe", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("ref", nargs="?", default="HEAD")
    w = sub.add_parser("wait")
    w.add_argument("ref")
    w.add_argument("--timeout", type=int, default=1800)
    w.add_argument("--interval", type=int, default=20)
    w.add_argument("--grace", type=int, default=120)
    lg = sub.add_parser("logs")
    lg.add_argument("run")
    lg.add_argument("--lines", type=int, default=150)
    return p


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "detect":
            result = cmd_detect(args.probe)
        elif args.cmd == "status":
            result = cmd_status(args.ref)
        elif args.cmd == "wait":
            result = cmd_wait(args.ref, args.timeout, args.interval, args.grace)
        else:
            result = cmd_logs(args.run, args.lines)
    except ForgeError as err:
        result = failed(str(err))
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

    eq(parse_remote("git@github.com:me/app.git"), ("github.com", "me/app"), "scp remote")
    eq(parse_remote("https://gitlab.example.org/group/sub/app.git"), ("gitlab.example.org", "group/sub/app"), "nested group")
    eq(parse_remote("ssh://git@git.example.org:2222/me/app.git"), ("git.example.org", "me/app"), "ssh with port")
    eq(parse_remote("https://user@codeberg.org/me/app"), ("codeberg.org", "me/app"), "https with user")
    eq(parse_remote("/srv/git/app.git"), None, "local path")

    def fake(answers: Dict[str, Tuple[int, Dict[str, str], str]]) -> Probe:
        return lambda url: answers.get(url, (404, {}, ""))

    h = "https://git.example.org"
    eq(probe_forge("git.example.org", fake({f"{h}/api/forgejo/v1/version": (200, {}, '{"version":"17.0.3"}')})), "forgejo", "forgejo probe")
    eq(probe_forge("git.example.org", fake({f"{h}/api/v1/version": (200, {}, '{"version":"28.0.1"}')})), "gitea", "gitea probe")
    eq(probe_forge("git.example.org", fake({f"{h}/api/v1/version": (200, {}, '{"version":"11.0.0+gitea-1.22.0"}')})), "forgejo", "forgejo by suffix")
    eq(probe_forge("git.example.org", fake({f"{h}/api/v4/version": (401, {"x-gitlab-meta": "{}"}, "")})), "gitlab", "gitlab probe")
    eq(probe_forge("git.example.org", fake({f"{h}/api/v3/meta": (200, {}, '{"verifiable_password_authentication":true}')})), "github", "ghes probe")
    eq(probe_forge("git.example.org", fake({})), None, "nothing answers")

    gh = github_runs([
        {"databaseId": 3, "workflowName": "CI", "status": "completed", "conclusion": "failure", "url": "u3", "event": "push"},
        {"databaseId": 2, "workflowName": "CI", "status": "completed", "conclusion": "success", "url": "u2", "event": "push"},
        {"databaseId": 1, "workflowName": "Release", "status": "in_progress", "conclusion": "", "url": "u1", "event": "push"},
    ])
    eq([r["id"] for r in latest(gh)], ["3", "1"], "latest run per workflow")
    eq(combined(latest(gh)), "failure", "failure wins")
    eq(combined(github_runs([{"databaseId": 1, "workflowName": "CI", "status": "queued"}])), "pending", "queued is pending")
    eq(combined(github_runs([{"databaseId": 1, "workflowName": "CI", "status": "completed", "conclusion": "skipped"}])), "success", "skipped passes")
    eq(combined([]), "none", "no runs")

    gl = gitlab_runs([{"id": 9, "status": "manual", "ref": "1.2.0", "source": "push", "web_url": "w"},
                      {"id": 8, "status": "success", "ref": "develop", "source": "push", "web_url": "w"}])
    eq(combined(gl), "blocked", "gitlab manual blocks")
    eq(gitlab_runs([{"id": 1, "status": "waiting_for_resource"}])[0]["state"], "pending", "gitlab waiting")
    eq(gitlab_runs([{"id": 1, "status": "failed"}])[0]["state"], "failure", "gitlab failed")

    fj = forgejo_runs([{"id": 204848, "status": "success", "workflow_id": "test.yml", "event": "push", "html_url": "h"},
                       {"id": 204840, "status": "running", "workflow_id": "lint.yml", "event": "push", "html_url": "h"}])
    eq(combined(fj), "pending", "forgejo running")
    eq(forgejo_runs([{"id": 1, "status": "failure", "workflow_id": "t.yml"}])[0]["state"], "failure", "forgejo failure")
    eq(gitea_runs([{"id": 5, "status": "completed", "conclusion": "cancelled", "path": "ci.yml"}])[0]["state"], "cancelled", "gitea cancelled")

    cs = commit_status_runs({"state": "failure", "statuses": [
        {"context": "ci / test (push)", "status": "error", "target_url": "t"},
        {"context": "ci / lint (push)", "status": "success", "target_url": "t"}]})
    eq(combined(cs), "failure", "commit status error fails")
    eq(commit_status_runs({"statuses": None}), [], "no statuses")

    eq(tail("a\nb\nc\n", 2), "b\nc", "tail")

    clock = iter([0, 10, 20, 30, 200, 210]).__next__
    states = iter(["none", "pending", "success"])
    got = cmd_wait("develop", 1800, 1, 120, lambda r: {"ok": True, "state": next(states)}, lambda s: None, clock)
    eq(got["state"], "success", "wait until success")
    clock = iter([0, 0, 130]).__next__
    states = iter(["none", "none"])
    got = cmd_wait("develop", 1800, 1, 120, lambda r: {"ok": True, "state": next(states)}, lambda s: None, clock)
    eq(got["state"], "none", "none after grace")
    clock = iter([0, 0, 50]).__next__
    got = cmd_wait("develop", 40, 1, 10, lambda r: {"ok": True, "state": "pending"}, lambda s: None, clock)
    eq(got["reason"], "still pending after 40s", "wait timeout")
    got = cmd_wait("develop", 40, 1, 10, lambda r: failed("gh not installed"), lambda s: None, iter([0, 0]).__next__)
    eq((got["ok"], got["state"]), (False, "unknown"), "fail open")

    print(f"forge.py: {checks} checks passed")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(selftest())
    sys.exit(main(sys.argv[1:]))

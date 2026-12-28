#!/usr/bin/env python3
"""roadmap: check and advance the roadmap files of a project.

Usage: roadmap.py lint <dir> [--track NAME]
       roadmap.py status <dir> [--track NAME] [--json] [--today YYYY-MM-DD]
       roadmap.py start <dir> <milestone-id> [--track NAME] [--today YYYY-MM-DD]
       roadmap.py except <dir> <milestone-id> [--track NAME] [--today YYYY-MM-DD]
       roadmap.py done <dir> <milestone-id> [--track NAME]
       roadmap.py through <dir> <milestone-id> [--track NAME]
       roadmap.py estimate <dir> <milestone-id> --agents V --owner V --waiting TEXT --developer V --basis TEXT
                           [--track NAME]
       roadmap.py estimate <dir> <milestone-id> --revise REASON [--agents V] [--owner V] [--waiting TEXT]
                           [--developer V] [--track NAME] [--today YYYY-MM-DD]
       roadmap.py actual <dir> <milestone-id> --agents V --span "START -> END" [--developer V] --why TEXT
                         [--track NAME]
       roadmap.py scope [--dir DIR] [--track NAME] [--milestone ID] [--json]
       roadmap.py link <item> [--epic ID] [--branch NAME] [--dir DIR]
       roadmap.py item [--branch NAME | --epic ID] [--dir DIR]
       roadmap.py ready [--dir DIR] [--json]
       roadmap.py tick [<item>] [--epic ID] [--dir DIR]
       roadmap.py audit [--dir DIR] [--json]
       roadmap.py sync [--dir DIR] [--json | --check]
       roadmap.py record [--dir DIR]
       roadmap.py pull [--dir DIR] [--json]
       roadmap.py bind [--dir DIR] [--json] [--apply]
       roadmap.py yt <item> <issue-id> [--dir DIR]
       roadmap.py linear <item> <issue-id> [--dir DIR]
       roadmap.py term add <word>... [--dir DIR]
       roadmap.py term list [--dir DIR]
       roadmap.py term remove <word>... [--dir DIR]
       roadmap.py --test

<dir> holds analysis.md and roadmap.md (roadmap-<track>.md for a track other than main). The
grammar is in skills/roadmap/references/format.md; every rule marked [lint] there is a rule id here.
  lint    one finding per line, `<file>:<line>: <rule-id>: <message>`; exit 1 when there is any;
          a feature is placed once across all the tracks of <dir>
  status  the current milestone: one human line, or the JSON object with --json; then a line for each
          milestone done and not released
  start   refuses unless the milestone is planned, every earlier one is done, shipped or dropped and
          lint is clean; then writes status, started, deadline and criteria-hash into the
          milestone and current and deadline into the frontmatter, and nothing else; prints a note
          for each open question whose `answer by` is this milestone or an earlier one, and one
          when the milestone has no estimate
  except  after a criterion of an active milestone changed and an Exceptions line dated today
          says why: records the new criteria-hash, so the next change trips the freeze again
  done    closes a milestone in work without a release: refuses while a must-have or a `cmd:`
          criterion is open or lint is not clean; then writes status and built (the commit of the
          develop branch) into the milestone and moves the frontmatter to the next one;
          prints the `manual:` criteria left for the owner to verify
  through records the last milestone the approved plan covers (`planned-through`), which is where an
          unattended run stops
  estimate
          writes the Estimate section of a planned milestone, or with --revise appends a dated
          `revised` line to the one of a started milestone, leaving the first estimate as it was
  actual  writes or replaces the `actual` line of that section, for a milestone started or finished
          and not dropped

The other commands join the roadmap to the work: an <item> is `<id>` (main track, or the only
one), `<track>:<id>`, or `none` for technical work. Without --dir they find
docs/apogee/roadmap/ in the main checkout of the project the current directory belongs to, and
ask `br` only when that project has .beads/.
  scope   the current milestone, or the one --milestone names, and its scope items
  link    labels a br epic `roadmap:<id>` (`roadmap-<track>:<id>`, `roadmap:none`), replacing its
          other roadmap label, and records the item in the branch's git config
          (branch.<name>.apogeeRoadmap): with --branch, or on the current branch without --epic
  item    prints the item recorded for a branch, or carried by an epic's label, or nothing
  ready   the ready epics split into run, deferred, unlinked and stale, what halts a run, and for a
          plan of whole milestones what follows them: build, close, start or stop
  tick    ticks the item's scope line; with --epic only once that epic is closed, and in a project
          with br only while no other open epic or labelled issue carries the item (else "not yet",
          exit 0)
  audit   where br and the roadmap disagree
  sync    writes sync/ops.json, the Linear operations that publish what changed since links.json,
          and names the bodies to write for new issues and milestones (trackers.json configures it);
          --check refuses a run whose bodies are missing, in another script or naming an id;
          both refuse first, for the same reason as lint, a title in the roadmap that holds a token
          of technical shape (an id, a file, a plan number, an identifier) no term allows
  record  merges sync/results.json, written by the apogee:tracker agent, into links.json
  pull    compares sync/snapshot.json, Linear as the agent read it, with links.json
  bind    before the first publish to a filled Linear project: pairs its milestones, issues and
          sub-issues with the roadmap into sync/bind.json; --apply writes those pairs to links.json
  yt      records a YouTrack issue on an item and labels its epics yt:<id>
  linear  records an issue the owner created in Linear as the item's, after pull
  term    the words the titles may keep although they look like code (a product or technology
          name: `OAuth2`, `Node.js`), in terms.json beside roadmap.md; `add` refuses an id or a file
          of the project, which no term allows, and a word that needs no term
Exit 2 on bad usage, an unreadable file or a failing tool.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from typing import Any, Callable, Dict, List, NoReturn, Optional, Tuple

# The modules live beside this file, wherever it is started from and whatever links to it.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

try:
    from roadmap_lib.model import (
        TAG_VERSION, Finding, InputError, Refusal, parse_budget, parse_date, parse_scope, parse_version, plural,
        read_file, roadmap_name,
    )
    from roadmap_lib.codes import (
        NO_CONTEXT, TERMS_FILE, BrKnown, Context, classify, load_terms, make_context, title_problems,
        tokens, tracker_ids,
    )
    from roadmap_lib.lint import (
        START_REWRITES, actual_text, criteria_hash, done_text, estimate_missing_note, estimate_text, except_text,
        format_status, freeze_hash, lint_texts, start_text, status_info, through_text,
    )
    from roadmap_lib.links import (
        LINKS_FILE, Git, Project, audit_info, br_runner, branch_items, epics_by_item, format_audit,
        format_ready, format_scope, git_release_of, git_runner, git_tag_after, issues, item_of_branch, item_of_epic,
        link, load_project, newest_tag_after, project_root, read_json, read_tracks, ready_info, release_tag, scope_info,
        sibling_texts, tick, with_open_branches, write_json,
    )
    from roadmap_lib.tracker import (
        SYNC_DIR, TRACKERS_FILE, bind_apply, bind_plan, body_sections, check_bodies, due_questions,
        format_bind, format_pull, inputs_fingerprint, pull_diff, record_results, script_of, set_linear,
        set_youtrack, stale_ops, sync_plan,
    )
except ImportError as error:
    # Not exit 1, which lint and a refusal use: a missing module is a broken tool.
    print(f"roadmap.py: cannot load roadmap_lib: {error}", file=sys.stderr)
    sys.exit(2)


def iso_date(value: str) -> date:
    parsed = parse_date(value)
    if parsed is None:
        raise argparse.ArgumentTypeError(f"{value!r} is not a YYYY-MM-DD date")
    return parsed


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        print(f"roadmap.py: {message}", file=sys.stderr)
        sys.exit(2)


def build_parser() -> Parser:
    parser = Parser(prog="roadmap.py", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    for name in ("lint", "status", "start", "except", "done", "through", "estimate", "actual"):
        sub = commands.add_parser(name)
        sub.add_argument("dir")
        if name not in ("lint", "status"):
            sub.add_argument("milestone")
        sub.add_argument("--track", default="main")
        if name in ("status", "start", "except", "estimate"):
            sub.add_argument("--today", type=iso_date, default=None)
        if name == "status":
            sub.add_argument("--json", action="store_true")
        if name == "estimate":
            for flag in ("agents", "owner", "waiting", "developer", "basis", "revise"):
                sub.add_argument(f"--{flag}", default=None)
        if name == "actual":
            for flag in ("agents", "span", "why"):
                sub.add_argument(f"--{flag}", required=True)
            sub.add_argument("--developer", default=None)
    for name in ("scope", "link", "item", "ready", "tick", "audit", "sync", "record", "pull", "bind", "yt", "linear"):
        sub = commands.add_parser(name)
        if name in ("link", "yt", "linear"):
            sub.add_argument("item")
        if name in ("yt", "linear"):
            sub.add_argument("issue")
        if name == "tick":
            sub.add_argument("item", nargs="?")
        sub.add_argument("--dir", default=None)
        if name in ("link", "item", "tick"):
            sub.add_argument("--epic", default=None)
        if name in ("link", "item"):
            sub.add_argument("--branch", default=None)
        if name == "scope":
            sub.add_argument("--track", default=None)
            sub.add_argument("--milestone", default=None)
        if name in ("scope", "ready", "audit", "sync", "pull", "bind"):
            sub.add_argument("--json", action="store_true")
        if name == "bind":
            sub.add_argument("--apply", action="store_true")
        if name == "sync":
            sub.add_argument("--check", action="store_true")
    sub = commands.add_parser("term")
    sub.add_argument("action", choices=("add", "list", "remove"))
    sub.add_argument("words", nargs="*")
    sub.add_argument("--dir", default=None)
    return parser


def run_lint(args: argparse.Namespace) -> int:
    analysis_path = os.path.join(args.dir, "analysis.md")
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    findings = lint_texts(read_file(analysis_path), read_file(roadmap_path), analysis_path, roadmap_path,
                          title_context(args.dir, git_runner(args.dir)), sibling_texts(args.dir, args.track))
    for finding in findings:
        print(f"{finding.file}:{finding.line}: {finding.rule}: {finding.message}")
    return 1 if findings else 0


def run_status(args: argparse.Namespace) -> int:
    text = read_file(os.path.join(args.dir, roadmap_name(args.track)))
    info = status_info(text, args.track, args.today or date.today(), lambda started: git_tag_after(args.dir, started),
                       lambda commit: git_release_of(args.dir, commit, set(read_tracks(args.dir)) - {args.track}))
    print(json.dumps(info, ensure_ascii=False) if args.json else format_status(info))
    return 0


def refuse_findings(findings: List[Finding]) -> None:
    if findings:
        for finding in findings:
            print(f"{finding.file}:{finding.line}: {finding.rule}: {finding.message}")
        raise Refusal("lint is not clean; nothing was written")


def run_start(args: argparse.Namespace) -> int:
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    analysis_path = os.path.join(args.dir, "analysis.md")
    text = read_file(roadmap_path)
    analysis = read_file(analysis_path)
    refuse_findings([f for f in lint_texts(analysis, text, analysis_path, roadmap_path,
                                           title_context(args.dir, git_runner(args.dir)), sibling_texts(args.dir, args.track))
                     if f.rule not in START_REWRITES])
    updated = start_text(text, args.milestone, args.today or date.today())
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    for question in due_questions(analysis, int(args.milestone[1:])):
        print(f"note: open question {question}: answer it before the work that needs it")
    note = estimate_missing_note(updated, args.milestone)
    if note:
        print(note)
    return 0


def run_except(args: argparse.Namespace) -> int:
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    updated, message = except_text(read_file(roadmap_path), args.milestone, args.today or date.today())
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    print(message)
    return 0


def run_done(args: argparse.Namespace) -> int:
    git = git_runner(args.dir)
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    analysis_path = os.path.join(args.dir, "analysis.md")
    text = read_file(roadmap_path)
    refuse_findings(lint_texts(read_file(analysis_path), text, analysis_path, roadmap_path,
                               title_context(args.dir, git), sibling_texts(args.dir, args.track)))
    ref = git(["config", "gitflow.branch.develop"]) or "develop"
    commit = git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
    if not commit:
        raise Refusal(f"{ref} is not a branch of this repository")
    updated, unverified = done_text(text, args.milestone, commit)
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    print(f"{args.milestone} is done at {commit[:12]} ({ref})")
    for line in unverified:
        print(f"verify by hand: {line}")
    return 0


def run_through(args: argparse.Namespace) -> int:
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    updated = through_text(read_file(roadmap_path), args.milestone)
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    print(f"the approved plan covers the milestones through {args.milestone}")
    return 0


def write_estimate(args: argparse.Namespace, rewrite: Callable[[str], Tuple[str, str]]) -> int:
    """Rewrites the roadmap for `estimate` and `actual`, and keeps the result only when it lints clean."""
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    analysis_path = os.path.join(args.dir, "analysis.md")
    updated, message = rewrite(read_file(roadmap_path))
    # Either command may run while the frontmatter still names a milestone that shipped.
    refuse_findings([f for f in lint_texts(read_file(analysis_path), updated, analysis_path, roadmap_path,
                                           title_context(args.dir, git_runner(args.dir)),
                                           sibling_texts(args.dir, args.track))
                     if f.rule not in START_REWRITES])
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    print(message)
    return 0


def run_estimate(args: argparse.Namespace) -> int:
    values = {key: getattr(args, key) for key in ("agents", "owner", "waiting", "developer", "basis")}
    return write_estimate(args, lambda text: estimate_text(text, args.milestone, values, args.revise,
                                                           args.today or date.today()))


def run_actual(args: argparse.Namespace) -> int:
    return write_estimate(args, lambda text: actual_text(text, args.milestone, args.agents, args.span,
                                                         args.developer, args.why))


def report(info: Dict[str, Any], as_json: bool, human: Callable[[Dict[str, Any]], str]) -> None:
    print(json.dumps(info, ensure_ascii=False) if as_json else human(info))


def run_scope(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    report(scope_info(project, args.track or project.default_track(), args.milestone), args.json, format_scope)
    return 0


def run_link(args: argparse.Namespace) -> int:
    git = git_runner(os.getcwd())
    print("\n".join(link(load_project(args.dir, git), git, args.item, args.epic, args.branch)))
    return 0


def run_item(args: argparse.Namespace) -> int:
    git = git_runner(os.getcwd())
    if args.epic:
        token = item_of_epic(load_project(args.dir, git), args.epic)
    else:
        token = item_of_branch(git, args.branch)
    if token:
        print(token)
    return 0


def run_ready(args: argparse.Namespace) -> int:
    report(ready_info(load_project(args.dir, git_runner(os.getcwd()))), args.json, format_ready)
    return 0


def run_tick(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    message, change = tick(project, args.item, args.epic)
    if change is not None:
        track, text = change
        with open(os.path.join(project.dir, roadmap_name(track)), "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    print(message)
    return 0


def run_audit(args: argparse.Namespace) -> int:
    report(audit_info(load_project(args.dir, git_runner(os.getcwd()))), args.json, format_audit)
    return 0


def sync_path(project: Project, name: str) -> str:
    return os.path.join(project.dir, SYNC_DIR, name)


def run_sync(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    config = read_json(os.path.join(project.dir, TRACKERS_FILE), None)
    if config is None:
        raise Refusal(f"there is no {TRACKERS_FILE} in {project.dir}; /apogee:roadmap publish sets it up")
    ctx = title_context(project.dir, git_runner(os.getcwd()))
    refuse_titles(project, ctx)
    if args.check:
        return run_sync_check(project, config, ctx)
    if os.path.isfile(sync_path(project, "results.json")):
        raise Refusal("sync/results.json holds a run not recorded yet; roadmap.py record first, "
                      "or the issues it created would be created again")
    epics = with_open_branches(epics_by_item(project), branch_items(git_runner(os.getcwd())))
    plan = sync_plan(project, config, epics)
    allowed_today = sorted(word for word, added in load_terms(project.dir).items() if added == date.today().isoformat())
    if allowed_today:
        plan["notes"].append(f"terms allowed today: {', '.join(allowed_today)}")
    write_json(sync_path(project, "ops.json"), {"ops": plan["ops"], "resolve": plan["resolve"],
                                                "inputs_hash": inputs_fingerprint(project, config)})
    plan["ops_file"] = sync_path(project, "ops.json")
    plan["bodies"] = [{**b, "file": sync_path(project, b["file"])} for b in plan["bodies"]]
    report(plan, args.json, format_sync)
    return 0


def roadmap_script(project: Project) -> Optional[str]:
    """The owner's script, read from what the roadmap says to a person: milestone names and items."""
    texts = [m.name for track in project.tracks for m in project.roadmaps[track].milestones]
    texts += [scope.text for track in project.tracks for m in project.roadmaps[track].milestones
              for scope in parse_scope(m.entries("Scope"))[0]]
    return script_of(" ".join(texts))


def project_repos(git: Git) -> List[str]:
    """The main checkout of the project and each of its submodules."""
    root = project_root(git)
    if root is None:
        return []
    paths = (git(["config", "--file", os.path.join(root, ".gitmodules"), "--get-regexp", r"\.path$"]) or "").split("\n")
    return [root] + [os.path.join(root, line.split(" ", 1)[1]) for line in paths if " " in line]


def tracked_files(git: Git) -> List[str]:
    """Every file git tracks in the project and its submodules, relative to each repository. A
    submodule's own entry in the project's index is a directory, not a file."""
    repos = project_repos(git)
    modules = {os.path.relpath(path, repos[0]) for path in repos[1:]}
    files: List[str] = []
    for path in repos:
        files += (git_runner(path)(["-c", "core.quotepath=false", "ls-files"]) or "").splitlines()
    return [name for name in files if name not in modules]


def title_context(directory: str, git: Git) -> Context:
    """What a title is judged against: br's ids, the tracker ids of links.json, the tracked files
    and the terms of the roadmap directory."""
    return make_context(all_br_known(git), tracker_ids(read_json(os.path.join(directory, LINKS_FILE), {})),
                        tracked_files(git), load_terms(directory))


def refuse_titles(project: Project, ctx: Context) -> None:
    """The one verdict on the roadmap's titles that `lint`, `sync` and `sync --check` share."""
    lines = [f"{track} {problem.ref}: {problem.message}" for track in project.tracks
             for problem in title_problems(project.roadmaps[track].milestones, ctx)]
    if lines:
        raise Refusal("\n".join(lines))


def all_br_known(git: Git) -> BrKnown:
    """Every issue id and id prefix of every br database of the project: the root's and each
    submodule's, since a code from any of them is one the owner never reads. A database br cannot
    read is skipped."""
    ids: List[str] = []
    prefixes: set = set()
    for path in project_repos(git):
        if os.path.isdir(os.path.join(path, ".beads")):
            br = br_runner(path)
            try:
                found = [str(e["id"]) for e in issues(br(["list", "--json", "-a", "--limit", "0"])) if e.get("id")]
            except InputError:
                continue
            ids += found
            try:
                config = br(["config", "get", "issue_prefix", "--json"])
            except InputError:
                config = None
            prefix = config.get("value") if isinstance(config, dict) else None
            if not (isinstance(prefix, str) and prefix):
                # No configured prefix: the one all the ids share.
                shared = {i.split("-", 1)[0] for i in found if "-" in i}
                prefix = shared.pop() if len(shared) == 1 and all("-" in i for i in found) else None
            if prefix:
                prefixes.add(prefix)
    return BrKnown(ids, sorted(prefixes))


def run_sync_check(project: Project, config: Dict[str, Any], ctx: Context) -> int:
    ops = read_json(sync_path(project, "ops.json"), None)
    if ops is None:
        raise Refusal("there is no sync/ops.json: run roadmap.py sync first")
    if stale_ops(ops, project, config):
        raise Refusal("the roadmap or its tracker files changed since sync wrote the operations: "
                      "run roadmap.py sync again")
    sections = body_sections(config.get("linear") or {})

    def read(name: str) -> Optional[str]:
        try:
            with open(sync_path(project, name), encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return None

    problems = check_bodies(ops["ops"], read, roadmap_script(project), ctx, sections)
    if problems:
        raise Refusal("\n".join(problems + ["fix the files, then run roadmap.py sync --check again"]))
    print("the bodies are ready to run")
    return 0


def format_sync(plan: Dict[str, Any]) -> str:
    if not plan["ops"]:
        return "\n".join(plan["notes"] + ["Linear is level with the roadmap"])
    lines = [f"{len(plan['ops'])} operations in {plan['ops_file']}"]
    lines += [f"write {b['file']}: {b['kind']} {b.get('item') or b.get('milestone')} {b.get('title') or b.get('name')}"
              + (f" ({b['length']})" if b.get("length") else "") for b in plan["bodies"]]
    return "\n".join(lines + plan["notes"])


def run_record(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    ops = read_json(sync_path(project, "ops.json"), {"ops": []})["ops"]
    results = read_json(sync_path(project, "results.json"), None)
    if results is None:
        raise Refusal("there is no sync/results.json: the tracker agent has not run the operations")
    team = (read_json(os.path.join(project.dir, TRACKERS_FILE), {}).get("linear") or {}).get("team")
    links, failed = record_results(project.links, ops, results, team)
    write_json(os.path.join(project.dir, LINKS_FILE), links)
    os.remove(sync_path(project, "results.json"))
    print(f"recorded {len(ops) - len(failed)} of {len(ops)} operations")
    for line in failed:
        print(f"failed {line}")
    return 1 if failed else 0


def run_pull(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    snapshot = read_json(sync_path(project, "snapshot.json"), None)
    if snapshot is None:
        raise Refusal("there is no sync/snapshot.json: the tracker agent writes it first")
    report(pull_diff(project.links, snapshot), args.json, format_pull)
    return 0


def run_bind(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    snapshot = read_json(sync_path(project, "snapshot.json"), None)
    if snapshot is None:
        raise Refusal("there is no sync/snapshot.json: the tracker agent writes it first")
    if args.apply:
        pairs = read_json(sync_path(project, "bind.json"), None)
        if pairs is None:
            raise Refusal("there is no sync/bind.json: run bind without --apply first")
        links, done = bind_apply(project, snapshot, pairs, epics_by_item(project))
        write_json(os.path.join(project.dir, LINKS_FILE), links)
        print("\n".join(done) or "nothing to pair")
        return 0
    plan = bind_plan(project, snapshot, epics_by_item(project))
    write_json(sync_path(project, "bind.json"), plan)
    report(plan, args.json, format_bind)
    return 0


def run_yt(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    links, done = (set_youtrack if args.command == "yt" else set_linear)(project, args.item, args.issue)
    write_json(os.path.join(project.dir, LINKS_FILE), links)
    print("\n".join(done))
    return 0


def run_term(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    terms = load_terms(project.dir)
    if args.action == "list":
        for word, added in sorted(terms.items()):
            print(f"{word} {added}")
        return 0
    if not args.words:
        raise InputError(f"term {args.action} needs at least one word")
    if args.action == "remove":
        missing = [word for word in args.words if word not in terms]
        if missing:
            raise Refusal(f"not a term: {', '.join(missing)}")
        for word in dict.fromkeys(args.words):
            del terms[word]
            print(f"removed {word}")
    else:
        ctx = title_context(project.dir, git_runner(os.getcwd()))
        problems = []
        for word in args.words:
            verdict = classify(word, ctx) if tokens(word) == [word] else ("hard", "it is not one word")
            if verdict is None:
                problems.append(f"{word}: needs no term, it is an ordinary word")
            elif verdict[0] == "hard":
                problems.append(f"{word}: {verdict[1]}; no term allows it, reword the title")
        if problems:
            raise Refusal("\n".join(problems))
        for word in args.words:
            if word not in terms:
                terms[word] = date.today().isoformat()
                print(f"added {word}")
            else:
                print(f"{word} is allowed since {terms[word]}")
    write_json(os.path.join(project.dir, TERMS_FILE), {"terms": dict(sorted(terms.items()))})
    return 0


COMMANDS: Dict[str, Callable[[argparse.Namespace], int]] = {
    "lint": run_lint, "status": run_status, "start": run_start, "except": run_except, "done": run_done, "through": run_through,
    "estimate": run_estimate, "actual": run_actual,
    "scope": run_scope, "link": run_link,
    "item": run_item, "ready": run_ready, "tick": run_tick, "audit": run_audit, "sync": run_sync,
    "record": run_record, "pull": run_pull, "bind": run_bind, "yt": run_yt, "linear": run_yt, "term": run_term,
}


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except InputError as exc:
        print(f"roadmap.py: {exc}", file=sys.stderr)
        return 2
    except Refusal as exc:
        print(f"roadmap.py: {exc}", file=sys.stderr)
        return 1


def run_self_test() -> int:
    import contextlib
    import io
    import tempfile

    # Imported here so that no other command depends on the self-test module loading.
    from roadmap_lib.selftest import (
        ANALYSIS, ANALYSIS_TWO, LINT_CASES, ROADMAP, ROADMAP_IOS, TODAY, self_test_advance,
        self_test_estimate, self_test_links, self_test_tracker,
    )

    failures: List[str] = []

    def check(label: str, got: object, want: object) -> None:
        if got != want:
            failures.append(f"FAIL {label}: got {got!r}, want {want!r}")

    def rules(analysis: str, roadmap: str) -> List[str]:
        return [f.rule for f in lint_texts(analysis, roadmap, "analysis.md", "roadmap.md")]

    def run(argv: List[str]) -> Tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exit_:
                code = int(exit_.code or 0)
        return code, out.getvalue() + err.getvalue()

    started = start_text(ROADMAP, "M1", TODAY)
    check("base lints clean", rules(ANALYSIS, ROADMAP), [])
    check("started base lints clean", rules(ANALYSIS, started), [])
    check("lint refuses a code in an item line and a milestone heading",
          rules(ANALYSIS, ROADMAP.replace("- [ ] F-01 One", "- [ ] F-01 One (deploy.py)").replace("## M1 Core:", "## M1 Core E5:")),
          ["title-code", "title-code"])
    check("crlf lints clean", rules(ANALYSIS, ROADMAP.replace("\n", "\r\n")), [])

    for rule, old, new, file, is_started in LINT_CASES:
        base = started if is_started else ROADMAP
        source = ANALYSIS if file == "a" else base
        label = f"lint {rule} ({old[:24]!r})"
        if old not in source:
            failures.append(f"FAIL {label}: the case text is not in the base")
            continue
        mutated = source.replace(old, new, 1)
        found = rules(mutated, base) if file == "a" else rules(ANALYSIS, mutated)
        check(label, rule in found, True)
    adopt = re.sub(r"^(- F-\d+ .*)$", r"\1 [as-is: planned]", ANALYSIS, flags=re.M)
    check("adopt with tags is clean", rules(adopt, ROADMAP.replace("mode: new", "mode: adopt")), [])
    ready = started.replace("- status: active", "- status: ready").replace("ready-since:", "ready-since: 2026-12-20")
    check("ready with ready-since is clean", rules(ANALYSIS, ready), [])
    check("ready without ready-since", "frontmatter-ready-since" in rules(ANALYSIS, ready.replace("ready-since: 2026-12-20", "ready-since:")), True)
    extension = started.replace("- deadline: 2026-12-24", "- deadline: 2026-12-26").replace("\ndeadline: 2026-12-24", "\ndeadline: 2026-12-26")
    excused = extension.replace("### Exceptions\n", "### Exceptions\n- 2026-12-20 extended to 2026-12-26: the vendor is late\n", 1)
    check("extension without a line", rules(ANALYSIS, extension), ["deadline-extended"])
    check("extension with a dated line", rules(ANALYSIS, excused), [])
    stale = excused.replace("- 2026-12-20", "- 2026-12-01")
    check("exception dated before started", rules(ANALYSIS, stale), ["deadline-extended"])
    def raises(call: Callable[[], object]) -> bool:
        try:
            call()
        except Refusal:
            return True
        return False

    again = excused.replace("extended to 2026-12-26", "extended to 2026-12-25")
    check("a second silent extension", rules(ANALYSIS, again), ["deadline-extended"])
    unnamed = extension.replace("### Exceptions\n", "### Exceptions\n- 2026-12-20 one extension: the vendor is late\n", 1)
    check("an extension line without the new deadline", rules(ANALYSIS, unnamed), ["deadline-extended"])
    reworded = started.replace("It works. cmd: `make test`", "It works. cmd: `make check`")
    noted = reworded.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 make check replaced make test: renamed\n", 1)
    check("a changed criterion with a line, not recorded", rules(ANALYSIS, noted), ["criteria-frozen"])
    recorded, _ = except_text(noted, "M1", date(2026, 12, 16))
    check("except records the criteria", rules(ANALYSIS, recorded), [])
    check("a second silent criteria change", rules(ANALYSIS, recorded.replace("make check", "make verify")), ["criteria-frozen"])
    check("except without a line of today", raises(lambda: except_text(noted, "M1", date(2026, 12, 17))), True)
    check("except unchanged", except_text(started.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 none\n", 1),
                                          "M1", date(2026, 12, 16))[1], "the criteria of M1 are as recorded; nothing to do")

    check("parse_date valid", parse_date("2026-12-14"), TODAY)
    check("parse_date invalid day", parse_date("2026-02-30"), None)
    check("parse_date wrong shape", parse_date("14.12.2026"), None)
    check("budget", (parse_budget("14d"), parse_budget("14"), parse_budget("d")), (14, None, None))
    check("plural", (plural(1, "day", "days"), plural(0, "day", "days")), ("day", "days"))

    criteria = ["- [ ] It works. cmd: `make test`", "- [ ] It shows. manual: open the page → it renders"]
    check("hash literal", criteria_hash(criteria), "6ba3f674")
    check("hash ignores the checkbox and whitespace", criteria_hash([criteria[0].replace("[ ]", "[x]"), f"  {criteria[1]}  "]), "6ba3f674")
    check("hash notices an edit", criteria_hash([criteria[0].replace("test", "check"), criteria[1]]) != "6ba3f674", True)
    check("hash notices a removal", criteria_hash(criteria[:1]) != "6ba3f674", True)
    check("hash joins with newlines", criteria_hash(["A", "B"]), "23519a43")
    check("freeze hash is the criteria hash, then the started and budget digest",
          (freeze_hash(criteria, "2026-12-14", "10d"), freeze_hash(criteria, "2026-12-15", "10d"),
           freeze_hash(criteria, "2026-12-14", "11d"),
           freeze_hash([criteria[0].replace("[ ]", "[x]"), criteria[1]], "2026-12-14", "10d")),
          ("6ba3f674d512ad86", "6ba3f6742990df00", "6ba3f674f073e3f1", "6ba3f674d512ad86"))
    check("start writes the sixteen-hex form", "- criteria-hash: 6ba3f674d512ad86" in started, True)
    legacy = started.replace("- criteria-hash: 6ba3f674d512ad86", "- criteria-hash: 6ba3f674")
    check("a criteria-only hash of an older version still lints clean, and still trips on a criterion",
          (rules(ANALYSIS, legacy), rules(ANALYSIS, legacy.replace("make test", "make check"))), ([], ["criteria-frozen"]))

    def moved(text: str, old: str, new: str) -> str:
        return (text.replace(old, new, 1).replace("- deadline: 2026-12-24", "- deadline: 2026-12-26")
                .replace("\ndeadline: 2026-12-24", "\ndeadline: 2026-12-26"))

    on_started = moved(started, "- started: 2026-12-14", "- started: 2026-12-16")
    on_budget = moved(started, "- budget: 10d", "- budget: 12d")
    check("started or budget moved together with the deadline trip the freeze, with the message for them",
          [[(f.rule, "never change" in f.message) for f in lint_texts(ANALYSIS, text, "a", "r")] for text in (on_started, on_budget)],
          [[("criteria-frozen", True)], [("criteria-frozen", True)]])
    check("a criterion trips the freeze with the message for criteria",
          [(f.rule, "roadmap.py except" in f.message) for f in lint_texts(ANALYSIS, noted, "a", "r")], [("criteria-frozen", True)])
    for label, text in (("started", on_started), ("budget", on_budget)):
        dated = text.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 moved\n", 1)
        check(f"except refuses a changed {label} even with a line dated today",
              raises(lambda: except_text(dated, "M1", date(2026, 12, 16))), True)
    legacy_noted = legacy.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 hash upgraded\n", 1)
    upgraded_text, upgraded_message = except_text(legacy_noted, "M1", date(2026, 12, 16))
    check("except writes the sixteen-hex form over an older hash",
          (upgraded_message, "- criteria-hash: 6ba3f674d512ad86" in upgraded_text, rules(ANALYSIS, upgraded_text)),
          ("recorded the criteria of M1", True, []))
    recorded_again, _ = except_text(noted, "M1", date(2026, 12, 16))
    check("except keeps the started and budget half when it records a criterion",
          [line for line in recorded_again.split("\n") if line.startswith("- criteria-hash:")][0].endswith("d512ad86"), True)
    ready_noted = noted.replace("- status: active", "- status: ready").replace("ready-since:", "ready-since: 2026-12-20")
    try:
        except_text(ready_noted, "M1", date(2026, 12, 16))
        check("except on a ready milestone", "recorded", "refused")
    except Refusal as exc:
        check("except on a ready milestone says to go through check", "/apogee:roadmap check" in str(exc), True)
    check("except refuses a line dated after today", raises(lambda: except_text(noted, "M1", date(2026, 12, 15))), True)

    before, after = ROADMAP.split("\n"), started.split("\n")
    changed = sorted(new for old, new in zip(before, after) if old != new)
    check("start rewrites only its lines", changed, sorted([
        "- status: active", "- started: 2026-12-14", "- deadline: 2026-12-24", "- criteria-hash: 6ba3f674d512ad86", "deadline: 2026-12-24",
    ]))
    check("start keeps the line count", len(before), len(after))
    check("start keeps CRLF", start_text(ROADMAP.replace("\n", "\r\n"), "M1", TODAY), started.replace("\n", "\r\n"))
    for label, text, target in (
        ("start refuses an unknown milestone", ROADMAP, "M9"),
        ("start refuses a later milestone", ROADMAP, "M2"),
        ("start refuses a started milestone", started, "M1"),
    ):
        try:
            start_text(text, target, TODAY)
            check(label, "started", "refused")
        except Refusal:
            pass

    info = status_info(started, "main", date(2026, 12, 17), lambda since: None)
    check("status current", (info["current"], info["name"], info["status"]), ("M1", "Core", "active"))
    check("status dates", (info["started"], info["deadline"], info["days_left"]), ("2026-12-14", "2026-12-24", 7))
    check("status counts", (info["scope"], info["criteria"], info["frozen"]),
          ({"must_open": 1, "must_done": 0, "nice_open": 1}, {"open": 2, "done": 0}, True))
    check("status human line", format_status(info), "M1 1.0.0 Core: active, 7 days left, 1 must-have and 2 criteria open")
    planned = status_info(ROADMAP, "main", TODAY, lambda since: None)
    check("status planned", (planned["days_left"], planned["frozen"], planned["started"]), (None, False, None))
    check("status planned human line", format_status(planned), "M1 1.0.0 Core: planned, not started, 1 must-have and 2 criteria open")
    done = started.replace("- [ ] F-01 One", "- [x] F-01 One").replace("- [ ] It works", "- [x] It works")
    check("status ticked", status_info(done, "main", TODAY, lambda since: None)["scope"]["must_done"], 1)
    check("status overdue", format_status(status_info(started, "main", date(2026, 12, 26), lambda since: None)).split(", ")[1], "2 days overdue")
    check("status tag", status_info(started, "main", TODAY, lambda since: "5.6.0")["tag_after_start"], "5.6.0")

    check("tag after started", newest_tag_after("5.6.0 2026-12-15\n5.5.0 2026-12-01\n", "2026-12-14"), "5.6.0")
    check("tag on the start day", newest_tag_after("5.6.0 2026-12-14\n", "2026-12-14"), None)
    check("no tags", newest_tag_after("", "2026-12-14"), None)
    check("a pre-release tag is not the release",
          (newest_tag_after("5.7.0-rc.1 2026-12-16\n5.6.0 2026-12-15\n", "2026-12-14"),
           newest_tag_after("v6.0.0-beta.2 2026-12-16\n6.0.0-alpha.1 2026-12-15\n", "2026-12-14"),
           newest_tag_after("5.7.0-rc.1 2026-12-16\n5.5.0 2026-12-01\n", "2026-12-14")),
          ("5.6.0", None, None))
    check("a name that only looks like a pre-release is a tag", newest_tag_after("release-candidate 2026-12-15\n", "2026-12-14"),
          "release-candidate")

    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (("analysis.md", ANALYSIS_TWO), ("roadmap.md", ROADMAP), ("roadmap-ios.md", ROADMAP_IOS)):
            with open(os.path.join(tmp, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        check("cli lint clean", run(["lint", tmp]), (0, ""))
        check("cli lint track", run(["lint", tmp, "--track", "ios"]), (0, ""))
        check("cli lint missing track", run(["lint", tmp, "--track", "web"])[0], 2)
        with open(os.path.join(tmp, "roadmap-ios.md"), "w", encoding="utf-8", newline="") as handle:
            handle.write(ROADMAP)
        code, out = run(["lint", tmp, "--track", "ios"])
        check("cli lint of a feature placed in two tracks", (code, out.count("feature-placement")), (1, 5))
        with open(os.path.join(tmp, "roadmap-ios.md"), "w", encoding="utf-8", newline="") as handle:
            handle.write(ROADMAP_IOS)
        check("cli lint missing dir", run(["lint", os.path.join(tmp, "nope")])[0], 2)
        check("cli bad date", run(["status", tmp, "--today", "soon"])[0], 2)
        check("cli start refuses", run(["start", tmp, "M2", "--today", "2026-12-14"])[0], 1)
        check("cli start, with the note of a milestone that has no estimate",
              run(["start", tmp, "M1", "--today", "2026-12-14"]),
              (0, "note: M1 has no estimate: its budget of 10d rests on nothing recorded\n"))
        code, out = run(["status", tmp, "--json", "--today", "2026-12-17"])
        check("cli status json", (code, json.loads(out)["days_left"]), (0, 7))
        check("cli status human", run(["status", tmp, "--today", "2026-12-17"]),
              (0, "M1 1.0.0 Core: active, 7 days left, 1 must-have and 2 criteria open\n"))
        with open(os.path.join(tmp, "roadmap.md"), encoding="utf-8", newline="") as handle:
            check("cli start wrote the file", handle.read(), started)
        check("cli start twice", run(["start", tmp, "M1"])[0], 1)

    with tempfile.TemporaryDirectory() as tmp_t:
        for name, text in (("analysis.md", ANALYSIS), ("roadmap.md", ROADMAP.replace("- [ ] F-01 One", "- [ ] F-01 One (R38)"))):
            with open(os.path.join(tmp_t, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        today = date.today().isoformat()
        check("term add refuses an id of the roadmap and a word that needs no term, and writes nothing",
              (run(["term", "add", "R38", "F-01", "--dir", tmp_t])[0], run(["term", "add", "Core", "--dir", tmp_t])[0],
               os.path.exists(os.path.join(tmp_t, TERMS_FILE))), (1, 1, False))
        check("lint refuses a plan number", run(["lint", tmp_t])[0], 1)
        check("term add allows a soft name once", (run(["term", "add", "R38", "--dir", tmp_t]),
                                                   run(["term", "add", "R38", "--dir", tmp_t])),
              ((0, "added R38\n"), (0, f"R38 is allowed since {today}\n")))
        check("lint passes with the term, and the list shows it",
              (run(["lint", tmp_t]), run(["term", "list", "--dir", tmp_t])), ((0, ""), (0, f"R38 {today}\n")))
        check("term remove brings the refusal back, and refuses a word that is no term",
              (run(["term", "remove", "R38", "--dir", tmp_t])[0], run(["lint", tmp_t])[0], run(["term", "remove", "R38", "--dir", tmp_t])[0]),
              (0, 1, 1))

    shipped = started.replace("- status: active", "- status: shipped", 1).replace(
        "- released-as:\n", "- released-as: v1.2.0\n", 1)
    check("a shipped milestone holds no unticked must-have, a ticked one or a nice-to-have may stay",
          ("shipped-open" in rules(ANALYSIS, shipped),
           "shipped-open" in rules(ANALYSIS, shipped.replace("- [ ] F-01 One", "- [x] F-01 One"))),
          (True, False))
    check("a shipped milestone may have no must-have left, an active one may not",
          ("scope-size" in rules(ANALYSIS, shipped.replace("- [ ] F-01 One\n", "")),
           "scope-size" in rules(ANALYSIS, started.replace("- [ ] F-01 One\n", ""))), (False, True))
    check("the finding for it names the line", [f.line for f in lint_texts(ANALYSIS, shipped, "a", "r") if f.rule == "shipped-open"],
          [next(no for no, line in enumerate(shipped.split("\n"), 1) if line == "- [ ] F-01 One")])

    def moved_to_later(text: str) -> str:
        return (text.replace("### Scope\n- [ ] F-02 Two\n", "### Scope\n- [ ] F-03 Three\n")
                .replace("## Later\n- none", "## Later\n- F-02 Two"))

    check("a deferral is history once its milestone shipped, and still checked before",
          ("deferred-placement" in rules(ANALYSIS, moved_to_later(shipped)),
           "deferred-placement" in rules(ANALYSIS, moved_to_later(ROADMAP)),
           "deferred-placement" in rules(ANALYSIS, moved_to_later(started.replace("- status: active", "- status: dropped", 1)))),
          (False, True, False))

    dropped_m1 = (started.replace("- status: active", "- status: dropped", 1).replace("current: M1", "current: M2", 1)
                  .replace("\ndeadline: 2026-12-24\n", "\ndeadline:\n", 1))
    many = "- [ ] F-01 One\n- [ ] T-01 Check\n- [ ] T-02 a\n- [ ] T-03 b\n- [ ] T-04 c\n- [ ] T-05 d"
    check("a dropped milestone lints clean and its items count as placed",
          (rules(ANALYSIS, dropped_m1), rules(ANALYSIS, dropped_m1.replace("- [ ] F-01 One\n- [ ] ~T-01 Check", many))),
          ([], []))
    check("the same scope in an active milestone is over the cap",
          rules(ANALYSIS, started.replace("- [ ] F-01 One\n- [ ] ~T-01 Check", many)), ["scope-size"])
    check("a milestone dropped before it started lints clean",
          rules(ANALYSIS, ROADMAP.replace("- status: planned", "- status: dropped", 1).replace("current: M1", "current: M2", 1)), [])
    check("a dropped milestone has no released-as, and is not the current one",
          ("released-as" in rules(ANALYSIS, dropped_m1.replace("- released-as:", "- released-as: 1.0.0", 1)),
           status_info(dropped_m1, "main", TODAY, lambda since: None)["current"]),
          (True, "M2"))
    check("the next milestone starts after a dropped one", "- status: active" in start_text(dropped_m1, "M2", TODAY), True)
    check("a dropped milestone after one not finished is out of order", "status-order" in rules(
        ANALYSIS, ROADMAP.replace("- status: planned\n- target: 1.1.0", "- status: dropped\n- target: 1.1.0")), True)

    sha = "a" * 40
    must_done = started.replace("- [ ] F-01 One", "- [x] F-01 One").replace("- [ ] It works", "- [x] It works")
    built, by_hand = done_text(must_done, "M1", sha)
    check("done closes the milestone, names what is left to verify and lints clean",
          (by_hand, "- status: done" in built, f"- depends: none\n- built: {sha}\n" in built, "\ncurrent: M2\ndeadline:\n" in built,
           rules(ANALYSIS, built)),
          (["It shows. manual: open the page \u2192 it renders"], True, True, True, []))
    check("done keeps CRLF", done_text(must_done.replace("\n", "\r\n"), "M1", sha)[0], built.replace("\n", "\r\n"))
    check("done refuses an open must-have, an open cmd criterion, a planned and a done milestone",
          [raises(lambda text=text, m=m: done_text(text, m, sha)) for text, m in (
              (started, "M1"), (must_done.replace("- [x] It works", "- [ ] It works"), "M1"),
              (must_done.replace("- [x] F-01 One", "- [ ] F-01 One"), "M1"), (must_done, "M2"), (built, "M1"))], [True] * 5)
    check("the next milestone starts after a done one", rules(ANALYSIS, start_text(built, "M2", TODAY)), [])
    check("built belongs to a finished milestone, is a full hash, and done needs it",
          ("built" in rules(ANALYSIS, built.replace(f"- built: {sha}\n", "")),
           "built" in rules(ANALYSIS, built.replace(sha, "abc1234")),
           "built" in rules(ANALYSIS, started.replace("- depends: none\n", f"- depends: none\n- built: {sha}\n", 1))),
          (True, True, True))
    check("a done milestone keeps its commit when it ships", "built" in rules(
        ANALYSIS, built.replace("- status: done", "- status: shipped").replace("- released-as:\n", "- released-as: 1.0.0\n", 1)), False)
    check("a done milestone holds no unticked must-have",
          "shipped-open" in rules(ANALYSIS, built.replace("- [x] F-01 One", "- [ ] F-01 One")), True)
    second = start_text(built, "M2", TODAY)
    waiting = status_info(second, "main", TODAY, lambda since: "1.0.0")
    check("status names the current milestone, then what waits for a release",
          (waiting["current"], format_status(waiting).split("\n")[1]),
          ("M2", "M1 1.0.0 Core: done, not released, 1 criterion to verify by hand:"))
    check("status prints what is left to verify", format_status(waiting).split("\n")[2:],
          ["  It shows. manual: open the page \u2192 it renders"])
    out_in = status_info(second, "main", TODAY, lambda since: "1.0.0", lambda commit: "1.0.0")
    check("the release of a done milestone is not taken for the current one's",
          (waiting["tag_after_start"], out_in["tag_after_start"], out_in["built"][0]["released_in"]), ("1.0.0", None, "1.0.0"))
    ready_second = second.replace("- status: active", "- status: ready").replace("\nready-since:", "\nready-since: 2026-12-20")
    check("a ready milestone is offered the tag even when it also holds an earlier one",
          status_info(ready_second, "main", TODAY, lambda since: "1.1.0", lambda commit: "1.1.0")["tag_after_start"], "1.1.0")
    check("only a final version tag of this track is a release",
          (release_tag("nightly-7\nandroid-2.0.0\n1.0.0-rc.1\nios-1.0.0\n", {"android"}), release_tag("android-v2.0.0\nv1.0.0\n", {"android"}),
           release_tag("nightly\n", set())), ("ios-1.0.0", "v1.0.0", None))
    through = through_text(started, "M2")
    check("through is written once, replaced after, and lints clean",
          ("\nready-since:\nplanned-through: M2\n---" in through, through_text(through, "M1").count("planned-through"), rules(ANALYSIS, through),
           "frontmatter-planned-through" in rules(ANALYSIS, through.replace("through: M2", "through: M9"))), (True, 1, [], True))
    check("through keeps CRLF, refuses an unknown and a finished milestone",
          (through_text(started.replace("\n", "\r\n"), "M2") == through.replace("\n", "\r\n"),
           raises(lambda: through_text(started, "M9")), raises(lambda: through_text(built, "M1"))), (True, True, True))
    check("a sha-256 repository's commit is a valid built", "built" in rules(ANALYSIS, built.replace(sha, "a" * 64)), False)
    check("status with every milestone finished and one not released", format_status(status_info(
        dropped_m1.replace("- status: planned", "- status: dropped").replace("- status: dropped", "- status: done", 1)
        .replace("- [ ] F-01 One", "- [x] F-01 One"), "main", TODAY, lambda since: None)).split("\n")[0], "no milestone in work")

    questions = ANALYSIS.replace("## Open questions\n- none",
                                 "## Open questions\n- Q-01 Does a refund need a second approval. answer by: M2\n"
                                 "- Q-02 Which provider? answer by: M1\n- Q-03 No milestone yet\n- Q-04 Late one. answer by: M3")
    check("open questions due at a milestone or before it",
          (due_questions(questions, 1), due_questions(questions, 2), due_questions(ANALYSIS, 5)),
          (["Q-02 Which provider? (answer by M1)"],
           ["Q-01 Does a refund need a second approval (answer by M2)", "Q-02 Which provider? (answer by M1)"], []))
    spellings = ANALYSIS.replace("## Open questions\n- none",
                                 "## Open questions\n- Q-05 Which provider. answer by: M1.\n- Q-04 Which host (answer by: M1)\n"
                                 "- Q-06 Which tax answer by: M1 is it\n- Q-07 [answer by: M2] Which plan")
    check("an open question is a line with `answer by: M<n>` anywhere in it",
          due_questions(spellings, 1), ["Q-05 Which provider (answer by M1)", "Q-04 Which host (answer by M1)",
                                        "Q-06 Which tax is it (answer by M1)"])
    check("a later question waits", due_questions(spellings, 2)[-1], "Q-07 Which plan (answer by M2)")
    with tempfile.TemporaryDirectory() as tmp_q:
        for name, text in (("analysis.md", questions), ("roadmap.md", ROADMAP)):
            with open(os.path.join(tmp_q, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        check("start prints a note for each open question that is due, and still starts",
              run(["start", tmp_q, "M1", "--today", "2026-12-14"]),
              (0, "note: open question Q-02 Which provider? (answer by M1): answer it before the work that needs it\n"
                  "note: M1 has no estimate: its budget of 10d rests on nothing recorded\n"))

    placed_apart = [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r", NO_CONTEXT, [ROADMAP_IOS])]
    check("two tracks over one analysis: each lints clean next to the other",
          (placed_apart, [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP_IOS, "a", "r", NO_CONTEXT, [ROADMAP])]), ([], []))
    check("a track alone misses the features of the other",
          [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r")], ["feature-placement", "feature-placement"])
    check("a feature placed in both tracks is a finding in each",
          ([f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r", NO_CONTEXT, [ROADMAP])].count("feature-placement"),
           [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r", NO_CONTEXT, [ROADMAP_IOS, ROADMAP_IOS])].count("feature-placement")),
          (5, 0))
    check("target below a shipped release", "target-order" in rules(ANALYSIS, shipped), True)
    check("target above a shipped release", "target-order" in rules(ANALYSIS, shipped.replace("- target: 1.1.0", "- target: 1.3.0")), False)
    coded_line = "- [ ] F-01 One (W4)"
    check("lint refuses a plan number in an item line",
          rules(ANALYSIS, ROADMAP.replace("- [ ] F-01 One", coded_line)), ["title-code"])
    check("lint refuses it in a shipped milestone too, since sync publishes that one as well",
          "title-code" in rules(ANALYSIS, shipped.replace("- [ ] F-01 One", coded_line)), True)
    check("lint refuses a br id as people shorten it when br is known",
          [f.rule for f in lint_texts(ANALYSIS, ROADMAP.replace("- [ ] F-01 One", "- [ ] F-01 One (core-zlg9)"),
                                      "analysis.md", "roadmap.md",
                                      make_context(BrKnown(["core-one-zlg9"], ["core"])))], ["title-code"])
    check("version of a tag", (parse_version("v1.2.0", TAG_VERSION), parse_version("ios-2.0.1", TAG_VERSION)), ((1, 2, 0), (2, 0, 1)))

    self_test_links(started, shipped, check)
    self_test_advance(through, through_text(must_done, "M2"), through_text(built, "M2"), check)
    self_test_tracker(started, check)
    self_test_estimate(run, check)

    for failure in failures:
        print(failure)
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

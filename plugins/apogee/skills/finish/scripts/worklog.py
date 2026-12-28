#!/usr/bin/env python3
"""worklog: how long a work branch really took, from git and the time it was opened.

Usage: worklog.py begin [--branch NAME]
       worklog.py snapshot [--branch NAME] [--base BRANCH]
       worklog.py record --branch NAME [--mode lead|solo|run-plan] [--item TOKEN] [--data DIR]
       worklog.py history [--json] [--limit N] [--data DIR] [--all-projects]
       worklog.py span <from> <to> [--json]
       worklog.py backfill [--data DIR]
       worklog.py --test

Run from inside the repository the branch lives in.
  begin     note that the branch was opened now; an earlier note is kept, unless the branch was
            created after it (a deleted branch of the same name left it)
  snapshot  on the branch, before the git-flow finish deletes it: its commits against the base
  record    right after the merge: append the branch to docs/apogee/worklog.jsonl of the main
            checkout, and to DIR/worklog.jsonl with --data
  history   finished branches, newest first: the journal, plus merges on develop it does not hold
  span      one interval over the commits in from..to (`-` for the root), for a milestone;
            parallel branches are not summed
  backfill  write the merges history derives from git into the journal

Only feature and bugfix branches (the git-flow prefixes) are history. A project without
docs/apogee/ in its main checkout gets no journal there: DIR/worklog.jsonl stands in for it.

Exit 0, except a refusal: one line on stderr, exit 2.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

Row = Dict[str, Any]

PAUSE = timedelta(minutes=60)
# Test-only: a fixed ISO 8601 "now", so that --test does not depend on the clock.
NOW_ENV = "APOGEE_WORKLOG_NOW"
JOURNAL = "worklog.jsonl"
PENDING_DIR = "apogee-worklog"
MERGE_SUBJECT = re.compile(r"^Merge branch '([^']+)'(?: into (\S+))?$")
ROW_KEYS = ("project", "path", "branch", "type", "started", "start_source", "ended", "minutes",
            "active_minutes", "commits", "files", "insertions", "deletions", "gaps", "mode", "item", "head")


class Refusal(Exception):
    pass


class Merge(NamedTuple):
    branch: str
    first: str
    head: str
    ended: str


# git

def run_git(args: Sequence[str]) -> Tuple[int, str, str]:
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refusal(f"git {args[0]}: {exc}")
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def git(*args: str) -> str:
    code, out, err = run_git(args)
    if code != 0:
        reason = err.splitlines()[0] if err else f"exit {code}"
        raise Refusal(f"git {' '.join(args)}: {reason}")
    return out


def git_try(*args: str) -> Optional[str]:
    code, out, _ = run_git(args)
    return out if code == 0 else None


def commit_sha(ref: str) -> str:
    return git("rev-parse", "--verify", f"{ref}^{{commit}}")


def project_root() -> str:
    """The main checkout of the project: the superproject's for a submodule, the common one for a
    linked worktree."""
    superproject = git_try("rev-parse", "--show-superproject-working-tree")
    where = ["-C", superproject] if superproject else []
    return os.path.dirname(git(*where, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def develop_branch() -> str:
    return git_try("config", "--get", "gitflow.branch.develop") or "develop"


def current_branch() -> str:
    name = git("branch", "--show-current")
    if not name:
        raise Refusal("HEAD is detached; pass --branch")
    return name


def work_prefixes() -> Tuple[str, str]:
    return (git_try("config", "--get", "gitflow.prefix.feature") or "feature/",
            git_try("config", "--get", "gitflow.prefix.bugfix") or "bugfix/")


def branch_created(branch: str) -> Optional[datetime]:
    """When the local branch was created, from its reflog; None when the reflog does not say (off,
    or its first entry expired). The entry's own date is in %gd: %cI is the commit's date."""
    out = git_try("reflog", "show", "--date=iso-strict", "--format=%gd%x09%gs", f"refs/heads/{branch}", "--")
    if not out:
        return None
    selector, subject = out.splitlines()[-1].split("\t", 1)
    if not subject.startswith("branch: Created"):
        return None
    return parse_time(selector[selector.rindex("@{") + 2:-1])


def commit_times(spec: str) -> List[Tuple[datetime, datetime]]:
    """(author date, committer date) of every commit in the range."""
    lines = git("log", "--format=%aI %cI", spec, "--").splitlines()
    return [(parse_time(author), parse_time(committer))
            for author, committer in (line.split() for line in lines)]


def diff_stats(spec: str) -> Tuple[int, int, int]:
    # --numstat rather than --shortstat: the latter's summary line follows the user's locale.
    files = insertions = deletions = 0
    for line in git("diff", "--numstat", spec, "--").splitlines():
        added, removed, _ = line.split("\t", 2)
        files += 1
        insertions += int(added) if added.isdigit() else 0
        deletions += int(removed) if removed.isdigit() else 0
    return files, insertions, deletions


def is_ancestor(commit: str, of: str) -> bool:
    return run_git(["merge-base", "--is-ancestor", commit, of])[0] == 0


def branch_merges(spec: str, first_parent: bool = True) -> List[Merge]:
    """Merges of work branches into the base branch: those on its own line, or all in the range."""
    base = develop_branch()
    prefixes = work_prefixes()
    walk = ["--first-parent"] if first_parent else []
    out = git_try("log", *walk, "--merges", "--format=%P%x09%cI%x09%s", spec, "--")
    merges: List[Merge] = []
    for line in (out or "").splitlines():
        parents, ended, subject = line.split("\t", 2)
        match = MERGE_SUBJECT.match(subject)
        if not match or not match.group(1).startswith(prefixes) or match.group(2) not in (None, base):
            continue
        first, head = parents.split()[:2]
        merges.append(Merge(match.group(1), first, head, stamp(parse_time(ended))))
    return merges


def covers(row: Row, merge: Merge) -> bool:
    """Whether the journal row is the branch this merge brought in. The row's head may be older
    than the merged tip: commits can follow the snapshot."""
    head = row["head"]
    if row["branch"] != merge.branch or not head:
        return False
    return head == merge.head or (is_ancestor(head, merge.head) and not is_ancestor(head, merge.first))


# time

def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def now() -> str:
    return os.environ.get(NOW_ENV) or stamp(datetime.now().astimezone())


def whole_minutes(interval: timedelta) -> int:
    return int(interval.total_seconds() // 60)


def pauses(start: datetime, points: Sequence[datetime], end: datetime) -> List[Tuple[datetime, datetime]]:
    """The intervals over an hour between consecutive points; points outside start..end are
    moved to its edge."""
    ordered = sorted([start, *(min(max(point, start), end) for point in points), end])
    return [(a, b) for a, b in zip(ordered, ordered[1:]) if b - a > PAUSE]


def stamped(gaps: List[Tuple[datetime, datetime]]) -> List[List[str]]:
    return [[stamp(a), stamp(b)] for a, b in gaps]


def idle(gaps: List[Tuple[datetime, datetime]]) -> timedelta:
    return sum((b - a for a, b in gaps), timedelta())


def duration(minutes: int) -> str:
    if minutes < 5:
        return "<5m"
    rounded = (minutes + 2) // 5 * 5
    return f"{rounded // 60}h {rounded % 60:02d}m"


def when(text: str) -> str:
    return parse_time(text).strftime("%Y-%m-%d %H:%M")


def worked(row: Row) -> str:
    """Elapsed time, and the time without pauses when it differs."""
    if row["active_minutes"] == row["minutes"]:
        return duration(row["minutes"])
    return f"{duration(row['minutes'])} elapsed, {duration(row['active_minutes'])} without pauses"


def pause_list(gaps: List[List[str]]) -> str:
    return ", ".join(f"{when(a)}->{when(b)}" for a, b in gaps)


# files

def pending_path(branch: str) -> str:
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.join(common, PENDING_DIR, branch.replace("/", "__") + ".json")


def read_pending(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return None
    except ValueError:
        raise Refusal(f"{path} is not JSON")
    if not isinstance(data, dict):
        raise Refusal(f"{path} is not a JSON object")
    return data


def write_pending(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data) + "\n")


def journal_path(root: str) -> str:
    return os.path.join(root, "docs", "apogee", JOURNAL)


def read_journal(path: str) -> List[Row]:
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except FileNotFoundError:
        return []
    rows: List[Row] = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        if isinstance(row, dict) and all(key in row for key in ROW_KEYS):
            rows.append(row)
        else:
            print(f"worklog.py: {path}:{number}: not a worklog row, skipped", file=sys.stderr)
    return rows


def has_journal(root: str) -> bool:
    return os.path.isdir(os.path.dirname(journal_path(root)))


def same_project(row: Row, root: str) -> bool:
    return row["path"] == root


def project_rows(root: str, data_dir: Optional[str]) -> List[Row]:
    """This project's finished branches: its journal, else its rows of the machine-wide copy."""
    if has_journal(root):
        return read_journal(journal_path(root))
    if not data_dir:
        return []
    return [row for row in read_journal(os.path.join(data_dir, JOURNAL)) if same_project(row, root)]


def append_rows(path: str, rows: List[Row]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+b") as handle:
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                handle.write(b"\n")
        handle.write("".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))


def copy_rows(data_dir: Optional[str], rows: List[Row], skip_held_of: Optional[str] = None) -> bool:
    """Append to the machine-wide copy; with skip_held_of (a project root), leave out the branches
    and heads it already holds for that project. False when there is no copy to write to."""
    if not data_dir:
        return False
    path = os.path.join(data_dir, JOURNAL)
    try:
        if skip_held_of:
            held = {(row["branch"], row["head"]) for row in read_journal(path)
                    if same_project(row, skip_held_of)}
            rows = [row for row in rows if (row["branch"], row["head"]) not in held]
        if rows:
            append_rows(path, rows)
    except OSError as exc:
        print(f"worklog.py: the machine-wide copy was not written: {exc}", file=sys.stderr)
        return False
    return True


# rows

def build_row(root: str, branch: str, base: str, head: str, started: Optional[str], ended: str,
              mode: Optional[str], item: Optional[str]) -> Row:
    times = commit_times(f"{base}..{head}")
    first = min((author for author, _ in times), default=None)
    end = parse_time(ended)
    begun = parse_time(started) if started else first or end
    files, insertions, deletions = diff_stats(f"{base}...{head}")
    gaps = pauses(begun, [committer for _, committer in times], end)
    return {
        "project": os.path.basename(root),
        "path": root,
        "branch": branch,
        "type": branch.split("/", 1)[0],
        "started": stamp(begun),
        "start_source": "recorded" if started else "first-commit",
        "ended": ended,
        "minutes": whole_minutes(end - begun),
        "active_minutes": whole_minutes(end - begun - idle(gaps)),
        "commits": len(times),
        "files": files,
        "insertions": insertions,
        "deletions": deletions,
        "gaps": stamped(gaps),
        "mode": mode,
        "item": item,
        "head": head,
    }


def derived_row(root: str, merge: Merge) -> Optional[Row]:
    """The row of a merge the journal does not hold; None, with a note, when git cannot tell."""
    try:
        return build_row(root, merge.branch, merge.first, merge.head, None, merge.ended, None, None)
    except (Refusal, ValueError) as exc:
        print(f"worklog.py: the merge of {merge.branch} is skipped: {exc}", file=sys.stderr)
        return None


def unrecorded_merges(rows: List[Row]) -> List[Merge]:
    return [merge for merge in branch_merges(develop_branch())
            if not any(covers(row, merge) for row in rows)]


def longest_pause(gaps: List[List[str]]) -> int:
    return max(whole_minutes(parse_time(b) - parse_time(a)) for a, b in gaps)


def summary(row: Row) -> str:
    text = f"{row['branch']}: {when(row['started'])} -> {when(row['ended'])}, {worked(row)}"
    if row["gaps"]:
        text += f", longest pause {duration(longest_pause(row['gaps']))}"
    if row["start_source"] == "first-commit":
        text += " (counted from the first commit)"
    return text


def history_line(row: Row) -> str:
    text = (f"{row['project']} {row['branch']} | {when(row['started'])} -> {when(row['ended'])} | "
            f"{worked(row)} | {row['commits']} commits, {row['files']} files, "
            f"+{row['insertions']} -{row['deletions']} | {row['mode'] or '-'} | start: {row['start_source']}")
    if row["gaps"]:
        text += f" | pauses: {pause_list(row['gaps'])}"
    return text


def newest_first(row: Row) -> datetime:
    return parse_time(row["ended"])


# commands

def stale(pending: Dict[str, Any], branch: str) -> bool:
    """A note older than the branch belongs to a deleted branch of the same name."""
    started, created = pending.get("started"), branch_created(branch)
    return bool(started and created and parse_time(started) < created)


def run_begin(args: argparse.Namespace) -> None:
    branch = args.branch or current_branch()
    path = pending_path(branch)
    pending = read_pending(path)
    if pending is None or stale(pending, branch):
        pending = {"branch": branch, "started": now()}
        write_pending(path, pending)
    print(f"started {pending.get('started') or 'unknown'}")


def run_snapshot(args: argparse.Namespace) -> None:
    branch = args.branch or current_branch()
    base_name = args.base or develop_branch()
    head = commit_sha(branch)
    base = git("merge-base", base_name, head)
    path = pending_path(branch)
    pending = read_pending(path)
    if pending is None or stale(pending, branch):
        pending = {"branch": branch, "started": None}
    times = commit_times(f"{base}..{head}")
    if not times and pending.get("head"):
        print(f"snapshot kept for {branch}: it has nothing beyond {base_name} now")
        return
    first = stamp(min(author for author, _ in times)) if times else None
    pending.update(base=base, head=head, first_commit=first)
    write_pending(path, pending)
    print(f"snapshot {branch}: {len(times)} commits beyond {base_name}")


def run_record(args: argparse.Namespace) -> None:
    path = pending_path(args.branch)
    pending = read_pending(path)
    if not pending or not pending.get("head") or not pending.get("base"):
        raise Refusal(f"no snapshot for {args.branch}")
    root = project_root()
    row = build_row(root, args.branch, pending["base"], pending["head"], pending.get("started"), now(),
                    args.mode, args.item or None)
    journal = has_journal(root)
    if journal:
        append_rows(journal_path(root), [row])
    copied = copy_rows(args.data, [row])
    # A row written nowhere keeps its snapshot, so that record can be run again.
    if journal or copied:
        os.remove(path)
    print(summary(row))
    if not journal:
        outcome = "recorded in the machine-wide copy only" if copied else "nothing recorded, the snapshot is kept"
        print(f"no docs/apogee/ in {root}: {outcome}")


def run_history(args: argparse.Namespace) -> None:
    root = project_root()
    rows = project_rows(root, args.data)
    candidates: List[Tuple[datetime, Any]] = [(newest_first(row), row) for row in rows]
    candidates += [(parse_time(merge.ended), merge) for merge in unrecorded_merges(rows)]
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    shown: List[Row] = []
    # Git statistics are read only for the merges that make the limit.
    for _, entry in candidates:
        if len(shown) == args.limit:
            break
        row = derived_row(root, entry) if isinstance(entry, Merge) else entry
        if row:
            shown.append(row)
    if args.all_projects and args.data:
        others = [row for row in read_journal(os.path.join(args.data, JOURNAL)) if not same_project(row, root)]
        shown += sorted(others, key=newest_first, reverse=True)[:args.limit]
    if args.json:
        print(json.dumps(shown, indent=2))
        return
    if not shown:
        print("no finished branches yet: nothing to compare with")
        return
    recorded = sum(row["start_source"] == "recorded" for row in shown)
    print(f"{len(shown)} branches: {recorded} with a recorded start, {len(shown) - recorded} derived from "
          "the first commit; a derived start understates the work before the first commit")
    for row in shown:
        print(history_line(row))


def run_span(args: argparse.Namespace) -> None:
    end_sha = commit_sha(args.end)
    spec = end_sha if args.start == "-" else f"{commit_sha(args.start)}..{end_sha}"
    log = git("log", "--format=%H %aI %cI", spec, "--")
    if not log:
        raise Refusal(f"no commits in {args.start}..{args.end}")
    commits = {sha: (parse_time(author), parse_time(committer))
               for sha, author, committer in (line.split() for line in log.splitlines())}
    rows = [row for row in read_journal(journal_path(project_root())) if row["head"] in commits]
    recorded = [(parse_time(row["started"]), f"recorded start of {row['branch']}")
                for row in rows if row["start_source"] == "recorded"]
    oldest = (min(author for author, _ in commits.values()), "oldest commit's author date")
    start, found_by = min([*recorded, oldest], key=lambda candidate: candidate[0])
    end = parse_time(git("log", "-1", "--format=%cI", end_sha, "--"))
    # A recorded start is activity too: the work before a branch's first commit is not a pause.
    points = [committer for _, committer in commits.values()] + [moment for moment, _ in recorded]
    gaps = pauses(start, points, end)
    # Every merge of the range, not its first-parent line: on main that line holds the releases.
    merges = branch_merges(spec, first_parent=False)
    unmerged = [row for row in rows if not any(covers(row, merge) for merge in merges)]
    result = {
        "from": args.start,
        "to": args.end,
        "start": stamp(start),
        "start_source": found_by,
        "end": stamp(end),
        "minutes": whole_minutes(end - start),
        "pauses": stamped(gaps),
        "minutes_without_pauses": whole_minutes(end - start - idle(gaps)),
        "branches": len(merges) + len(unmerged),
    }
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"start: {when(result['start'])} ({found_by})")
    print(f"end: {when(result['end'])}")
    print(f"elapsed: {duration(result['minutes'])}")
    print(f"pauses: {pause_list(result['pauses']) or 'none'}")
    print(f"elapsed without pauses: {duration(result['minutes_without_pauses'])}")
    print(f"branches merged: {result['branches']}")


def run_backfill(args: argparse.Namespace) -> None:
    root = project_root()
    merges = sorted(unrecorded_merges(project_rows(root, args.data)), key=lambda merge: parse_time(merge.ended))
    rows = [row for row in (derived_row(root, merge) for merge in merges) if row]
    journal = has_journal(root)
    if journal and rows:
        append_rows(journal_path(root), rows)
    copied = copy_rows(args.data, rows, skip_held_of=root)
    print(f"backfilled {len(rows) if journal or copied else 0} rows")
    if not journal:
        outcome = "written to the machine-wide copy only" if copied else "nothing written"
        print(f"no docs/apogee/ in {root}: {outcome}")


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="worklog.py", description="How long a work branch took.")
    commands = parser.add_subparsers(dest="command", required=True)
    begin = commands.add_parser("begin")
    begin.add_argument("--branch")
    snapshot = commands.add_parser("snapshot")
    snapshot.add_argument("--branch")
    snapshot.add_argument("--base")
    record = commands.add_parser("record")
    record.add_argument("--branch", required=True)
    record.add_argument("--mode", choices=("lead", "solo", "run-plan"))
    record.add_argument("--item")
    record.add_argument("--data")
    history = commands.add_parser("history")
    history.add_argument("--json", action="store_true")
    history.add_argument("--limit", type=positive, default=20)
    history.add_argument("--data")
    history.add_argument("--all-projects", action="store_true")
    span = commands.add_parser("span")
    span.add_argument("start", metavar="from")
    span.add_argument("end", metavar="to")
    span.add_argument("--json", action="store_true")
    backfill = commands.add_parser("backfill")
    backfill.add_argument("--data")
    return parser


COMMANDS: Dict[str, Callable[[argparse.Namespace], None]] = {
    "begin": run_begin, "snapshot": run_snapshot, "record": run_record, "history": run_history,
    "span": run_span, "backfill": run_backfill,
}


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        COMMANDS[args.command](args)
    except (Refusal, OSError) as exc:
        print(f"worklog.py: {exc}", file=sys.stderr)
        return 2
    return 0


# self-test

def at(clock: str, day: int = 1) -> str:
    return f"2026-03-{day:02d}T{clock}:00+00:00"


class Sandbox:
    """A throwaway repository on `develop`, isolated from the user's git config."""

    def __init__(self, path: str, journal: bool = True) -> None:
        self.path = path
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith("GIT_") and key != NOW_ENV}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        os.makedirs(os.path.join(path, "docs", "apogee") if journal else path)
        self.git("init", "-q", "-b", "develop")

    def git(self, *args: str, when_: Optional[str] = None, cwd: Optional[str] = None) -> str:
        env = dict(self.env)
        if when_:
            env.update(GIT_AUTHOR_DATE=when_, GIT_COMMITTER_DATE=when_)
        return subprocess.run(["git", *args], cwd=cwd or self.path, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, name: str, when_: str, cwd: Optional[str] = None) -> str:
        with open(os.path.join(cwd or self.path, name), "a", encoding="utf-8") as handle:
            handle.write(f"{name}\n")
        self.git("add", name, cwd=cwd)
        self.git("commit", "-q", "-m", name, when_=when_, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def merge(self, branch: str, when_: str) -> None:
        self.git("switch", "-q", "develop")
        self.git("merge", "-q", "--no-ff", "--no-edit", branch, when_=when_)
        self.git("branch", "-q", "-d", branch)

    def open(self, branch: str, when_: str, *start: str) -> None:
        """Create the branch at a given time: the time goes into its reflog."""
        self.git("switch", "-q", "-c", branch, *start, when_=when_)

    def cli(self, *args: str, clock: Optional[str] = None, cwd: Optional[str] = None) -> Tuple[int, str, str]:
        env = dict(self.env)
        if clock:
            env[NOW_ENV] = clock
        result = subprocess.run([sys.executable, os.path.abspath(__file__), *args], cwd=cwd or self.path,
                                env=env, capture_output=True, text=True, timeout=60)
        return result.returncode, result.stdout.strip(), result.stderr.strip()


def run_self_test() -> int:
    import copy
    import tempfile

    failures: List[str] = []

    def check(label: str, got: object, want: object) -> None:
        if got == want:
            print(f"ok   {label}")
        else:
            failures.append(label)
            print(f"FAIL {label}: got {got!r}, want {want!r}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        data = os.path.join(tmp, "data")
        nothing = "no finished branches yet: nothing to compare with"

        empty = Sandbox(os.path.join(tmp, "empty"))
        check("history of a repository without commits", empty.cli("history"), (0, nothing, ""))
        check("history of a repository without commits, JSON", empty.cli("history", "--json"), (0, "[]", ""))

        repo = Sandbox(os.path.join(tmp, "proj"))
        journal = journal_path(repo.path)
        root_sha = repo.commit("base", at("08:00"))
        pending = os.path.join(repo.path, ".git", PENDING_DIR, "feature__one.json")

        def rows() -> List[Row]:
            return read_journal(journal)

        repo.open("feature/one", at("09:00"))
        check("begin", repo.cli("begin", clock=at("09:00")), (0, f"started {at('09:00')}", ""))
        check("a second begin keeps the first", repo.cli("begin", clock=at("09:30")),
              (0, f"started {at('09:00')}", ""))
        repo.commit("a", at("09:40"))
        repo.commit("b", at("12:00"))
        check("snapshot", repo.cli("snapshot"), (0, "snapshot feature/one: 2 commits beyond develop", ""))
        repo.merge("feature/one", at("12:10"))
        code, out, err = repo.cli("record", "--branch", "feature/one", "--mode", "solo", "--item", "F-01",
                                  "--data", data, clock=at("12:15"))
        check("record", (code, out, err),
              (0, "feature/one: 2026-03-01 09:00 -> 2026-03-01 12:15, 3h 15m elapsed, "
               "0h 55m without pauses, longest pause 2h 20m", ""))
        row = rows()[0]
        check("record: the row",
              [row[key] for key in ("project", "type", "started", "start_source", "ended", "minutes",
                                    "commits", "files", "insertions", "deletions", "mode", "item")],
              ["proj", "feature", at("09:00"), "recorded", at("12:15"), 195, 2, 2, 2, 0, "solo", "F-01"])
        check("record: a pause over an hour is listed", row["gaps"], [[at("09:40"), at("12:00")]])
        check("record: the path and the time without pauses", (row["path"], row["active_minutes"]), (repo.path, 55))
        check("record: the pending file is gone", os.path.exists(pending), False)
        check("record: the machine-wide copy", read_journal(os.path.join(data, JOURNAL)), [row])
        check("record without a snapshot is refused", repo.cli("record", "--branch", "feature/one"),
              (2, "", "worklog.py: no snapshot for feature/one"))

        repo.open("bugfix/two", at("13:00"))
        repo.cli("begin", clock=at("13:00"))
        repo.commit("c", at("13:20"))
        repo.cli("snapshot")
        repo.git("switch", "-q", "develop")
        repo.git("merge", "-q", "--ff-only", "bugfix/two")
        repo.git("branch", "-q", "-d", "bugfix/two")
        repo.cli("record", "--branch", "bugfix/two", clock=at("13:25"))
        row = rows()[-1]
        check("a one-commit branch merged fast-forward",
              (row["branch"], row["commits"], row["files"], row["minutes"], row["gaps"], row["item"]),
              ("bugfix/two", 1, 1, 25, [], None))

        repo.git("switch", "-q", "-c", "feature/three")
        repo.commit("d", at("14:00"))
        repo.cli("snapshot")
        repo.merge("feature/three", at("14:30"))
        repo.cli("record", "--branch", "feature/three", clock=at("14:30"))
        row = rows()[-1]
        check("a branch without begin starts at its first commit",
              (row["started"], row["start_source"], row["minutes"]), (at("14:00"), "first-commit", 30))

        repo.git("switch", "-q", "-c", "feature/four")
        repo.commit("e", at("15:00"))
        repo.merge("feature/four", at("15:30"))

        repo.open("feature/five", at("16:00"))
        repo.cli("begin", clock=at("16:00"))
        repo.commit("f", at("16:10"))
        repo.cli("snapshot")
        repo.commit("g", at("16:20"))
        repo.merge("feature/five", at("16:30"))
        repo.cli("record", "--branch", "feature/five", clock=at("16:30"))

        code, out, _ = repo.cli("history", "--json")
        listed = json.loads(out)
        check("history: journal and git, newest first, nothing twice",
              [(entry["branch"], entry["start_source"]) for entry in listed],
              [("feature/five", "recorded"), ("feature/four", "first-commit"),
               ("feature/three", "first-commit"), ("bugfix/two", "recorded"), ("feature/one", "recorded")])
        check("history: one figure without pauses, two with them",
              ("| 0h 30m |" in repo.cli("history")[1],
               "| 3h 15m elapsed, 0h 55m without pauses |" in repo.cli("history")[1]), (True, True))
        check("history: a row derived from git",
              [listed[1][key] for key in ("started", "ended", "commits", "files", "minutes", "mode")],
              [at("15:00"), at("15:30"), 1, 1, 30, None])
        lines = repo.cli("history", "--limit", "2")[1].splitlines()
        check("history: the limit and the first line",
              (len(lines), lines[0].startswith("2 branches: 1 with a recorded start, 1 derived")), (3, True))

        check("backfill", repo.cli("backfill", "--data", data)[:2], (0, "backfilled 1 rows"))
        check("backfill is idempotent", repo.cli("backfill", "--data", data)[:2], (0, "backfilled 0 rows"))
        check("backfill: the journal holds each branch once",
              sorted(entry["branch"] for entry in rows()),
              ["bugfix/two", "feature/five", "feature/four", "feature/one", "feature/three"])

        # A second project of the same directory name.
        namesake = dict(rows()[0], path=os.path.join(tmp, "elsewhere", "proj"), branch="feature/namesake")
        append_rows(os.path.join(data, JOURNAL), [namesake])
        listed = json.loads(repo.cli("history", "--json", "--data", data, "--all-projects")[1])
        check("history: projects are told apart by path",
              [entry["path"] == repo.path for entry in listed], [True] * 5 + [False])
        # A lost journal is rebuilt without repeating anything in the machine-wide copy.
        os.remove(journal)
        repo.cli("backfill", "--data", data)
        held = read_journal(os.path.join(data, JOURNAL))
        os.remove(journal)
        repo.cli("backfill", "--data", data)
        keys = [(entry["path"], entry["branch"], entry["head"]) for entry in held]
        check("backfill leaves out what the machine-wide copy holds",
              (read_journal(os.path.join(data, JOURNAL)) == held, len(keys) - len(set(keys))), (True, 0))
        with open(journal, "rb") as handle:
            whole = handle.read()
        with open(journal, "a", encoding="utf-8") as handle:
            handle.write('{"cut')

        tree = os.path.join(tmp, "tree")
        repo.git("worktree", "add", "-q", "-b", "feature/six", tree, when_=at("17:00"))
        repo.cli("begin", clock=at("17:00"), cwd=tree)
        repo.commit("h", at("17:10"), cwd=tree)
        repo.cli("snapshot", cwd=tree)
        repo.git("worktree", "remove", tree)
        repo.merge("feature/six", at("17:20"))
        blocked = os.path.join(repo.path, "base")
        code, out, err = repo.cli("record", "--branch", "feature/six", "--data", blocked, clock=at("17:20"))
        with open(journal, "rb") as handle:
            written = handle.read()
        added = written[len(whole):].decode("utf-8").splitlines()
        check("a line cut short does not swallow the next row",
              (added[0], json.loads(added[1])["branch"]), ('{"cut', "feature/six"))
        with open(journal, "wb") as handle:
            handle.write(written.replace(b'{"cut\n', b""))
        check("a copy that cannot be written does not fail the record",
              (code, err.startswith("worklog.py: the machine-wide copy was not written:")), (0, True))
        check("a branch opened in a linked worktree is in the main checkout's journal",
              (rows()[-1]["branch"], rows()[-1]["project"], rows()[-1]["start_source"]),
              ("feature/six", "proj", "recorded"))
        spanned = json.loads(repo.cli("span", root_sha, "develop", "--json")[1])
        check("span counts merged branches once each", spanned["branches"], 5)

        repo.open("feature/stale", at("18:00"))
        repo.cli("begin", clock=at("18:05"))
        repo.git("switch", "-q", "develop")
        repo.git("branch", "-q", "-d", "feature/stale")
        repo.open("feature/stale", at("19:00"))
        check("begin replaces the note of a deleted branch of the same name",
              repo.cli("begin", clock=at("19:05")), (0, f"started {at('19:05')}", ""))
        repo.cli("snapshot")
        repo.git("switch", "-q", "develop")
        repo.git("branch", "-q", "-d", "feature/stale")
        repo.commit("moved", at("19:30"))
        repo.open("feature/stale", at("20:00"))
        repo.cli("snapshot")
        note = read_pending(os.path.join(repo.path, ".git", PENDING_DIR, "feature__stale.json")) or {}
        check("snapshot drops the note of a deleted branch of the same name",
              (note.get("started"), note.get("head")), (None, repo.git("rev-parse", "HEAD")))

        flow = Sandbox(os.path.join(tmp, "flow"))
        flow.commit("base", at("08:00"))
        flow.git("branch", "main")
        flow.git("switch", "-q", "main")
        flow.git("tag", "1.0.0")
        for number, name in enumerate(("feature/x", "bugfix/y")):
            flow.git("switch", "-q", "develop")
            flow.open(name, at(f"{9 + number:02d}:00"))
            flow.commit(f"f{number}", at(f"{9 + number:02d}:30"))
            flow.merge(name, at(f"{9 + number:02d}:40"))
        for name in ("release/1.1.0", "hotfix/1.0.1", "support/old"):
            flow.open(name, at("11:00"))
            flow.commit(name.replace("/", "-"), at("11:10"))
            flow.merge(name, at("11:20"))
        flow.open("release/1.2.0", at("12:00"))
        flow.commit("version", at("12:10"))
        flow.git("switch", "-q", "main")
        flow.git("merge", "-q", "--no-ff", "--no-edit", "release/1.2.0", when_=at("12:20"))
        flow.git("tag", "1.2.0")
        flow.git("switch", "-q", "develop")
        check("span between two tags counts the work branches, not the release merge",
              json.loads(flow.cli("span", "1.0.0", "1.2.0", "--json")[1])["branches"], 2)
        check("release, hotfix and support merges are not history",
              [entry["branch"] for entry in json.loads(flow.cli("history", "--json")[1])],
              ["bugfix/y", "feature/x"])

        flow.git("switch", "-q", "--orphan", "feature/alien")
        flow.commit("alien", at("13:00"))
        flow.git("switch", "-q", "develop")
        flow.git("merge", "-q", "--no-edit", "--allow-unrelated-histories", "feature/alien", when_=at("13:10"))
        code, out, err = flow.cli("history", "--json")
        check("a merge git cannot measure is skipped by history, with one line",
              (code, len(json.loads(out)), len(err.splitlines()), "feature/alien" in err), (0, 2, 1, True))
        check("a merge git cannot measure is skipped by backfill", flow.cli("backfill")[:2], (0, "backfilled 2 rows"))

        again = Sandbox(os.path.join(tmp, "again"))
        again.commit("base", at("08:00"))
        again.open("feature/seven", at("09:00"))
        again.cli("begin", clock=at("09:00"))
        first = again.commit("s1", at("09:10"))
        again.git("switch", "-q", "develop")
        note_path = os.path.join(again.path, ".git", PENDING_DIR, "feature__seven.json")

        def noted() -> Tuple[object, object]:
            note = read_pending(note_path) or {}
            return note.get("started"), note.get("head")

        again.cli("snapshot", "--branch", "feature/seven")
        check("snapshot of a branch that is not checked out", noted(), (at("09:00"), first))
        again.git("switch", "-q", "feature/seven")
        second = again.commit("s2", at("09:20"))
        again.git("switch", "-q", "develop")
        again.cli("snapshot", "--branch", "feature/seven")
        check("a second snapshot moves the head to the new commit", noted(), (at("09:00"), second))
        again.git("merge", "-q", "--no-ff", "--no-edit", "feature/seven", when_=at("09:30"))
        check("a snapshot after the merge says it keeps the earlier one",
              again.cli("snapshot", "--branch", "feature/seven"),
              (0, "snapshot kept for feature/seven: it has nothing beyond develop now", ""))
        check("a snapshot after the merge keeps the head", noted(), (at("09:00"), second))

        library = Sandbox(os.path.join(tmp, "library"), journal=False)
        library.commit("base", at("08:00"))
        above = Sandbox(os.path.join(tmp, "above"))
        above.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", library.path, "lib")
        above.git("commit", "-q", "-m", "lib", when_=at("08:10"))
        inside = copy.copy(above)
        inside.path = os.path.join(above.path, "lib")
        inside.open("feature/sub", at("09:00"))
        inside.cli("begin", clock=at("09:00"))
        inside.commit("m", at("09:20"))
        inside.cli("snapshot")
        inside.merge("feature/sub", at("09:30"))
        code = inside.cli("record", "--branch", "feature/sub", clock=at("09:30"))[0]
        check("record inside a submodule writes the superproject's journal",
              (code, [(entry["project"], entry["path"], entry["branch"], entry["commits"])
                      for entry in read_journal(journal_path(above.path))],
               os.path.exists(os.path.join(inside.path, "docs"))),
              (0, [("above", above.path, "feature/sub", 1)], False))

        bare = Sandbox(os.path.join(tmp, "bare"), journal=False)
        bare_data = os.path.join(tmp, "bare-data")
        note_line = f"no docs/apogee/ in {bare.path}: "
        bare.commit("base", at("08:00"))
        bare.open("feature/old", at("08:10"))
        bare.commit("o", at("08:20"))
        bare.merge("feature/old", at("08:30"))
        bare.open("feature/new", at("09:00"))
        bare.cli("begin", clock=at("09:00"))
        bare.commit("n", at("09:20"))
        bare.cli("snapshot")
        bare.merge("feature/new", at("09:30"))
        out = bare.cli("record", "--branch", "feature/new", clock=at("09:30"))[1]
        check("without docs/apogee and --data nothing is recorded",
              out.splitlines()[1], note_line + "nothing recorded, the snapshot is kept")
        out = bare.cli("record", "--branch", "feature/new", "--data", bare_data, clock=at("09:30"))[1]
        check("without docs/apogee the row goes to the machine-wide copy",
              out.splitlines()[1], note_line + "recorded in the machine-wide copy only")
        listed = json.loads(bare.cli("history", "--json", "--data", bare_data)[1])
        check("history without docs/apogee reads the machine-wide copy",
              [(entry["branch"], entry["start_source"]) for entry in listed],
              [("feature/new", "recorded"), ("feature/old", "first-commit")])
        check("backfill without docs/apogee", bare.cli("backfill", "--data", bare_data)[1].splitlines(),
              ["backfilled 1 rows", note_line + "written to the machine-wide copy only"])
        check("docs/apogee is not created", os.path.exists(os.path.join(bare.path, "docs")), False)

        pair = Sandbox(os.path.join(tmp, "pair"))
        first = pair.commit("base", at("08:00"))
        pair.open("feature/a", at("09:00"))
        pair.cli("begin", clock=at("09:00"))
        pair.commit("a1", at("10:00"))
        pair.git("switch", "-q", "-c", "feature/b", first)
        pair.commit("b1", at("10:30"))
        pair.git("switch", "-q", "feature/a")
        pair.commit("a2", at("11:00"))
        pair.cli("snapshot")
        pair.git("switch", "-q", "feature/b")
        pair.commit("b2", at("11:30"))
        pair.merge("feature/a", at("11:40"))
        pair.merge("feature/b", at("11:50"))
        pair.cli("record", "--branch", "feature/a", clock=at("11:45"))
        spanned = json.loads(pair.cli("span", first, "develop", "--json")[1])
        check("span over parallel branches is one interval",
              [spanned[key] for key in ("start", "start_source", "end", "minutes", "pauses",
                                        "minutes_without_pauses", "branches")],
              [at("09:00"), "recorded start of feature/a", at("11:50"), 170, [], 170, 2])
        append_rows(journal_path(pair.path), [dict(read_journal(journal_path(pair.path))[0], branch="feature/c",
                                                   started=at("13:30"), head=pair.git("rev-parse", "HEAD"))])
        pair.commit("c1", at("14:00"))
        spanned = json.loads(pair.cli("span", first, "develop", "--json")[1])
        check("span: a later branch's recorded start is not inside a pause",
              spanned["pauses"], [[at("11:50"), at("13:30")]])
        pair.commit("late", at("09:00", 2))
        spanned = json.loads(pair.cli("span", first, "develop", "--json")[1])
        check("span shows a night as a pause",
              [spanned[key] for key in ("minutes", "pauses", "minutes_without_pauses")],
              [1440, [[at("11:50"), at("13:30")], [at("14:00"), at("09:00", 2)]], 200])
        code, out, _ = pair.cli("span", "-", "develop")
        check("span from the root", (code, out.splitlines()[0]),
              (0, "start: 2026-03-01 08:00 (oldest commit's author date)"))
        check("span over an empty range is refused", pair.cli("span", "develop", "develop"),
              (2, "", "worklog.py: no commits in develop..develop"))

    check("durations", [duration(minutes) for minutes in (4, 5, 62, 63, 600)],
          ["<5m", "0h 05m", "1h 00m", "1h 05m", "10h 00m"])
    print(f"worklog.py --test: {'FAILED: ' + str(len(failures)) if failures else 'all passed'}")
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

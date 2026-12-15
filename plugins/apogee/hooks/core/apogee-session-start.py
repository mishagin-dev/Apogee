#!/usr/bin/env python3
"""
SessionStart hook — inject Apogee's rules, keep AI tooling out of git, auto-prime managed projects.

Five jobs:

0. **Rules injection.** Apogee's general rules (`rules/RULES.md`) and tone (`rules/SOUL.md`) live
   in the plugin, not in the project's `CLAUDE.md`, so they update with the plugin and a project's
   `CLAUDE.md` is never rewritten on update (ADR 0009). They are injected as additionalContext on
   every session start, including `resume`, `clear` and `compact`, so a compacted session keeps
   them. Gated on a `docs/apogee/` directory in cwd or an ancestor (a project set up with Apogee,
   or one of its submodules); elsewhere the plugin stays silent.

1. **Exclude maintenance.** The toolkit's decision is that a repository holds code and project
   documentation only: `CLAUDE.md`, `GEMINI.md`, `docs/apogee/`, `.claude/`, `.beads/`, `.scratch/` are
   personal working state and live in `.git/info/exclude`, never in `.gitignore`. `setup.sh` writes
   that list once; this hook re-asserts it on every session start, for the repo root and each
   first-level submodule, so a path created later (the first plan file, the first memory entry, a
   submodule's own `CLAUDE.md`) never surfaces in `git status` and never gives the agent a reason
   to wonder whether it should be committed. Gated on `docs/apogee/` existing at the repo root (the
   scaffold marker); a repo that was never set up with Apogee is left alone. The list is
   `config/exclude-list.txt`, shared with `setup.sh`.

2. **Prime directive.** A session in a project with `docs/apogee/` should load it with
   `/apogee:prime`. A hook cannot run a slash command, so this injects an additionalContext
   directive; it is a hint the model may pass over for an explicit command, which is why lead,
   plan-feature and run-plan run prime themselves. Trigger: `docs/apogee/` here or above. Only
   `startup` and `clear` sessions: re-priming a resumed or compacted session is redundant.

3. **Cleanup reminder.** Parallel agents leave linked worktrees behind, each with its own build
   directory. On `startup` and `clear`, in a repo with `docs/apogee/` at its root, this counts the
   worktrees of the repo and its first-level submodules. When one is stale or holds no unpushed
   commit, or there are many, it injects one line pointing at `/apogee:cleanup`. Context only.

4. **Handoff pickup.** `/apogee:handoff` writes `docs/apogee/handoffs/<date-time>-<name>.md`.
   On `startup` and `clear`, the one fresh waiting file written in this checkout is injected,
   with a warning when the branch or HEAD has moved since, and moved to `<stem>.picked-up.md`:
   one session picks it up. Otherwise the waiting files are listed for the user to choose from.

5. **Roadmap reminder.** On `startup` and `clear`, one line per `docs/apogee/roadmap/roadmap*.md`
   (the frontmatter only): the current milestone ready to ship and unreleased, past its deadline,
   or the days left. A milestone not started, or a file that does not parse, gets no line.
   Context only.

**Rules in parts.** Claude Code keeps at most 10,000 characters of one hook's additionalContext
in context; past that it saves the output to a file and shows a 2 KB preview. The limit is per
hook command, so the rules go out as parts: `--rules N` prints part N, cut at section headings to
at most RULES_PART_CHARS, and hooks.json runs one command per part. Jobs 1-5 run in the command
without `--rules` and stay short. The self-test checks that hooks.json has a command for every
part, so a rule file that grows fails `validate.sh` instead of going silently missing.

With `--subagent --rules N` it serves the `SubagentStart` event for the agents listed in the
hooks.json matcher: Apogee's own (`apogee:*`) and `general-purpose`, which also runs every
`context: fork` skill such as `update-docs` (the matcher is in hooks.json). A subagent does not
see what SessionStart injected into the main conversation, so it gets `RULES.md` here, in parts,
under the same `docs/apogee/` gate. Nothing else runs in that mode.

Fail-open: any parse/IO error exits 0 with no output, so session start is never blocked.
"""

import datetime
import itertools
import json
import os
import subprocess
import sys
import time

PRIME_DIRECTIVE = (
    "This is an Apogee-managed project: its context is in docs/apogee. Load it with "
    "/apogee:prime before working on a task, unless the task is /apogee:init (which writes "
    "those docs) or the docs were already read in this session. /apogee:lead, "
    "/apogee:plan-feature and /apogee:run-plan load it themselves."
)

# Only auto-prime fresh sessions, not resumed/compacted ones.
ACTIVE_SOURCES = {"startup", "clear"}

EXCLUDE_LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "exclude-list.txt")
RULES_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rules"))
RULES_FILES = ("SOUL.md", "RULES.md")
RULES_PREAMBLE = (
    "Apogee toolkit rules, delivered by the apogee plugin at session start. The project's own "
    "CLAUDE.md overrides them wherever the two disagree."
)
SUBAGENT_PREAMBLE = (
    "Apogee toolkit rules, delivered by the apogee plugin to this subagent. You work for the main "
    "session: report to it, not to the user, and leave commits to it. The project's own CLAUDE.md "
    "overrides these rules wherever the two disagree."
)
# RULES.md sections the agents in SLIM_AGENTS never act on: they work inside a brief, without the
# Agent and Skill tools, and leave the work loop, delegation and skill routing to the main session.
# The rules-auditor and the reviewer judge against every rule, and general-purpose can delegate,
# so they get all of RULES.md.
MAIN_ONLY_SECTIONS = ("Work loop", "Delegation", "Tools", "Texts and UI")
SLIM_AGENTS = {"apogee:scout", "apogee:worker", "apogee:test-runner", "apogee:fact-checker",
               "apogee:researcher", "apogee:tester", "apogee:tracker"}
EXCLUDE_COMMENT = "# Apogee: AI tooling is local-only by decision (see exclude-list.txt in the plugin)"
# Live worktrees at which the cleanup reminder fires even when none is merged yet.
LIVE_WORKTREE_THRESHOLD = 5
# A worktree whose index is older than this is taken as idle (no agent in it).
IDLE_MINUTES = 120
# Session start must stay fast; counting stops refining past this.
SCAN_BUDGET_SECONDS = 2
# A handoff is meant to be about 40 lines; past this it is cut so the output stays under the
# 10,000-character hook limit together with the notices.
HANDOFF_MAX_CHARS = 7000
# Picked-up handoffs are kept this long for a second look, then deleted at session start.
PICKED_KEEP_DAYS = 7
# One part of the rules per hook command, under Claude Code's 10,000-character hook limit.
RULES_PART_CHARS = 9000
# The roadmap reminder reads at most this many roadmap files, and this many lines of each.
ROADMAP_MAX_FILES = 5
ROADMAP_FRONTMATTER_LINES = 40
HOOKS_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks.json")


def _git(args, cwd, timeout=3):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _exclude_patterns():
    try:
        with open(EXCLUDE_LIST, encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def ensure_excluded(repo, patterns):
    """Append any pattern missing from `repo`'s .git/info/exclude. Returns the count added."""
    exclude = _git(["rev-parse", "--git-path", "info/exclude"], repo)
    if not exclude:
        return 0
    if not os.path.isabs(exclude):
        exclude = os.path.join(repo, exclude)
    try:
        present = set()
        if os.path.isfile(exclude):
            with open(exclude, encoding="utf-8") as f:
                present = {ln.strip() for ln in f}
        missing = [p for p in patterns if p not in present]
        if not missing:
            return 0
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "a", encoding="utf-8") as f:
            f.write("\n" + EXCLUDE_COMMENT + "\n" + "\n".join(missing) + "\n")
        return len(missing)
    except OSError:
        return 0


def submodule_paths(root):
    out = _git(["config", "--file", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"], root)
    paths = []
    for line in out.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            candidate = os.path.join(root, parts[1].strip())
            if os.path.isdir(candidate) and _git(["rev-parse", "--git-dir"], candidate):
                paths.append(candidate)
    return paths


def maintain_excludes(cwd):
    root = _git(["rev-parse", "--show-toplevel"], cwd)
    if not root or not os.path.isdir(os.path.join(root, "docs", "apogee")):
        return
    patterns = _exclude_patterns()
    if not patterns:
        return
    ensure_excluded(root, patterns)
    for sub in submodule_paths(root):
        ensure_excluded(sub, patterns)


def _idle(worktree: str) -> bool:
    """True when the worktree's index has not been written for IDLE_MINUTES (no one in it)."""
    try:
        with open(os.path.join(worktree, ".git"), encoding="utf-8") as f:
            gitdir = f.read().strip().removeprefix("gitdir: ")
        if not os.path.isabs(gitdir):
            gitdir = os.path.join(worktree, gitdir)
        return time.time() - os.path.getmtime(os.path.join(gitdir, "index")) > IDLE_MINUTES * 60
    except OSError:
        return False


def worktree_counts(root: str) -> tuple[int, int, int]:
    """(live, prunable, idle) linked worktrees of `root` and its first-level submodules.

    prunable: git would prune the record (its directory is gone). idle: nobody has touched it
    for IDLE_MINUTES and HEAD holds no commit that a base branch or a remote lacks; it may
    still hold uncommitted work, which /apogee:cleanup checks. Cheap by design (no du, no
    status, a time budget): one list per gitdir, one rev-list per idle candidate.
    """
    live = prunable = idle = 0
    seen = set()
    deadline = time.monotonic() + SCAN_BUDGET_SECONDS
    for repo in [root, *submodule_paths(root)]:
        common = _git(["rev-parse", "--path-format=absolute", "--git-common-dir"], repo)
        if not common or common in seen:
            continue
        seen.add(common)
        bases = _git(["--git-dir", common, "for-each-ref", "--format=%(refname)",
                      "refs/heads/develop", "refs/heads/main", "refs/heads/master"], repo).split()
        blocks = _git(["--git-dir", common, "worktree", "list", "--porcelain"], repo).split("\n\n")
        for block in blocks[1:]:
            fields = dict((ln.split(" ", 1) + [""])[:2] for ln in block.splitlines() if ln)
            path, head = fields.get("worktree", ""), fields.get("HEAD", "")
            if not path:
                continue
            if "prunable" in fields:
                prunable += "locked" not in fields
                continue
            live += 1
            if time.monotonic() > deadline or not _idle(path):
                continue
            ahead = _git(["--git-dir", common, "rev-list", "--count", head, "--not", "--remotes",
                          *bases], repo, timeout=1)
            idle += ahead == "0"
    return live, prunable, idle


def cleanup_reminder(cwd: str) -> str:
    """One line pointing at /apogee:cleanup when worktrees pile up; '' otherwise."""
    root = _git(["rev-parse", "--show-toplevel"], cwd)
    if not root or not os.path.isdir(os.path.join(root, "docs", "apogee")):
        return ""
    live, prunable, idle = worktree_counts(root)
    if prunable + idle == 0 and live < LIVE_WORKTREE_THRESHOLD:
        return ""
    return (
        f"Worktrees in this repo and its first-level submodules: {live} live, {idle} of them "
        f"idle with every commit pushed or merged (maybe done), {prunable} prunable records. "
        "Mention this to the user once, in one line, and offer /apogee:cleanup (it checks for "
        "uncommitted work and removes only what they pick)."
    )


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def roadmap_reminders(roadmap_dir: str, today: datetime.date) -> str:
    """One line per roadmap file in `roadmap_dir` whose current milestone is ready to ship, past
    its deadline or counting down; '' when nothing applies. Reads only each file's frontmatter."""
    try:
        names = sorted(n for n in os.listdir(roadmap_dir)
                       if n.startswith("roadmap") and n.endswith(".md"))[:ROADMAP_MAX_FILES]
    except OSError:
        return ""
    lines = []
    for name in names:
        try:
            with open(os.path.join(roadmap_dir, name), encoding="utf-8") as f:
                head = []
                for line in itertools.islice(f, ROADMAP_FRONTMATTER_LINES):
                    head.append(line)
                    if len(head) > 1 and line.strip() == "---":
                        break
            fields = _frontmatter("".join(head))
            current = fields.get("current", "")
            ready = fields.get("ready-since", "")
            deadline = fields.get("deadline", "")
            if not current or not (ready or deadline):
                continue
            track = fields.get("track", "")
            label = f"Roadmap {track}" if track not in ("", "main") else "Roadmap"
            if ready:
                since = datetime.datetime.strptime(ready, "%Y-%m-%d").date()
                lines.append(
                    f"{label}: {current} has been ready to ship for {_days(max((today - since).days, 0))} "
                    "and no release is recorded. Tell the user in one line: /apogee:release ships it, and "
                    "when it was already released, /apogee:roadmap check records that.")
                continue
            due = datetime.datetime.strptime(deadline, "%Y-%m-%d").date()
            if due < today:
                lines.append(
                    f"{label}: {current} is {_days((today - due).days)} past its deadline ({deadline}). "
                    "Tell the user in one line and offer /apogee:roadmap check: the default is to "
                    "cut scope, not to move the date.")
            else:
                lines.append(f"{label}: {current}, {_days((due - today).days)} left until {deadline}.")
        except (OSError, ValueError):
            continue
    return "\n".join(lines)


def has_apogee_docs(start: str) -> bool:
    """True if `start` or an ancestor holds `docs/apogee/` (a project set up with Apogee)."""
    return bool(apogee_docs_dir(start))


def apogee_docs_dir(start: str) -> str:
    """The nearest `docs/apogee/` at `start` or above; '' if none."""
    dir_ = os.path.abspath(start)
    while True:
        candidate = os.path.join(dir_, "docs", "apogee")
        if os.path.isdir(candidate):
            return candidate
        parent = os.path.dirname(dir_)
        if parent == dir_:
            return ""
        dir_ = parent


def _frontmatter(text: str) -> dict[str, str]:
    """`key: value` pairs of a leading `---` block; {} if there is none."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    return {}


def session_checkout(cwd: str, root: str) -> str:
    """The checkout whose git state the session sees: the outermost superproject around `cwd`
    when it shares the project's repository (the main checkout or a linked worktree, also from a
    zone's submodule); else `root` (a nested, unrelated repository inside the project)."""
    top = _git(["rev-parse", "--show-toplevel"], cwd)
    while top:
        outer = _git(["rev-parse", "--show-superproject-working-tree"], top)
        if not outer:
            break
        top = outer

    def common(d):
        return _git(["rev-parse", "--path-format=absolute", "--git-common-dir"], d)
    if top and common(top) == common(root):
        return top
    return root


def _prune_picked(folder: str) -> None:
    """Delete picked-up handoffs older than PICKED_KEEP_DAYS; they were read once already."""
    cutoff = time.time() - PICKED_KEEP_DAYS * 86400
    try:
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if name.endswith(".picked-up.md") and os.path.getmtime(path) < cutoff:
                os.remove(path)
    except OSError:
        pass


def handoff_context(cwd: str) -> str:
    """The waiting handoff for this session, or a list to choose from; '' if none waits.

    `/apogee:handoff` writes `docs/apogee/handoffs/<YYYY-MM-DD-HHMM>-<name>.md`. Several sessions
    usually share the main checkout, so the file is keyed by name and time, not by checkout. A
    waiting file is injected, and moved to `<stem>.picked-up.md` so it is picked up once, only
    when it is the one fresh file waiting and was written in this session's checkout (or does not
    say where). Anything else is listed (time, branch, checkout, stale) for the user to pick; the
    session moves the chosen one itself. A legacy `docs/apogee/handoff.md` counts as one more.
    """
    docs = apogee_docs_dir(cwd)
    if not docs:
        return ""
    folder = os.path.join(docs, "handoffs")
    _prune_picked(folder)
    _prune_picked(docs)
    try:
        waiting = sorted(os.path.join(folder, n) for n in os.listdir(folder)
                         if n.endswith(".md") and not n.endswith(".picked-up.md"))
    except OSError:
        waiting = []
    legacy = os.path.join(docs, "handoff.md")
    if os.path.isfile(legacy):
        waiting.append(legacy)
    if not waiting:
        return ""

    def read(path: str, limit: int) -> str:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read(limit)
        except (OSError, ValueError):
            return ""

    def stale(path: str) -> bool:
        try:
            return time.time() - os.path.getmtime(path) > PICKED_KEEP_DAYS * 86400
        except OSError:
            return False

    root = os.path.dirname(os.path.dirname(docs))  # the project the docs belong to
    checkout = os.path.realpath(session_checkout(cwd, root))
    metas = {path: _frontmatter(read(path, 1000)) for path in waiting}
    fresh = [p for p in waiting if not stale(p)]
    here = [p for p in fresh if os.path.realpath(metas[p].get("checkout") or checkout) == checkout]
    if len(fresh) != 1 or here != fresh:
        lines = []
        for path in waiting:
            meta = metas[path]
            marks = [f"written {meta.get('written', '?')}", f"branch {meta.get('branch', '?')}"]
            if path not in here:
                marks.append(f"checkout {meta.get('checkout', '?')}")
            if stale(path):
                marks.append(f"stale, older than {PICKED_KEEP_DAYS} days")
            lines.append(f"- {path} ({', '.join(marks)})")
        return "\n".join([
            "Handoffs from earlier sessions are waiting, none clearly this session's:", *lines,
            "Ask the user through AskUserQuestion which one this session continues, or none; "
            "offer to delete stale ones. Read the chosen file, rename it to `<stem>.picked-up.md` "
            "and `touch` it, so it is not offered again and is kept a week; compare its branch "
            "and head with this session's before trusting its State; leave the others.",
        ])

    path = fresh[0]
    picked = path[:-len(".md")] + ".picked-up.md"
    text = read(path, HANDOFF_MAX_CHARS + 1)
    try:
        os.replace(path, picked)
        os.utime(picked)  # the keep window starts at pickup
    except OSError:
        return ""
    if not text.strip():
        return ""
    meta = metas[path]
    branch = _git(["branch", "--show-current"], checkout)
    head = _git(["rev-parse", "--short", "HEAD"], checkout)
    notes = []
    others = [p for p in waiting if p != path]
    if others:
        notes.append(f"Stale handoffs also wait ({', '.join(others)}); mention them to the user "
                     "once and offer to delete them.")
    if meta.get("branch") and branch and meta["branch"] != branch:
        notes.append(f"It was written on branch {meta['branch']}; this session is on {branch}.")
    if meta.get("head") and head and not head.startswith(meta["head"]) and not meta["head"].startswith(head):
        notes.append(f"HEAD moved since ({meta['head']} -> {head}): read `git log --oneline "
                     f"{meta['head']}..HEAD` before trusting its State section.")
    if len(text) > HANDOFF_MAX_CHARS:
        text = text[:HANDOFF_MAX_CHARS]
        notes.append(f"The handoff is longer than {HANDOFF_MAX_CHARS} characters; read the rest "
                     "from the file.")
    written = meta.get("written", "at an unknown time")
    return "\n".join([
        f"A previous session handed a task over (written {written}); the file is now {picked}, "
        "so later sessions do not pick it up again. Tell the user in one line which handoff you "
        "picked up, then continue from its Next step unless they ask for something else.",
        *notes, "", text.strip(),
    ])


def load_rules(files: tuple[str, ...] = RULES_FILES, preamble: str = RULES_PREAMBLE,
               skip: tuple[str, ...] = ()) -> str:
    """The rule files from the plugin, preamble first, without the `## ` sections named in `skip`;
    '' if none can be read."""
    parts = []
    for name in files:
        try:
            with open(os.path.join(RULES_DIR, name), encoding="utf-8") as f:
                text = f.read().strip()
        except OSError:
            continue
        pieces = text.split("\n## ")
        kept = [pieces[0]] + [p for p in pieces[1:] if p.split("\n", 1)[0].strip() not in skip]
        parts.append("\n## ".join(kept))
    return (preamble + "\n\n" + "\n\n".join(parts)) if parts else ""


def split_parts(text: str, limit: int = RULES_PART_CHARS) -> list[str]:
    """`text` packed into pieces of at most about `limit` characters, cut only at `## ` headings.

    A single section longer than `limit` stays whole; the self-test then fails on the part size.
    """
    pieces = text.split("\n## ")
    sections = [pieces[0].strip("\n")] + ["## " + p.strip("\n") for p in pieces[1:]]
    out, cur = [], ""
    for sec in filter(None, sections):
        cand = sec if not cur else cur + "\n\n" + sec
        if len(cand) <= limit or not cur:
            cur = cand
            continue
        out.append(cur)
        cur = sec
    if cur:
        out.append(cur)
    return out


def rule_parts(files: tuple[str, ...] = RULES_FILES, preamble: str = RULES_PREAMBLE,
               skip: tuple[str, ...] = ()) -> list[str]:
    """The rules as parts that each fit one hook's output, labelled `part i of n`."""
    rules = load_rules(files, preamble, skip)
    if not rules:
        return []
    budget = RULES_PART_CHARS - 200  # room for the label
    parts = split_parts(rules, budget)
    n = len(parts)
    if n == 1:
        return parts
    return [f"[Apogee rules, part {i + 1} of {n}]\n\n{part}" for i, part in enumerate(parts)]


def rules_main(index: int, subagent: bool) -> None:
    """Print part `index` of the rules for SessionStart, or of RULES.md for SubagentStart."""
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    cwd = data.get("cwd") or os.getcwd()
    if not os.path.isdir(cwd) or not has_apogee_docs(cwd):
        return
    if subagent:
        skip = MAIN_ONLY_SECTIONS if data.get("agent_type") in SLIM_AGENTS else ()
        parts = rule_parts(("RULES.md",), SUBAGENT_PREAMBLE, skip)
    else:
        parts = rule_parts()
    if index >= len(parts):
        return
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SubagentStart" if subagent else "SessionStart",
            "additionalContext": parts[index],
        }
    }))


def hook_part_indices(event: str) -> list[int]:
    """The N of every `--rules N` command hooks.json runs for `event`, in order."""
    with open(HOOKS_JSON, encoding="utf-8") as f:
        config = json.load(f)
    out = []
    for group in config["hooks"].get(event, []):
        for hook in group.get("hooks", []):
            words = hook.get("command", "").split()
            if "--rules" in words:
                out.append(int(words[words.index("--rules") + 1]))
    return out


def main() -> None:
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}

    cwd = data.get("cwd") or os.getcwd()
    if not os.path.isdir(cwd):
        return

    maintain_excludes(cwd)

    context = []
    if data.get("source", "") in ACTIVE_SOURCES:
        docs = apogee_docs_dir(cwd)
        if docs:
            context.append(PRIME_DIRECTIVE)
        reminder = cleanup_reminder(cwd)
        if reminder:
            context.append(reminder)
        roadmap = roadmap_reminders(os.path.join(docs, "roadmap"), datetime.date.today()) if docs else ""
        if roadmap:
            context.append(roadmap)
        handoff = handoff_context(cwd)
        if handoff:
            context.append(handoff)
    if not context:
        return

    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "\n\n".join(context),
        }
    }))


def _run_self_test() -> None:
    """Run: python3 apogee-session-start.py --test"""
    import tempfile

    ok = True

    def check(label, got, want):
        nonlocal ok
        mark = "ok  " if got == want else "FAIL"
        if got != want:
            ok = False
        print(f"  {mark} {label}: {got!r} (want {want!r})")

    patterns = _exclude_patterns()
    check("exclude list loaded", bool(patterns), True)

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "-C", tmp, "init", "-q"], check=True, capture_output=True)
        exclude_path = os.path.join(tmp, ".git", "info", "exclude")

        def exclude_text():
            try:
                with open(exclude_path, encoding="utf-8") as f:
                    return f.read()
            except OSError:
                return ""

        maintain_excludes(tmp)
        check("repo without docs/apogee is left alone", EXCLUDE_COMMENT in exclude_text(), False)
        os.makedirs(os.path.join(tmp, "docs", "apogee"))
        maintain_excludes(tmp)
        content = exclude_text()
        check("all patterns written", all(p in content.splitlines() for p in patterns), True)
        check("second run adds nothing", ensure_excluded(tmp, patterns), 0)
        for probe in ("CLAUDE.md", ".claude/plans/x.md", ".beads/issues.jsonl", "docs/apogee/ai-context/spec.md"):
            d = os.path.dirname(os.path.join(tmp, probe))
            os.makedirs(d, exist_ok=True)
            open(os.path.join(tmp, probe), "w").close()
            r = subprocess.run(["git", "-C", tmp, "check-ignore", "-q", probe], capture_output=True)
            check(f"git ignores {probe}", r.returncode, 0)
        open(os.path.join(tmp, "src.py"), "w").close()
        r = subprocess.run(["git", "-C", tmp, "check-ignore", "-q", "src.py"], capture_output=True)
        check("git still sees src.py", r.returncode, 1)

    rules = load_rules()
    check("rules load (SOUL + RULES)", all(h in rules for h in ("how to be", "the rules")), True)
    check("rules carry the override preamble", rules.startswith(RULES_PREAMBLE), True)
    sub_rules = load_rules(("RULES.md",), SUBAGENT_PREAMBLE, MAIN_ONLY_SECTIONS)
    check("subagent rules: RULES.md only, own preamble",
          (sub_rules.startswith(SUBAGENT_PREAMBLE), "the rules" in sub_rules, "how to be" in sub_rules),
          (True, True, False))
    headings = [ln[3:].strip() for ln in load_rules(("RULES.md",)).splitlines() if ln.startswith("## ")]
    check("main-only sections exist in RULES.md", all(h in headings for h in MAIN_ONLY_SECTIONS), True)
    check("subagent rules: main-only sections left out, the rest kept",
          ([h for h in MAIN_ONLY_SECTIONS if f"\n## {h}\n" in sub_rules],
           all(f"\n## {h}\n" in sub_rules for h in headings if h not in MAIN_ONLY_SECTIONS)),
          ([], True))

    def run_rules(cwd, index, subagent, agent_type="apogee:worker"):
        """rules_main on a fake payload; its stdout, parsed or None."""
        import contextlib
        import io
        out = io.StringIO()
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"cwd": cwd, "agent_type": agent_type}))
        try:
            with contextlib.redirect_stdout(out):
                rules_main(index, subagent)
        finally:
            sys.stdin = saved
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    with tempfile.TemporaryDirectory() as tmp:
        check("subagent hook: no docs/apogee -> silent", run_rules(tmp, 0, True), None)
        os.makedirs(os.path.join(tmp, "docs", "apogee"))
        payload = (run_rules(tmp, 0, True) or {}).get("hookSpecificOutput", {})
        check("subagent hook: event name", payload.get("hookEventName"), "SubagentStart")
        check("subagent hook: injects the subagent rules",
              SUBAGENT_PREAMBLE in payload.get("additionalContext", ""), True)
        check("part past the last -> silent", run_rules(tmp, 99, False), None)

        def all_parts(agent_type):
            return "\n".join((run_rules(tmp, i, True, agent_type) or {}).get(
                "hookSpecificOutput", {}).get("additionalContext", "") for i in range(5))
        check("subagent hook: a worker gets no main-only section, the rules-auditor and "
              "general-purpose get them",
              ("\n## Work loop\n" in all_parts("apogee:worker"),
               "\n## Work loop\n" in all_parts("apogee:rules-auditor"),
               "\n## Delegation\n" in all_parts("general-purpose")),
              (False, True, True))

    # The full RULES.md is the largest subagent payload; hooks.json must carry all of its parts.
    for event, files, preamble, skip in (
            ("SessionStart", RULES_FILES, RULES_PREAMBLE, ()),
            ("SubagentStart", ("RULES.md",), SUBAGENT_PREAMBLE, ())):
        parts = rule_parts(files, preamble, skip)
        check(f"{event}: every part under the hook limit",
              all(len(p) <= RULES_PART_CHARS for p in parts), True)
        indices = hook_part_indices(event)
        check(f"{event}: hooks.json runs each part once, from 0 up, at least {len(parts)}",
              (indices == list(range(len(indices))), len(indices) >= len(parts)), (True, True))
        joined = "\n".join(parts)
        check(f"{event}: no rule text lost",
              all(line in joined for line in load_rules(files, preamble, skip).splitlines() if line.strip()),
              True)
    sample = "# T\n\n" + "\n\n".join(f"## S{i}\n\n" + ("word " * 300) for i in range(6))
    cut = split_parts(sample, 4000)
    check("split: at headings, each under the limit",
          (len(cut) > 1, all(len(c) <= 4000 for c in cut), all(c.lstrip().startswith(("#", "word")) for c in cut)),
          (True, True, True))
    with tempfile.TemporaryDirectory() as tmp:
        check("no docs/apogee -> no rules", has_apogee_docs(tmp), False)
        sub = os.path.join(tmp, "app", "submodule")
        os.makedirs(os.path.join(tmp, "docs", "apogee"))
        os.makedirs(sub)
        check("docs/apogee in an ancestor -> rules", has_apogee_docs(sub), True)

    with tempfile.TemporaryDirectory() as tmp:
        # Isolated from the user's git config (signing, hooks) so the test runs the same anywhere.
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

        def backdate(worktree):
            gitdir = open(os.path.join(worktree, ".git")).read().strip().removeprefix("gitdir: ")
            old = time.time() - (IDLE_MINUTES + 1) * 60
            os.utime(os.path.join(gitdir, "index"), (old, old))

        def g(*args):
            subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=env)

        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, "docs", "apogee"))
        g("init", "-q", "-b", "develop")
        g("commit", "-q", "--allow-empty", "-m", "c0")
        check("no worktrees -> no reminder", cleanup_reminder(repo), "")
        g("worktree", "add", "-q", "--detach", os.path.join(tmp, "ahead"))
        subprocess.run(["git", "-C", os.path.join(tmp, "ahead"), "commit", "-q", "--allow-empty",
                        "-m", "x"], check=True, capture_output=True, env=env)
        check("one unmerged worktree -> no reminder", cleanup_reminder(repo), "")
        g("worktree", "add", "-q", "--detach", os.path.join(tmp, "merged"))
        check("merged but in use -> no reminder", cleanup_reminder(repo), "")
        backdate(os.path.join(tmp, "ahead"))
        backdate(os.path.join(tmp, "merged"))
        check("idle and merged -> reminder", "/apogee:cleanup" in cleanup_reminder(repo), True)
        g("worktree", "add", "-q", "--detach", os.path.join(tmp, "gone"))
        subprocess.run(["rm", "-rf", os.path.join(tmp, "gone")], check=True)
        check("counts live, prunable, idle", worktree_counts(repo), (2, 1, 1))

    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for args in (["init", "-q", "-b", "develop"], ["commit", "-q", "--allow-empty", "-m", "c0"]):
            subprocess.run(["git", "-C", tmp, *args], check=True, capture_output=True, env=env)
        docs = os.path.join(tmp, "docs", "apogee")
        os.makedirs(docs)
        sub = os.path.join(tmp, "src")
        os.makedirs(sub)
        check("handoff: no file -> nothing", handoff_context(sub), "")
        head = _git(["rev-parse", "--short", "HEAD"], tmp)

        def write_handoff():
            with open(os.path.join(docs, "handoff.md"), "w", encoding="utf-8") as f:
                f.write(f"---\nwritten: 2026-12-04 10:00\nbranch: develop\nhead: {head}\n---\n\n"
                        "# Handoff: x\n")

        write_handoff()
        fresh = handoff_context(sub)
        check("handoff: injected from a subdirectory", "# Handoff: x" in fresh, True)
        check("handoff: current -> no warning", ("HEAD moved" in fresh, "this session is on" in fresh),
              (False, False))
        check("handoff: picked up once", (handoff_context(sub), sorted(os.listdir(docs))),
              ("", ["handoff.picked-up.md"]))
        nested = os.path.join(sub, "nested")
        os.makedirs(nested)
        subprocess.run(["git", "-C", nested, "init", "-q", "-b", "other"], check=True, capture_output=True, env=env)
        write_handoff()
        check("handoff: git state read at the project root, not a nested repo",
              "this session is on" in handoff_context(nested), False)
        write_handoff()
        subprocess.run(["git", "-C", tmp, "commit", "-q", "--allow-empty", "-m", "c1"], check=True,
                       capture_output=True, env=env)
        subprocess.run(["git", "-C", tmp, "checkout", "-q", "-b", "feature/y"], check=True,
                       capture_output=True, env=env)
        moved = handoff_context(sub)
        check("handoff: moved -> both warnings", ("HEAD moved" in moved, "this session is on feature/y" in moved),
              (True, True))

        # Named handoffs: one waiting is injected, several are listed for the user to pick.
        folder = os.path.join(docs, "handoffs")
        os.makedirs(folder)

        def write_named(stem, extra=""):
            with open(os.path.join(folder, stem + ".md"), "w", encoding="utf-8") as f:
                f.write(f"---\nwritten: 2026-12-05 10:00\nbranch: develop\n{extra}---\n\n"
                        f"# Handoff: {stem}\n")

        write_named("2026-12-05-1000-pay")
        one = handoff_context(sub)
        check("handoff: a single named file is picked up",
              ("# Handoff: 2026-12-05-1000-pay" in one, sorted(os.listdir(folder))),
              (True, ["2026-12-05-1000-pay.picked-up.md"]))
        write_named("2026-12-05-1100-a")
        write_named("2026-12-05-1200-b")
        write_handoff()
        many = handoff_context(sub)
        check("handoff: several are listed, none injected or moved",
              ("2026-12-05-1100-a.md" in many, "2026-12-05-1200-b.md" in many, "handoff.md" in many,
               "AskUserQuestion" in many, "# Handoff" in many,
               sum(n.endswith(".picked-up.md") for n in os.listdir(folder))),
              (True, True, True, True, False, 1))
        for stem in ("2026-12-05-1100-a", "2026-12-05-1200-b"):
            os.remove(os.path.join(folder, stem + ".md"))
        os.remove(os.path.join(docs, "handoff.md"))

        zone = os.path.join(tmp, "worktrees", "z")
        subprocess.run(["git", "-C", tmp, "worktree", "add", "-q", "-b", "feature/z", zone],
                       check=True, capture_output=True, env=env)
        check("handoff: checkout is the project, the worktree, or the project for a nested repo",
              tuple(os.path.realpath(session_checkout(d, tmp)) for d in (sub, zone, nested)),
              tuple(os.path.realpath(p) for p in (tmp, zone, tmp)))
        write_named("2026-12-05-1300-z", f"checkout: {tmp}\n")
        elsewhere = handoff_context(zone)
        check("handoff: written in another checkout -> listed, not taken",
              (f"checkout {tmp}" in elsewhere, "# Handoff" in elsewhere), (True, False))
        os.remove(os.path.join(folder, "2026-12-05-1300-z.md"))
        write_named("2026-12-05-1300-z", f"checkout: {zone}\n")
        zoned = handoff_context(zone)
        check("handoff: written in this checkout -> taken, branch warning",
              ("# Handoff: 2026-12-05-1300-z" in zoned, "this session is on feature/z" in zoned),
              (True, True))
        picked_at = os.path.getmtime(os.path.join(folder, "2026-12-05-1300-z.picked-up.md"))
        check("handoff: the keep window starts at pickup", time.time() - picked_at < 60, True)
        old = time.time() - (PICKED_KEEP_DAYS + 1) * 86400
        write_named("2026-11-01-0900-old")
        os.utime(os.path.join(folder, "2026-11-01-0900-old.md"), (old, old))
        only_stale = handoff_context(sub)
        check("handoff: a stale one is listed as stale, not taken",
              ("stale, older than" in only_stale, "# Handoff" in only_stale), (True, False))
        write_named("2026-12-05-1500-new")
        mixed = handoff_context(sub)
        check("handoff: one fresh beside a stale one -> fresh taken, stale named",
              ("# Handoff: 2026-12-05-1500-new" in mixed, "Stale handoffs also wait" in mixed),
              (True, True))
        os.remove(os.path.join(folder, "2026-11-01-0900-old.md"))
        inner = os.path.join(tmp, "lib")
        subprocess.run(["git", "init", "-q", "-b", "main", inner], check=True, capture_output=True, env=env)
        subprocess.run(["git", "-C", inner, "commit", "-q", "--allow-empty", "-m", "l0"],
                       check=True, capture_output=True, env=env)
        subprocess.run(["git", "-C", zone, "-c", "protocol.file.allow=always", "submodule", "add",
                        "-q", inner, "lib"], check=True, capture_output=True, env=env)
        check("handoff: a submodule inside a zone belongs to the zone",
              os.path.realpath(session_checkout(os.path.join(zone, "lib"), tmp)), os.path.realpath(zone))
        with open(os.path.join(folder, "2026-12-05-1400-x.md"), "wb") as f:
            f.write(b"# Handoff: \xff broken\n")
        check("handoff: invalid UTF-8 does not raise", "broken" in handoff_context(sub), True)
        check("handoff: nothing waiting -> nothing", handoff_context(sub), "")
        stale = os.path.join(folder, "2026-12-05-1000-pay.picked-up.md")
        legacy_picked = os.path.join(docs, "handoff.picked-up.md")
        for p in (stale, legacy_picked):
            os.utime(p, (old, old))
        handoff_context(sub)
        check("handoff: old picked-up files are pruned, the legacy one too",
              (os.path.exists(stale), os.path.exists(legacy_picked)), (False, False))

    with tempfile.TemporaryDirectory() as tmp:
        today = datetime.date(2026, 12, 10)

        def write_roadmap(name, **fields):
            body = "".join(f"{k.replace('_', '-')}: {v}\n" for k, v in fields.items())
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                f.write(f"---\nproject: p\n{body}---\n\n# Roadmap\n")

        check("roadmap: no directory -> nothing", roadmap_reminders(os.path.join(tmp, "none"), today), "")
        check("roadmap: empty directory -> nothing", roadmap_reminders(tmp, today), "")
        write_roadmap("roadmap.md", track="main", current="M1", deadline="2026-12-28")
        check("roadmap: deadline ahead -> days left",
              roadmap_reminders(tmp, today), "Roadmap: M1, 18 days left until 2026-12-28.")
        write_roadmap("roadmap.md", track="main", current="M1", deadline="2026-12-11")
        check("roadmap: one day left", "1 day left" in roadmap_reminders(tmp, today), True)
        write_roadmap("roadmap.md", track="main", current="M1", deadline="2026-12-10")
        check("roadmap: deadline today -> 0 days left", "0 days left" in roadmap_reminders(tmp, today), True)
        write_roadmap("roadmap.md", track="main", current="M1", deadline="2026-12-07")
        past = roadmap_reminders(tmp, today)
        check("roadmap: past deadline",
              ("M1 is 3 days past its deadline (2026-12-07)" in past, "/apogee:roadmap check" in past),
              (True, True))
        write_roadmap("roadmap.md", track="main", current="M1", deadline="2026-12-07", ready_since="2026-12-08")
        ready = roadmap_reminders(tmp, today)
        check("roadmap: ready-since wins over the deadline",
              ("ready to ship for 2 days" in ready, "/apogee:release" in ready, "deadline" in ready),
              (True, True, False))
        check("roadmap: a ready milestone also names the check that records a release already made",
              "/apogee:roadmap check" in ready, True)
        write_roadmap("roadmap.md", track="main", current="M1")
        check("roadmap: milestone not started -> nothing", roadmap_reminders(tmp, today), "")
        write_roadmap("roadmap.md", track="main", deadline="2026-12-07")
        check("roadmap: no current -> nothing", roadmap_reminders(tmp, today), "")
        write_roadmap("roadmap.md", track="main", current="M1", deadline="soon")
        check("roadmap: malformed date -> nothing", roadmap_reminders(tmp, today), "")
        with open(os.path.join(tmp, "roadmap.md"), "wb") as f:
            f.write(b"---\ncurrent: M1\ndeadline: 2026-12-07\n\xff\n---\n")
        check("roadmap: invalid UTF-8 -> nothing", roadmap_reminders(tmp, today), "")
        with open(os.path.join(tmp, "roadmap.md"), "w", encoding="utf-8") as f:
            f.write("no frontmatter\n")
        check("roadmap: no frontmatter -> nothing", roadmap_reminders(tmp, today), "")
        write_roadmap("roadmap.md", track="main", current="M2", deadline="2026-12-28")
        write_roadmap("roadmap-web.md", track="web", current="M1", deadline="2026-12-07")
        write_roadmap("analysis.md", current="M9", deadline="2026-12-07")
        two = roadmap_reminders(tmp, today).splitlines()
        check("roadmap: one line per roadmap file, the track named unless main",
              (len(two), two[0].startswith("Roadmap web: M1"), two[1].startswith("Roadmap: M2")),
              (2, True, True))

    print("\n" + ("All tests passed." if ok else "SOME TESTS FAILED."))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    if "--test" in sys.argv:
        _run_self_test()
    else:
        try:
            if "--rules" in sys.argv:
                rules_main(int(sys.argv[sys.argv.index("--rules") + 1]), "--subagent" in sys.argv)
            else:
                main()
        except Exception:
            # Fail-open: never block session start.
            pass
        sys.exit(0)

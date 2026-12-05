#!/usr/bin/env python3
"""
SessionStart hook — inject Apogee's rules, keep AI tooling out of git, auto-prime managed projects.

Four jobs:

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

2. **Prime directive.** For projects the user manages with Apogee, every session should begin with
   `/apogee:prime`. A hook cannot run a slash command, so this injects an additionalContext
   directive. Trigger: `.beads/` AND `docs/apogee/` at the same repo root. Only `startup` and
   `clear` sessions — re-priming a resumed or compacted session is redundant and noisy.

3. **Cleanup reminder.** Parallel agents leave linked worktrees behind, each with its own build
   directory. On `startup` and `clear`, in a repo with `docs/apogee/` at its root, this counts the
   worktrees of the repo and its first-level submodules. When one is stale or holds no unpushed
   commit, or there are many, it injects one line pointing at `/apogee:cleanup`. Context only.

4. **Handoff pickup.** `/apogee:handoff` writes `docs/apogee/handoffs/<checkout>.md` (`main`, or
   a worktree's directory name). On `startup` and `clear` this injects the file for the session's
   checkout, with a warning when the branch or HEAD has moved since it was written, and moves it
   to `<checkout>.picked-up.md`: one session picks it up. Handoffs for other checkouts are only
   named, so parallel sessions do not take each other's.

**Rules in parts.** Claude Code keeps at most 10,000 characters of one hook's additionalContext
in context; past that it saves the output to a file and shows a 2 KB preview. The limit is per
hook command, so the rules go out as parts: `--rules N` prints part N, cut at section headings to
at most RULES_PART_CHARS, and hooks.json runs one command per part. Jobs 1-4 run in the command
without `--rules` and stay short. The self-test checks that hooks.json has a command for every
part, so a rule file that grows fails `validate.sh` instead of going silently missing.

With `--subagent --rules N` it serves the `SubagentStart` event for the agents listed in the
hooks.json matcher: Apogee's own (`apogee:*`) and `general-purpose`, which also runs every
`context: fork` skill such as `update-docs` (the matcher is in hooks.json). A subagent does not
see what SessionStart injected into the main conversation, so it gets `RULES.md` here, in parts,
under the same `docs/apogee/` gate. Nothing else runs in that mode.

Fail-open: any parse/IO error exits 0 with no output, so session start is never blocked.
"""

import json
import os
import subprocess
import sys
import time

PRIME_DIRECTIVE = (
    "This is an Apogee-managed project (beads tracker detected). "
    "Before doing anything else, run the /apogee:prime command to load project "
    "context (docs/apogee)."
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
# One part of the rules per hook command, under Claude Code's 10,000-character hook limit.
RULES_PART_CHARS = 9000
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


def handoff_key(cwd: str, root: str) -> tuple[str, str]:
    """(key, checkout) for the session's handoff file. The key is the checkout, not the branch:
    a checkout holds one branch at a time, parallel sessions on different branches work in
    different worktrees, and a task that moves between branches (a finish, an unattended run)
    stays in its checkout. From a submodule the checkout is the superproject around it, so a
    session in a zone's submodule belongs to that zone. `main` is the project's main checkout
    (and a nested repository inside it); a linked worktree of the project is keyed by its
    directory name, so a worktree must not be named `main`.
    """
    top = _git(["rev-parse", "--show-toplevel"], cwd)
    while top:
        outer = _git(["rev-parse", "--show-superproject-working-tree"], top)
        if not outer:
            break
        top = outer

    def common(d):
        return _git(["rev-parse", "--path-format=absolute", "--git-common-dir"], d)
    if top and os.path.realpath(top) != os.path.realpath(root) and common(top) == common(root):
        return os.path.basename(top), top
    return "main", root


def handoff_context(cwd: str) -> str:
    """The handoff for this session's checkout, with a staleness warning, plus a line naming the
    handoffs waiting in other checkouts; '' if there are none.

    `/apogee:handoff` writes `docs/apogee/handoffs/<key>.md` (see `handoff_key`). Only a session
    in that checkout picks it up, once: the file is moved to `<key>.picked-up.md`, replacing the
    previous one. A legacy single `docs/apogee/handoff.md` counts as the main checkout's.
    """
    docs = apogee_docs_dir(cwd)
    if not docs:
        return ""
    folder = os.path.join(docs, "handoffs")
    legacy = os.path.join(docs, "handoff.md")
    try:
        waiting = sorted(n[:-len(".md")] for n in os.listdir(folder)
                         if n.endswith(".md") and not n.endswith(".picked-up.md"))
    except OSError:
        waiting = []
    if not waiting and not os.path.isfile(legacy):
        return ""
    root = os.path.dirname(os.path.dirname(docs))  # the project the docs belong to
    key, checkout = handoff_key(cwd, root)
    path = os.path.join(folder, key + ".md")
    if key == "main" and key not in waiting and os.path.isfile(legacy):
        path = legacy
    waiting = [k for k in waiting if k != key]
    out = []
    if path != legacy and key == "main" and os.path.isfile(legacy):
        out += [f"An older handoff also waits in {legacy}: read it and ask the user whether it "
                "still applies.", ""]
    text = ""
    picked = path[:-len(".md")] + ".picked-up.md"
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(HANDOFF_MAX_CHARS + 1)
        os.replace(path, picked)
    except (OSError, ValueError):
        text = ""
    if text.strip():
        meta = _frontmatter(text)
        branch = _git(["branch", "--show-current"], checkout)
        head = _git(["rev-parse", "--short", "HEAD"], checkout)
        notes = []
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
        out += [
            f"A previous session handed this task over (written {written}); the file is now {picked}, "
            "so later sessions do not pick it up again. Tell the user in one line that you picked "
            "it up, then continue from its Next step unless they ask for something else.",
            *notes, "", text.strip(),
        ]
    if key != "main" and os.path.isfile(legacy):
        waiting.append("main")
    if waiting:
        live = {os.path.basename(line[len("worktree "):]) for line in
                _git(["worktree", "list", "--porcelain"], root).splitlines()
                if line.startswith("worktree ")}
        names = [k if k == "main" or k in live else f"{k} (worktree removed)"
                 for k in sorted(set(waiting))]
        out += ["", f"Handoffs are waiting for other checkouts ({', '.join(names)}; `main` is the "
                f"main checkout, the rest are worktree directories) in {folder}. They are not "
                "yours: mention them to the user in one line and leave them; a session in that "
                "checkout picks one up, and one whose worktree was removed is the user's to read "
                "or delete."]
    return "\n".join(out).strip()


def load_rules(files: tuple[str, ...] = RULES_FILES, preamble: str = RULES_PREAMBLE) -> str:
    """The rule files from the plugin, preamble first; '' if none can be read."""
    parts = []
    for name in files:
        try:
            with open(os.path.join(RULES_DIR, name), encoding="utf-8") as f:
                parts.append(f.read().strip())
        except OSError:
            continue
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


def rule_parts(files: tuple[str, ...] = RULES_FILES, preamble: str = RULES_PREAMBLE) -> list[str]:
    """The rules as parts that each fit one hook's output, labelled `part i of n`."""
    rules = load_rules(files, preamble)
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
    parts = rule_parts(("RULES.md",), SUBAGENT_PREAMBLE) if subagent else rule_parts()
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


def find_apogee_root(start: str) -> bool:
    """True if `start` or any ancestor is a Apogee project root."""
    dir_ = os.path.abspath(start)
    while True:
        beads = os.path.isdir(os.path.join(dir_, ".beads"))
        aictx = os.path.isdir(os.path.join(dir_, "docs", "apogee"))
        if beads and aictx:
            return True
        parent = os.path.dirname(dir_)
        if parent == dir_:
            return False
        dir_ = parent


def main() -> None:
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}

    cwd = data.get("cwd") or os.getcwd()
    if not os.path.isdir(cwd):
        return

    maintain_excludes(cwd)

    context = []
    if data.get("source", "") in ACTIVE_SOURCES:
        if find_apogee_root(cwd):
            context.append(PRIME_DIRECTIVE)
        reminder = cleanup_reminder(cwd)
        if reminder:
            context.append(reminder)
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
    sub_rules = load_rules(("RULES.md",), SUBAGENT_PREAMBLE)
    check("subagent rules: RULES.md only, own preamble",
          (sub_rules.startswith(SUBAGENT_PREAMBLE), "the rules" in sub_rules, "how to be" in sub_rules),
          (True, True, False))

    def run_rules(cwd, index, subagent):
        """rules_main on a fake payload; its stdout, parsed or None."""
        import contextlib
        import io
        out = io.StringIO()
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"cwd": cwd, "agent_type": "apogee:worker"}))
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

    for event, files, preamble in (("SessionStart", RULES_FILES, RULES_PREAMBLE),
                                   ("SubagentStart", ("RULES.md",), SUBAGENT_PREAMBLE)):
        parts = rule_parts(files, preamble)
        check(f"{event}: every part under the hook limit",
              all(len(p) <= RULES_PART_CHARS for p in parts), True)
        indices = hook_part_indices(event)
        check(f"{event}: hooks.json runs each part once, from 0 up, at least {len(parts)}",
              (indices == list(range(len(indices))), len(indices) >= len(parts)), (True, True))
        joined = "\n".join(parts)
        check(f"{event}: no rule text lost",
              all(line in joined for line in load_rules(files, preamble).splitlines() if line.strip()),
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

        # Per-checkout handoffs: a session takes only its own checkout's file.
        folder = os.path.join(docs, "handoffs")
        os.makedirs(folder)

        def write_key(key):
            with open(os.path.join(folder, key + ".md"), "w", encoding="utf-8") as f:
                f.write(f"---\nwritten: 2026-12-05 10:00\n---\n\n# Handoff: {key}\n")

        zone = os.path.join(tmp, "worktrees", "z")
        subprocess.run(["git", "-C", tmp, "worktree", "add", "-q", "-b", "feature/z", zone],
                       check=True, capture_output=True, env=env)
        check("handoff: keys are main and the worktree name",
              (handoff_key(sub, tmp)[0], handoff_key(nested, tmp)[0], handoff_key(zone, tmp)[0]),
              ("main", "main", "z"))
        write_key("main")
        write_key("z")
        mine = handoff_context(sub)
        check("handoff: own checkout picked, other listed",
              ("# Handoff: main" in mine, "# Handoff: z" in mine, "(z;" in mine), (True, False, True))
        check("handoff: other checkout left in place", sorted(os.listdir(folder)),
              ["main.picked-up.md", "z.md"])
        with open(os.path.join(folder, "z.md"), "w", encoding="utf-8") as f:
            f.write("---\nbranch: develop\n---\n\n# Handoff: z\n")
        zoned = handoff_context(zone)
        check("handoff: the worktree takes its own file, git state from the worktree",
              ("# Handoff: z" in zoned, "this session is on feature/z" in zoned), (True, True))
        write_handoff()
        check("handoff: a legacy file belongs to the main checkout",
              ("# Handoff" in handoff_context(zone), "(main;" in handoff_context(zone)), (False, True))
        check("handoff: the main checkout takes the legacy file", "# Handoff: x" in handoff_context(sub), True)
        write_handoff()
        write_key("main")
        both = handoff_context(sub)
        check("handoff: own file first, the legacy one named", ("# Handoff: main" in both,
              "An older handoff also waits" in both), (True, True))
        os.remove(os.path.join(docs, "handoff.md"))
        inner = os.path.join(tmp, "lib")
        subprocess.run(["git", "init", "-q", "-b", "main", inner], check=True, capture_output=True, env=env)
        subprocess.run(["git", "-C", inner, "commit", "-q", "--allow-empty", "-m", "l0"],
                       check=True, capture_output=True, env=env)
        subprocess.run(["git", "-C", zone, "-c", "protocol.file.allow=always", "submodule", "add",
                        "-q", inner, "lib"], check=True, capture_output=True, env=env)
        check("handoff: a submodule inside a zone belongs to the zone",
              handoff_key(os.path.join(zone, "lib"), tmp)[0], "z")
        with open(os.path.join(folder, "main.md"), "wb") as f:
            f.write(b"# Handoff: \xff broken\n")
        check("handoff: invalid UTF-8 does not raise", "broken" in handoff_context(sub), True)
        check("handoff: nothing waiting -> nothing", handoff_context(sub), "")
        write_key("gone")
        check("handoff: a removed worktree is marked", "gone (worktree removed)" in handoff_context(sub), True)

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

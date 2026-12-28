---
name: finish
description: "Close the unit of work /apogee:start opened, and the only way work is closed in an Apogee project. feature/bugfix: review, docs, public docs, clean tree, git-flow finish into develop, push develop. hotfix: review, then the release preparation (version, CHANGELOG, gate, notes) and the operator's commands. research: check the note is complete, mark it done, propose the follow-up. Detects the type from the current branch."
argument-hint: "[research <slug>]"
---

# Finish

The exit that `/apogee:start` opens. One command closes any unit of work; what it does depends on
the type. The raw `git flow <type> finish` commands are this skill's internals; don't run them
directly. Nothing here reaches `main` or creates a tag: for a hotfix this command prepares and
hands the finish to the operator (ADR 0007).

**Context from user:** $ARGUMENTS

Same rule throughout: if you're tempted to silently paper over a problem (stale docs, a dirty
tree, a failing gate, open steps), STOP and surface it.

---

## Detect the type

1. `$ARGUMENTS` starts with `research` → **research**, the slug (if given) names the file.
2. Else `git branch --show-current`, matched against the git-flow prefixes
   (`git config --get-regexp '^gitflow\.prefix\.'`, defaults `feature/ bugfix/ hotfix/ release/`):
   `feature/` or `bugfix/` → **work branch**; `hotfix/` → **hotfix**; `release/` → **release**.
3. Else (on `develop`, `main`, or a repo without git-flow): look for research files with
   `status: open` in `docs/apogee/research/`. Exactly one → **research** on that file. Several →
   list them and ask which. None, in a git-flow repo → nothing to finish; say so. None, in a repo
   **without** git-flow on a non-default branch → **plain branch** (below).

---

## Work branch (feature / bugfix)

1. **Survey.** Base = `gitflow.branch.develop`. `git log <base>..HEAD --oneline`,
   `git diff <base> --stat`, `git status`. No commits and a clean tree → offer
   `git flow <type> delete <slug>` instead of a finish. Diffs over ~200 lines or 10 files: summarise
   through an `apogee:scout` sub-agent (it runs on Haiku whatever the session model; built-in
   `Explore` follows the session onto Opus or Fable) rather than reading the whole diff here.

   **Roadmap item.** `roadmap.py item` (`roadmap.py` is
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py"`, run on the branch) prints
   the item `/apogee:start` recorded, or nothing. Keep it for step 9: the record lives in the
   branch's git config, which the git-flow finish deletes with the branch.

   **Work journal** (feature / bugfix only). On the branch, run
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/finish/scripts/worklog.py" snapshot`: it keeps the
   branch's commits for step 9, since the git-flow finish deletes the branch.
2. **Review loop.** Run `apogee:review-work <base>`: tests of the change, review of the whole
   branch, fixes committed on the branch, tests again. It stops the finish if its tests are still
   red after two repair rounds. Skip only if it already ran in this session and no code was
   committed after its last commit; reviews of single units or rounds on the way never count.
   Note the commit it ended on.
3. **Docs.** Skip if `apogee:update-docs` already ran in this session after the last code commit.
   Otherwise read its "When to Skip" list
   (`${CLAUDE_PLUGIN_ROOT}/skills/update-docs/SKILL.md`, the section only: invoking the skill
   starts its agent) and apply it here. If the change is substantive, run
   `apogee:update-docs <base> <note>`, where `<note>` is one to three lines on the decisions taken
   and the blockers left in this session: it runs as a separate agent on Sonnet that sees the diff
   but not this conversation. Then, when any doc under `docs/` declares `sources:` overlapping
   the branch's changed files and was not itself touched on the branch, run
   `apogee:public-docs update <base>`. `update-docs` edits `docs/apogee/` and the
   `CLAUDE.md` files, root and nested, which are local-only in most projects, so there is
   nothing to commit; public-docs output under `docs/`, and any `CLAUDE.md` the project tracks
   (`git status --short` shows it modified), commit through `apogee:git-commit`.
4. **Clean tree.** `git status` must be empty. Dirty → STOP; show `git status` and
   `git diff --stat`, and offer: commit named files, discard, abort. **Never `git add -A`.** This
   has no exception, autonomous or not (ADR 0006): a dirty tree at this point means commit
   discipline broke somewhere.

   **Clean history.** Before the merge is the last point where a bad message is cheap to fix. In
   the repo and in each submodule with commits on the branch:
   `bash "${CLAUDE_PLUGIN_ROOT}/skills/git-commit/scripts/check-local-names.sh" --range <base>..HEAD`.
   `FAIL` → STOP, list the commits. Rewording a published branch needs a force push, so it is the
   user's call: ask through `AskUserQuestion` (reword, or finish as is), and give the commands
   (`git rebase -i <base>` with `reword`, then `git push --force-with-lease origin <branch>`).
   Don't finish until they answer.
5. **Tracker** (beads projects). The epic linked to this branch (`external_ref`) should have all
   steps closed. Open steps → close the ones actually done, ask about the rest; don't close
   unfinished work to get past this.
6. **Still current.** If code (not docs) was committed after the commit `review-work` ended on —
   typically by step 3 or 5 — re-run its step 4 (tests of the change) on the new head. Red → STOP
   on the branch. The full suite is not run here; it belongs to the release preparation and CI.
7. **Finish.** A zone worktree (`git config --worktree --get apogee.zone` succeeds: it prints
   the zone's submodules, or an empty line for a zone in a repository without submodules) closes
   itself: run
   `(cd <worktree> && bash "${CLAUDE_PLUGIN_ROOT}/skills/start/scripts/zone-worktree.sh" close)`,
   in a subshell, so the session's shell does not stand in the directory close removes. It merges each
   zone submodule's branch into that submodule's develop with git flow from the main checkout,
   pins the superproject branch to them, and removes the worktrees (without submodules it only
   removes the worktree); then run the
   `git flow <type> finish <slug>` it prints, from the main checkout, and go on to step 8. It
   stops on uncommitted changes, on a main checkout off `develop`, on a merge conflict, or on
   commits or a stash that only a submodule populated inside the zone holds (push them first):
   report where, and resolve there before re-running. A submodule nested in a zone path is taken
   down by the close itself, its ignored files (build output) with it. Any other linked worktree
   (`git rev-parse --git-dir` differs from `--git-common-dir`) → STOP and point at the main
   checkout before touching anything. Otherwise, from the main checkout, release the branch from
   linked worktrees: git will
   not delete a branch another worktree has checked out, so the finish would stop half-way. In
   the repo and in each submodule, `git worktree list --porcelain` names them
   (`branch refs/heads/<type>/<slug>`); remove each with `git worktree remove <path>`, no
   `--force`. When git refuses:
   - uncommitted or untracked files, or a lock → work the branch does not hold, or a lock someone
     set → STOP and report the path;
   - "working trees containing submodules cannot be moved or removed" → check it with
     `apogee:cleanup`'s inventory (`--no-size`); only a `REMOVE` verdict lets you delete the
     directory by its path and `git worktree prune` the gitdirs, else STOP and report.

   If a remote exists, bring `develop` level with `origin` first: another session may have
   pushed it. `git fetch origin develop:develop`; git refuses when `develop` is checked out in
   some worktree, and there `git fetch origin` then `git -C <that worktree> merge --ff-only
   origin/develop` does it. Still refused (local `develop` diverged) → STOP and report. A zone
   close does the same on the main checkout before running the printed finish.
   Right before the finish (after a zone's close), repeat step 1's snapshot with
   `--branch <type>/<slug>`: review, docs and the zone's pins have added commits since.
   Then, via the `apogee:git-flow` skill's command map:
   ```bash
   git flow <type> finish <slug>
   ```
   In lead mode the zone close, this finish and step 8's pushes run with `run_in_background`,
   one at a time, each started when the previous one's notification is in (`apogee:lead` "The
   foreground stays free").
   Invoked from `/apogee:run-plan`'s loop, prefix it with `APOGEE_RUN_PLAN=1` (the hook then checks
   for open epic steps, fail-closed); never add the prefix outside that loop. A merge conflict →
   STOP, leave the tree as it is, report the files. Worktree + git-flow is unsupported by AVH →
   STOP and point at the main checkout.

   **Work journal** (feature / bugfix), as soon as the finish has merged, before step 8:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/finish/scripts/worklog.py" record --branch <type>/<slug> \
     --mode <lead|solo|run-plan> [--item <item>] --data "${CLAUDE_PLUGIN_DATA}"
   ```
   The mode is `run-plan` from its loop, `lead` in lead mode, else `solo`; the item is step 1's.
   Report what it prints. A refusal or failure goes into the report and stops nothing.
8. **Publish.** If a remote exists: `git push origin develop`, and delete the remote work branch
   (`git push origin --delete <type>/<slug>`) if it was published. In a superproject, push each
   submodule first: after a zone close that is each zone submodule's `develop`
   (`git -C <path> push origin develop`, then delete its published work branch), since the
   superproject's `develop` now pins those commits. Never `main`, never tags. A push of
   `develop` rejected as non-fast-forward (another session pushed in between):
   `git fetch origin` and `git merge origin/develop` on `develop` (the one hand merge allowed: it
   only joins develop with its own remote), re-run the tests of the change, push again; a
   conflict → STOP and report.

   **CI of `develop`.** After the push, start
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/ci/scripts/forge.py" wait develop` with
   `run_in_background` and go on; it returns one JSON line when the run is final (or after its
   timeout). `none` or `unknown`: one line in the report (`unknown` with its `reason`), nothing
   else. `success`: say so when it lands. `pending` after the timeout: say it is still running,
   with its link. `blocked`: a run waits for a person (a manual job, an approval); report it, do
   not play it. `cancelled`: usually a newer push superseded it; say so. `failure`: follow `apogee:ci` "When CI is red" (the log
   tail, the first error, a `bugfix` unit offered, never a fix committed on `develop`). Nothing
   here blocks: `develop` is pushed and a human reads the report. Unattended (run-plan,
   `/apogee:unattended`): the result goes into the handoff instead of a question.
9. **Close the epic** (beads): this branch's epic only,
   `br close <epicId> --actor "${BR_ACTOR:-assistant}"`; not
   `br epic close-eligible`, which also closes the epics of branches not merged yet. Log
   `br comments add <epicId> --message "finish: merged <branch> into develop"`.

   **Tick the roadmap item**, in every project, once step 7's merge is done; when step 8 stops,
   run this before stopping, since the merge is already local (in beads, after the epic is
   closed: the tick waits for a closed epic). Beads: `roadmap.py tick [<item>]
   --epic <epicId>` (without an item from step 1 it reads the epic's label). Otherwise, with an
   item from step 1: `roadmap.py tick <item>`. Neither: nothing to tick. It ticks only when the
   epic is closed and no other open epic or labelled issue carries the item (with `br`, that
   check for other open epics and issues also runs without `--epic`), and says "not yet" otherwise; `none`
   ticks nothing. Report its line. A refusal (the item's milestone is done, shipped or dropped, it was
   moved to `Later` or `Never`, or is gone) is reported for `/apogee:roadmap check`, never fixed
   by editing the file. The roadmap is local-only: nothing to commit. Criteria are ticked only by
   `/apogee:roadmap`, modes `check` and `close`.
   A tick line ending in `youtrack <id>` means the team's YouTrack issue is done: draft its
   comment and ask the owner as `${CLAUDE_PLUGIN_ROOT}/skills/roadmap/references/trackers.md`,
   "After finish", says; nothing is sent without their yes, and unattended the draft goes into
   the report.

   **Linear.** When `docs/apogee/roadmap/links.json` exists in the main checkout, bring Linear
   level after the tick: the `publish` steps 1–6 of that reference ("Who runs it"), without
   asking. A failure goes into the report and stops nothing.
10. **Report:** branch, commit count, one-line summary, the duration line from step 7, docs
    touched, worktrees removed, pushed or not, anything carried forward (low-severity review
    notes, skipped docs and why). Then run
    `bash "${CLAUDE_PLUGIN_ROOT}/skills/cleanup/scripts/inventory.sh" --no-size`. Remove the
    `REMOVE` entries noted `this session` (the session's own worktrees, now merged; not one a
    subagent of this session is still in) as
    `apogee:cleanup` step 3 does, and name them in the report. A `PRUNE` entry is
    a record whose directory is not there. The record may still be the only name of a detached
    commit made in it, and a worktree that was moved by hand or sits on a volume not mounted
    looks the same, with its index in that record. Prune a gitdir here
    (`git --git-dir=<gitdir> worktree prune -v`, one gitdir per command) only when every
    `PRUNE` entry it lists passes both checks:
    - its PATH is under the project's own `worktrees/` directory, where only zones and this
      toolkit's worktrees live;
    - its REF is a branch name, or the commit it is detached at is held by a branch or a
      remote: `git --git-dir=<gitdir> for-each-ref --contains <sha> refs/heads refs/remotes`
      prints a line (not `git branch --contains`, which also counts a detached `HEAD`).

    The report gives the count pruned. A gitdir with an entry that fails either check, and any
    other `REMOVE` entry, are left: add one line with their counts and offer `/apogee:cleanup`.
    Other worktrees may belong to agents still at work.

---

## Hotfix

Steps 1–6 of the work branch, with base = the production branch (so `review-work main`), then the
release preparation, whose CI gate runs the full suite:
follow sections A–G of
`${CLAUDE_PLUGIN_ROOT}/skills/release/references/prepare-and-hand-over.md` with `<type>` =
`hotfix` and `<version>` = the branch slug. That bumps the version, writes the CHANGELOG section,
runs the gate, commits the prep, writes the notes file to `$TMPDIR` and prints the operator's
three commands (finish, push, publish). Stop there: the finish merges into `main` and tags, and
the hook refuses it to an agent. After the hand-over, make no commit on the branch until the
operator says the finish has not been run.

## Release branch

A `release/<version>` branch is `/apogee:release`'s; running `finish` on it resumes the same
preparation: sections A–G of the reference with `<type>` = `release`.

---

## Research

Hand over to `apogee:research` with `close <note path>`: it checks the conclusion, the sources and
the second opinion, closes the note and its tracker issue, promotes what lasts, and proposes the
follow-up. No git in this mode: `docs/apogee/` is local-only.

---

## Plain branch (repo without git-flow)

The production-branch wall (ADR 0007) applies in every repo with a `main`, so an agent never
merges into it. Steps 1–6 of the work branch with base = the default branch, then push the
branch (`git push -u origin <branch>`) and hand over: print `gh pr create --fill` (or the merge
command) for the operator. Offer to initialise git-flow for next time (the `apogee:git-flow` skill, `main` + `develop`); with git-flow, `finish` can
merge into `develop` on its own.

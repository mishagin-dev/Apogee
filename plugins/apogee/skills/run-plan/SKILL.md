---
name: run-plan
description: "Autonomously drive a br-recorded plan epic by epic, through every milestone the plan covers, in a beads + git-flow project; pushes develop, never main or tags."
argument-hint: "[max-epics: <N>] [notes]"
---

# Run Plan Command

Drive a beads-recorded plan to completion autonomously: pick the next ready epic, open its
git-flow branch, implement and close every step, run the review→docs pipeline and the project's
tests of the change, finish the branch into develop, then move to the next epic — repeating with **no
per-micro-decision confirmation** (no "should I start this branch?", no "should I merge?"). The one
hard, non-negotiable exception: this command **never touches `main` or tags** -- it pushes
`develop` and work branches (ADR 0007), and the hook refuses anything beyond that. With a
roadmap the loop ends where the approved plan ends: a plan of one milestone builds one, a plan of
three builds three, each closed when it is built and none released. Without a roadmap a circuit
breaker (3 epics per invocation) stops the loop so you can check in; re-invoke `/apogee:run-plan`
to continue.

**Context from user:** $ARGUMENTS

---

## $ARGUMENTS conventions

One documented use for `$ARGUMENTS`:

- `max-epics: <N>` — the circuit-breaker cap for this invocation. Default 3 without a roadmap, none
  with one (the plan is the bound); `max-epics: 0` means unlimited for this run. Example: `/apogee:run-plan max-epics: 1` to watch the very first
  autonomous epic closely before trusting the default cap.

Anything else in `$ARGUMENTS` is free-form context for you to factor into which epic you pick first
(e.g. "prioritize the auth epic") — it does not change any safety behavior below.

---

## Philosophy

This is the autonomous counterpart to the normal work loop (`/apogee:prime` → `/apogee:start` → work, tracked in
`br` → `/apogee:finish`) — it *is* that
loop, run end-to-end by the agent instead of pausing between each stage. After a Plan Mode
approval in a beads + git-flow project, `plugins/apogee/hooks/core/plan-approved.py` has the agent
record the plan in `br` as an epic plus child steps and then ask how to carry it out; this command
is what the "as usual" answer starts. Once started it needs no further confirmation: it exists to
remove the per-step friction on projects where a plan has been approved and recorded as epics +
steps. It does **not**
relax any of this repo's hard technical guardrails: a merge conflict, an unexpected dirty file, a
failing test, or a release/hotfix branch
still stop the loop exactly as they would in interactive use. Softening only applies to the
confirmation *prompts* that exist purely to ask "are you sure" on things the plan already answered —
not to correctness checks.

**This loop is now the only place with a hard backstop.** [ADR 0005](../../../../docs/decisions/0005-enforcement-safety-only.md)
stripped Apogee's enforcement layer down to two safety gates, on the grounds that a recoverable
mistake made in front of a human does not need a wall. That reasoning does not extend here: an
unattended loop has no human to notice tracker drift, so the open-epic-steps DENY was kept —
narrowed to *only* the commands this command tags, and fail-closed. Every other rule the loop
follows (commit through the skill, one epic per branch) is prose you must actually follow; the
production-branch wall (push to `main`, tags, release finish) is the other thing that will stop you.

**Design record:** the reasoning behind the stateless command tag, the fail-closed backstop, the
no-exception clean-tree rule and the circuit-breaker default is recorded in
[ADR 0006](../../../../docs/decisions/0006-run-plan-autonomy-design.md), together with the two
high-severity gaps the first implementation had. Don't relitigate any of it without a comparable
review; the regression coverage lives in `enforce-git-flow-skill.py --test` and
`tests/smoke-run-plan.sh`.

---

## Pre-flight

1. **Confirm this project is beads + git-flow.** Both `.beads/` and
   `git config --get-regexp '^gitflow\.branch\.'` non-empty are required. Missing either → refuse
   to start and say why (this Apogee repo itself, with beads deliberately inert, will correctly
   refuse here).
2. **Dependency graph must be sane.** Run `br dep cycles --json`. Non-empty → abort before touching
   anything; a broken dependency graph makes `br ready` unreliable, and there is nothing safe to
   automate on top of it.
3. **Resolve the circuit breaker and the test runner.** `max_epics` is the `max-epics:` value
   from `$ARGUMENTS`, else 3 without a roadmap and 0 with one (`0` = unlimited). Tests per epic are the ones covering its changes
   (`/apogee:finish` step 6), run with the targeted form documented in the Testing section of the
   project's `CLAUDE.md` (HTML comments stripped). No way to run tests documented or detectable →
   say so in the pre-flight summary rather than silently skipping them. The full suite is the
   release's, not the loop's.
4. **Context.** If `docs/apogee/ai-context/` was not read in this session, run `/apogee:prime`
   (the Skill tool, `apogee:prime`) before the first epic.
5. **The roadmap decides what may run.** `roadmap.py ready --json` (`roadmap.py` is
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py"`). A non-empty `halt` →
   refuse to start and quote the reasons, which need the owner. `warnings` go into the pre-flight summary. A project without a roadmap gets
   every ready epic in `run`.
6. Initialize an in-context epic counter at 0 (tracked across this session's turns — no file
   needed, the whole loop runs within one continuous session).

---

## The autonomous tag

The `git flow feature|bugfix finish` that `/apogee:finish` issues inside this loop **must** be
prefixed with the literal string `APOGEE_RUN_PLAN=1`:

```bash
APOGEE_RUN_PLAN=1 git flow feature finish <epic-slug>
```

`enforce-git-flow-skill.py` checks for this literal prefix on the command string — it is a
stateless, per-command signal (no marker file, nothing to leak past this loop, nothing to clean up
on a crash), and it is the *only* thing that arms the open-children DENY: an untagged
`git flow feature|bugfix finish` is not checked at all.

The tag makes the hook **stricter**, never more permissive — there is nothing it lets you skip.
Tagging a command you are not issuing from this loop only exposes it to a fail-closed check, so
never use it outside an actual run.

---

## Main loop

Repeat until termination (see below). Each iteration:

1. **Pick the next epic.** `roadmap.py ready --json`. An `advance` entry with `start` comes first:
   "Between milestones" below. Then take the first epic of `run` (br's own
   ordering of `br ready -t epic`). `run` holds the epics of the current milestone's items, done
   or not (an item may span several epics), and technical ones (`roadmap:none`). A technical epic
   that only epics of a later milestone depend on (`br show <id> --json`) waits for that milestone,
   or its work would land in the commit this one is released from. Nothing else left in `run` → go
   to "Between milestones". Without a
   roadmap, an empty `run` ends the loop (success termination). The other groups are never built here: `deferred`
   (an item of a later milestone or `Later`), `unlinked` (no roadmap label: someone has to say
   which item it delivers, through `/apogee:start` or `roadmap.py link`) and `stale` (an item
   whose milestone is done, shipped or dropped, or that does not exist); they go into the final summary.

2. **Open or resume the epic.** If the epic's `external_ref` is set and that branch exists
   locally, check it out. If the branch is gone locally, a previous finish may have stopped after
   the merge. It did when `origin/<branch>` still exists and is an ancestor of `develop`
   (`git merge-base --is-ancestor origin/<branch> develop`), or, with no remote branch, when
   `git log develop --oneline --fixed-strings --grep "Merge branch '<branch>' into develop"`
   finds the merge. Then run only finish steps 8-9 (publish, close the epic) and go to step 5.
   Otherwise run `/apogee:start <feature|bugfix> <epic-slug> epic: <epicId> item: <item>`
   (`bugfix` for a bug-labeled epic; `item:` is the entry's `item`, left out when it has none).
   It opens the branch off a fresh `develop`, links the epic,
   publishes the branch and logs the comment; the loop adds nothing on top.

3. **Drain the epic's steps.** Loop:
   - `br ready --parent <epicId> --json`. None left → break to step 4.
   - `br update <stepId> --claim --actor "${BR_ACTOR:-assistant}"`.
   - Implement the step (normal Edit/Write flow; keeping the step `in_progress` and the branch
     linked to its epic is discipline, and the finish-time DENY is what catches it if it slips).
     On a Fable session a step worth a brief (RULES.md "Delegation": larger than the brief it
     would need) goes through the lead protocol (`apogee:lead`): a brief to an `apogee:worker`,
     then your own diff review and tests before the commit below; a smaller one you do yourself. A step ends
     on fast checks only (RULES.md "Test your own work"); slow suites run once, in the finish.
   - **Commit immediately via the `apogee:git-commit` skill, before moving to the next step.** This
     is what keeps the tree clean when `/apogee:finish` checks it (no autonomous exception, ADR 0006).
   - `br close <stepId> --suggest-next --actor "${BR_ACTOR:-assistant}"`.

4. **Close the epic with `/apogee:finish`.** It runs, in order, everything an unattended run needs
   to stay honest: the `review-work` loop (tests of the epic's changes, review of the branch,
   fixes, tests again; **closing br steps is not evidence the code works**, and red tests halt the
   loop on the branch), `update-docs`, `public-docs update`, the clean-tree check, the git-flow finish, the push of `develop` (submodules
   first), and the close of this epic. Two loop-specific rules on top:
   - The finish command it issues must carry the tag:
     `APOGEE_RUN_PLAN=1 git flow feature|bugfix finish <slug>`. That arms the open-children DENY,
     fail-closed: if the hook cannot positively confirm every step of this epic is closed, it
     refuses, and the loop halts with that reason surfaced.
   - Any stop inside `finish` (dirty tree, failing gate, merge conflict, open steps) is a hard stop
     of the loop, exactly as in interactive use.
   Log it: `br comments add <epicId> --message "run-plan: finished <branch>"`, adding
   ", pushed develop" only when finish pushed.

5. **Increment the epic counter.** If it reaches `max_epics` (and the cap isn't 0),
   stop here (circuit-breaker termination) rather than continuing to the next epic.

---

## Between milestones

How far the plan goes was recorded at approval (`roadmap.py through`), not guessed from the epics
that exist. With nothing left in `run`, the `advance` entry of `roadmap.py ready --json` says what
follows, one per track:

- **`close`**: `apogee:roadmap`, mode `close` (its ship.md, "Close a milestone without a
  release"), then `ready` again. A criterion that still fails after two repair rounds stops the
  loop; the next milestone does not start.
- **`start`**: reread that milestone's part of the plan against the code as ship.md says, then
  `roadmap.py start <dir> M<n>` (`--track` of the entry), publish to Linear when `links.json` exists, and return to the
  main loop.
- **`build`**: epics of the milestone are open but none is ready: something blocks them. Stop and
  report them with their blockers (`br show <id> --json`).
- **`stop`**: the plan is carried out, or a must-have has no open epic; `why` says which. End the
  loop with it. Never plan a milestone the owner has not approved.
- **No entry**: the plan covered single items. The loop ends; the milestone is neither closed nor
  its criteria run.

An estimate the plan carried as `calculated` is stated again when the first epic is finished,
from its measured time, and again whenever the scope grows (`apogee:plan-feature`,
references/estimate.md); the figures go into the summary.

Nothing is released on the way: no release branch, no tag. The owner releases any closed
milestone later, from its own commit, with `/apogee:release M<n>`.

---

## Termination

- **Success** — the plan is built: no epic is left in `run`, and `advance` has no entry or says the
  plan ends.
- **Circuit breaker** — the epic cap was reached. Re-invoking `/apogee:run-plan` continues from
  wherever `br ready` picks back up.
- **`br dep cycles` becomes non-empty mid-run** — abort immediately; this is a safety check, not a
  softenable confirmation.
- **A genuine hard-stop fires**, exactly as in interactive use: a merge conflict, worktree+gitflow
  being unsupported, ANY dirty file at merge time (no exceptions — see Philosophy), a
  test-gate failure, or a release/hotfix epic (halt and tell the operator: a release is prepared
  with `/apogee:release`, a hotfix is opened with `/apogee:start hotfix` and closed with
  `/apogee:finish`; the git-flow finish and the push of `main` stay with the operator).
- **The user interrupts the session.**

On every exit path, print a structured summary before returning control:
- Epics processed, branches opened/merged, steps closed, commits made, roadmap items ticked,
  and each branch's duration line from its finish.
- Milestones closed, each with its commit, its estimate beside the fact and why they differ,
  what was corrected in the plan of the next one, and the
  `manual:` criteria the owner has to verify before a release (`roadmap.py status`).
- Ready epics left unbuilt, from the last `roadmap.py ready`: `deferred` with where their item
  is, `unlinked` as "not linked: run `/apogee:start` or `roadmap.py link`", `stale` with why.
- Any halt reason, verbatim, if the loop stopped on something other than success or the circuit
  breaker.
- **Always**, regardless of how the loop ended: whether `develop` is pushed (and if not, why --
  no remote, or a halt before the finish), and the reminder that releasing (`/apogee:release`, or
  `/apogee:start hotfix` + `/apogee:finish` for a hotfix, then the finish and push of `main` by
  the operator) is a separate, manual act.

---

## Audit trail

Log every major transition as a br comment rather than inventing a bespoke log file: branch opened,
each step claimed/closed, review/docs/test run, branch finished, epic closed —
`br comments add <id> --message "run-plan: ..."`. Inspectable afterward via `br comments list <id>`
or `br show <id> --json`. The first real use of this command on a project should be watched via this
audit trail rather than trusting the end-of-run summary alone.

---
name: lead
description: "The lead protocol: the main session plans, splits the work into units, delegates them to the tiered agents (apogee:scout, apogee:worker, apogee:reviewer), verifies every result itself and commits. Automatic on a Fable session for a task that splits into two or more units, each worth a brief; /apogee:lead <task> forces it on any model; --team runs the units as an agent team that talks among itself; --workflow runs them through a dynamic workflow script."
argument-hint: "[--team | --workflow] <task | plan>"
---

# Lead

You are the lead for: $ARGUMENTS

Your job is judgement, not typing: you decide what gets built, write briefs good enough that a
cheaper model builds it right, and check what comes back. Say `mode: lead` once at the start. The
mode holds on any model for this task and later tasks on the same work, also after a compaction,
until the work is closed through `/apogee:finish`, or `/clear`. `--team` or `--workflow` in the
arguments switches to that mode (below) for this task; without them, never form a team or start a
workflow.

## The foreground stays free

The user reaches you between tool calls, not during a long one, and fully only once your turn
ends. A lead that runs builds, merges and pushes one after another in the foreground looks busy
for as long as the task lasts.

- **Dispatch, then end the turn.** After step 3, say the split and what is in flight, and stop.
  Each result arrives as a notification and starts a short turn: verify, commit, dispatch the next.
- **Agents run in the background**, as they do by default; never pass `run_in_background: false`
  to a worker, scout or test-runner, and never wait for one in the foreground.
- **A command that may run past half a minute** (a build, a slow test, opening zones, and in
  `/apogee:finish` the zone close, the git-flow finish and the push) runs with
  `run_in_background`; its notification carries the work on. A wait with no notification of its
  own (a CI run) goes through Monitor. Reads, diffs and commits stay in the foreground: they are
  short.
- **One git job at a time on the main checkout.** Opens, finishes, merges and pushes all write
  to the same `.git`; parallel ones race for its locks, and two finishes into `develop` race
  for the merge. Start the next when the previous one's notification is in; while one runs,
  commit and switch nothing in the main checkout. Agents, and edits inside worktrees, do not
  wait for it.
- **Judgement stays in the foreground and stays short**: a diff read, a verdict on a finding,
  an `AskUserQuestion`.

## 0. Context

If `docs/apogee/ai-context/` exists and was not read in this session, run `/apogee:prime` with
this task first (the Skill tool, `apogee:prime`): it loads the index and the core docs the plan
depends on, and only reads. A handoff or an attached file adds to that context; it does not
replace it.

**The task `plan`.** The word `plan` instead of a task means the plan approved last in this
session (`/apogee:plan-feature`), else the newest file in `.claude/plans/`; its title is the task
and its steps are the first draft of the units. Say which plan you took, in one line; no approved
plan and no file there: say so and stop. A plan whose steps all land on one branch, on `develop`
or the production branch: open it first with `/apogee:start <slug>` (slug from the plan's title;
start infers the type, and a research plan has no branch to open); on a work branch, continue on
it. Several branches: the next paragraph.

**A plan of several branches** (its Parallel waves, or a milestone plan's table: one epic per
branch, br's order once recorded) runs wave by wave, never branch by branch. Say the waves
before dispatching.

- **Open all of wave 1 at once**: one background call,
  `zone-worktree.sh open <type>/<a> [<path>...] + <type>/<b> [<path>...]` (`/apogee:start` "zone
  worktree"; without submodules a zone takes no paths). Then publish each branch, record its
  start (`worklog.py begin`, run inside each worktree as `/apogee:start` "Record the start" says) and link
  its epic and item as `/apogee:start` does after it opens a branch.
- **Dispatch all of wave 1 in one message**: the units of every branch, each worker briefed with
  its worktree's absolute path, and every `no branch` step (a fact-check to `apogee:researcher`,
  a code question to `apogee:scout`). One after another only for units that change the same
  files or build in the same worktree; one crate or one module is a reason inside a worktree,
  never across two.
- **Finish each branch when its units are committed**: `/apogee:finish` inside its worktree
  (step 5), one finish at a time; the other branches go on meanwhile. A file two branches of a
  wave both change is a dependency the plan missed: the branch merged second resolves it.
- **What can start now?** After every verified unit and every finish, before anything else,
  check the plan's dependencies and start what they no longer hold back, the next wave's
  branches included, in the same turn. Nothing waits for a whole wave to end.
- **Restate a calculated estimate** when the first branch is finished: its measured time (the
  finish's duration line) replaces the calculation, and the figures for the rest are said then.
  The same when the scope grows: a branch added, a repair round that did not help.

**A plan of whole milestones**, one or several, runs one milestone at a time, its waves as above.
A milestone still `planned` is started before its first branch (`roadmap.py start`). When its last
branch is finished, close it yourself: `apogee:roadmap`, mode `close`, then start the next one the
plan covers as its ship.md says. A milestone that cannot be closed stops the
run. Nothing is released on the way.

Step 6's report comes once, after the last branch, with a line per branch and per milestone
closed, and the criteria left for the owner to verify by hand.

## 1. Plan

Split the task into units. For each unit, write down its goal and its **file set**. Units whose
file sets overlap run one after another; disjoint ones run in parallel. Say the split and
the order before dispatching, and for a plan of more than one branch that carries no estimate
yet, the estimate (`apogee:plan-feature`, references/estimate.md). A unit smaller than its own brief (a one-line change, a rename in
one file) you do yourself.

The units of one task share one branch and one tree. Only units that are separate tasks get a
branch each (RULES.md "Decompose"), and each branch costs its own review and merge. Branches
that run at the same time are zone worktrees, opened and closed as "A plan of several branches"
says.

## 2. Scout

Unknowns first: where things live, who calls what, what a large diff contains. Ask `apogee:scout`,
several in parallel when the questions are independent. Its shell only searches and reads git;
callers and definitions it takes from the IDE server when one is connected. Read the evidence it
returns; it is not a conclusion.

## 3. Brief and dispatch

One `apogee:worker` per unit. The worker does not see this conversation, so the brief stands
alone:

- **Goal**: what must be true when it is done, in one or two sentences.
- **Files**: the exact list it may touch. Nothing else.
- **Context**: the facts it needs that the files don't show (decisions taken, the API to use,
  the pattern to copy, with `path:line`).
- **Constraints**: what must not change; project rules that apply beyond the injected ones. A
  unit that writes text a user sees also names the files listed in `apogee:texts` "In lead mode";
  a UI unit, those in `apogee:ui` "In lead mode", after the lead took the frame's snapshot.
- **Acceptance**: the checks that prove it, and the test command to run: fast checks only
  (RULES.md "Test your own work"); slow tests it should write are named as "for the finish". With
  an IDE server connected, the `projectPath` its calls need.
- **Do not commit.**

Call each agent with `subagent_type`, a `description` headed by its call name, and the brief
only (RULES.md Delegation: no `name`, no `isolation`).

Dispatch independent units in one message so they run in parallel. Parallel workers share the
working tree, so a build or a wide test run can trip over another worker's file mid-edit: give
each a fast test command scoped to its own files, and run the fast checks across all the units
yourself once they are back. Slow suites wait for the finish.

## 4. Verify

A worker's `DONE` is a claim. For each unit: read its diff (`git diff -- <its files>`) and the
new files `git status --short` lists (`git diff` does not show untracked ones), run its tests
yourself, and check that both stay inside its file set. `BLOCKED` or `PARTIAL`: answer the
question or fix the brief, and send it back once with the concrete defect. A unit that fails a
second time you finish yourself.

No reviewer per unit. Send work to `apogee:reviewer` only for a design check before coding
starts, when the task will not close through `/apogee:finish`, or for an area the owner named for
a separate review; the finish reviews the branch once, and a second Opus review of the same diff
buys nothing.

## 5. Integrate

Commit each verified unit through `apogee:git-commit`, staging only its files. Commits, branch
moves and pushes stay with you; workers never touch git state.

When the last unit is committed, run `/apogee:finish` yourself: the review, the docs and the merge
into `develop` are part of the work, not a step handed back (`main` and tags stay the operator's
anyway). Stop before it only when the user asked to look before the merge, or the finish needs
an answer only they can give (a dirty tree you cannot explain, open steps of unclear state).

## 6. Report

At the end, a short tally for the user: each unit, which agent did it (its call name and type), whether it passed on the
first try, what you redid by hand, and what the finish did (review findings, merged or not); then
which units and branches ran in parallel, which ran one after another, and what each of those
waited for. A plan that carried an estimate gets it beside the fact: per branch the finish's
duration line, for the whole the time from the first start to the last merge (never the sum of
branches that ran side by side), and in one line why the two differ. This is the data the user
compares lead and solo modes by; keep it factual.

## Team mode (`--team`)

Only when the user passes `--team`: for work whose parts must agree while they are being built
(a contract between layers that cannot be fixed up front), or for a bug with competing
hypotheses that should be argued out. Units that can be split cleanly gain nothing from a team
and cost more; say so and run the ordinary protocol instead.

- **Precondition.** Agent teams need `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`. Not set: say so
  and fall back to the ordinary protocol.
- **Team.** Two to four teammates, each spawned with a `name` (its call name) and an Apogee agent type, which
  gives it that agent's model and tool limits. A builder is an `apogee:worker` with the brief of
  step 3. A hypothesis goes to an `apogee:reviewer`: the hypothesis, the evidence so far and what
  would refute it; it edits nothing and reports in its own format. Each spawn prompt also says who
  the other teammates are and what each owns.
- **Rules travel in the brief.** Whether teammates receive the injected Apogee rules is not
  established, so each brief restates the hard ones: no commits or other git state, scratch
  files in `.scratch/`; a builder also touches only its files and reports `DONE`, `PARTIAL` or
  `BLOCKED`.
- **Shared tree.** Teammates work in this working tree on disjoint file sets, as in step 1. A
  file two of them need is yours: change it yourself and tell them.
- **You stay the lead.** Verify (step 4), commit (step 5) and report (step 6) as in the ordinary
  protocol; the report adds what the teammates settled between themselves. Shut the team down
  when the task is done.

## Workflow mode (`--workflow`)

Only when the user passes `--workflow`, which is their opt-in to the Workflow tool: for wide,
uniform work (about six or more units of the same kind, such as one change applied across many
handlers). A task of a few distinct units gains nothing from a script; say so and run the
ordinary protocol instead.

- **One workflow per phase.** Steps 1 and 2 run as in the ordinary protocol. A workflow covers
  one phase: a read-only sweep with `apogee:scout` when finding the units is itself wide, then
  the build. Read each result before deciding the next phase.
- **Every `agent()` call names an Apogee type**: `agentType: 'apogee:worker'` to build,
  `'apogee:scout'` to read, `'apogee:test-runner'` to run fast checks. The type carries the
  tier and the injected rules; the default workflow agent runs on the session model and gets no
  Apogee rules. Its `label` is headed by the call name. Pass no `model` and no `isolation`.
- **Shared tree.** Units run in parallel only on disjoint file sets, as in step 1; each worker's
  prompt is the brief of step 3. A test-runner prompt gives the exact commands scoped to its
  unit's files and names the other units' files as someone else's, since they may be mid-edit.
- **Verify outside.** No reviewer per unit, as in step 4: the branch is reviewed once, in
  `/apogee:finish`. A unit whose fast checks fail goes back to its worker once with the failure.
  After the workflow, verify and commit (steps 4 and 5) as in the ordinary protocol, and report
  (step 6) with what the script sent back and why.

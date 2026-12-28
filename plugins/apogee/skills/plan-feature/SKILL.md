---
name: plan-feature
description: "Plan a feature, or with a roadmap the current milestone or several in a row (one epic per item, ordered by priority and dependencies, in waves), in Plan Mode with parallel research and an independent second opinion before exiting. After approval it asks how to carry the plan out: as usual, or through /apogee:lead with subagents, a team or a workflow; --lead [--team | --workflow] answers in advance."
argument-hint: "[--lead [--team | --workflow]] [feature description | M<n> | M<n>-M<m>]"
effort: high
---

# Plan Feature Command

Plan a feature with parallel research and an independent second opinion (`apogee:second-opinion`) before exiting plan mode. Designed to run inside Plan Mode (toggle with Shift+Tab).

**Usage:** `/apogee:plan-feature [--lead [--team | --workflow]] [feature description]`

`--lead` is the user's request to carry the plan out as soon as they approve it, through
`/apogee:lead`; `--team` or `--workflow` after it picks the lead's mode and is passed on. Without
`--lead`, the way to carry the plan out is asked after approval. The flags are not part of the
feature description.

---

## Load context first

Run `/apogee:prime` with `$ARGUMENTS` as the task (the Skill tool, `apogee:prime`) unless the core
docs were already read in this session: research then starts from those docs instead of
rescanning the codebase. It only reads, so it is safe in Plan Mode.

If `$ARGUMENTS` is empty after loading and the project has no roadmap: propose the next feature
from `progress.md`'s priorities or known issues, and confirm it with the user before treating it
as the feature to plan.

## With a roadmap: what to plan

When `docs/apogee/roadmap/` holds a `roadmap*.md` and `$ARGUMENTS` names no one feature, read the
roadmap first: `roadmap.py scope --json`
(`python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py" scope --json`), the current
milestone with its target version and its items, done or not. Several tracks
(`roadmap-<track>.md` beside `roadmap.md`): `scope --track <track> --json` for each, and the
question below names the track of each option; a milestone plan covers one track.

- `$ARGUMENTS` is `milestone`, `release` or a milestone id: the whole current milestone, no
  question.
- A range, `M1-M3`: those milestones, no question. It starts at the current one and skips none;
  `scope --milestone M<n> --json` reads each later one. **What the plan covers is what gets
  built**: one milestone, and the run stops after it; three, and it goes through three.
- Empty: one `AskUserQuestion`. First option the whole milestone, its open items counted, the
  must-haves and nice-to-haves (recommended); then the milestone and the one after it, when there
  is one; then one option per open item to plan alone, up to two, must-haves first. The other
  open items, and that a longer range (`M1-M3`) can be typed, go into the question for "Other".
- One open item: plan that item, no question. Nothing open: say so and point at
  `/apogee:roadmap check`.

A feature the user names that is not in the current milestone's scope is named in the plan as
outside it, with where `/apogee:roadmap add` would place it (Plan Mode only reads; `add` runs
after approval).

### A milestone plan

One plan for every open item of the milestone, so the order and the parallelism are decided once:

- **One epic per item**, headed `item: <id>`, with its steps, each step's file list and test
  command, as below. An item too large for one branch is split into epics with the same `item:`
  line. Technical work the items need first (a shared model, a migration) is its own epic,
  `item: none`.
- **Priority**: must-haves before nice-to-haves; a nice-to-have that would push a must-have past
  the deadline is named as the first to cut.
- **Order**: an epic follows the ones it depends on, from the `- <id> needs <id>` lines of the
  Dependencies section of `docs/apogee/roadmap/analysis.md` and from the code (an API before its
  client). An epic that changes files another epic also changes runs after it. Each such order is
  a dependency in the table, so it is recorded in br and not only written down.
- **Waves**: epics with no dependency between them and disjoint file sets form a wave. A table
  closes the plan: wave, epic, item, must or nice, depends on, files, agent hours. Under a lead the epics of a
  wave run side by side, a worktree each; `run-plan`, unattended, takes them one after another in
  that order.
- Research and the second opinion cover the whole plan, not each epic.

A plan of whole milestones, one or several, records its last one at approval,
`roadmap.py through <dir> M<n>`: a run closes and starts milestones up to it and no further. Its
estimate is recorded then too, per milestone: `roadmap.py estimate <dir> M<n>` with the five
values for one still `planned` or started without an estimate, and with
`--revise "planned in detail"` and the values that changed for a started one that has one. A
plan of single items records nothing and closes no milestone by itself; an end recorded by an
earlier milestone plan stays in force.

**Several milestones** are one plan and one approval, a part per milestone in order, each with
its own epics and its own table. Waves never cross from one milestone into the next: the next
starts when the one before is closed. Every epic of every part is recorded in br at approval;
a technical epic (`item: none`) of a later part is recorded as blocking the item epics that need
it, and one that nothing needs as blocked by the last epic of the milestone before, which is how
`run-plan` knows not to build it early.
The later parts are written on what is known now and are corrected against the code before their
milestone starts, scope and criteria excepted; so their steps may be coarser, but each names its
files. The plan says in one line what is only checked by hand in each milestone: a fault there is
found after the next ones are built on it.

### One item

The plan opens with one line, `item: <id>` (`<track>:<id>` for another track,
`none` for technical work and fixes): the item it delivers, from `roadmap.py scope`
(`python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py" scope`). The epics recorded
after approval are linked to it, and `run-plan` builds them in its milestone; work usually starts
here, not at `/apogee:start`, so this line is where the item is decided. Unsure which item, or
whether the work is one: ask through `AskUserQuestion` before exiting Plan Mode. A feature
outside the roadmap gets `item: add` and the placement line above; after approval, `add` runs
first and its new id is the one linked. `add` may leave the idea in `Later`, which `link`
refuses: then the epics are linked `none` and the report says the idea is in `Later`.

---

## Approach

For concerns not directly in front of you — a third-party API/SDK, a platform capability, a library version question, or a cross-cutting code search — dispatch sub-agents in parallel (`apogee:researcher` for an
external question, `apogee:scout` for code search). Plan mode may route the exploration to Explore instead; Explore gets no Apogee rules, so with an IDE server connected its brief names the server, `projectPath` and the tools for callers and definitions (RULES.md "IDE"). Treat training data as potentially stale, especially for fast-moving platforms, SDKs, and APIs. Context7 MCP first; WebSearch only if Context7 lacks coverage. For a genuinely deep external unknown that ad-hoc WebSearch can't settle — a new third-party integration, an unfamiliar protocol, a compliance/regulatory requirement — escalate to the `deep-research` skill **if it's available**. It's the top rung of the ladder, not a default: skip it for routine, code-adjacent lookups.

For architecture decisions, state the tradeoff, not just the chosen option. For UI flows, plan how you'll verify the change end-to-end (manual browser test, simulator run, integration test — whatever applies). The review and the tests of the change run inside `/apogee:finish`; don't plan a separate review step.

Before exiting plan mode, invoke `/apogee:second-opinion` on the draft. You are the authority — the second model's role is to flag blind spots or alternatives worth considering, not to overwrite your judgment. Note what you took vs rejected, then exit plan mode with the synthesized plan.

Write the plan as steps, each with:

- **Branch**: the work branch it lands on (`feature/<slug>`), or `no branch` for research, a
  fact-check or the owner's input;
- **Files**: the files (and repositories) it changes, and its test command;
- **Depends on**: the steps it needs first, or `none`. A dependency is a real need: an output it
  uses, a file another step also changes. The owner's order ("reliability, then NextDNS") is a
  priority, which decides who goes first when two steps compete, never a dependency unless the
  owner said one step needs the other;
- **Estimate**: for a step that is a branch, its agent hours as a range.

A plan with more than one branch, or with a `no branch` step, ends with **Parallel waves**:
wave 1 is every step with no dependency, wave 2 what wave 1 unblocks, and so on, each step under
its branch. A lead starts all of wave 1 at once, so a dependency left out or invented here
becomes lost time or a conflict there.

**The plan closes with its estimate** when it has more than one branch or covers a milestone; a
smaller plan has none. Read [references/estimate.md](references/estimate.md), then the history:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/finish/scripts/worklog.py" history --all-projects --data "${CLAUDE_PLUGIN_DATA}"
```

Five lines follow from it: agent work (with the branches side by side and one after another,
while the way of carrying the plan out is not chosen), the owner's time and what is needed of
them, what is waited for, the developer equivalent in days, and the basis: what the figures rest
on and how far they can be trusted. With nothing to compare with, the plan says so and names the
first branch after which the figures are stated again. A plan of several milestones gives the
five lines for each.

**The first call after approval is the mode question** (in a beads project, after recording the
epic and its steps with the plan-approval hook's commands). One `AskUserQuestion`, four options:
as usual (solo), lead with subagents, lead as a team (`--team`), lead through a workflow
(`--workflow`). What each option gives and costs, its tags and the recommendation rule arrive
with the directive the plan-approved hook injects at approval; the recommendation follows the
plan's shape, not the session model. Whether to ask is not your call: a one-step plan, a research plan, or a plan with
nothing to split yet is asked too, and starting work without the answer is a defect. Only three
cases skip it: `--lead` (or the user said how in this conversation), an unattended session (take
as usual and note it in the report), and `/apogee:init`. Then:
- **Lead (by flag or answer):** run `/apogee:lead plan` (plus `--team` or `--workflow`). Its
  `/apogee:start` links the recorded epic (`epic: <id>`). The lead takes this plan, opens the
  branch when the session is on `develop`, and ends with `/apogee:finish`, run by itself. A plan
  of several branches (a milestone plan among them): the lead runs it wave by wave, every branch
  of a wave at once, and finishes each branch as it is done ("A plan of several branches" in
  `apogee:lead`).
- **As usual:** in a beads + git-flow project hand off to `/apogee:run-plan`, which builds the
  epics of each milestone the plan covers, in br's order, and closes it; else open the work with `/apogee:start` (and
  close it with `/apogee:finish`).

---

**Feature to plan:** $ARGUMENTS

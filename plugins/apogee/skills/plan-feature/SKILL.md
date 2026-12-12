---
name: plan-feature
description: "Plan a feature in Plan Mode with parallel research and an independent second opinion before exiting. After approval it asks how to carry the plan out: as usual, or through /apogee:lead with subagents, a team or a workflow; --lead [--team | --workflow] answers in advance."
argument-hint: "[--lead [--team | --workflow]] [feature description]"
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

If `$ARGUMENTS` is empty after loading: propose the next feature from `progress.md`'s priorities
or known issues, and confirm it with the user before treating it as the feature to plan.

When `docs/apogee/roadmap/roadmap.md` exists, that proposal comes from the current milestone's open
scope instead. A feature the user asks for that is not in the current milestone's scope is named in
the plan as outside it, with where `/apogee:roadmap add` would place it (Plan Mode only reads;
`add` runs after approval).

With a roadmap, the plan opens with one line, `item: <id>` (`<track>:<id>` for another track,
`none` for technical work and fixes): the item it delivers, from `roadmap.py scope`
(`python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py" scope`). The epics recorded
after approval are linked to it, and `run-plan` builds them in its milestone; work usually starts
here, not at `/apogee:start`, so this line is where the item is decided. Unsure which item, or
whether the work is one: ask through `AskUserQuestion` before exiting Plan Mode. A feature
outside the roadmap gets `item: add` and the placement line above; after approval, `add` runs
first and its new id is the one linked.

---

## Approach

For concerns not directly in front of you — a third-party API/SDK, a platform capability, a library version question, or a cross-cutting code search — dispatch sub-agents in parallel (`apogee:researcher` for an
external question, `apogee:scout` for code search). Plan mode may route the exploration to Explore instead; Explore gets no Apogee rules, so with an IDE server connected its brief names the server, `projectPath` and the tools for callers and definitions (RULES.md "IDE"). Treat training data as potentially stale, especially for fast-moving platforms, SDKs, and APIs. Context7 MCP first; WebSearch only if Context7 lacks coverage. For a genuinely deep external unknown that ad-hoc WebSearch can't settle — a new third-party integration, an unfamiliar protocol, a compliance/regulatory requirement — escalate to the `deep-research` skill **if it's available**. It's the top rung of the ladder, not a default: skip it for routine, code-adjacent lookups.

For architecture decisions, state the tradeoff, not just the chosen option. For UI flows, plan how you'll verify the change end-to-end (manual browser test, simulator run, integration test — whatever applies). The review and the tests of the change run inside `/apogee:finish`; don't plan a separate review step.

Before exiting plan mode, invoke `/apogee:second-opinion` on the draft. You are the authority — the second model's role is to flag blind spots or alternatives worth considering, not to overwrite your judgment. Note what you took vs rejected, then exit plan mode with the synthesized plan.

Write the plan as steps, each with its file list and its test command: a lead, if chosen, splits
the work by file sets, and a list it does not have to guess keeps parallel units apart.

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
  branch when the session is on `develop`, and ends by pointing at `/apogee:finish`.
- **As usual:** in a beads + git-flow project hand off to `/apogee:run-plan`; else open the work
  with `/apogee:start` (and close it with `/apogee:finish`).

---

**Feature to plan:** $ARGUMENTS

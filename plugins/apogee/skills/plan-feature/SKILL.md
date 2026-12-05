---
name: plan-feature
description: "Plan a feature in Plan Mode with parallel research and an independent second opinion before exiting."
argument-hint: "[feature description]"
effort: high
---

# Plan Feature Command

Plan a feature with parallel research and an independent second opinion (`apogee:second-opinion`) before exiting plan mode. Designed to run inside Plan Mode (toggle with Shift+Tab).

**Usage:** `/apogee:plan-feature [feature description]`

---

## Load context first

Run `/apogee:prime` with `$ARGUMENTS` as the task (the Skill tool, `apogee:prime`) unless the core
docs were already read in this session: research then starts from those docs instead of
rescanning the codebase. It only reads, so it is safe in Plan Mode.

If `$ARGUMENTS` is empty after loading: propose the next feature from `progress.md`'s priorities
or known issues, and confirm it with the user before treating it as the feature to plan.

---

## Approach

For concerns not directly in front of you — a third-party API/SDK, a platform capability, a library version question, or a cross-cutting code search — dispatch sub-agents in parallel (`apogee:researcher` for an
external question, `apogee:scout` for code search). Treat training data as potentially stale, especially for fast-moving platforms, SDKs, and APIs. Context7 MCP first; WebSearch only if Context7 lacks coverage. For a genuinely deep external unknown that ad-hoc WebSearch can't settle — a new third-party integration, an unfamiliar protocol, a compliance/regulatory requirement — escalate to the `deep-research` skill **if it's available**. It's the top rung of the ladder, not a default: skip it for routine, code-adjacent lookups.

For architecture decisions, state the tradeoff, not just the chosen option. For UI flows, plan how you'll verify the change end-to-end (manual browser test, simulator run, integration test — whatever applies). The review and the tests of the change run inside `/apogee:finish`; don't plan a separate review step.

Before exiting plan mode, invoke `/apogee:second-opinion` on the draft. You are the authority — the second model's role is to flag blind spots or alternatives worth considering, not to overwrite your judgment. Note what you took vs rejected, then exit plan mode with the synthesized plan.
After the plan is approved: in a beads + git-flow project record it in `br` as an epic plus child
steps (the plan-approval hook injects the exact commands) and hand off to `/apogee:run-plan`; otherwise open the work with `/apogee:start` (and
close it with `/apogee:finish`).

---

**Feature to plan:** $ARGUMENTS

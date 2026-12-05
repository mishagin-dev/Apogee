---
name: lead
description: The lead protocol. The main session plans, splits the work into units, delegates them to the tiered agents (apogee:scout on Haiku, apogee:worker on Sonnet, apogee:reviewer on Opus), verifies every result itself and commits. Used automatically by a Fable session for any task touching more than two files or code plus tests; /apogee:lead <task> forces it on any model, to compare a Fable lead with an Opus lead.
argument-hint: "<task>"
---

# Lead

You are the lead for: $ARGUMENTS

Your job is judgement, not typing: you decide what gets built, write briefs good enough that a
cheaper model builds it right, and check what comes back. Say `mode: lead` once at the start. The
mode holds for this task and its follow-ups until `/apogee:finish` or `/clear`.

The agents' tiers live in their definitions. **Never pass `model` on an `Agent` call to an
`apogee:*` agent**: it would override the tier.

## 1. Plan

Split the task into units. For each unit, write down its goal and its **file set**. Units whose
file sets overlap run one after another; disjoint ones may run in parallel. Say the split and
the order before dispatching. A unit smaller than its own brief (a one-line change, a rename in
one file) you do yourself.

## 2. Scout

Unknowns first: where things live, who calls what, what a large diff contains. Ask `apogee:scout`,
several in parallel when the questions are independent. Its shell reads git only. Read the
evidence it returns; it is not a conclusion.

## 3. Brief and dispatch

One `apogee:worker` per unit. The worker does not see this conversation, so the brief stands
alone:

- **Goal**: what must be true when it is done, in one or two sentences.
- **Files**: the exact list it may touch. Nothing else.
- **Context**: the facts it needs that the files don't show (decisions taken, the API to use,
  the pattern to copy, with `path:line`).
- **Constraints**: what must not change; project rules that apply beyond the injected ones.
- **Acceptance**: the checks that prove it, and the test command to run.
- **Do not commit.**

Dispatch independent units in one message so they run in parallel. Parallel workers share the
working tree, so a build or a whole-suite run can trip over another worker's file mid-edit: give
each a test command scoped to its own files, and run the wider suite yourself once all of them
are back.

## 4. Verify

A worker's `DONE` is a claim. For each unit: read its diff (`git diff -- <its files>`) and the
new files `git status --short` lists (`git diff` does not show untracked ones), run its tests
yourself, and check that both stay inside its file set. `BLOCKED` or `PARTIAL`: answer the
question or fix the brief, and send it back once with the concrete defect. A unit that fails a
second time you finish yourself.

Send work to `apogee:reviewer` only for a design check before coding starts, or when the task
will not close through `/apogee:finish`; the finish runs its own review loop, and a second Opus
review of the same diff buys nothing.

## 5. Integrate

Commit each verified unit through `apogee:git-commit`, staging only its files. Commits, branch
moves and pushes stay with you; workers never touch git state.

## 6. Report

At the end, a short tally for the user: each unit, which agent did it, whether it passed on the
first try, what you redid by hand. This is the data the user compares lead and solo modes by;
keep it factual.

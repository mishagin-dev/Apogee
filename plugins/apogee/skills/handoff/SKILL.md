---
name: handoff
description: "Hand the current task over to a fresh session: write docs/apogee/handoff.md (goal, state, decisions, dead ends, next step), which the next session receives at start. Use when the user asks for a handoff or a new session, says they are switching model or machine, or when the context-size reminder suggests it."
argument-hint: "[note]"
---

# Handoff

Write what the next session needs to continue this task without this conversation, then tell the
user to start it. Runs inline, not as a fork: the material is this conversation, which a fork does
not see.

**Note from the user:** $ARGUMENTS

## What goes in

Only what the next session cannot get from the code, `git log` or `docs/apogee/`. A fact already in
`progress.md`, an ADR or a commit message gets a pointer, not a copy. Target 40 lines, hard cap 80.

1. **State.** Run `git branch --show-current`, `git rev-parse --short HEAD`, `git status --short`.
   Uncommitted changes are listed by file with one line each on what they are and whether they
   are finished; a half-done edit says where it stops.
2. **Write** `docs/apogee/handoff.md` (the `docs/apogee/` of the project root; overwrite any older
   one, there is only ever one):

```markdown
---
written: <YYYY-MM-DD HH:MM>
branch: <branch>
head: <short sha>
---

# Handoff: <the task, one line>

## Goal
<what the user asked for, in their terms; what done looks like>

## State
<branch, HEAD, uncommitted files and their state, tests: last run and result>

## Done
<what is finished in this session, by commit or file; one line each>

## Decisions
<each choice made with the user or by you, and why; what the user ruled out>

## Dead ends
<what was tried and did not work, and why, so it is not tried again>

## Open questions
<what is undecided, and whose call it is>

## Next step
<the exact first action: a command, a file and what to change in it>

## Read first
<files and docs to open before acting, with why>
```

   Leave out a section that would be empty. The user's note, if given, goes into the section it
   belongs to. Facts that will outlive the task (a project rule, a domain fact) go to their
   owner instead (`CLAUDE.md`, `docs/apogee/domain/`), and a lesson about working with the user
   goes to memory; the handoff file is deleted when the task closes.
3. **Commit nothing.** `docs/apogee/` is local-only. Uncommitted code stays as it is: committing
   half-done work only to hand it over is the user's call, so mention it instead.

## Report

Two lines: the file written and its next step; then tell the user to run `/clear` (or open a new
session in this directory). The session-start hook gives the next session the file and warns if
the branch or HEAD has moved since. `/apogee:finish` deletes the file when it closes the branch it
names.

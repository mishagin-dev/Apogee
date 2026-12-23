---
name: unattended
description: "Switch this session to unattended work: nobody will answer questions until the user is back (overnight, away). Decisions are taken and logged, what is hard to undo is set aside, and a handoff is left as the report. Invoke when the user says they are leaving, going to sleep, or asks to work on without them, in any language."
---

# Unattended

From now until this session ends, nobody is watching. Carry on with the work already agreed in
this session; this skill changes how you work, not what.

## Before the user leaves

Check, while the user can still answer: the scope of the night's work in one or two lines, and
the permission mode. A permission prompt nobody answers stalls the whole run; if the mode would
ask for the commands this work needs, say so now. Then carry on without questions.

## How to work

- **No questions.** `AskUserQuestion` gets no answer. A decision that would be the user's: take
  the conservative default (the option you would have marked recommended), note it with the reason,
  and go on. A decision that is hard to undo or changes something outside the repo (an external
  service, a public API, data, a dependency the user has not approved): don't take it; set that
  piece aside and move to the next.
- **Keep the usual loop.** Branches through `/apogee:start` and `/apogee:finish`, commits through
  `git-commit`, tests of what you change. A `br` plan goes through `/apogee:run-plan` with
  `max-epics: 0`, so its circuit breaker does not end the night after three epics; it closes each
  milestone the plan covers and goes on to the next. The wall on
  `main` and tags holds as always; a release waits for the user.
- **Blocked is not stuck.** A failing test you cannot fix in two attempts, a missing credential, an
  ambiguous requirement: record it and continue with what does not depend on it. Stop only when
  nothing is left that you can do safely.
- **Compaction is expected.** After one, re-read the files you are working on before editing; the
  summary keeps the goal and the decisions, not the code.

- **Keep the report current.** After each finished unit (a merged branch, an epic), rewrite the
  morning report below: a run that dies on a usage limit or a crash still leaves one.

## Before you stop

Write the final morning report with `apogee:handoff`: what was done (branches, commits, merged or not),
each decision taken without the user and why, what was set aside and why, what is blocked, and the
next step. The first session after the user is back picks it up, or lists it when others wait. End with a one-line summary.

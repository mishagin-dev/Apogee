# Analysis: the six parts and the story map

Written to `analysis.md`; the grammar and the lint rules are in [format.md](format.md). The
analysis answers "what is there to build and what do we not know". It does not decide what ships
when: that is [slicing.md](slicing.md).

## The six parts

Each part is present, even if it holds only `- none`.

| Part | What belongs in it | What does not |
|---|---|---|
| Goals `G-nn` | An outcome a user or the owner gets, in one sentence, with no solution in it | "Build an admin panel" (a solution), "be fast" (no measure) |
| Features `F-nn` | Something a user can do or see | Tests, migrations, plumbing: these are `T-nn` in a milestone's scope |
| Components `C-nn` | The technical parts, each with the features it serves | A component that serves no feature: drop it or find the feature |
| Dependencies | `F-x needs F-y`, and `external:` lines for a service, an approval or an account | Ordering preferences |
| Risks `R-nn` | What can go wrong, how likely, how bad | Generic risks ("it may take longer") |
| Open questions `Q-nn` | A fact that is missing, with the milestone by which it must be answered | A decision the owner can take now: ask it |

Two or three goals are enough. More means the task is several tasks: say so and ask which comes
first.

## Is it a feature?

Two tests, both must pass:

1. **A user can do or see it.** "Block a user" passes. "Session store" fails: it is a component.
2. **It is one unit of work**, a single `/apogee:start` branch. "Roles and audit log" fails: split
   it into two features. A feature that needs a design phase, or whose size nobody can estimate,
   is split until each piece can be.

Ids are never reused or renumbered: the roadmap and the history point at them.

## The story map

1. **Backbone.** The user's activities, in the order they happen, as short verbs: sign in → find a
   user → see their subscription → act on it → see what happened. Five to eight is typical.
2. **Tasks under each activity.** Every feature goes under the activity it serves, most
   essential at the top. Roles and the audit log sit low under "act on it" and "see what
   happened"; they are not on the thin path.
3. **The walking skeleton** is the top row: one thin path through every activity, the least that
   lets a user complete the whole journey once. It becomes `M1` ([slicing.md](slicing.md)). An
   activity the skeleton skips is a hole in the backbone, not a later feature: check that the
   journey really ends.

Write the map into the conversation for the owner; only the features, components and
dependencies it produced go to the file.

## Open questions: now or later

- **Ask now** when the answer changes the first milestone: who the user is, whether there is an
  existing system to integrate with, a hard date, a legal limit. Use `AskUserQuestion`; an answer
  becomes a goal, a feature or a risk, and the question is not recorded.
- **Record with `answer by: M<n>`** when the answer matters only later: "Does a refund need a
  second approval" matters when refunds are built, not before. The milestone named is the last
  one that can start without the answer. `roadmap.py start` for that milestone, or a later one,
  prints a note naming the question while it is still on its line.
- **Send to `apogee:researcher`** a question about the outside world that code and the owner
  cannot answer: a provider's rate limit, whether a library does what the plan needs. One
  question per brief; the answer goes into the part it affects.

An open question with no `answer by` is a sign it is not understood yet: resolve it or name its
milestone.

## Adopt mode

Every feature carries `[as-is: …]`; the classes and their evidence are in [adopt.md](adopt.md).

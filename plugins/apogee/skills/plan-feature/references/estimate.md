# Estimates: how long, in hours, before the work starts

A plan of more than one branch and every milestone state an estimate before the owner approves
them. A small fix or a one-branch change needs none. The commands are in the `SKILL.md` that sent
you here: `worklog.py` reads how long finished branches took, `roadmap.py estimate` and `actual`
keep a milestone's figures.

## What is stated

Four figures and what they rest on, each a range in whole units. No minutes and no decimals:
`2-4h`, never `2h 37m`; precision that does not exist is not shown.

| Line | Unit | What it covers |
|---|---|---|
| Agent work | hours | From the start to the last merge into `develop`, with tests, review and fixes |
| Owner's time | hours | Decisions, checks done by hand, the release, texts, designs. Listed, so the owner sees what is needed of them |
| Waiting | who or what | A store review, a client's answer, access from a provider. A term only when it is known; else `none` |
| Developer equivalent | person-days | The same work done by one developer of middle level who knows the code, with tests and review, without meetings. A reference for quoting to clients |
| Basis | `<word>: <text>` | `measured`, `similar` or `calculated`, a colon, and the work it rests on |

Agent work and the developer equivalent are counted apart, each by its own method below. Neither
is ever derived from the other: an agent hour is not a fraction of a developer day.

While the way of carrying the plan out is not chosen, agent work is given twice: with the
branches of a wave side by side (a lead), and one after another. What is recorded for a
milestone is the figure of the way chosen, and until then the one after another.

## Read the history first

`worklog.py history --all-projects`, with the `--data` the `SKILL.md` writes, lists the finished
branches of this project and of the owner's other projects on this machine: start, end, time
without pauses, commits, files, lines, mode. For milestones, the Estimate sections of the
finished ones in `roadmap.md` hold each estimate and its `actual`, and `worklog.py span <from>
<to>` gives the interval of one.

- A row with `start: recorded` is a measurement. A row with `start: first-commit` misses the work
  before the first commit, often most of it: a lower bound, never the figure.
- Pauses are printed. A night inside an interval is not work: read the time without pauses, and
  the start and end beside it.
- Parallel branches are not added up. A wave lasts as long as its longest branch, and a plan as
  long as its longest chain of dependencies; one after another, it is the sum.

Then the basis, the first that holds:

1. **`measured`**: this project has recorded rows of the same kind of work (a like number of
   steps and files, the same mode), or earlier milestones with an `actual`. The range is their
   spread, widened when the new work is larger.
2. **`similar`**: the rows come from the owner's other projects, or only first-commit rows
   exist. Name them, and widen the range.
3. **`calculated`**: nothing comparable. Say so in these words: there is nothing to compare
   with. Count as below, give a wide range (the upper bound at least twice the lower), and
   propose a small first piece, usually the first branch: when it is merged its measured time
   replaces the calculation, and the rest is stated again at once.

A guess is never written as `measured` or `similar`.

## Agent work, counted

Count passes, not effort. What a developer would need says nothing about an agent, and is where
the habit of answering in days comes from.

- the branches, and the steps in each;
- the project's test command, timed once now;
- per branch, the finish: the review, its fixes, the tests of the change twice, the docs, the
  merge, the CI run;
- per milestone, the close: the criteria, and a repair round when one fails.

Side by side, take the longest chain; one after another, the sum.

## The developer equivalent

Split the work into tasks a developer would name (a screen with a list and a form, an
integration with a provider, a migration). Give each a best, a usual and a worst case in days,
and add them up into the range. State the assumption in the line's basis when it differs from
the default above.

- With the requirements fixed, estimates of this kind are off by about 1.5 times either way;
  before that, by up to 4 times. The range is never narrower than that: the upper bound is at
  least 1.5 times the lower.
- A task with no usual case (a rare integration, research, undocumented code) is named as such.
- Once the work is built, check the figure against its volume: Basic COCOMO for a small familiar
  project gives `2.4 x KLOC^1.05` person-months of 152 hours (19 days), KLOC being the thousands
  of lines added. Agents write more code than a person would for the same task, and the model is
  within a factor of two only about 60% of the time, so this is an upper bound to compare with,
  not the figure. The `actual` line carries the corrected range.
- A figure the owner corrected is the best basis there is for the next one: use it and say so.

## From the figures to a budget

A milestone's `budget` stays what it was: calendar days, 1 to 42, frozen at the start. It is
derived, not picked:

1. Hours of work a day: what the owner gives the project, asked once and kept as a line of the
   Project Rules in the project's `CLAUDE.md`, `Owner's hours a day: <n>`. No line: ask and
   write it; unattended, assume two and mark it `[OWNER: confirm]`.
2. Days of work: the upper bounds of agent work and of the owner's time, divided by those hours,
   rounded up. Agent work that will run unattended is left out of the sum.
3. Add the upper bound of a known waiting term.
4. Add half again for what turns up, so the planned work fits in about two thirds.

Show the line of arithmetic to the owner with the budget. The developer equivalent takes no part
in it. A milestone that cannot fit gets a smaller scope, not a longer budget.

## When the scope changes

The new figures are said when the change is made, not at the end: an item added or swapped, a
branch the review made necessary, a repair round that did not help, in whatever way the plan is
carried out. A `planned` milestone is estimated again with the five values, and its budget
derived again before `start` freezes it. A started one that has an estimate takes
`roadmap.py estimate <dir> M<n> --revise "<reason>"` with the values that changed: the first
estimate stays, so the fact has something to be compared with. A started one without an
estimate takes its first, with the five values and no `--revise`.

The Estimate section is written by `roadmap.py` only, never by an edit of the file.

## The fact

- A branch: `/apogee:finish` records it and reports the line.
- A milestone, when it is closed or found shipped: `worklog.py span`, then `roadmap.py actual`
  with the agent hours, the start and end, the developer equivalent checked against the volume,
  and in one line why the fact differs from the estimate (ship.md of `apogee:roadmap`, "The
  fact"). The report shows the estimate, the fact and that line.
- The owner's time and the waiting leave no trace in git. What is known is the calendar: the
  dates of the close and of the release. Hours are written only when the owner names them.

## What an estimate is not

It is not a promise. It blocks no work and no release, and no test, review or criterion is
skipped to meet it.

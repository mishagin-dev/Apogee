# Ship: `check` and `add` in detail

The verdict and the rules around it. The grammar of the files is [format.md](format.md); the
steps of each mode are in `SKILL.md`. A project with several tracks runs `roadmap.py lint`,
`status`, `start`, `except`, `done` and `through` once per track, with `--track <name>`.

## Per-criterion results

| Result | Evidence |
|---|---|
| `PASS` | A `cmd:` was run in this session and exited 0, or a `manual:` step was performed and the stated result was seen. The output or the observation is quoted |
| `FAIL` | The command failed, or the step gave a different result. The first lines of output or what was seen are quoted |
| `UNVERIFIED` | The command cannot run here (no service, no credentials), or the step needs a device, an account or a person the session does not have. Say what is missing |

`UNVERIFIED` is never counted as passed: the criterion stays open and the milestone is not
`ready` until the step is performed, or the owner replaces the criterion under Freeze below. A
box is ticked only on `PASS`.

## Blockers

A blocker is one of:

- a written release criterion that `FAIL`s;
- data loss, a security hole, or a crash on the main path, with no workaround for the user.

Everything else found late is a nice-to-have by default: it is recorded and moves to the next
milestone. A bug with a workaround, a cosmetic fault, a missing polish item and a slow screen
that stays within a written criterion are not blockers. When the call is unclear, ask the owner
through `AskUserQuestion` whether it is a blocker, with the recommended answer first.

## The verdict

One of two lines, nothing else on the verdict itself:

- `SHIP`: every criterion is `PASS`, and no blocker was found.
- `NOT YET: <blockers>`: the failing criteria and the blocking findings, one line each. Leftovers
  and nice-to-haves are not blockers and are not listed here; they follow the verdict as their
  own lines.

A criterion left `UNVERIFIED` keeps the verdict at `NOT YET`: it is named on the line as
`unverified: <criterion>`, apart from the blockers, and what is missing to verify it is stated.

## The leftovers: is it good enough

For what remains open (nice-to-haves, non-blocking findings), the test is four questions, all yes:

1. The release gives users enough benefit.
2. It has no critical problem.
3. The benefit outweighs the known problems.
4. Further polishing would cost more than it gives.

All yes: `SHIP`. A no names what to fix, and that is then a blocker or a written reason to cut.

## Close a milestone without a release

Building and releasing are apart: the agent closes a milestone when it is built, the owner
releases when they choose, one milestone or several at once. Mode `close` runs without questions,
from `/apogee:run-plan`, from a lead on a plan of whole milestones, or when the owner asks. A
must-have still open ends it at once: nothing is verified or repaired around work not built.

1. **CI.** `develop` is pushed; read its run with `forge.py wait develop` (`apogee:ci`), started
   with `run_in_background`. `success`, `none` and `unknown` pass, the last two with a line in the
   report; so does `blocked`, a run waiting for a person. `failure` is a `FAIL` below. `pending`
   or `cancelled`: wait once more; still so → stop as after a failed repair, since the commit
   recorded in step 5 does not move later.
2. **br.** `roadmap.py audit`: tick the items whose epics are all closed; the other findings go
   into the report.
3. **Criteria.** Verify each as "Per-criterion results" says and tick what passed. A `manual:`
   step this session cannot perform stays open: it does not hold the milestone, it waits for the
   owner. A `cmd:` that cannot run here does hold it.
4. **A `FAIL`** is repaired: `/apogee:start bugfix <slug> item: none`, the fix, `/apogee:finish`,
   then the criteria again. After two rounds that did not help, stop: the milestone stays
   `active`, the next one does not start, the report names the criterion and what was tried. The
   criterion itself is never changed to pass, and scope is never moved out to close.
5. **`roadmap.py done <dir> M<n>`** writes `done` and the commit of `develop`, and prints the
   `manual:` criteria left. They go into the report as the owner's list before the release.
6. **The fact**, as the section below says. The report shows the estimate, the fact and the
   reason side by side.
7. **Linear**, when `links.json` exists: `publish` (trackers.md).
8. **The instructions as a whole.** `apogee:update-docs` reads the rules files against each
   branch's diff; across all of them it checks only that the paths they name exist. Whether
   their statements still hold, and agree with each other, nobody checks on the way. The report
   ends with one line offering the owner that audit now that a milestone is built: in Claude
   Code, `/doctor prompt-audit`, which they start themselves. Nothing is audited here.

A deadline that has passed does not stop the close: say it in the report. A fault found later in
a `done` milestone does not reopen it: it is a `bugfix` with `item: none` on `develop`, and
`/apogee:release M<n>` offers the fixes made since the milestone was built, so the chosen ones go
out with it. Found when its release branch is already open, it is fixed on that branch.

**The next milestone** starts only when the approved plan covers it: `planned-through` in the
roadmap (`roadmap.py through`, written at approval) names it or a later one. Before `roadmap.py start`, reread its part of the plan
against the code as it is now and correct the steps (add, reword, close a needless one), each
correction with its reason in the report, and a correction that changes its estimate with the
new figures (`roadmap.py estimate`) and its budget derived again before `start` freezes it. Its
scope and criteria stay as the owner approved them.
An open question `start` prints is answered by the recommended default and logged, or, when the
answer is hard to undo, the item that needs it is set aside.

## The fact

Recorded once per milestone that has an estimate, when it is closed (`close`) or when `check`
sets it `ready` or records it `shipped`. A milestone without an estimate has nothing to compare
with: report the span alone.

1. `python3 "${CLAUDE_PLUGIN_ROOT}/skills/finish/scripts/worklog.py" span <from> <to>` prints
   the start, the end, the pauses and the time without them. `<to>` is the milestone's `built`
   commit, else its release tag, else `develop`. `<from>` is the `built` commit of the milestone
   before, else its `released-as` tag; for the first milestone, the last commit before its
   `started` date (`git rev-list -1 --before=<started> <to>`), and `-` only when there is none.
2. `roadmap.py actual <dir> M<n> --agents <hours> --span "<start -> end>" --developer <days>
   --why "<one line>"`, as "The fact" in
   `${CLAUDE_PLUGIN_ROOT}/skills/plan-feature/references/estimate.md` says: whole hours, the
   developer equivalent checked against the volume, and why the fact differs from the estimate.

## Known issues

On `SHIP`, write the open nice-to-haves and the non-blocking findings as a short list the owner
can paste into the release notes: what the user sees, the workaround, the milestone it moves to.
Items that moved to the next milestone are written into its Scope, as `~` items unless they are
must-haves of its goal.

## Before a milestone is set `shipped`

A `done` milestone already holds none. Lint refuses a `shipped` milestone that holds an unticked must-have: the work would be lost from
the plan. So before `check` sets `shipped`, each open must-have of the milestone either was
ticked (it passed) or moves to a later milestone: its line leaves the Scope, a Deferred line
`- <id> <text> → M<n>: <reason>` stays in the shipped milestone, and the item is placed in the
Scope of `M<n>`. An open `br` epic of such an item keeps its label (it names the item, not the
milestone); `roadmap.py audit` reports an open epic whose item sits in a done, shipped or dropped
milestone. Open nice-to-haves (`~`) may stay unticked: they are the known issues. The Deferred
line of a shipped or dropped milestone is history: lint does not check it against the later
moves of the item.

## Past the deadline

The default is to cut. Ask one question through `AskUserQuestion`, three options, the
recommended first:

1. **Ship reduced.** Move every unfinished must-have to the next milestone with a Deferred line,
   and ship what passes; say the new estimate of the milestone that takes them. Recommended unless a criterion cannot pass without them.
2. **Extend once**, by at most a quarter of the budget. Offered only when everything left is a
   must-have with no unknowns. Record it under Exceptions with the date, the new deadline (the
   line must name it, or lint refuses the extension) and why;
   a second extension is not offered.
3. **Drop the milestone.** Set `status: dropped` (no `released-as`; the next milestone then
   starts). An item wanted later moves first, with a Deferred line, to a later milestone or
   `Later`; an item left in the dropped Scope is cancelled in Linear on the next `publish`, and
   `pull` does not report that cancellation as the owner's. A ticked item stays done. A dropped
   milestone has no cap on its scope.

No option moves the date by hand: an extension is an Exceptions line and a deadline within the
cap in [format.md](format.md). `started` and `budget` never move: the second half of the criteria hash covers them, and
`roadmap.py except` refuses to record a change of them.

A moved item keeps the epics and branches linked to it: their label names the item, not the
milestone. `/apogee:run-plan` stops building them until their milestone is current, and an epic
already in flight that finishes anyway ticks the item in its new milestone, with a warning.

## `add`: the swap rule

An idea never grows the current milestone. It goes to the next milestone or `Later`. To enter the
current one it swaps: something of equal size (one unit of work) leaves to the next milestone,
the owner chooses what, and both moves are one `AskUserQuestion`. A nice-to-have may be swapped
without a question; a must-have of a started milestone needs the owner. A swap changes scope only;
criteria are frozen.

A release criterion cannot be added by `add`: that is a change after the start (below).

## Freeze

From `roadmap.py start`, a milestone's criteria do not change. Changing one needs a line under
Exceptions dated that day, today and no other day (which criterion replaced which, and why), then
`roadmap.py except <dir> <milestone>` (with several tracks, with `--track`), which records the
new criteria. Lint refuses a changed hash until then, and again at the next change. A criterion
that turned out wrong is replaced in the open, not edited to pass. `except` refuses a `ready`
milestone: it returns to `active` through `check` first (SKILL.md, `check` step 6), since a
criterion that changes after the verdict makes the verdict void.

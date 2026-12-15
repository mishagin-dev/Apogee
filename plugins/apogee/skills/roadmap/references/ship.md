# Ship: `check` and `add` in detail

The verdict and the rules around it. The grammar of the files is [format.md](format.md); the
steps of each mode are in `SKILL.md`. A project with several tracks runs `roadmap.py lint`,
`status`, `start` and `except` once per track, with `--track <name>`.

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

## Known issues

On `SHIP`, write the open nice-to-haves and the non-blocking findings as a short list the owner
can paste into the release notes: what the user sees, the workaround, the milestone it moves to.
Items that moved to the next milestone are written into its Scope, as `~` items unless they are
must-haves of its goal.

## Before a milestone is set `shipped`

Lint refuses a `shipped` milestone that holds an unticked must-have: the work would be lost from
the plan. So before `check` sets `shipped`, each open must-have of the milestone either was
ticked (it passed) or moves to a later milestone: its line leaves the Scope, a Deferred line
`- <id> <text> → M<n>: <reason>` stays in the shipped milestone, and the item is placed in the
Scope of `M<n>`. An open `br` epic of such an item keeps its label (it names the item, not the
milestone); `roadmap.py audit` reports an open epic whose item sits in a shipped or dropped
milestone. Open nice-to-haves (`~`) may stay unticked: they are the known issues. The Deferred
line of a shipped or dropped milestone is history: lint does not check it against the later
moves of the item.

## Past the deadline

The default is to cut. Ask one question through `AskUserQuestion`, three options, the
recommended first:

1. **Ship reduced.** Move every unfinished must-have to the next milestone with a Deferred line,
   and ship what passes. Recommended unless a criterion cannot pass without them.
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

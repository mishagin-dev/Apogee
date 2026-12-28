---
name: roadmap
description: "Turn a development task, or the current state of a project, into a roadmap of milestones with a fixed calendar deadline each, and answer whether the current milestone can ship from release criteria written before the work started. Load it to plan a product or a large task into versions, to decide what goes into the MVP, to check whether the current milestone can ship, when an idea arrives while a milestone is in progress, to close a built milestone without releasing it, or to publish the roadmap to Linear, pull the owner's changes back, or take issues from YouTrack."
argument-hint: "[new <task or brief path> | adopt | check | close | add <idea> | publish | pull | intake]"
---

# Roadmap

A release gets postponed when "ready" has no definition and the plan keeps growing. This skill
fixes both: the date is set once and does not move, what does not fit moves to a later
milestone, and "can this ship?" is answered from criteria written before the work began. It
states a verdict; the owner decides.

**Context from user:** $ARGUMENTS

## The project's files

All under `docs/apogee/roadmap/`, local to this machine: `analysis.md`, `roadmap.md`, and
`roadmap-<track>.md` for a project that releases several products separately. The grammar of
both files is [format.md](references/format.md). In a zone, a linked worktree or a submodule they
are not there: use the main checkout of the project root by absolute path (`git rev-parse
--path-format=absolute --git-common-dir`, its parent directory). The first time this skill writes
the directory, it adds its line to `docs/apogee/README.md`.

The text of both files is in the owner's language, the one this session talks in; headings, field
keys, ids and keywords stay as [format.md](references/format.md) writes them.

`roadmap.py` in this skill stands for `python3
"${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py"`: `roadmap.py lint <dir>`,
`roadmap.py status <dir>`, `roadmap.py start <dir> <milestone>` and `roadmap.py except <dir>
<milestone>` (records changed criteria after their Exceptions line), and `done` and `through`
("Close a milestone without a release" in ship.md). Structure, caps, dates and the
criteria freeze are checked by the script, not by the model's reading of its own output. A project
with several tracks runs `lint`, `status`, `start`, `except`, `done` and `through` once per track, with `--track
<name>` (the default is `main`); the analysis is shared, and `lint` judges that each feature is
placed once across all the tracks.

The same script joins the roadmap to the work, so the other skills never spell a label or a
config key themselves: `scope` (the current milestone's items), `link` (an item to a br epic and
a branch), `item` (a branch's item), `ready` (which epics `run-plan` may build), `tick` (after
the work merged) and `audit` (where `br` and the roadmap disagree). The grammar of the link is in
[format.md](references/format.md), "The link to the work". For the tracker view it writes the
operations (`sync`), remembers what was published (`record`), compares (`pull`), pairs a Linear
project filled by hand (`bind`) and attaches issues (`yt`, `linear`); the `apogee:tracker` agent
runs the MCP calls.

## Pick the mode

| The task | Mode | Reference |
|---|---|---|
| Plan a task or a new product | `new <task>` | [analysis.md](references/analysis.md), [slicing.md](references/slicing.md), [example.md](references/example.md) |
| Plan an existing project from what it is today | `adopt` | [adopt.md](references/adopt.md), then as `new` |
| Can the current milestone ship? | `check` | [ship.md](references/ship.md) |
| The milestone is built and work goes on without a release | `close` | [ship.md](references/ship.md) "Close a milestone without a release" |
| An idea arrived while a milestone runs | `add <idea>` | [ship.md](references/ship.md) |
| Show the roadmap in Linear, or bring it level | `publish` | [trackers.md](references/trackers.md) |
| The owner changed something in Linear | `pull` | [trackers.md](references/trackers.md) |
| Take issues from the team's YouTrack | `intake` | [trackers.md](references/trackers.md) |

Read a reference when its mode starts, not before. **No argument:** ask the mode through
`AskUserQuestion`, never guess it. Without a roadmap: `adopt` first when the project has code,
`new` first when it has none (the task, or the path of a brief, goes in "Other" or is asked
next). With a roadmap: `check`, `add`, `publish`, `intake`, with `pull` named in the question for
"Other". A mode that needs text (the task, the idea) asks for it in the same call.

## Limits that hold in every mode

- **A milestone is not a release number.** It has a name (`M1 MVP`); the number is whatever
  `/apogee:release` derives. A shipped milestone records `released-as: <tag>`. Never write a
  version number as a milestone name; the version the owner means it to ship as is its `target`.
- **The deadline is set once**, by `roadmap.py start`. It changes only through the one extension:
  an Exceptions line that names the new deadline, within the cap (see
  [ship.md](references/ship.md)). `started` and `budget` never change.
- **A `title-code` finding is fixed in the title**: reword it, or allow a product name with
  `roadmap.py term add` ([references/format.md](references/format.md), Terms).
- **A lint failure is fixed by moving scope to a later milestone**, never by rewording, merging
  or shrinking items to pass a cap. The caps exist to force the cut.
- **Criteria are frozen from the start of a milestone.** Changing one needs a dated line under
  Exceptions that says what replaced what and why, then `roadmap.py except`.
- **An estimate is not a promise** and blocks nothing. Its section is written by
  `roadmap.py estimate` and `actual`, never by an edit; the first estimate of a started milestone
  stays, and a change goes in with `--revise`.
- **Nothing here blocks a release.** The skill states a verdict and names the next step; the
  owner ships or does not.
- **The owner's decisions go through `AskUserQuestion`** with concrete options, the recommended
  one first, each with its trade-off in one line: the MVP line, a cut, an extension, a swap.
  Unattended: write the recommended option and mark it `[OWNER: confirm]`.

## new

1. **Intake.** Read the task and the project's files. A task that is a path is a brief (a
   research or planning note written elsewhere, often in Claude Desktop): it is the task, read
   in full, and `analysis.md` links it as its source. Ask through `AskUserQuestion` (up to four
   questions) only what the task leaves open: who uses it, the one outcome that matters, the
   hours a day the owner gives the project (kept as `Owner's hours a day: <n>` in the Project
   Rules of `CLAUDE.md`; budgets are derived from it),
   hard constraints.
2. **Analysis.** Write `analysis.md` as [analysis.md](references/analysis.md) says. External
   unknowns (a provider's limits, a library's fit) go to `apogee:researcher`, one question per
   brief.
3. **Story map.** The backbone is the user's activities in order; the walking skeleton is one
   thin path through every activity.
4. **Milestones.** Cut as [slicing.md](references/slicing.md) says: the skeleton is `M1`, later
   milestones add value in order. Write `roadmap.md` with every milestone `planned`.
   Then estimate each milestone as `${CLAUDE_PLUGIN_ROOT}/skills/plan-feature/references/estimate.md`
   says, from the history
   (`python3 "${CLAUDE_PLUGIN_ROOT}/skills/finish/scripts/worklog.py" history --all-projects --data "${CLAUDE_PLUGIN_DATA}"`),
   derive its `budget` from the figures and record them:
   `roadmap.py estimate <dir> M<n> --agents <h> --owner <h> --waiting <text> --developer <d> --basis <text>`.
5. **Cut pass.** Put the cut questions to every must-have of `M1` yourself. Then call
   `apogee:reviewer` once, with `subagent_type`, its call name and the brief only. The brief gives it the
   absolute paths of `analysis.md` and the draft `roadmap.md` and of `slicing.md`
   (`${CLAUDE_PLUGIN_ROOT}/skills/roadmap/references/slicing.md`), and asks for an argument to
   defer each must-have of the first milestone, one line each. An item stays only if the
   end-to-end path breaks without it.
6. **Lint, then confirm.** Run `roadmap.py lint` (per track, with several); fix by moving scope out.
   Then ask the owner,
   through `AskUserQuestion`, to confirm the MVP line: the must-haves of `M1` and what was
   deferred, with the recommended cut first. A second question in the same call sets the
   targets: the proposed `X.Y.Z` of each milestone (for `adopt`, counted up from the project's
   latest tag), the owner's choice written into `target`. The call shows, per milestone, its
   estimate and the arithmetic of its budget.
7. **Start.** `roadmap.py start <dir> M1` (per track, with several) writes `started`, `deadline`
   and the criteria hash. Tell the owner the date. Each later milestone starts when the one before
   it is `done`, `shipped` or `dropped`. `start` prints a note for each open question of `analysis.md`
   whose `answer by` is this milestone or an earlier one: put each to the owner, through
   `AskUserQuestion`, before the work that needs the answer. A note that the milestone has no
   estimate means its budget rests on nothing: estimate it now, before the work.
8. **One plan, not two.** In `docs/apogee/ai-context/progress.md`, replace the bodies of `Next
   Steps`, `Future Phases` and `Deferred Work` with one line each, "See `docs/apogee/roadmap/`".
   For `adopt`, what they held was read by the inventory and is now in the analysis or the
   roadmap; for `new`, anything there the roadmap does not cover is placed with `add` first.
   From here on `/apogee:update-docs` keeps them that way.
9. **Linear.** With `trackers.json`, run `publish`. Without it and with a Linear MCP server in the
   session (`ToolSearch` finds `CreateIssue`), the owner keeps the plan in Linear: ask through
   `AskUserQuestion` with "publish now" recommended first (the first `publish`, which sets up
   `trackers.json` and pairs a project already filled by hand), "not now" second. A young
   roadmap is no reason to wait: the items of milestones not started get short bodies until
   they start. No Linear server: say in one line that `publish` is there when wanted. Unattended:
   not now, and say so in the report. "Not now" goes into the root `CLAUDE.md` Project Rules as
   `Linear: not now`, so `/apogee:init --migrate` does not ask again.

## adopt

The same nine steps, with the inventory first. Delegate it to `apogee:scout` with the brief in
[adopt.md](references/adopt.md); the inventory classes every feature as-is and the owner triages
what is half-built. `M1` ships what already works and adds no new feature. A project at 5.5.0
gets `M1`, not "0.1.0".

## check

[ship.md](references/ship.md). Run it when the owner asks whether to ship, when the reminder says
a milestone is overdue or ready, and after a release.

1. `roadmap.py status <dir>`: the milestone, days left, open scope, open criteria, then each
   milestone `done` and not released. With several tracks, once per track (`--track`), and the
   rest of `check` per track. A line "released in <tag>, not recorded yet" is a fact read from
   git: set that milestone `shipped` with `released-as: <tag>`, no question (with several tracks
   and a tag that names none of them, ask). One tag may ship
   several. A `done` milestone's open `manual:` criteria are put to the owner as a list to
   perform; what they report passed is ticked.
2. **Reconcile with tags.** A `tag_after_start` on an `active` or `ready` milestone (a final tag:
   a pre-release one is not offered): ask whether that tag shipped it. If yes, first move the
   milestone's open must-haves to a later milestone with a Deferred line each (lint refuses a
   shipped milestone that holds one; see [ship.md](references/ship.md)), then set `shipped` and
   `released-as`, then start the next milestone with `roadmap.py start`. If no, leave it and go
   on. A `released-as` other than the milestone's
   `target` is named in the report; when lint then reports `target-order`, the later targets are
   raised, with the owner's choice of numbers.
   A milestone recorded `shipped` or set `ready` here that has an estimate and no `actual`
   gets its fact now ([ship.md](references/ship.md), "The fact").
3. **Reconcile with br** (beads projects): `roadmap.py audit`. Each finding is a question to the
   owner through `AskUserQuestion`, never a silent fix: an item whose epics are all closed
   (`roadmap.py tick <item>`), a ticked item with an epic still open (untick it, or close the
   epic), a label naming no item (`roadmap.py link <item> --epic <id>`, or `none`), an epic not
   linked at all (link it, or leave it out of `run-plan`), an open epic whose item sits in a
   done, shipped or dropped milestone (move the item to a later milestone with a Deferred line, or close
   the epic). Technical work closed in the milestone is listed in the report: it is where time
   went that the scope does not show.
4. **Verify each criterion.** A `cmd:` is run. A `manual:` is performed when this session can do
   it; otherwise ask the owner or leave it `UNVERIFIED`. Tick what passed.
5. **Verdict**, as [ship.md](references/ship.md) defines: `SHIP`, or `NOT YET: <blockers>`
   listing blockers only.
6. On `SHIP`: set `status: ready` and `ready-since` to today. Write the open nice-to-haves and the
   non-blocking findings as known issues for the release notes. Name `/apogee:release` as the next
   step. This skill cannot run it: the user starts it. An owner who wants
   to build on and release later gets `close` instead. A `ready` milestone whose criteria must
   change first returns to `active` here (`status: active`, and `ready-since` emptied
   in the frontmatter); `roadmap.py except` refuses a `ready` one.
7. **Past the deadline**, ask the cut question of [ship.md](references/ship.md) before anything
   else.

## add

[ship.md](references/ship.md). The owner has an idea while a milestone is running.

1. **Classify.** Find the idea's feature id in `analysis.md`; a new idea gets a new line there.
   It is a feature (a user can do or see it) or plumbing (`T-nn` in a scope).
2. **Place it.** Default: the next milestone, or `Later`. Into the current milestone only as a
   swap: something of equal size leaves, and the owner chooses through `AskUserQuestion`.
3. **Re-lint**, and tell the owner where the idea went and what it displaced, if anything.
4. **Say the new estimate** of each milestone whose scope changed, in the same message, and
   record it: `roadmap.py estimate`, with `--revise "<reason>"` for a started one that has an
   estimate. A `planned` milestone's budget is derived again from the new figures.

In Plan Mode this skill only reads: say where the idea would go, and write after the plan is
approved.

## publish, pull, intake

[trackers.md](references/trackers.md), step by step. The roadmap file stays the source of
truth: `publish` sends what changed since the last run and writes a body only once (the first
one pairs a Linear project already filled by hand, so nothing is created twice), `pull`
brings back moves, cancellations and new issues as questions to the owner, `intake` reads
YouTrack only when the owner asks. Texts a person reads are written here, in the main session;
`apogee:tracker` only runs the calls. Nothing goes to YouTrack without the owner's yes.

Once Linear has been published (`links.json` exists), `add`, `check` and `/apogee:finish` end
with a `publish` of their own, without asking: the owner reads Linear and does not keep it by
hand.

## In lead mode

The lead runs every mode itself. Nothing is delegated to `apogee:worker`: the roadmap is a
decision record, not code. Only the sub-agents named above are called: `apogee:scout`,
`apogee:researcher`, `apogee:reviewer`, `apogee:tracker`.

## Report

- The mode run and the files written or changed.
- `lint` result, and for `new` and `adopt` the MVP line the owner confirmed and the date it
  started.
- For `check`: the audit's findings and what the owner chose, `released-as` against `target`,
  the verdict, blockers only, criteria left `UNVERIFIED` and why, known issues
  written, and the next step.
- For `add`: where the idea went, what it displaced, and the estimate it changed.
- For `new` and `adopt`: each milestone's estimate and how its budget follows from it. For
  `close`: the estimate, the fact, and in one line why they differ.
- For `publish`: issues and milestones created and updated, failures, the notes of `sync`. For
  `pull`: each change and what the owner chose. For `intake`: the issues taken and their items.
- Every owner decision made, and every `[OWNER: confirm]` left open.

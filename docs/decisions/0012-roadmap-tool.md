# ADR 0012 — `apogee:roadmap`: milestones with a fixed deadline and written ship criteria

**Status:** Accepted · **Date:** 2026-12-10

## Context

The operator postpones releases because something always feels not quite right, and named four
places where the work sticks: the boundary of the MVP, cutting a large task into pieces that can
ship separately, a finished version that does not go out, and a plan that grows while it is
built. The toolkit had a work loop (`start`, `finish`, `release`) and a tracker for agents
(`br`), but nothing that said what a version is, what is left out of it on purpose, and when it
is good enough. `progress.md` holds free-form next steps; `/apogee:release` derives a number
from commit types and knows nothing about scope or readiness; `br` has labels, priorities and
due dates but no milestone object.

The operator's decisions: a version has a fixed time budget and a variable scope; the roadmap is
a local file; the first release of the tool is the core, and a human-facing view in an external
tracker comes after a trial by hand.

What shaped the design:

- A model asked for an MVP produces a large one, and a model asked to judge its own plan against
  a cap edits the numbers until the cap holds. Effort estimates in agent-days measure the wrong
  resource here: building is cheap, the operator's review and decisions are not.
- `/apogee:release` cannot be started by the model, and the operator may run the release finish
  in a terminal after the session has closed, so nothing inside a session can be relied on to
  record that a milestone shipped.
- `/apogee:update-docs` runs as a forked agent that sees only the diff and prunes finished lines
  by default; it cannot keep a file whose criteria must not change.
- The roadmap file is outside git, so "this field was not edited" has no history to check
  against.

Options rejected:

- **A third-party planning framework** (phase and milestone systems for coding agents). Each
  brings its own directory layout, commands and loop beside Apogee's, and none ties a version to
  a deadline that does not move.
- **The roadmap in the external tracker as the source of truth.** Every mode would depend on a
  network service and its MCP server, and a script could not check the structure. The tracker
  becomes a view, published one way, in a later release.
- **Milestones numbered as versions.** A project at 5.5.0 that adopts a roadmap would be offered
  "0.1.0"; a milestone cut down to fixes ships as a patch; a project that releases several
  platforms has several numbers at once.
- **A gate on the release.** A release is reversible in every way that matters before the
  operator's own finish, and a human is present: neither question of ADR 0005 is answered with
  yes.
- **A new agent for the cut.** One more description in every session (ADR 0010) for a job the
  existing `apogee:reviewer` does on a design.
- **A cap on must-have effort as a share of the budget** (the DSDM 60 % rule). It sums the
  model's own estimates. Replaced by counts the script can see and a calendar deadline.

## Decision

1. **One skill, `/apogee:roadmap`, four modes.** `new <task>` and `adopt` plan; `check` answers
   whether the current milestone can ship; `add` places an idea that arrives while a milestone
   runs. The model may load it: `release`, `finish` and `plan-feature` point at it.
2. **Two local files** in `docs/apogee/roadmap/`: `analysis.md` (goals, features, components,
   dependencies, risks, open questions) and `roadmap.md` (milestones, `Later`, `Never`). Markdown
   only; `roadmap.py status --json` is the structured view.
3. **A milestone is named, not numbered** (`M1 MVP`). It carries a budget in calendar days, a
   deadline, a scope of at most five must-haves plus nice-to-haves, deferred items each with a
   target, two to seven release criteria, and risks. A shipped milestone records the tag it went
   out under; the number stays `/apogee:release`'s.
4. **Both planning modes run one pipeline**: analysis, a story map, the first milestone as the
   walking skeleton, a cut pass (the planner's own, then one `apogee:reviewer` run arguing to
   defer every must-have), lint, the operator's confirmation of the MVP line. `adopt` starts
   from an inventory of what exists, and its first milestone ships what already works.
5. **What can be a script is a script** (as in ADR 0011). `roadmap.py lint` checks the structure,
   the caps, that every feature of the analysis is placed exactly once, that every deferred item
   has a later target, and that dates match the budget. `roadmap.py start` sets the dates and
   stores a hash of the criteria; a later lint refuses changed criteria without a dated
   exception. A lint failure is fixed by moving scope out.
6. **The deadline does not move.** Past it the default is to cut scope. One extension of at most
   a quarter of the budget is offered only when nothing but must-haves without unknowns remains,
   and is recorded.
7. **A criterion is checkable**: a command, or a manual step and its observable result. `check`
   gives each `PASS`, `FAIL` or `UNVERIFIED`; an unverified criterion is never counted as passed.
   A blocker is a failed criterion, or data loss, a security hole or a crash on the main path
   with no workaround. Everything else found late moves to the next milestone and is listed as a
   known issue.
8. **A reminder at session start, not a gate.** The session-start hook reads the frontmatter of
   each roadmap file and adds one line: days left, days past the deadline, or days a milestone
   has been ready and unreleased. The frontmatter mirrors the current milestone so the hook needs
   no parser of the body; the lint checks the mirror.
9. **State follows tags.** `status` reports a tag created after the milestone started; the next
   `check` offers it as the release of that milestone and starts the next one.
10. **Links, each a few lines**: `release` shows the milestone's status beside the version
    suggestion; `finish` ticks the scope item a branch delivered; `plan-feature` proposes the
    next feature from the current scope and names a request outside it. `update-docs` and
    `run-plan` are not linked.
11. **The roadmap's text is in the owner's language.** The file is the one document of the
    toolkit a person reads to decide, and its publication to a tracker is read by the same
    person; this is the exception to "English on disk". Headings, field keys, ids and keywords
    stay English, so the script and the hook read any language the same way.

## Consequences

- One skill, one script, one reminder line; no hook added, no agent added: the blocking surface
  of ADR 0005 is unchanged.
- `progress.md` keeps its "Next Steps", "Future Phases" and "Deferred Work" sections. In a
  project with a roadmap the two can disagree until a later release points one at the other.
- `run-plan` does not know the current milestone: an unattended run builds whatever epic `br`
  calls ready. A label per milestone is planned with the tracker publication.
- The caps can still be met with coarser items. The checks against that are the rule that an
  item is one unit of work, the reviewer's cut pass, and the operator's confirmation; none of
  them is mechanical.
- **Open until the first real use**: whether the reviewer's pass moves the MVP line often enough
  to keep, and whether the reminder is read or ignored. The pass is dropped if it does not.
- The second opinion required by `plan-feature` was not available when this was designed (the
  pinned model was not recognised by `agy`); the draft was reviewed by a planning agent against
  the files instead, which is not an opinion from another model family.
- A project that releases several products keeps one roadmap file per track; each call reads one
  track.
- Version and changelog are not touched on the feature branch: `/apogee:release` writes both.

## Amendment (2026-12-10) — the roadmap is kept by the work loop

**Context.** The first release linked the roadmap to the work in prose: `finish` ticked "the scope
item the branch delivered" by reading, `run-plan` built whatever `br` called ready, and
`progress.md` kept a second plan. The operator wants the roadmap kept by the machinery, and asked
for the version a milestone is meant to ship as.

**Decision.**

1. **A milestone has a `target`** (`X.Y.Z`), the eighth field, second after `status`. Lint checks
   the shape, that targets rise down the file, and that a milestone not shipped aims above every
   shipped `released-as`. This amends decision 3: the name stays a name, and the number of a
   release is still `/apogee:release`'s, which shows the target beside its suggestion.
2. **The chain item → br epic → branch is held by the script.** `roadmap.py` gains `scope`,
   `link`, `item`, `ready`, `tick` and `audit`, and is the only place that spells the link: a br
   label `roadmap:<id>` (`roadmap-<track>:<id>`, `roadmap:none` for technical work) and the git
   config key `branch.<name>.apogeeRoadmap`, written in every project. The label names the item,
   not its milestone, so an item that moves keeps its epics. This amends decision 10:
   - `start` decides the item before opening a branch (`item:`, the epic's label, `none` for a
     fix, or a question for a feature) and links it; the plan-approval hook asks to link each
     recorded epic when a roadmap exists;
   - `finish` reads the item before git-flow deletes the branch and ticks it through `tick`,
     which waits until the epic is closed and no other open epic carries the item;
   - `run-plan` builds only what `ready` puts in `run`, the epics of the current milestone's items
     (done or not, since one item may take several epics) and technical ones; it halts when the
     current milestone has not started, and reports deferred, unlinked and stale epics;
   - `check` reconciles `br` with the file through `audit`, each fix a question to the owner;
   - `prime` shows `status` per track; `update-docs` keeps the plan sections of `progress.md` as
     one pointer and never edits the roadmap.
3. **The local file stays the source of truth; Linear is its view, both ways.** `publish`
   writes a milestone per version (`<target> — <name>`) and an issue per item, with the steps of
   its `br` epics as sub-issues and the analysis's `needs` lines as blockers, in the format the
   operator chose on a trial project. `links.json` remembers what was sent, so a publish sends
   only the difference, and an issue's body is written once (a short body is replaced once, when
   its milestone starts: amendment point 7): later runs change the structure
   (title, milestone, state, blockers, sub-issues) and leave the operator's edits alone. `pull`
   reports what the operator changed in the structure (a move to another version, a cancel, a
   deleted or a new issue), each a question; statuses are not pulled, since an item is ticked
   only once its epics close.
4. **YouTrack, the team's tracker, is read on request only.** An issue taken from it is placed
   through `add`, and its id is kept on the item (`links.json`), on its epics (`yt:<ID>`) and on
   the Linear issue, which carries its own title and a link, not the team's text. When `tick`
   closes such an item, `finish` drafts a comment and the state change; they are sent only on the
   operator's yes, never unattended.
5. **The MCP calls run in a new agent, `apogee:tracker`, on Haiku.** `roadmap.py sync` writes the
   operations to a file, the main session writes the bodies, the agent runs the calls and writes
   the results, `roadmap.py record` merges them. The agent writes no text and decides nothing; it
   exists because Linear and YouTrack answer with large JSON that would otherwise fill the main
   session's context, and because the work is mechanical once the operations are written. A
   subagent sees the session's MCP servers, in the background too (checked on Linear and
   YouTrack before building it).

**Rejected.**

- **A lint rule that a shipped milestone has no open items.** Open nice-to-haves of a shipped
  milestone are its known issues by design; the rule would make history unwritable.
- **Halting `run-plan` on a tag created after the milestone started.** A hotfix in the middle of a
  milestone would keep the tag there after the owner said it did not ship the milestone, and every
  later run would halt. `ready` reports it as a warning.
- **A label with the milestone in it** (`roadmap:M1/F-03`). A swap or a cut moves the item and
  every label would go stale.
- **A new hook.** No outcome here is irreversible: a wrong tick is one character in a local file.
- **The tracker agent writing the texts.** Cheaper, but the issue bodies are the format the
  operator settled by hand, and the YouTrack comment is read by the team.
- **Rewriting bodies on every publish, or keeping them locally.** The first loses the operator's
  edits in Linear, the second doubles the files and the tokens for a text that lives in Linear.

**Consequences.**

- The two Consequences above about `progress.md` disagreeing with the roadmap and `run-plan` not
  knowing the milestone no longer hold.
- A project that adopts a roadmap with epics already open sees them as `unlinked` and `run-plan`
  builds none of them until each is linked. Strict on purpose; `check` lists them.
- `roadmap.py` now runs `br` and `git`. Both are called through one helper each, and the self-test
  covers the logic with fakes; `tests/roadmap.sh` runs the commands against a stub `br`.
- The second opinion was available this time (Gemini through `agy`). It found that ticking on the
  first epic's finish would close an item that spans several epics, and that the join was spread
  across four skills' prose; both shaped the script commands above.

## Amendment (2026-12-12) — from a brief to Linear, and a Linear project filled by hand

**Context.** Walking through how a project gets a roadmap (an empty folder, a project without
Apogee, one with it) showed three gaps: a first `publish` to a Linear project the operator had
filled by hand would create every milestone, issue and sub-issue a second time; Linear went stale
between the publishes the operator remembered to run, though they read it and do not edit it;
and work starts at an approved plan far more often than at `/apogee:start`, while only `start`
decided the item. The operator also starts new projects from a brief written in a Claude Desktop
session, which `init` had no place for.

**Decision.**

1. **`roadmap.py bind` pairs a filled Linear project before the first publish.** The tracker's
   snapshot now carries the milestones with their ids; `bind` proposes the one-to-one matches (a
   milestone whose name holds its target or its name, an issue with an item's title, a sub-issue
   with a step's title under a paired issue) in `sync/bind.json`, the main session adds the pairs
   it sees by meaning, the operator confirms them, and `bind --apply` writes them to `links.json`
   with what Linear holds now. The paired bodies are never rewritten; an unpaired issue stays the
   operator's and `pull` reports it. `adopt` reads such a project as part of its inventory, so
   items keep the issues' titles.
2. **`publish` runs on its own once Linear is published** (`links.json` exists): at the end of
   `finish`, and after `add` and `check`. The first publish, with its pairing, stays the
   operator's. It runs unattended too: Linear is the operator's own view and every run can be
   redone. A failure is reported and stops nothing.
3. **The plan decides the item.** With a roadmap, an approved plan opens with `item: <id>`
   (`none`, or `add` for a feature outside the roadmap, placed after approval); the plan-approval
   hook links the recorded epics to it.
4. **`init` takes a brief.** A file path among its arguments is a brief: on a project without code
   it replaces the code research, it is kept unchanged as a closed research note, `spec.md` and
   `CLAUDE.md` take its facts, and `init` ends with `roadmap new` from it (`adopt` on a project
   with code). `new` and `adopt` end by offering the first `publish`. The installer stays the
   first step: it already sets up git, the scaffold, `br` and git-flow.
5. **A bare `/apogee:roadmap` asks the mode** through `AskUserQuestion`, instead of guessing
   `check`.
6. **Each exception is tied to its change.** The branch review found that one dated Exceptions
   line silenced the freeze for the rest of the milestone: any later change of criteria or
   deadline passed lint. Now an extension is excused only by a line that names the new deadline,
   and changed criteria only once `roadmap.py except` records them (it re-hashes them when a line
   dated that day exists). A second silent change trips the rule again. No field was added to the
   format.
7. **The first publish is recommended, and bodies follow the milestones.** A session in another
   project advised against publishing a fresh roadmap (an outward write, a plan that will move,
   one owner), because the question carried no default and the operator's choice of Linear lives
   in this repository's memory, not in the skill. `new` and `adopt` now recommend the first
   publish when a Linear server is connected. The one valid point, that bodies written once go
   stale while later milestones move, is met by writing a short body (the Result line) for the
   items of a milestone not started, and asking for the full body when it starts.
8. **A plan can cover the whole milestone.** In a project set up with a roadmap, `plan-feature`
   offered to plan one task, while the lead protocol and `run-plan` can carry many. With a
   roadmap and no one feature named, it now reads `roadmap.py scope` first and asks: the whole
   milestone (recommended) or one item. A milestone plan has one epic per open item, must-haves
   first, an order from the analysis's `needs` lines and the files the epics share, and waves of
   epics that could run side by side. The plan-approval hook tells the agent to record the epics in
   that order with their priorities and dependencies, each linked to its item. The epics run one branch at a time
   (`run-plan`, or the lead taking them in turn); running a wave's epics in parallel needs a
   worktree per branch in an ordinary repository, a separate decision taken after this has been
   used on a real project. (Superseded for the lead by ADR 0010, amendment 2026-12-12: a wave's
   epics now run side by side.)
9. **An item goes to In Progress when its work starts.** Linear was brought level only at the
   finish, so an issue went from Todo straight to Done. `sync` now counts an item recorded on an
   open branch (`branch.<name>.apogeeRoadmap`, which `link` writes in every project) as started,
   and `/apogee:start` publishes right after linking. The epic's br status is left alone: an
   `in_progress` epic drops out of `br ready`, and `run-plan` could not resume it.
10. **Sub-issues speak the owner's language; ids live in one block.** Once epics were linked to
    items, `sync` published each br step as a sub-issue under br's English title, without a
    description, and reset any title the owner fixed by hand. Now a step gets a body file like an
    item: its title and description are written for the owner, then never reset from br; a step
    published the old way is rewritten once (links.json holds what was sent, not Linear's title,
    so a rename made in Linear before the upgrade goes with it). Item ids, br ids and step numbers appear in no title
    or body; the script builds a collapsed beads block (titled in the owner's language,
    `linear.beads_title`) holding them and the tracker rewrites only that block when an item's
    epics change. `sync --check` refuses a body file missing, in another writing system than the
    roadmap, or naming an id, before anything runs. `bind` pairs a sub-issue by the step id in
    its description, since titles no longer match br. In conversation the agent names work by
    its Linear issue and title (SOUL.md "Voice"); `scope` prints each item's issue.
    Amended: `sync --check` also refuses an item body without the headings of
    `linear.sections` (all three when full, the result when short), a sub-issue file without
    `# <title>` or without text, a code in a body (an id br or the roadmap knows anywhere; a
    plan number, a step number or `<prefix>-<hash>` outside backticks), and operations older
    than the roadmap, `analysis.md`, `trackers.json` or `links.json` (a fingerprint in
    `ops.json`). A roadmap label on a br task or bug counts as the item's link: its id goes
    into the beads block, its status into the item's state, and `tick` and `audit` wait for it
    to close; only epics give sub-issues.

**Rejected.**

- **Running the installer from `init`.** The installer is already the operator's first step and
  does everything `init` would repeat.
- **Publishing into a new Linear project and archiving the old one.** No new code, but the
  operator's texts in the old issues would not come along.
- **Dropping `pull`.** The operator does not edit Linear now, but its snapshot is what `bind`
  reads, and the code is written and tested.

## Amendment (2026-12-14) — an audit of the paths outside Linear

**Context.** An independent audit of the skill found defects outside the Linear publish path: a
project with several tracks could not lint clean; an open must-have of a shipped milestone
dropped out of the plan; `started` and `budget` could move together with the deadline; "drop the
milestone" had no state; the YouTrack update after `finish` broke the next Linear publish.

**Decision.**

1. **Placement is judged across the tracks.** The analysis is shared, so a feature is placed once
   across all `roadmap*.md` files of the directory: placed nowhere, or in two tracks, is the
   finding. Each track's `lint` (and `start`) reads its siblings. An `F-` or `T-` id appears once
   in a roadmap file: a repeated feature of the analysis stays `feature-placement`, any other
   repeated id is `item-duplicate`.
2. **A shipped milestone holds no unticked must-have** (`shipped-open`). The finding says to move
   it to a later milestone with a Deferred line; nice-to-haves may stay unticked. `audit` reports
   an open `br` epic whose item sits in a shipped or dropped milestone. This narrows the first
   amendment's rejected rule (no open items in a shipped milestone): open nice-to-haves remain
   its known issues, and a must-have that was not delivered is the one thing the history must not
   lose.
3. **The criteria hash covers `started` and `budget`, in a second half.** `start` and `except`
   write sixteen hex characters: the first eight are the hash of the criteria lines (the whole of
   the older form), the last eight the digest of `started` and `budget`. A changed first half is
   excused by an Exceptions line dated today and `except`; a changed second half is not excused
   by anything, and `except` refuses to re-record it, so those two values never change. An older
   eight-hex value is compared with the criteria only, so no roadmap breaks, and the next `except`
   upgrades it from the values the file then holds. The deadline extension stays legal: the
   deadline is in neither half and keeps its own record (an Exceptions line naming it, within the
   cap).
4. **A milestone can be `dropped`.** Terminal like `shipped`, without `released-as`; it counts as
   finished for the status order, `start` and the current milestone. Its Scope may hold unticked
   items and has no cap. `publish` sends its unticked items to Linear as `canceled`, and `pull`
   does not report that cancellation as the owner's (`sync` marks the item `dropped` in
   `links.json`; the mark is written by `sync` alone, so a cancellation recorded by `bind` is
   reported). The item's sub-issues follow it: open steps are canceled, closed ones stay completed.
5. **The YouTrack run has its own files**, `sync/yt-ops.json` and `sync/yt-results.json`, which
   `sync`, `sync --check` and `record` never read. `record` also skips, and reports as not
   recorded, an operation key that is not a Linear one.
6. **A Deferred line of a shipped or dropped milestone is history**: `deferred-placement` is not
   checked there, so a later move of the item does not block `start`.
7. **`link` refuses an item in `Later`**, as for `Never` and finished milestones: it is moved into
   a milestone with `add` first, or the work is linked `none`.
8. **`except` takes a line dated today only**, and refuses a `ready` milestone, which returns to
   `active` through `check` first.
9. **Pre-release tags do not ship a milestone**: `status` and `ready` skip `-alpha.`, `-beta.` and
   `-rc.` tags (ADR 0014).
10. **Open questions are read.** `start <milestone>` prints a note for each `Q-` line whose
    `answer by` is that milestone or an earlier one; it never refuses.
11. **The session-start reminder for a ready milestone** names `/apogee:roadmap check` beside
    `/apogee:release`, since the release may already have happened.

**Existing roadmaps.** Two states that linted clean now fail: a `shipped` milestone with an
unticked must-have, and one `T-` (or unknown `F-`) id placed twice in a file. Two tracks that
each placed every feature (a copy of one file) now fail too.

## Amendment (2026-12-14) — the script is split into modules

**Context.** `roadmap.py` reached about 3500 lines, a third of them self-tests, and every change
and every review paid for reading it whole.

**Decision.** `roadmap.py` stays the one entry point, called by absolute path, and holds the CLI
layer. Beside it, the `roadmap_lib/` package holds the rest: `model` (the text and its parsing),
`codes` (what a title must not carry), `lint`, `links` (br and git), `tracker` and `selftest`
(fixtures and checks). The entry anchors its imports on its own directory
(`sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))`), so it runs from any working
directory and under `python3 -I`. Stdlib only. `roadmap.py --test` still runs the self-tests;
`run_self_test` stays in the entry because it drives `main`.

**Consequences.** Behaviour is unchanged: the definitions moved verbatim. "One script" in the
Consequences above now means one entry point.

## Amendment (2026-12-15) — the gaps left to reading

**Context.** Three things were still left to the agent's own care: whether a body it wrote is
true, a `br` slug standing alone in a title, and `tick <item>` without `--epic`, which did not
look at `br`.

**Decision.**

1. **The bodies are fact-checked by another agent.** After `sync --check`, when the run wrote a
   full item body or a milestone body, `publish` calls `apogee:fact-checker` once with the body
   files and the sources of each; a statement no source supports goes, or its section says that
   no source says, before the run. No script
   can judge this, and the session that wrote a body cannot either. It is a check on the way,
   not a gate: without the agent the report says the bodies went out unchecked.
2. **A lone slug is a note.** `sync`, and `sync --check` for sub-issue titles, name a title that
   holds the multi-word slug of a `br` issue with no other form of its id. A refusal was tried
   and caught ordinary words (`real-time`, `app-store`), so the exit code does not change.
3. **`tick` reads `br` whenever the project has it.** Without `--epic` too, an item with an open
   epic or labelled issue is "not yet".

**Consequences.** No agent is added: `publish` becomes one more caller of an existing one (the
roster of ADR 0010 is unchanged), on Sonnet, once per run that wrote such bodies. The blocking
surface of ADR 0005 is unchanged: the fact check and the note refuse nothing.

## Amendment (2026-12-16) — titles are refused by shape, not by a list

**Context.** The rule that a Linear title carries no code was a list of forbidden shapes, grown
release by release (5.7.1, 5.7.2, 5.8.0): each time a host session found a writing outside it
(`stand-caddyfile-zlg9`, `Core-zlg9`, `Q-01`, `MIS-116`, `Caddyfile`, `sync_plan`). The three
commands also reached the rule by three paths: `lint` read the roadmap, `sync` the planned
operations, `sync --check` the `ops.json` on disk, so an `ops.json` written by 5.7.2, which has no
fingerprint and was not judged stale, let a bad title pass `--check` with exit 0.

**Decision.**
- The rule is inverted: every token of technical shape is refused. A first class is never
  allowed (ids of the roadmap and the analysis, anything `br` knows in any writing, tracker ids
  of the keys in `links.json`, tracked files and paths). A second class (letters with digits,
  identifiers, file-like names, a `br` slug standing alone) is allowed word by word in
  `terms.json`.
- `terms.json` is kept by the session through `roadmap.py term add`, which refuses the first
  class; the owner sees the words allowed that day in the `sync` output. A list the owner keeps
  by hand was rejected by the owner: the judgement "a product name or a code" is the session's.
- One function gives the verdict for `lint`, `sync` and `sync --check`, for every milestone,
  finished ones included, since `sync` publishes those too. `sync --check` runs it before it
  reads `ops.json`.
- An `ops.json` without a fingerprint is stale.
- The note for a lone `br` slug of the previous amendment is gone: the slug is a refusal of the
  second class.

**Consequences.** A host roadmap with product names in its titles (`GitHub`, `iOS`, `S3`) is
refused once after the update, until the session adds them as terms; titles of shipped
milestones are checked now and may need rewording. Bodies keep their softer rule (a file name
and a technology name may stand there); only the first class widened for them. The blocking
surface of ADR 0005 is unchanged: this is a refusal of a tool's own command, not a hook.

## Amendment (2026-12-22) — Linear's tools take UUIDs

Linear replaced the tool set of its MCP server: `save_issue`, `save_milestone`, `get_issue`,
`list_issues` and `list_milestones` are gone, and with them the references by name. The new
tools (`CreateIssue`, `UpdateIssue`, `CreateProjectMilestone`, `UpdateProjectMilestone`) take a
UUID for a team, a project, a milestone, an issue and a parent; only `RetrieveEntities` reads an
issue by its identifier.

1. **The script writes the tool's own arguments.** `sync` emits each operation under the new
   tool's name and in its shape (`{"issue": {"id": ...}}`, `{"state": {"type": ...}}`,
   `relationships` and `issueRelations` for blockers). The tracker substitutes references and
   calls; it maps no field. The translation is tested in the script, not left to a Haiku agent.
2. **A UUID is read once and kept.** `links.json` holds an issue's `uuid` beside its
   identifier, and the team's and projects' under `linear_ids`. What it lacks, `sync` writes as
   a reference (`@team`, `@project:<name>`, `@issue:<identifier>`) and lists under `resolve`;
   the tracker reads those before the first operation, and `record` stores them. A roadmap
   published before this needs no migration command: its issues are read on the first run that
   changes them.
3. **Names match exactly.** Linear's search returns near matches and misses a full name with
   punctuation, so the tracker lists the projects and takes only the one whose name equals the
   configured name; issues read by identifier are paired by the identifier each reply carries,
   never by its place. An operation whose reference was not found fails as `unresolved`
   instead of landing in another project or issue.
4. **The earlier tool set is not supported.** The server is hosted by Linear and the same for
   every session; keeping two argument shapes would double what the tracker has to get right.
   A session that still offers only `save_issue` gets a report that says so.

**Consequences.** The identifier stays what people and `pull` see; the UUID is plumbing. The
snapshot reads issues fifty at a time, the new limit of a page, and carries each issue's UUID,
so `bind` pairs a filled project without a second read.

## Amendment (2026-12-23) — A milestone closes without a release

A milestone could end only `shipped` or `dropped`, so the next one waited for a release. The
release is the operator's (ADR 0007), and a test team may hold one for a week: an unattended run
could never pass the end of a milestone.

1. **`done` is built, not released.** `roadmap.py done` closes a milestone in work once every
   must-have and every `cmd:` criterion is ticked, and records in `built` the commit of the
   develop branch. The next milestone starts after `done`, `shipped` or `dropped`. `manual:`
   criteria nobody performed stay open and are listed by `status` until the owner verifies them:
   they hold the release, not the work.
2. **The approved plan is the bound.** `/apogee:plan-feature M1-M3` plans several milestones in
   one approval; the last one is recorded in the frontmatter (`planned-through`), and `run-plan`
   and the lead close and start milestones up to it. The epics that exist do not decide it: an
   item moved by a cut keeps its epic, and technical epics hide the items they block. What
   follows (`close`, `start`, `stop`) is computed by `roadmap.py ready`, not read from prose. The steps of a later milestone
   are corrected against the code before it starts, its scope and criteria are not.
3. **A release can be cut from a milestone.** `/apogee:release M1` branches from `built`, so a
   half-built next milestone stays out. `git flow release start` accepts only a branch as its
   base, so this one branch is made with `git switch -c`; `git flow release finish` takes it. When
   another release went out in between, its tag is merged into the release branch first. Fixes made
   on `develop` since are offered to the owner and cherry-picked.
4. **Git says what shipped.** The first final version tag that contains `built` is the release of that
   milestone; `status` names it and `check` records it without a question. It is not offered as
   the release of the milestone in work.

**Rejected.** Letting the agent run the release finish locally and leaving the push to the
operator: unpublished merges would pile up on `main` and hold every push of `develop`, and the
moment of a release, to testers or to production, is the owner's to choose. ADR 0007 stands
unchanged.

**Consequences.** A fault only a person can see in the first milestone may be found after the
third is built on it; the plan names what is checked by hand, and the owner sizes the range with
that in mind. `built` is an optional field, so existing roadmaps lint as before.

## Amendment (2026-12-27) — Estimates in hours, and the fact beside them

**Context.** A milestone carried one number, `budget` in days, picked by habit (14, 28). Measured
on a real project, milestones budgeted at 14 to 28 days were built in one and a half to three
hours. The number stood for three different things at once: agent work, the owner's time and
waiting; none was stated, none rested on anything, and nothing compared the plan with the fact.
Git alone cannot give the fact either: the interval from a branch's first commit to its merge
misses the work before the first commit, which outside lead mode is most of it.

**Decision.**

1. **Four figures, apart.** A plan of several branches and every milestone state agent work and
   the owner's time in hours, what is waited for, and the developer equivalent in person-days,
   each a range in whole units, with a basis: `measured`, `similar` or `calculated`. Agent hours
   and developer days are never derived from each other. The method is one reference,
   `plan-feature/references/estimate.md`.
2. **The budget is derived.** It stays calendar days under the freeze, and follows from the
   figures and the hours a day the owner gives the project. There is no default.
3. **Where the figures live.** A milestone's estimate and fact are an optional `### Estimate`
   section of `roadmap.md`, written by `roadmap.py estimate` and `actual`, checked by lint,
   outside the criteria hash. The first estimate of a started milestone stays; a change is a
   dated `revised` line. A separate hand-kept log was rejected: nothing would check it.
4. **A work journal.** `/apogee:start` records when a branch opens, `/apogee:finish` writes a
   row when it merges (`finish/scripts/worklog.py`), into the project's local-only
   `docs/apogee/worklog.jsonl` and a copy in the plugin's data directory, so that a new project
   can rest on the owner's other ones. Pauses over an hour are listed, never silently removed.
5. **Linear gets the developer days only.** Agent hours stay local.

**Rejected.** Reference figures shipped in the plugin: they go stale with the next model, while
the journal renews itself. Hashing the first estimate at the start: it would guard against an
edit that the rule already forbids, at the price of a second freeze.

**Consequences.** An estimate is not a promise and blocks nothing. The owner's hours and the
waiting leave no trace in git: their fact is the calendar between the close and the release,
unless the owner names the hours. On a first project with no journal the figures are a
calculation until the first branch is merged.

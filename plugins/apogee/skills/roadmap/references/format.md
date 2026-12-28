# The roadmap files

Two files in `docs/apogee/roadmap/`: `analysis.md` and `roadmap.md` (a project that releases
several products separately keeps one `roadmap-<track>.md` per track beside the shared
analysis). `roadmap.py lint <dir>` checks everything marked **[lint]** below; the grammar here
and the script's parser are one definition. With several tracks, `lint`, `status`, `start` and
`except` run once per track (`--track <name>`, `main` by default).

## Language

The free text of both files (goals, item titles, reasons, criteria, risks) is written in the
language the owner talks to the session in: the roadmap is the owner's document, read by a
person, and it is the one exception to "English on disk". Everything the script reads stays as
written here: the section headings, the field keys and their values, the ids (`M1`, `F-01`,
`T-01`), the keywords `cmd:`, `manual:`, `mitigate:`, `accept:`, `answer by:`, `needs`,
`external:`, `serves`, `as-is`, `measured:`, `similar:`, `calculated:`, `why:`, and `none`, `Later`, `Never`.

## analysis.md

Six second-level sections, in this order, each present even when it holds only `- none`:

```markdown
# Analysis: <task or project>

## Goals
- G-01 <outcome a user or the owner gets>

## Features
- F-01 <what a user can do> [as-is: shipped|working-unreleased|half-built|planned|broken]

## Components
- C-01 <technical part> (serves F-01, F-02)

## Dependencies
- F-03 needs F-01
- external: <service, approval, account>

## Risks
- R-01 <what can go wrong>: <how likely, how bad>

## Open questions
- Q-01 <question>. answer by: M2
```

- Feature ids are `F-` and two or more digits, unique. **[lint]**
- The `[as-is: …]` tag is required on every feature in `adopt` mode and absent in `new`.
  **[lint]**
- An open question is a line `- Q-nn <question>` with `answer by: M<n>` anywhere in it (after a
  full stop, or in brackets); `roadmap.py start` prints a note for each one whose milestone is the
  one starting or an earlier one. It reads nothing else of them.
- A feature is something a user can do or see. A test, a migration or a piece of plumbing that a
  milestone needs is written in the roadmap's scope with an id from `T-01` on, and has no line
  here.

## roadmap.md

### Frontmatter

```yaml
---
project: <name>
track: main
mode: new
current: M1
deadline: 2026-12-28
ready-since:
---
```

The file opens with this block. **[lint]** `mode` is `new` or `adopt`. `current` is the id of the first milestone that is not `done`, `shipped` or `dropped`, empty when there is none;
`deadline` repeats that milestone's deadline (empty while it is `planned`); `ready-since` is the
date its status became `ready`, empty otherwise. The three mirror the body so the session-start
reminder reads only these lines; **[lint]** checks them against the body. An optional
`planned-through: M<n>`, written by `roadmap.py through`, is the last milestone the approved plan
covers, where an unattended run stops; **[lint]** it names a milestone of the file.

### A milestone

```markdown
## M1 MVP: one operator handles a support request without SQL
- status: active
- target: 0.1.0
- released-as:
- budget: 14d
- started: 2026-12-14
- deadline: 2026-12-28
- criteria-hash: 3f9a1c0e91d4b7a2
- depends: none

### Scope
- [ ] F-01 Sign in for one seeded admin
- [x] T-01 End-to-end test of the block path
- [ ] ~F-07 Remember the last search

### Deferred
- F-04 Roles → M2: one admin is enough to operate

### Release criteria
- [ ] An operator signs in, finds a user by email and blocks them. cmd: `npm run e2e -- block-user`
- [ ] A wrong password is refused. manual: sign in with a wrong password → the form shows an error

### Risks
- Sessions are new to the stack. mitigate: the framework's built-in sessions
- No audit trail. accept: single operator until M2

### Exceptions
- 2026-12-20 criterion "export works" replaced by "a wrong password is refused": export moved to M2

### Estimate
- agents: 2-4h
- owner: 1-2h
- waiting: store review, 1-3d
- developer: 6-12d
- basis: similar: the two earlier milestones of this project
- revised: 2026-12-20 agents 3-6h: two items added
- actual: agents 3h, 2026-12-20 10:00 -> 13:05; developer 8-10d; why: the review found one defect
```

- **Heading**: `## M<n> <name>: <goal>`; ids run `M1`, `M2`, … in file order with no gap. The
  goal says what a user can do after this milestone that they could not before. **[lint]** The
  only other second-level headings are `## Later` and `## Never`.
- **Sections**: all five (`Scope`, `Deferred`, `Release criteria`, `Risks`, `Exceptions`) are
  present, `Exceptions` empty until it is needed. **[lint]** `Estimate` is optional, see "The
  estimate" below.
- **Fields**, one per line, all eight present, in this order, and `built` after them once
  `roadmap.py done` wrote it. **[lint]**
  - `status`: `planned`, `active`, `ready`, `done`, `shipped` or `dropped`. At most one milestone
    is `active` or `ready`; every milestone before it is `done`, `shipped` or `dropped`, every one
    after it `planned`. `done` is built and not released: no work lands in it any more, the next
    milestone may start, and it becomes `shipped` when a release holds it. `dropped` is terminal, like `shipped`, and has no `released-as`: the milestone was
    given up, before it started (its `started`, `deadline` and `criteria-hash` stay empty) or
    after. Its Scope may hold unticked items and has no cap; its items count as placed; lint does
    not check its Deferred lines against later moves. The next milestone starts after it, and
    `publish` cancels its unticked items in Linear.
  - `target`: `X.Y.Z`, the version the owner means the milestone to ship as. **[lint]** Higher
    than the target of every milestone before it, and for a milestone not yet shipped higher
    than every shipped milestone's `released-as` (read as `X.Y.Z` at the end of the tag, a `v`
    or a prefix ignored): when a release went out higher than planned, the later targets move
    up. It is a plan, not the number: `/apogee:release` derives the version and shows the
    target beside it.
  - `released-as`: the tag the milestone shipped under; set if and only if `shipped`. A
    milestone is not a release number: the number is whatever `/apogee:release` derives.
  - `budget`: `<n>d`, calendar days, 1 to 42.
  - `started`, `deadline`: `YYYY-MM-DD`; empty while `planned`, set otherwise, and `deadline` =
    `started` + `budget`. One extension is allowed, recorded under Exceptions by a line that
    names the new deadline; then `deadline` is at most `started` + `budget` × 1.25.
  - `criteria-hash`: written by `roadmap.py start`, and by `roadmap.py except` after a recorded
    change of criteria; never by hand; empty while `planned`. Its first half covers the criteria,
    its second half the `started` and `budget` values (see "The criteria hash"), so those two
    cannot move together with the deadline unnoticed.
  - `depends`: `none` or earlier milestone ids, comma-separated.
  - `built`: the full hash of the commit the milestone was built at, written by `roadmap.py done`
    and kept when it ships; `/apogee:release M<n>` cuts the release there. Required while `done`,
    absent before. **[lint]**
- **Scope**: `- [ ] <id> <text>` or `- [x] …`; a `~` before the id marks a nice-to-have.
  `<text>` is the item's Linear title, and a milestone's name its Linear name: words a person
  reads, no token of technical shape. **[lint]** checks every milestone, finished ones too, and
  `sync` and `sync --check` give the same verdict from the same function. Two classes:
  - **Never allowed**: an id of the roadmap or the analysis (`F-01`, `Q-02`, `M2`); anything `br`
    knows, in any writing (`core-stand-caddyfile-zlg9`, `core-zlg9`, `ZLG9`, `zlg9.3`,
    `stand-caddyfile-zlg9`, `core_zlg9`), with the ids and prefix of every database of the
    project; a tracker id whose key `links.json` holds (`MIS-116`); a tracked file or path
    (`main.rs`, `crates/core`).
  - **Refused unless the word is a term**: letters and digits in one word (`E5`, `R38`, `S3`,
    `OAuth2`), a commit hash, `_`, a path, a colon between words (`std::fmt`, `a:b`; `12:30` passes), a dot inside a name (`Node.js`, `.env`), a
    capital inside a word (`syncPlan`, `GitHub`), a call (`run()`), a flag, a variable or an
    assignment, the multi-word slug of a `br` issue (`stand-caddyfile`), capitals with a number
    after a hyphen (`UTF-8`, `E-5`), a tracked file without an extension (`Caddyfile`).

  Words, numbers, versions (`1.2.3`, `v2`), `4K` and plain hyphenated words (`sign-in`) pass.
  See "Terms" below for the second class.
  **[lint]** 1 to 5 must-haves (0 to 5 for a `shipped` milestone, which may have moved them all
  out; not checked for a `dropped` milestone); any number of nice-to-haves. A `done` or
  `shipped` milestone holds no unticked must-have: it moves to a later milestone with a Deferred line first
  (nice-to-haves may stay unticked). An id is `F-nn` (from the
  analysis) or `T-nn` (work the milestone needs that is not a feature), and appears once in a
  roadmap file: a repeat is a finding (`feature-placement` for a feature of the analysis,
  `item-duplicate` for any other id). **[lint]** One item is one unit
  of work, a single `/apogee:start` branch; a bigger one is split in the analysis, not hidden
  here.
- **Deferred**: `- <id> <text> → <target>: <reason>`; the target is a later milestone that
  exists, `Later` or `Never`. **[lint]** The section may hold only `- none`. The id must be
  placed in the target while the milestone is not finished; the Deferred line of a `done`,
  `shipped` or `dropped` milestone is history and is not checked, so a later move of the item does not break it.
- **Release criteria**: `- [ ] <statement>. cmd: \`<command>\`` or `… manual: <step> → <result>`.
  **[lint]** 2 to 7 lines, each with exactly one of `cmd:` and `manual:`, and at least as many
  criteria as a third of the must-haves, rounded up. Wording is the skill's job: a statement
  names an observable result, without adjectives that cannot be measured.
- **Risks**: `- <risk>. mitigate: <how>` or `… accept: <why>`. **[lint]** At least one line.
- **Exceptions**: lines that start with a `YYYY-MM-DD` date, or empty. **[lint]** A `deadline`
  later than `started` + `budget` needs a line dated on or after `started` that names that
  deadline. Criteria that no longer match `criteria-hash` are refused until `roadmap.py except`
  records them, which it does only on an `active` milestone and only when a line dated that day
  (today, not later) says what changed; a `ready` milestone returns to `active` through
  `/apogee:roadmap check` first. Each change is excused by its own record: a later silent one
  trips the rule again. `started` and `budget` are not excused by anything: they never change.

### The estimate

An optional sixth section, `### Estimate`, the last of its milestone: how long it takes and what
that rests on, then what it took. A milestone without it lints as before; one with it follows the
rules below, rule id `estimate`. It is not a promise and it blocks nothing: `budget` stays
calendar days, and the section is in neither half of the criteria hash, so writing, revising and
completing it leave the freeze as it was.

- **Lines**: `agents`, `owner`, `waiting`, `developer`, `basis`, once each and in this order;
  then any number of `revised` lines; then at most one `actual` line. **[lint]** An empty section
  is a finding, and so is one that is not last. **[lint]** So are a second `### Estimate` section
  and a mistyped heading (`estimate`, `estimates` or `estimation` in any case, with or without a colon, other than `Estimate`), which
  would otherwise hide the estimate; other unknown sections are ignored. **[lint]**
  - `agents`: agent work from start to merge, tests, review and fixes included. `owner`: the
    owner's own time (decisions, manual checks, the release, texts, designs). Both are whole
    hours: `<n>h`, `<n>-<m>h` (n < m) or `<1h`; no minutes and no decimals. **[lint]**
  - `waiting`: `none`, or who or what is waited for. A term, given only when it is known, ends the
    value: `, <n>d`, `, <n>-<m>d` or `, <1d`. **[lint]** for an empty value.
  - `developer`: the same work for one human developer, in person-days: `<n>d`, `<n>-<m>d` or
    `<1d`. A reference for clients; it takes no part in the budget. **[lint]**
  - `basis`: what the numbers rest on, one of three words and then a text. **[lint]**
    `measured:` this project's own recorded work; `similar:` other work used by analogy;
    `calculated:` no comparable work, counted bottom-up.
  - `revised`: `<YYYY-MM-DD> <key> <value>[, <key> <value>...]: <reason>`, the keys being `agents`,
    `owner`, `waiting` and `developer`, each value as in its own line. **[lint]** The first `: `
    starts the reason, so a revised `waiting` text holds none.
  - `actual`: `agents <hours>, <start -> end>; developer <days>; why: <why it differs>`; the
    `developer` part is optional, the span holds no `;`. Only on an `active`, `ready`, `done` or
    `shipped` milestone, or a `dropped` one that has `started`: there it is history, like its
    dates. **[lint]**
- **`roadmap.py estimate <dir> M<n> --agents <v> --owner <v> --waiting <text> --developer <v>
  --basis <text>`** writes or replaces the section of a `planned` milestone, and writes the first one of a
  started milestone that has none. A started one keeps
  its first estimate, so that the fact has something to be compared with: `--revise "<reason>"`
  with any of `--agents`, `--owner`, `--waiting`, `--developer` appends a `revised` line dated
  today. `done`, `shipped` and `dropped` milestones refuse, and so does `--revise` without an
  estimate.
- **`roadmap.py actual <dir> M<n> --agents <v> --span "<start -> end>" [--developer <v>]
  --why "<text>"`** writes or replaces the `actual` line. It refuses a milestone without an
  estimate.

Both write only when the result lints clean. `start` prints a note for a milestone without an
estimate and starts it all the same.

### The tail

```markdown
## Later
- F-12 Bulk import

## Never
- F-15 Custom themes: no user asked
```

Both sections are present; `- none` when empty. A `Never` line carries its reason after the
colon. **[lint]**

### Terms

`terms.json` beside the roadmap holds the words of the second class the titles may keep: product
and technology names. It is written only by `roadmap.py term add <word>...` (`term list`,
`term remove`), never by hand, and by the session, not the owner: on a `title-code` finding the
session rewords the title when the token names work (a plan number, a slug, an identifier), and
adds the word when it is the name of the thing itself (`S3`, `GitHub`). `term add` refuses a
token of the first class and a word that needs no term. `sync` prints `terms allowed today: ...`
so the owner sees what was allowed; a word they object to is removed and the title reworded.

### Across the two files **[lint]**

- Every feature of the analysis appears exactly once in the roadmap: in one milestone's Scope,
  or in `Later`, or in `Never`. A Deferred line is a pointer and does not count; its id must be
  placed in the target it names. With several tracks the analysis is shared, so once means once
  across all the `roadmap*.md` files of the directory: placed in none, or in two tracks, is the
  finding, and each track's `lint` judges it against the others.
- No `F-` id in the roadmap is missing from the analysis.

## The criteria hash

Sixteen hex characters, two halves of eight, each the start of a SHA-256. The first half is the
digest of the milestone's criteria lines (UTF-8), each without its leading `- [ ] ` or `- [x] `
and surrounding whitespace, joined by a newline. The second half is the digest of
`started: <date>`, a newline and `budget: <n>d`. Ticking a box changes neither; editing, adding or
removing a criterion changes the first, a different `started` or `budget` the second. A changed
first half is excused by an Exceptions line dated today and `roadmap.py except`; a changed second
half is not excused by anything, and `except` refuses to record it: the values go back. The
`deadline` is in neither, since an extension moves it by its own record. A milestone started by an
older version carries eight hex characters, the first half alone: lint compares those with the
criteria only, and the next `roadmap.py except` writes the sixteen-character form from the
`started` and `budget` the file has then. The Estimate section is in neither half.

## What `status --json` prints

```json
{"track": "main", "current": "M1", "name": "MVP", "target": "0.1.0", "status": "active",
 "started": "2026-12-14", "deadline": "2026-12-28", "days_left": 3, "ready_since": null,
 "scope": {"must_open": 2, "must_done": 2, "nice_open": 1},
 "criteria": {"open": 2, "done": 0}, "frozen": true, "tag_after_start": null,
 "estimate": null, "built": []}
```

`days_left` is negative past the deadline. `tag_after_start` is the newest git tag created after
`started`, when the project root is a git repository: `check` offers it as `released-as`. The
release of an earlier milestone is not offered, unless this one is `ready`: one release may hold
both. `built` lists the milestones `done` and not
recorded as shipped: `id`, `name`, `target`, `commit`, `unverified` (the `manual:` criteria left
open) and `released_in`, the first final version tag that holds the commit; a tag whose
prefix names another track is skipped. With no milestone in work
`current` is null and only `built` is filled.

`estimate`, of the current milestone and of each `built` entry, is null without an Estimate
section (or with one short of its five first lines), otherwise:

```json
{"agents": "2-4h", "owner": "1-2h", "waiting": "store review, 1-3d", "waiting_days": "1-3d",
 "developer": "6-12d", "basis": "similar: the two earlier milestones of this project",
 "revised": ["2026-12-20 agents 3-6h: two items added"], "actual": null,
 "in_force": {"agents": "3-6h", "owner": "1-2h", "waiting": "store review, 1-3d",
              "developer": "6-12d", "waiting_days": "1-3d"}}
```

The keys beside `in_force` are the first estimate, `waiting_days` the term its `waiting` ends with
or null; `in_force` holds the latest value of each after the revisions, its `waiting_days` the term
of the `waiting` in force. The human output shows the first estimate, which the actual is compared
with; after revisions a `revised:` line with the value in force of each key they changed and the
date and reason of the latest; then the actual, when there is one:

```
  estimate: agents 2-4h, owner 1-2h, waiting store review, 1-3d, developer 6-12d (similar)
  revised: agents 3-6h (2026-12-20: two items added)
  actual: agents 3h, 2026-12-20 10:00 -> 13:05; why: the review found one defect
```

## The link to the work

A roadmap item is joined to the work that delivers it in two places, written and read only by
`roadmap.py` (`link`, `item`, `ready`, `tick`, `audit`):

- **The item token**: `<id>` for the `main` track (or the only track), `<track>:<id>` for another
  (`ios:T-01`), `none` for technical work that delivers no item.
- **The br epic** carries one label: `roadmap:<id>`, `roadmap-<track>:<id>` or `roadmap:none`.
  The label names the item, not its milestone, so an item that moves keeps a valid label.
  Several epics may carry the same item; it is ticked when the last of them closes.
- **The work branch** carries the token in git config, `branch.<name>.apogeeRoadmap`, in every
  project, with or without beads. Git drops the key with the branch, so `/apogee:finish` reads
  it before the merge.

Only an item in the scope of a milestone not `done`, `shipped` or `dropped` can be linked or
ticked. An item in `Later` or `Never` is refused by `link`: it is moved into a milestone with
`/apogee:roadmap add` first, or the work is linked `none`. Ticking an item of a later,
`planned` milestone is allowed with a warning: the work landed ahead of the plan.

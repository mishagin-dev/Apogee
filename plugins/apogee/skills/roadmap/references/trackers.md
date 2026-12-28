# The tracker view: Linear and YouTrack

The roadmap file is the source of truth. Linear is the owner's view of it, published from it, and
`pull` brings back only what the owner changed in the structure there. YouTrack is the team's
tracker: read on request, written only after `finish` and the owner's yes.

Three kinds of work, three owners:

- **`roadmap.py`** decides *what* changes: `sync` writes the operations, `record` remembers what
  was published, `pull` compares, `bind` pairs a filled Linear project before the first publish,
  `yt` attaches a YouTrack issue.
- **The main session** writes every text a person reads (issue and milestone bodies, YouTrack
  comments) and asks the owner every question.
- **`apogee:tracker`** (Haiku) calls the MCP tools and writes their results to files. It is
  called with `subagent_type` and a brief that names its job (`run`, `snapshot`, `search`) and
  the absolute paths; it writes no text and decides nothing.

Files, all in `docs/apogee/roadmap/` of the main checkout, local-only:

| File | Written by | Holds |
|---|---|---|
| `trackers.json` | this skill, once, from the owner's answers | where to publish and what to read |
| `links.json` | `roadmap.py record`, `roadmap.py yt` | what was published: ids, the last values sent, and Linear's UUIDs once read |
| `terms.json` | `roadmap.py term` | the product and technology names a title may keep ([format.md](format.md), Terms) |
| `sync/ops.json` | `roadmap.py sync` | the operations of one run |
| `sync/*.md` | the main session | bodies of new issues and milestones |
| `sync/results.json` | `apogee:tracker` | what each operation returned |
| `sync/yt-ops.json` | the main session | the operations of the YouTrack update after `finish` |
| `sync/yt-results.json` | `apogee:tracker` | what each of them returned |
| `sync/snapshot.json` | `apogee:tracker` | Linear as read for `pull` and `bind` |
| `sync/bind.json` | `roadmap.py bind`, then the main session | the pairs to apply on the first publish |

`sync/ops.json` and `sync/results.json` are the Linear run's: `sync`, `sync --check` and `record`
read them and nothing else. The YouTrack update has its own pair, `yt-ops.json` and
`yt-results.json`, which those commands never read, so one run cannot be taken for the other
(a `results.json` left by YouTrack would stop the next `sync` and break `record`).

## Setup

The first `publish` or `intake` without `trackers.json` asks the owner through `AskUserQuestion`
what it needs and writes the file:

```json
{
  "linear": {"team": "<team name or key>", "projects": {"main": "<Linear project>"},
             "beads_title": "<the beads block's title in the owner's language>",
             "sections": {"result": "<Result>", "done": "<Done when>", "check": "<How to check>"}},
  "youtrack": {"url": "https://<instance>", "project": "<key>",
               "query": "project: <key> #Unresolved", "done_state": "<state after finish>"}
}
```

`projects` maps each track to one Linear project. `beads_title` names the collapsed block at the
end of every issue that lists its `br` ids (the owner's words for "Linked in beads"); `sections`
holds the three headings of an item body in the owner's words (Result, Done when, How to check),
which `sync --check` looks for. A file without either gets it from the session, in the owner's
language, without a question, since `sync` refuses to run without them. The YouTrack part is
needed only for `intake` and the after-finish update; `done_state` is one of the project's states
(read the issue fields schema of one issue to offer them).

`team` and the projects are written as the owner names them: the team's name or key, each
project's exact name. Linear's tools take UUIDs instead, for a team, a project, a milestone and
an issue alike, so `sync` writes a UUID where `links.json` holds one and otherwise a reference
(`@team`, `@project:<name>`, `@issue:<identifier>`), listed under `resolve` in `ops.json`. The
tracker reads those first, and `record` keeps them: an issue's `uuid` beside its identifier,
the team and the projects under `linear_ids`. Each is read once; a roadmap published before
this has its issues read on the first run that changes them. A project renamed in Linear is
renamed in `trackers.json` too, and is read again under the new name. A team or a project
deleted and made again under the same name has a new UUID: remove its line from `linear_ids`
in `links.json`, and the next run reads it again.

## publish

0. **First run** (no `links.json` yet): the Linear project may already hold the plan, filled by
   hand. Pair it before anything is created, or the run makes a second copy of every milestone,
   issue and sub-issue:
   - `apogee:tracker`, job `snapshot`, as in `pull` step 1. An empty project: go on to step 1.
   - `roadmap.py bind` pairs what matches exactly (a milestone whose name holds its `target` or
     its name, an issue with an item's title, a sub-issue under a paired issue whose description
     names the step's `br` id or whose title is the step's) into `sync/bind.json`, and lists the
     rest.
   - For what is left, propose pairs by meaning (the owner's issue "Mac: release in the App
     Store" is the item "Publish the Mac app") and confirm them all with the owner in one
     `AskUserQuestion`: the pairs as written, with corrections, or none. Add the confirmed ones to
     `bind.json`'s `milestones`, `items` and `steps` maps, then `roadmap.py bind --apply`.
   - A Linear issue left unpaired is the owner's: it is not touched, and `pull` reports it as new.
     The bodies of paired issues stay as they are; `publish` changes only their structure.
   - The snapshot does not read relations, so the next `sync` sends the roadmap's blockers for
     paired issues again; Linear keeps one relation, and the ones a project filled by hand lacked
     are added.
1. `roadmap.py sync`. It prints the number of operations, the body files to write, and notes.
   "Linear is level with the roadmap": done, unless a note names items with **no br epic
   linked** (it is printed first among the notes). Act on that note before anything else: for
   each item, find the epic that does its work (`br list`, by title and description) and link it
   (`roadmap.py link <item> --epic <id>`), then `sync` again; the beads block and the full body
   both draw on it. An item with no epic in `br` stays unlinked, and the report says so. A
   feature `analysis.md` records as `[as-is: shipped]` or `[as-is: working-unreleased]` is not
   named: its work exists without an epic.

   Titles are not body files: an issue's title is the item's line in the roadmap, a milestone's
   name its heading, sent as they are. They carry no token of technical shape; the rule and its
   two classes are [format.md](format.md), Scope and Terms. `lint`, `sync` and `sync --check`
   judge the roadmap's titles through one function, finished milestones included: `sync` names
   the lines to reword and writes nothing, and `sync --check` gives the same refusal before it
   reads `ops.json`. A title is fixed in the roadmap, not in `ops.json`. For a token of the
   second class decide which it is: work named by a code (a plan number, a `br` slug, an
   identifier) is reworded; the name of a product or a technology is allowed with
   `roadmap.py term add <word>`, and the report of the run names each word added.

   A roadmap label on a `br` task or bug counts as the item's link: its id goes into the beads
   block (unless it is a step of one of the item's epics), its status into the item's state, and
   `tick` and `audit` wait for it to close. Only epics give sub-issues.
2. **Write each body file** it names, in the owner's language, before anything runs. A body is
   written once, when the issue or milestone is created; later runs change only the structure
   (title, milestone, state, blockers, sub-issues, the YouTrack link, the beads block), so the
   owner's edits in Linear stay. The one exception is the item of a milestone not started yet:
   `sync` marks its body `(short)`, and it is the **Result** line only, since its scope still
   moves. When that milestone starts, `sync` names the same file again `(full)` and the full body
   below replaces the short one.

   No body names an internal id: no item ids (`T-01`), no `br` ids, no step numbers. The ids go
   into the **beads block**, which the script builds and the tracker writes at the end of the
   description: a collapsed section titled `beads_title`, holding the item's epics with their
   steps (`<epic>; <epic>.2, .3`) or the sub-issue's step. When an epic is linked to an item
   already published, the next run rewrites that block only; the old `>>> Links` block of an
   earlier publish is replaced by it.
   - **Item** (the owner's format): a **Result** line, what a person gets; a table of
     properties (version, platform where the project has several, what it waits for, what is
     needed from the owner); **Done when**: outcome bullets, never a list of the steps, which
     are sub-issues; **How to check**: numbered steps a person can follow; **Not included**.
     The three headings are `trackers.json`'s `sections` and are always present in a full body.
     Sources: the item line, its feature in `analysis.md`, the epic's description in `br`, the
     milestone's criteria. An item with no epic (an `adopt` milestone shipping what already
     works) has its feature's `[as-is: …]` evidence instead: the `CHANGELOG.md` entry, the
     merged commits, the tests that cover it. Read them before writing. Where no source says
     anything, the section says so in one line, never left out or guessed; a row, a bullet or
     **Not included** may be left out: a short true body beats a full invented one. A code goes
     inside backticks only when it is literal text a person must type or read (a command, a
     key name), never as a reference to work; an item id or a `br` id is refused there too. A
     YouTrack item gets its own wording: never the
     YouTrack text, which stays in YouTrack.
   - **Milestone**: what the user gets in this version, done when (the release criteria in plain
     words), what is not included (its Deferred lines). When the milestone has an estimate, one
     more line: the developer equivalent in days (the `developer` line of its Estimate
     section), as the estimate a client would be quoted, with the assumption behind that figure
     in the session's own words. Agent hours, the owner's hours and the durations of recorded
     work never go to Linear, the `basis` line included: they stay in `roadmap.md`. The body is
     written once, when the milestone is created: an estimate written or revised after that does
     not reach Linear, and the report says so.
   - **Sub-issue** (a step of the item's epic; `br` keeps it in English, Linear shows it to the
     owner): the first line `# <title>`, what the step makes true, in the owner's language, with
     no codes (no step numbers, item or `br` ids, file names unless the step is about one file);
     then one to three lines: what changes and how to see it is done. Source: the step's title
     and description in `br`, the plan. A step published before this format is named `(rewrite)`
     once (a rename made in Linear before that is not seen, and is replaced); after that its title
     and description are the owner's, and no run resets them from `br`.
3. **Check**: `roadmap.py sync --check`. It refuses operations older than their inputs (the
   tracks' texts, `analysis.md`, `trackers.json`, `links.json`, or carry no
   fingerprint at all, as one written before 5.8.0 does: run `sync` again), a body file
   not written, one in another writing system than the roadmap, a full item body without one of
   the three sections (a short one without the result), a sub-issue whose first line is not
   `# <title>` or that has no text after it, a body carrying a code (an id of the roadmap, of `br` or
   of the tracker anywhere, backticks included; a plan number or a step number outside
   backticks unless it is a term; a file name is allowed), and a sub-issue's first line under
   the title rule of step 1; fix the file (or the roadmap line, then `sync`) and check again. Nothing runs before it
   passes. A pass is mechanical: it does not see an invented fact or a missed link.

   **Then the facts**, when this run wrote a full item body or a milestone body: the session
   that wrote them is the worst judge of what it made up. One `apogee:fact-checker` call, for
   all of them together. Its brief names each body file and, beside it, the sources step 2
   gives for that body: the item's line in the roadmap and its feature in `analysis.md`, the
   epic to read (`br show <id>`), the milestone's criteria and the `developer` line of its
   Estimate section, and for a feature that is as-is
   its `CHANGELOG.md` entry, commits and tests. It says these sources are what the bodies are
   checked against (planned work has no code yet), and asks one thing: every statement of a body
   that no source supports, or that a source contradicts. A finding is fixed in the body file
   (the statement goes, or the section says that no source says), then `sync --check` again;
   the agent is not called a second time for the same bodies. A run that wrote only short
   bodies or sub-issues skips this. When the session does not offer the agent, the report says
   the bodies went out unchecked.
4. **Run**: `apogee:tracker`, job `run`, with the paths of `sync/ops.json` and
   `sync/results.json`. When the session does not offer `apogee:tracker`, the main session runs
   the job itself, exactly as the agent's own instructions give it
   (`${CLAUDE_PLUGIN_ROOT}/agents/tracker.md`), and says so in the report.
5. `roadmap.py record`. Failed operations are reported; the next `publish` retries them. One
   that failed as `unresolved` names a team, a project or an issue Linear did not find under
   that name: correct it in `trackers.json` (or the issue with `roadmap.py linear`), then
   `sync` again. A tracker that reports the earlier Linear tool set (`save_issue`) cannot run
   these operations: the session's Linear server has to be the current one.
6. Report: created, updated, failed, and the notes (an item that left the scope is not moved in
   Linear by the script: the owner moves or cancels it there, or `pull` brings it back).

Sub-issues are the steps of the item's epics in `br`, with their status and the item's milestone
(Linear does not take it from the parent, and they move with the item); a project without beads
publishes items without sub-issues. Blockers come from the `needs` lines of `analysis.md`. Every
unticked item of a `dropped` milestone is sent with the state `canceled` (a ticked one stays
completed); its body stays as it is. Its sub-issues follow it: a step not closed in `br` is sent
as `canceled`, a closed one stays completed, and a step never published is not created. `sync`
marks the item `dropped` in `links.json`, and `pull` does not report a cancellation carrying that
mark as the owner's; one without it, including an issue the owner canceled before `bind`, is reported.

**Who runs it.** The owner reads Linear and does not keep it by hand, so `publish` also runs
without being asked once `links.json` exists (the first publish, with its pairing, is the
owner's): at the end of `/apogee:start` (the item's issue goes to In Progress) and of
`/apogee:finish`, and after `add` and `check` change the roadmap. It
writes the bodies `sync` asks for as step 2 says, and runs unattended too, since Linear is the
owner's own view and every run can be redone. A failure is reported and never stops the finish.

## pull

1. `apogee:tracker`, job `snapshot`, with each track's Linear project and the path of
   `sync/snapshot.json`.
2. `roadmap.py pull`: `moved` (an item put into another version), `canceled`, `gone` (deleted or
   archived), `new` (an issue nobody published).
3. Each line is a question to the owner, through `AskUserQuestion`, and an accepted one is
   applied by this skill's own rules: a move into the current milestone is a swap (ship.md), a
   move out is a Deferred line, a cancel goes to `Never` with the reason or to `Later`, a new
   issue goes through `add` and then `roadmap.py linear <item> <issue id>`, so it is not
   published twice. Re-lint after.
4. `publish` afterwards brings Linear level again: the structure only, so the bodies the owner
   wrote there stay.

Statuses are not pulled: an item is ticked only by `finish`, after its epics close.

## intake (YouTrack)

Only when the owner asks.

1. `apogee:tracker`, job `search`, with `trackers.json`'s query (or the owner's) and a number.
   It writes no file, and neither does the rest of `intake`: no `sync/` file is touched, so a
   Linear run waiting for `record` is not disturbed.
2. Show the list; the owner picks what to take (`AskUserQuestion`, or the ids typed).
3. For each: `add` places it, with a title in the owner's language; then
   `roadmap.py yt <item> <YouTrack id>`. The id travels from there: the epic gets `yt:<id>` when
   it is linked, the Linear issue a link to the YouTrack issue on the next `publish`.

## After finish (YouTrack)

When `roadmap.py tick` prints `youtrack <id>`, the item is done and the team should hear it:

1. Draft the comment in the team's language: what was done, in a person's words, and that it is
   merged into `develop` and goes out with the next release. No internal ids, no paths.
2. Ask the owner through `AskUserQuestion`: send it with the state set to `done_state`, send the
   comment only, or skip. Show the draft in the question.
3. On yes: write `sync/yt-ops.json` (`{"ops": [{"key", "tool", "args"}]}`, never `ops.json`) with
   `youtrack.add_issue_comment` (`issueId`, `text`) and, if chosen, `youtrack.update_issue`
   (`issueId`, `customFields: {"State": "<done_state>"}`), and run `apogee:tracker` job `run` with
   the paths of `sync/yt-ops.json` and `sync/yt-results.json`. Report what it returned, and delete
   both files. `record` is not run for these, and the Linear `publish` that follows is not
   affected by them.

Unattended, nothing is sent: the draft goes into the report for the owner.

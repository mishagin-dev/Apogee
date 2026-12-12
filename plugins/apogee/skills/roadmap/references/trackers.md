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
| `links.json` | `roadmap.py record`, `roadmap.py yt` | what was published: ids and the last values sent |
| `sync/ops.json` | `roadmap.py sync` | the operations of one run |
| `sync/*.md` | the main session | bodies of new issues and milestones |
| `sync/results.json` | `apogee:tracker` | what each operation returned |
| `sync/snapshot.json` | `apogee:tracker` | Linear as read for `pull` and `bind` |
| `sync/bind.json` | `roadmap.py bind`, then the main session | the pairs to apply on the first publish |

## Setup

The first `publish` or `intake` without `trackers.json` asks the owner through `AskUserQuestion`
what it needs and writes the file:

```json
{
  "linear": {"team": "<team name or key>", "projects": {"main": "<Linear project>"}},
  "youtrack": {"url": "https://<instance>", "project": "<key>",
               "query": "project: <key> #Unresolved", "done_state": "<state after finish>"}
}
```

`projects` maps each track to one Linear project. The YouTrack part is needed only for `intake`
and the after-finish update; `done_state` is one of the project's states (read the issue fields
schema of one issue to offer them).

## publish

0. **First run** (no `links.json` yet): the Linear project may already hold the plan, filled by
   hand. Pair it before anything is created, or the run makes a second copy of every milestone,
   issue and sub-issue:
   - `apogee:tracker`, job `snapshot`, as in `pull` step 1. An empty project: go on to step 1.
   - `roadmap.py bind` pairs what matches exactly (a milestone whose name holds its `target` or
     its name, an issue with an item's title, a sub-issue with a step's title under a paired
     issue) into `sync/bind.json`, and lists the rest.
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
   "Linear is level with the roadmap": done.
2. **Write each body file** it names, in the owner's language, before anything runs. A body is
   written once, when the issue or milestone is created; later runs change only the structure
   (title, milestone, state, blockers, sub-issues, the YouTrack link), so the owner's edits in
   Linear stay. The one exception is the item of a milestone not started yet: `sync` marks its
   body `(short)`, and it is the **Result** line plus the `>>> Links` block only, since its scope
   still moves. When that milestone starts, `sync` names the same file again `(full)` and the full
   body below replaces the short one.
   - **Item** (the owner's format): a **Result** line, what a person gets; a table of
     properties (version, platform where the project has several, what it waits for, what is
     needed from the owner); **Done when**: outcome bullets, never a list of the steps, which
     are sub-issues; **How to check**: numbered steps a person can follow; **Not included**.
     Sources: the item line, its feature in `analysis.md`, the epic's description in `br`, the
     milestone's criteria. Tracker ids (`br`, the item id) go only into a collapsed block at the
     end (`>>> Links`, closed by `>>>`). A YouTrack item gets its own wording: never the YouTrack
     text, which stays in YouTrack.
   - **Milestone**: what the user gets in this version, done when (the release criteria in plain
     words), what is not included (its Deferred lines).
3. **Run**: `apogee:tracker`, job `run`, with the paths of `sync/ops.json` and
   `sync/results.json`.
4. `roadmap.py record`. Failed operations are reported; the next `publish` retries them.
5. Report: created, updated, failed, and the notes (an item that left the scope is not moved in
   Linear by the script: the owner moves or cancels it there, or `pull` brings it back).

Sub-issues are the steps of the item's epics in `br`, with their status and the item's milestone
(Linear does not take it from the parent, and they move with the item); a project without beads
publishes items without sub-issues. Blockers come from the `needs` lines of `analysis.md`.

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
3. On yes: write `sync/ops.json` with `youtrack.add_issue_comment` (`issueId`, `text`) and, if
   chosen, `youtrack.update_issue` (`issueId`, `customFields: {"State": "<done_state>"}`), and
   run `apogee:tracker` job `run`. Report what it returned. `record` is not run for these.

Unattended, nothing is sent: the draft goes into the report for the owner.

# The tracker view: Linear and YouTrack

The roadmap file is the source of truth. Linear is the owner's view of it, published from it, and
`pull` brings back only what the owner changed in the structure there. YouTrack is the team's
tracker: read on request, written only after `finish` and the owner's yes.

Three kinds of work, three owners:

- **`roadmap.py`** decides *what* changes: `sync` writes the operations, `record` remembers what
  was published, `pull` compares, `yt` attaches a YouTrack issue.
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
| `sync/snapshot.json` | `apogee:tracker` | Linear as read for `pull` |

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

1. `roadmap.py sync`. It prints the number of operations, the body files to write, and notes.
   "Linear is level with the roadmap": done.
2. **Write each body file** it names, in the owner's language, before anything runs. A body is
   written once, when the issue or milestone is created; later runs change only the structure
   (title, milestone, state, blockers, sub-issues, the YouTrack link), so the owner's edits in
   Linear stay.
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

Sub-issues are the steps of the item's epics in `br`, with their status; a project without beads
publishes items without sub-issues. Blockers come from the `needs` lines of `analysis.md`.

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

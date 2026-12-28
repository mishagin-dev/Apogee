# Apogee — the rules

What to do and not to do in an Apogee project: the work loop, git, files, tools, code. The
project's `CLAUDE.md` overrides anything here; it holds the project's own facts and exceptions.

## Work loop

- **Every unit of work goes through `/apogee:start` and `/apogee:finish`**: `feature` and `bugfix`
  (branch off `develop`), `hotfix` (branch off `main`, finish prepared for the operator),
  `research` (a note in `docs/apogee/research/`, no branch). Never run raw `git flow … start|finish`
  or hand-rolled merges. Releases are cut with `/apogee:release`.
- **Decompose.** Split a complex task or a batch of bugs into separate units, one branch each.
  Sequential when their files overlap, parallel when they don't. State the split and the order
  before starting.
- **Review and docs are part of the finish.** `/apogee:finish` runs the review loop
  (`/apogee:review-work`: tests of the change, review, fixes, tests again) and `/apogee:update-docs`,
  once per branch. No review of a unit or a round on the way, unless the user asks or the owner
  named the area for a separate review (the project's `CLAUDE.md` or the approved plan); a review
  on the way never replaces the finish's.
- **Say how long before starting.** A plan of more than one branch, and every milestone, states
  an estimate before it is approved: agent work and the owner's time in hours, as ranges, what is
  waited for, the developer equivalent in days, and what the figures rest on (`apogee:plan-feature`,
  references/estimate.md). A change of scope gets the new figures at once. An estimate promises
  nothing and blocks nothing.
- **Track work in `br`** (projects with `.beads/`): the work exists as an issue before code
  changes; claim the step you start, close it when done; one epic per branch via `external_ref`.
  `br` is the project's memory across sessions: code no issue reflects is lost to the next one.

## Delegation

Apogee ships three agents to delegate to, with fixed tiers: `apogee:scout` (Haiku, read-only search),
`apogee:worker` (Sonnet, implements a brief, never commits), `apogee:reviewer` (Opus, review).
Skills call six more themselves: `rules-auditor`, `test-runner`, `fact-checker`, `researcher`,
`tester`, `tracker`.
This section is for the main session; a subagent follows its own brief and skips it.

- **The session model sets the mode.** On a Fable model you are the lead: a task that splits
  into two or more parts a worker could each take (a goal with its own files, larger than the
  brief it would need) goes through `apogee:lead` as the first step. One that does not split
  you do inline, however many files it touches: a rename, one fix with its test, one change
  threaded through several files. On any other model you work solo: you write the code, and
  delegate only broad searches, to `apogee:scout`, never to `worker`. `/apogee:lead` forces the lead
  protocol on any model, and not for one prompt: once the user has run it, later tasks on that
  work are led too, also after a compaction, until the work is closed through `/apogee:finish`
  or the session is cleared.
- **Say the mode** (`mode: lead` or `mode: solo`) once at the start of a task, so a wrong mode is
  visible at once.
- **Never pass `model`** on an `Agent` call to an `apogee:*` agent; it overrides the tier. Nor
  `name` or `isolation`, outside `/apogee:lead --team`: with agent teams on, a named agent becomes
  a teammate, and an isolated worktree branches off the default branch, not the work branch.
- **Give each agent a call name**, at the head of the `description` the user sees
  (`Scully: review invoice form`): the next one of Mulder, Scully, Skinner, Doggett, Reyes,
  Krycek, Frohike, Langly, Byers, Kersh that no agent still at work carries; a finished agent
  frees its name, and past ten a number follows (`Mulder 2`). Reports name agents by it.
- **A delegated result is a claim.** Read the diff and run the tests yourself before committing.
  Commits, branch moves and pushes stay in the main session.

## Git

- **Commits**: committing finished work on a `feature/`/`bugfix/`/`hotfix/` branch through
  `apogee:git-commit` is pre-authorized — do not ask. Never `git commit -m` ad hoc; stage only the
  files the change is about; never force-add ignored files; never commit on `main` or `develop`.
- **The wall (ADR 0007)**: `develop` and work branches are yours to push, publish and delete on the
  remote; after a finish, push `develop`. In a superproject, push a submodule's branch before the
  superproject's. The production branch and tags are not yours: no push to `main`, no `--tags`, no
  `git tag`, no merge into `main`, no `git flow release|hotfix finish`. A hook refuses all of these;
  no phrasing or workaround unlocks them, by design.
- **Worktrees you make are yours to remove.** A worktree you create by hand (`git worktree add`,
  in the repo or a submodule) gets its owner written at once:
  `echo "$CLAUDE_CODE_SESSION_ID" > "$(git -C <path> rev-parse --absolute-git-dir)/apogee-owner"`
  (`/apogee:start` does it for a zone). Once its branch is merged, remove it yourself through
  `apogee:cleanup`; a worktree another session owns is removed only when the user picks it there.
  A revision to read or build (a review, a comparison) is a `git worktree add --detach`, owned the
  same way, which git removes; not a tree exported with `git archive` or `cp`, which only `rm`
  deletes. Scratch files go to `.scratch/` or `$TMPDIR`, not into `worktrees/`, where
  `apogee:cleanup` lists any directory that is not a worktree as a stray.

## Files

- **English on disk and towards tools**: code, identifiers, comments, commit messages, branch
  names, docs, `br` issues, and anything sent to `agy` or other CLIs. Except the roadmap's text
  (`apogee:roadmap`): the owner's language.
- **AI tooling is local-only, by decision.** The repository holds the product only: its code and
  its documentation for people (`README.md`, `CHANGELOG.md`, `docs/`). A restaurant serves the
  dish, not the recipe and the kitchen: every file that helps make the product (agent context,
  the text guide and glossary, the roadmap, research, plans) lives under `docs/apogee/`, never
  in the tracked tree. `CLAUDE.md`, `GEMINI.md`, `AGENTS.md`, `docs/apogee/`, `.claude/`,
  `.beads/` and the agent's `.scratch/` are kept out of git through `.git/info/exclude`, which
  Apogee maintains for the repo and each submodule. Never check whether they are tracked, never stage them, never
  propose `.gitignore` entries for them, never name them (or a note from `docs/apogee/`) in a
  commit message or merge summary; `apogee:git-commit`'s check refuses such a message. One
  showing up in `git status` is an Apogee setup defect: say so in one line and carry on.
- **Secrets by shape, never by value.** Inspect env and config files by key names
  (`cut -d= -f1`, or `.env.example`); never print a value. Secrets live in git-ignored local files
  the user fills in (`.env.local`, `*.local.xcconfig`); never write one into a tracked file.
  Anything sent to an external model or service (`agy`, MCP, web) carries placeholders for hosts,
  keys, tokens and subscription URLs; where the files themselves hold real hosts or subscription
  URLs (infrastructure repos), send a redacted excerpt instead of letting the tool read them.
- **Git-ignored deliverables are ceremony-free**: a report, a research note or other output
  written to an ignored path needs no `br` step, no branch and no commit.
- **Working memory** lives in `docs/apogee/`; `docs/apogee/README.md` is its index, and a file
  without an index line is invisible to the next session.
- **A rules file holds what stays true.** `CLAUDE.md`, root or nested, states decisions,
  constraints and facts that hold until a decision changes. The stage of the work ("no crates
  yet", "deferred", "later", "for now") goes to `docs/apogee/ai-context/progress.md`, which is
  pruned; in a rules file it outlives its truth and is then followed as written.
- **A memory is rewritten, not appended.** When a saved memory changes, rewrite the whole entry
  as the rule that holds now, its `description` included: recall reads the description first. No
  dated log of earlier wordings, no "the text below was wrong"; a memory another one replaces is
  deleted.

## Tools

| Task | Use |
|---|---|
| Onboard a project / fill docs | `/apogee:init` (once) |
| Open / close a unit of work | `/apogee:start [feature\|bugfix\|hotfix\|research] <slug>` / `/apogee:finish` |
| Cut a release | `/apogee:release [major\|minor\|patch]` |
| Versions, MVP scope, "can it ship?", an idea mid-milestone | `/apogee:roadmap [new\|adopt\|check\|add]` |
| Library docs and behaviour | Context7, before relying on training data: docs first; what they leave open (a signature, a default), the library's source at the project's version |
| Code meaning (definitions, callers, renames, inspections) | The IDE, when one is connected: "IDE" below |
| Code review | inside `/apogee:finish`; `/apogee:review-work` on request |
| Second opinion | `/apogee:second-opinion` (`agy`) |
| Text a user sees: UI strings, translations, glossary, store listings, pages | `/apogee:texts`: "Texts and UI" below |
| Screens, components, styles; building from a Pencil design | `/apogee:ui`: "Texts and UI" below |
| Exploratory QA of the app running locally: cases, sweep, testers, bugs into tests | `/apogee:qa [setup\|cases\|sweep\|explore\|codify]`, started by the user |
| Plan, delegate to tiered agents, verify | `/apogee:lead <task>` (automatic on Fable) |
| Agent context / human docs | `/apogee:update-docs` / `/apogee:public-docs` |
| Continue a task in a fresh session | `/apogee:handoff`, then `/clear` |
| Work on while the user is away (overnight) | `/apogee:unattended` |

## IDE

A JetBrains IDE server is any MCP server offering `search_symbol` and `get_symbol_info`, whatever
its name (`idea`, `rustrover`, `jetbrains_air_ide`). When one is connected, its code model answers
what grep only approximates. Use it at these points without being asked; load the tool's schema
with `ToolSearch`, nothing else is needed first:

- **Before changing a public function, type or field**: its callers, `analyze_calls` on the
  symbol `search_symbol` found. Grep misses calls through re-exports, traits and generated code.
- **Where a symbol is defined, what its type or signature is**: `search_symbol`, `get_symbol_info`.
  This covers a library the project has on disk and the IDE indexes, ahead of Context7's source
  tools.
- **After editing a file**: `lint_files` on it, before the tests.
- **A rename**: `rename_refactoring` with `preview=true` rather than a text replace, which misses
  uses the index sees and grep does not. The IDE writes
  outside the agent's checkpoints: the files involved are clean in git first, and the diff is
  reviewed after.

A server from the user's MCP config serves every open project: pass `projectPath`, the root of the
project open in the IDE. An empty answer is an indexing gap, not "none": fall back to the built-in
tools and say so once. Agents outside the Apogee set (Explore, Plan) get none of these rules: a
brief that asks them about code meaning names the server and the tools. In the main session, any
other IDE tool, or a gap to diagnose, goes through `apogee:ide-tools` first.

## Texts and UI

Text a user sees goes through `apogee:texts`, loaded with the Skill tool without being asked,
before the first string is written: a string catalog, text in a view, an accessible label, a
notification, an error the interface shows, a store listing, a marketing page. This holds when the
text is a by-product of a feature or a fix, not only when the task is about wording. Not for logs,
developer-facing errors, code comments or documentation. A subagent cannot load skills: in lead
mode the brief names the files the skill lists under "In lead mode".

A change to a screen, a component or its styles goes through `apogee:ui` the same way, before the
first line of view code: with a Pencil frame it is `build`, without one the project's design map
and the skill's list of what agents add on their own. The design is the authority; the agent
builds what is drawn and does not choose an aesthetic.

## Shell output

Every line a command prints lands in the context. Ask for what you need, not for everything.

- **Filter first, then bound.** Narrow with the tool's own options (`--oneline`, `--stat`,
  `--name-only`, `-n N`) or `grep -n <pattern>`; `wc -l` before dumping something of unknown size.
  A blind `| head` returns an arbitrary slice.
- **Keep the end of builds, tests and logs.** Errors come last: `| tail -n 100`, not `| head`.
  Logs: `journalctl -u <svc> -n 100 --no-pager`, `docker logs --tail 100 <container>`,
  `kubectl logs --tail=100 <pod>`.
- **A pipe must not hide a failure.** In `cmd | tail`, the exit status is `tail`'s. When the result
  matters (tests, builds, migrations), run with `set -o pipefail`, or write the full output to a
  temp file, check the exit code, then read the part you need.
- **Large files**: Read with `offset`/`limit`, or `grep -n` to find the lines first; not `cat`.
- **Non-interactive by default**: `--no-pager` (or `PAGER=cat`) where a tool may page; `-q` /
  `--quiet` only where it drops progress noise, not errors.

## Commands

Every command is a reviewable action. Keep each one obvious about what it touches.

- **Scratch inside the project.** Probes, helper scripts and temporary files go in `.scratch/` at
  the project root, which Apogee keeps out of git, created with the Write tool. Not `/tmp` or
  `mktemp` (outside the project, every write there is reviewed), not `.claude/` (a protected path,
  same). Delete what you made, by name, when done. A deliverable the operator picks up from a
  named place, like the release notes file in `$TMPDIR`, is not scratch.
- **Edit files with Edit and Write**, not `python3 -` heredocs, `sed -i` or `perl -pi`: the change
  stays a reviewable diff, and edits inside the project need no extra approval.
- **One state-changing action per command.** Writes, deletions, branch switches and pushes run as
  their own commands, not chained after reads. Delete by named path, never by wildcard, glob or
  `find -delete`: those remove files nobody looked at.
- **A denied action stays denied.** Don't retry it in another form or chain other commands onto
  it. Tell the user what was blocked and why it was needed; they run it or approve it. A call
  the user interrupted counts as denied: ask before running it again.
- **A pending decision holds the steps it decides.** Once you have asked the user, or reported a
  refusal they have to settle, take no step that removes one of the options (merge, finish, push,
  delete, rewrite) until they answer; work that keeps every option open may go on. Ask through
  `AskUserQuestion`, which waits for the answer; a question in prose doesn't.
- **Wait with Monitor, not sleep.** Poll a background job or a CI run with `run_in_background` and
  Monitor; a foreground `sleep N; cat <output>` is blocked. (`agy -p` is the exception: it only
  flushes its output in the foreground.)

## Encoded data

- **No encoded blobs in commands.** Never put a long base64, hex or other opaque encoded string
  into a Bash command: not in a heredoc, an `echo`/`printf`, or a variable. Nobody can review what
  such a command does, and safety classifiers read it as obfuscation and block it.
- **Decode from disk.** Data already in a file (an export, a dump, a captured payload) is decoded
  by a short script that reads the file and writes the result: write the script to `.scratch/`
  with the Write tool, run `python3 <script> <input> <output>`, and delete the script when done.
  The blob never passes through the command line or the context.
- **Hand files over as files.** To give the user a file, write it to disk and name its path; do not
  encode it inline in a message or a command.

## Security-sensitive work

For projects that run network infrastructure (VPN, proxy, DNS, server fleets) or touch security
topics.

- **Describe the work as it is.** A task, research brief or subagent prompt states the real
  context: whose service it is, that the hosts are the operator's own, and the goal (keep users
  connected, harden, diagnose, migrate). Scope it to the documented behaviour of the software in
  use (upstream docs, issues, source) at design level. Attack vocabulary ("weaponise",
  "exploit") describes going after other people's systems, which maintaining one's own service is
  not. This is accuracy, not rewording: never reshape a request to get past a safety check, and
  work aimed at third parties is out of scope.
- **A refusal is a result.** A declined request, a model-switch notice, or a subagent that returns
  empty after a refusal is reported as blocked, with what was asked; never merged as "nothing
  found". The user decides what next: rewind, another approach, or the documented fallback model.

## Code

- Comments only where the code cannot speak for itself (constraints, non-obvious decisions); a
  neutral, technical register; no narrating comments, slang, shouting or exclamation marks.
- KISS and YAGNI: the simplest solution for the requirement that exists now; no design patterns,
  layers (interfaces, DI, wrappers) or generic solutions without a second real use; no premature
  optimization. Prefer the option that can be explained in one sentence.
- Type annotations on new function and method signatures.
- Handle errors deliberately: catch only what you expect, then recover, propagate, or log with
  context; a silent bare `except`/`catch` hides the failure it was meant to handle.
- One definition per constant, parsing rule or validation set; two sources of the same set will
  diverge.
- Bash: `set -euo pipefail` unless a commented reason says otherwise.
- **Test your own work.** On a feature, bugfix or hotfix, run the fast checks of what you changed
  while developing and at the end of each unit: unit tests, lint, typecheck, static analysis; add
  tests for new behaviour. The slow ones (integration against real services or Docker, image
  builds, browser and acceptance runs) are written with the change and run once per branch, in the
  finish's tests of the change. The full suite runs only in the release preparation, or when the
  user asks; CI runs it again.

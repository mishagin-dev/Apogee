<div align="center">

# Apogee

### Durable project memory and a safe, repeatable git workflow for Claude Code.

[![CI](https://github.com/mishagin-dev/Apogee/actions/workflows/validate.yml/badge.svg)](https://github.com/mishagin-dev/Apogee/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/mishagin-dev/Apogee)](https://github.com/mishagin-dev/Apogee/releases)
[![License: MIT](https://img.shields.io/github/license/mishagin-dev/Apogee)](LICENSE)

[Install](#install) · [See it work](#see-it-work) · [Getting started](#getting-started) · [How it works](#how-it-works) · [Docs](#documentation)

</div>

---

> [!IMPORTANT]
> Apogee is a Claude Code plugin that registers hooks and copies a few context files into your
> project. It makes no network calls of its own. It never commits its files to your repository:
> everything it writes is kept out of git through `.git/info/exclude`. Agents it guides can push
> `develop` and work branches, but a hook refuses anything that would reach `main` or create a tag.
> Disable it with `/plugin disable apogee@apogee`; full removal is [two steps](#uninstall).

```text
/plugin marketplace add mishagin-dev/Apogee
/plugin install apogee@apogee
```

---

## The problem

Claude Code starts every session from zero. It does not remember what the project is, what was
decided last week, or what is half-done, and it improvises git: work lands on whatever branch is
checked out, branches get named however, and an agent left alone long enough will merge and push
wherever it can.

If you have kept an architecture decision log, a `CONTRIBUTING.md`, or a git-flow convention, you
already know the fix: write the context down once and make the workflow a habit. Apogee does that
for an agent. It keeps a small set of project docs that every session loads, and routes every unit
of work through one entry and one exit on top of [git-flow](https://nvie.com/posts/a-successful-git-branching-model/)
(work branches merge into `develop`; `main` only receives releases), with issues tracked in
[`br`](https://github.com/Dicklesworthstone/beads_rust), a local issue tracker for agents.

It started from the [Claude Code Development Kit](https://github.com/peterkrueck/Claude-Code-Development-Kit)
and keeps a couple of its ideas (context docs loaded at session start, a review step before
merging); the rest is its own. It is a personal toolkit with opinionated dependencies (git-flow
AVH, the `br` tracker); read it as such.

---

## See it work

A feature, from an empty session to `develop` on the remote (an *epic* is a `br` issue grouping
the steps of one branch):

```text
> /apogee:prime
  Apogee: billing service. Stack: Symfony 8.1, PostgreSQL. Next up: invoice export (progress.md).
  Index: domain/vat-rules.md, design/design-system.md.

> /apogee:start feature invoice CSV export
  Opened feature/invoice-csv-export off develop at 4f2a91c, published to origin.
  Carried along: none.
  Epic bill-7 created and linked, step bill-7.1 claimed.
  Other open work: none.

  ... the agent implements, committing each step through apogee:git-commit ...

> /apogee:finish
  Review: 0 high, 1 low (noted). Intent: MATCHES.
  Docs: spec.md updated; public docs: docs/export.md refreshed (sources: src/Export/).
  Tests of the change: tests/Export (12 passed). Full suite runs at release and in CI.
  Finished feature/invoice-csv-export into develop (6 commits), pushed develop, epic closed.
```

And the line it will not cross:

```text
> git push origin main
  Denied: This push targets 'main'. Publishing 'main' or tags is reserved for the operator
  (ADR 0007): push `develop` and work branches freely; for a release, /apogee:release prepares
  the branch and prints the finish and push commands to run in a terminal.
```

---

## Install

Requirements: Claude Code, `git`, `jq`. Optional, each unlocks one part: [git-flow AVH](https://github.com/petervanderdoes/gitflow-avh)
(the branch workflow), [`br`](https://github.com/Dicklesworthstone/beads_rust) (the issue tracker and `/apogee:run-plan`),
`agy` (independent second opinion), `gh` (publishing releases).

**1. The plugin**, once per machine, from the GitHub marketplace in a Claude Code session:

```text
/plugin marketplace add mishagin-dev/Apogee
/plugin install apogee@apogee
/reload-plugins
```

**2. Each project**, from its directory:

```bash
curl -fsSL https://raw.githubusercontent.com/mishagin-dev/Apogee/main/install.sh | bash
```

It downloads the project templates to a temporary directory, copies them in, enables the plugin
for the project, and removes the download. If step 1 was skipped and the `claude` CLI is on PATH,
it registers the marketplace and installs the plugin itself.

### What it touches

| Where | What | Reversible by |
|---|---|---|
| `~/.claude/settings.json` | `enabledPlugins["apogee@apogee"] = true`; with `--per-project`, `<project>/.claude/settings.json` instead | `/plugin disable apogee@apogee` |
| Your project | `CLAUDE.md`, `GEMINI.md`, `docs/apogee/` (index, four context docs, nine empty working-memory dirs), `.claude/settings.local.json` (permission baseline, `plansDirectory`, `autoMemoryDirectory`) | delete them; none are tracked |
| `.git/info/exclude` | Lines keeping the files above, plus `AGENTS.md`, `.claude/`, `.beads/`, the agent's `.scratch/` and the Playwright CLI's `.playwright-cli/`, out of git; never `.gitignore` | delete the lines |
| Repo setup | `git init -b main`, `br init` (`.beads/`), git-flow with `main` + `develop` (`gitflow.*` config) if missing; `--no-git-init`, `--no-tracker-init` to skip | see Uninstall |

Hooks run locally on tool calls; none of them sends data anywhere. At session start one also
counts the repo's git worktrees and, when some look done or stale, has the agent offer
`/apogee:cleanup`; it deletes nothing. It also adds one line per roadmap file: days left to the
milestone's deadline, past it, or ready and not released. The permission baseline
allows the plugin's own commands (`br`, `agy`, `git diff`, pushes of `develop` and work branches)
and the JetBrains IDE (`idea`) and Context7 MCP tools,
and denies destructive ones (`sudo`, `rm -rf`, `git push --force`, `git reset --hard`, pushes of
`main` and tags).

<details>
<summary><b>Install from a local clone, per-project, or without scaffolding</b></summary>

```bash
/path/to/Apogee/setup.sh /path/to/project                  # enable globally (default)
/path/to/Apogee/setup.sh /path/to/project --per-project    # enable in this project only
/path/to/Apogee/setup.sh /path/to/project --no-scaffold    # plugin only, no CLAUDE.md / docs
```

Flags pass through the one-liner with `bash -s --`, e.g. `… | bash -s -- --per-project`.
`APOGEE_BRANCH` installs the templates from another branch. Full reference: [docs/INSTALL.md](docs/INSTALL.md).

</details>

<details>
<summary><b>Update</b></summary>

In Claude Code: `/plugin marketplace update apogee`, then `/reload-plugins`. Hook matchers are
read when a session starts, so start a new session (or reload) after updating. Existing
`CLAUDE.md` and docs in your projects are never overwritten, and they don't need to be: Apogee's
rules arrive with the plugin. A project set up before 4.0 runs `/apogee:init --migrate` once to
move its old toolkit sections out of `CLAUDE.md`. The same command replaces a `GEMINI.md` from
an earlier version, whose reading list slows every second-opinion call, and then asks about what
later versions added and the project has not set up yet (CI, public docs, the roadmap, Linear,
text and design guides), without touching the docs it already has.

</details>

### Uninstall

1. `/plugin uninstall apogee@apogee` and `/plugin marketplace remove apogee`.
2. In each project, whatever you don't want to keep: `CLAUDE.md`, `GEMINI.md`, `docs/apogee/`,
   `.claude/settings.local.json` (or `.claude/` as a whole), `.beads/`, and the Apogee lines in
   `.git/info/exclude`. If setup initialised git-flow and you don't want it: `git config
   --remove-section gitflow.branch` and `--remove-section gitflow.prefix`, and delete `develop`.

---

## Getting started

1. **Once per project:** `/apogee:init` in Plan Mode. It reads the codebase and fills
   `docs/apogee/ai-context/` and `CLAUDE.md` with what it found, for you to approve. In a project
   with string catalogs it also writes the text guide and glossary (`/apogee:texts setup`),
   asking you what the catalogs leave open, and with Pencil designs it maps them to code
   (`/apogee:ui setup`). It ends by planning the roadmap (`/apogee:roadmap adopt`). On an empty
   project, give it a brief instead, the plan you worked out elsewhere:
   `/apogee:init docs/brief.md` keeps the brief, fills the docs from it and plans the roadmap
   from it (`/apogee:roadmap new`).
2. **Every session:** `/apogee:prime`. A session-start hook reminds the agent to run it, and
   `/apogee:lead`, `/apogee:plan-feature` and `/apogee:run-plan` run it themselves.
3. **Every piece of work:** `/apogee:start <type> <slug>`, work, `/apogee:finish`.

| Type | Opens | Finish does |
|---|---|---|
| `feature`, `bugfix` | A branch off a fresh `develop`, published, linked to a `br` epic | Review, docs, tests of the change, merge into `develop`, push `develop` |
| `hotfix` | A branch off `main` with the next patch version | Review, version bump, CHANGELOG, then hands you the finish commands |
| `research` | A dated note in `docs/apogee/research/`, no branch | Checks the conclusion, sources and second opinion, closes it, proposes the follow-up |

   In a superproject where several sessions work at once, `/apogee:start feature <slug> in <path>...`
   opens the work in a worktree of its own, populated with just those submodules (each a worktree
   of its own repository, so nothing is cloned). Sessions stop moving each other's branch and
   submodule pins; `/apogee:finish` merges the submodules, pins them and removes the worktree.

4. **Releases:** `/apogee:release [major|minor|patch|alpha|beta|rc]` prepares the release
   branch, CHANGELOG and release notes by the project's versioning scheme (plain `a.b.c`;
   alpha/beta/rc pre-releases tagged on the release branch before the final; or `a.b.c` plus a
   build number for app stores, which `/apogee:init` asks once), then prints three commands for
   you to run:

   ```bash
   GIT_MERGE_AUTOEDIT=no git flow release finish -m "4.0.0" 4.0.0
   git push origin main develop --tags
   gh release create 4.0.0 --notes-file "$TMPDIR/apogee-release-4.0.0.md" --verify-tag
   ```

Plan Mode works too: approve a plan in a project with `br` and git-flow, and `/apogee:run-plan`
executes it epic by epic, unattended, through the same start/finish pair. With a roadmap the plan
sets how far it goes: `/apogee:plan-feature M1` builds one milestone, `/apogee:plan-feature M1-M3`
three in a row, each closed when it is built. Nothing is released on the way: you release when you
choose, all of `develop` or one milestone from the commit it was built at
(`/apogee:release M1`). Without a roadmap it stops after three epics (`max-epics:` to change); run
it again to continue.

A plan of several branches, and every milestone, comes with an estimate before you approve it:
agent work and your own time in hours, what is waited for, the equivalent in developer days to
quote to a client, and what the figures rest on. They come from how long finished branches of
this and your other projects took, recorded at each `/apogee:finish`; on a project with no
history the plan says there is nothing to compare with and restates the figures after the first
branch. When a milestone closes, the estimate is shown beside the fact.

---

## How it works

Three layers with a hard boundary. The **plugin** (hooks, skills and agents) is installed once and only
enabled per project, so an update reaches every project at once; it also carries Apogee's rules
(`RULES.md`) and tone (`SOUL.md`), injected at the start of every session. The **content**
(`CLAUDE.md`, `docs/apogee/`) is copied into each project and owned by it, local-only: `CLAUDE.md`
holds only the project's facts, decisions and exceptions, overrides the plugin's rules, and is
never rewritten by an update. Your **preferences**
(language, model, effort) stay in your global Claude Code settings.

The session model sets how work gets done. On Fable the agent leads: it splits a task into units,
hands each to a `worker` agent (Sonnet), and checks every diff and runs the tests itself before
committing. On any other model it works solo. Searches go to `scout` (Haiku) in both modes, and
`reviewer` (Opus) does design and diff reviews. `/apogee:lead` turns on lead mode on any model, so
you can compare the two modes on the same task.

<details>
<summary><b>The hooks: two that block, the rest inform</b></summary>

The context hooks switch themselves off unless their trigger exists in the project (`.beads/`,
git-flow config, `docs/apogee/`), so enabling the plugin globally is safe. The two blocking hooks
are always on.

Two hooks can refuse an action, both guarding something that cannot be undone:

- **Secret scan.** A high-confidence credential (vendor-prefixed token, private key, credentialed
  connection string) in a call to an MCP server, a web fetch, or the `agy` CLI is denied.
- **Production-branch wall.** Any push whose destination is `main` or a tag, in any refspec
  spelling, any force push, a merge while `main` is checked out, `git tag <name>`, and
  `git flow release|hotfix finish` are denied to the agent, in every repo with a `main`.

Everything else injects context: the reminder to run `/apogee:prime`, keeping AI files out of
git, recording an approved plan in `br`, a reminder about open branches. Rules that are not
irreversible live in `RULES.md` and the skills, where a project's `CLAUDE.md` or a human can
override them.
Catalog: [docs/HOOKS.md](docs/HOOKS.md).

</details>

<details>
<summary><b>Working memory: docs/apogee</b></summary>

| Path | Holds |
|---|---|
| `README.md` | The index `/apogee:prime` reads: one line per file and when to read it |
| `ai-context/` | `spec.md`, `project-structure.md`, `progress.md`, `deployment-infrastructure.md` |
| `domain/` | Business rules the code does not explain |
| `design/` | Design sources and `design-system.md` |
| `diagrams/`, `research/`, `prompts/`, `reports/` | Schemas, dated research notes, reusable prompts, generated reports |
| `qa/` | `/apogee:qa`: how the app starts and signs in (`config.md`), test cases, and one directory per run with findings and the report |
| `roadmap/` | `/apogee:roadmap`: `analysis.md` and `roadmap.md`, the milestones with their deadlines and release criteria; `trackers.json` and `links.json` when it publishes to Linear or reads YouTrack; local to the machine |
| `handoffs/` | `/apogee:handoff`: a task handed to the next session, which receives it at start |

`/apogee:update-docs` keeps it current and pruned. Human-facing docs under `docs/` are a separate
job: `/apogee:public-docs`, where each doc declares the source paths it covers and `/apogee:finish`
refreshes the ones whose sources changed.

</details>

<details>
<summary><b>All skills</b></summary>

| Skill | Purpose |
|---|---|
| `/apogee:init`, `/apogee:prime` | Onboard a project once; load its context every session |
| `/apogee:plan-feature` | Plan in Plan Mode with parallel research and a second opinion; with a roadmap it reads the current milestone and asks whether to plan all of it (one epic per item, in priority and dependency order, with the waves that could run side by side), the next one too, or one item; `M1-M3` plans several milestones, and what is planned is what gets built; after approval asks how to carry the plan out (as usual or through `/apogee:lead`, with subagents, a team or a workflow); `--lead [--team \| --workflow]` answers in advance |
| `/apogee:start`, `/apogee:finish` | Open and close every unit of work (feature, bugfix, hotfix, research) |
| `/apogee:release` | Prepare a release from `develop` by the project's scheme: plain `a.b.c`, alpha/beta/rc pre-releases, or a build number for app stores; `M1` cuts it from the commit that milestone was built at; you run the finish and the tags |
| `/apogee:roadmap` | Turn a task or a brief (`new`) or a project as it is today (`adopt`) into milestones with a fixed deadline each, release criteria written before the work starts, and deferred items with their target milestone; `check` answers `SHIP` or `NOT YET` with blockers only and, past the deadline, proposes the cut; `add` files a mid-milestone idea in a later one. A script checks structure, caps, dates and that the criteria stay frozen. A milestone is not a release number but carries a target version: `/apogee:release` still derives the number and shows the milestone's status and target beside it; nothing blocks a release. The work loop keeps it current: `/apogee:start` links each branch and `br` epic to an item, `/apogee:finish` ticks it once its epics close, `/apogee:run-plan` builds the milestones the plan covers, one after another, and `close` marks each one built without a release. `publish` shows it in Linear (pairing a project you filled by hand first, and after that again at every finish), `pull` brings your changes there back as questions, `intake` takes issues from YouTrack on request, and a finished one gets a drafted comment you approve before it is sent |
| `/apogee:ci` | CI for a project on GitHub, GitLab, Gitea or Forgejo: `setup` writes a minimal CI (and, if you want, a release job on tags with notes from `CHANGELOG.md`) from the project's own commands; one read-only script reads what CI says about a commit on any of the four forges. `/apogee:finish` watches the CI of `develop` after its push, `/apogee:release` checks the base before the hand-over and the tag's run after your push; a red run gets its first error and a `bugfix` offered, nothing blocks |
| `/apogee:run-plan` | Execute an approved `br` plan unattended, epic by epic and milestone by milestone, without releasing |
| `/apogee:lead` | Lead a task, or `plan` (the last approved plan), on any model: split it, delegate to `worker` agents, verify and commit yourself; `--team` and `--workflow` are the opt-in modes |
| `/apogee:review-work` | The review loop `finish` runs: tests of the change, `/code-review` for bugs, a rules audit and an intent check, fixes, tests again |
| `/apogee:update-docs`, `/apogee:public-docs` | Agent context and human docs, respectively |
| `/apogee:unattended` | Work on while you are away: no questions, decisions logged, a handoff left as the morning report |
| `/apogee:handoff [name]` | Hand the current task to a fresh session: goal, state, decisions, dead ends, next step, in a file named by date, time and name; the next session gets it at start, or asks which one when several wait |
| `/apogee:second-opinion` | An independent model via `agy` for contested decisions |
| `apogee:research` | The research procedure `start` and `finish` hand over to: a dated note, deep reasoning, a required second opinion from `agy` |
| `/apogee:cleanup` | Find agent worktrees, their stale records and build directories across the repo and its submodules; delete what you pick |
| `/apogee:texts` | Text a user sees: UI strings, accessible labels, translations with the project's glossary, store listings, catalog checks; `setup` writes the project's text guide and glossary under `docs/apogee/texts/`, `glossary` builds or refreshes the glossary from the catalogs. Loaded on its own before any user-facing string is written |
| `/apogee:ui` | Screens built from the project's design: `build` implements a Pencil frame in the project's own components and tokens without adding what the design lacks, `verify` compares the result with the frame, `audit` removes AI-look additions without redesigning, `setup` writes the local design-to-code map. Loaded on its own before any screen, component or style change |
| `/apogee:qa` | Exploratory QA of the app running locally, started only by you: `setup` records how the app starts and signs in, `cases` writes test cases, `sweep` crawls a site mechanically for typical bugs, `explore` sends `tester` agents through the app under a profile and a tour and replays every finding before reporting it, `codify` turns confirmed bugs into tests in the project's own suite. Web through the Playwright CLI, command-line programs in a throwaway home, native apps (iOS, tvOS, Android, Android TV, macOS) through `idb`, `simctl`, `adb` and Peekaboo; the web and the native drivers are written from documentation and not yet run against a browser or a device. Installs nothing and refuses to open or navigate to a non-local host |
| `/apogee:readme` | Write or validate a README like this one |
| `/apogee:ai-clean-room` | Black-box reimplementation procedure, manual only |
| `apogee:git-commit`, `apogee:git-flow`, `apogee:br`, `apogee:symfony-cli-workflow` | The lower layer the entry points use |

</details>

---

## FAQ

**Does it work without git-flow or `br`?** Mostly. Project memory, review, docs and research
notes work anywhere. Without git-flow, `finish` pushes the branch and leaves the merge to you;
`run-plan` needs both. The related context hooks stay off.

**Why can't the agent release?** By design: everything below `main` is autonomous, and the
release is kept for a human. The reasoning is recorded as an architecture decision record,
[ADR 0007](docs/decisions/0007-production-branch-wall.md).

**Will it commit `CLAUDE.md` into my repository?** No. AI tooling is local-only by decision; a
session-start hook re-asserts the excludes for the repo and its submodules.

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): the three layers and the repository layout
- [docs/HOOKS.md](docs/HOOKS.md): every hook, its trigger and its decision
- [docs/INSTALL.md](docs/INSTALL.md): install, per-project enable, update, sync, uninstall
- [docs/decisions/](docs/decisions/): the eight ADRs, from the tracker choice to start/finish
- [CHANGELOG.md](CHANGELOG.md)

## Contributing

Issues and pull requests are welcome; this is a personal toolkit, so changes that fit its
opinions are the ones that land. `bash scripts/validate.sh` must pass.

## License

MIT, see [LICENSE](LICENSE).

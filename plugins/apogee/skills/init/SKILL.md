---
name: init
description: "Bootstrap a project's Apogee context: research the codebase, fill docs/apogee/ai-context and the root CLAUDE.md, seed a CLAUDE.md per first-level submodule; in a project with string catalogs, set up its text guide and glossary through apogee:texts; with Pencil designs, map them to code through apogee:ui; ask whether the project keeps documentation for people (apogee:public-docs) and whether it wants CI (apogee:ci); then plan the roadmap (from a brief on an empty project, from the code otherwise) through apogee:roadmap. Run once per project, in Plan Mode."
argument-hint: "[--migrate] [brief path] [notes]"
effort: high
disable-model-invocation: true
---

# Init Command

Bootstrap a project's Apogee context: research the codebase, plan, then fill the full doc set
(`docs/apogee/ai-context/*` + root `CLAUDE.md`) and seed a flat `CLAUDE.md` in each first-level
submodule. Designed to run inside Plan Mode (toggle with Shift+Tab).

**Usage:** `/apogee:init [--migrate] [brief path] [notes]`

Run this once on a new project (or after adding submodules), after the Apogee installer has set it
up (git, the scaffold, `br`, git-flow). Optional `[notes]` steer focus (e.g. "this is a mobile
app", "skip the legacy/ dir"). A path among the arguments that names a file is a **brief**: the
research, decisions and plan the owner worked out elsewhere (often a Claude Desktop session)
before the code exists. `--migrate` brings a project set up by an earlier Apogee up to date: it
converts `CLAUDE.md` to the project-only layout and `GEMINI.md` to the current template, then
asks only about what the project has not set up yet (section "Migrate" below), and stops.

**What goes into `CLAUDE.md`.** Only this project's facts, settled decisions and its own rules or
exceptions, in the scaffold's sections (Project, Operator Model, Key Architecture Decisions,
Project Rules, Testing, Privacy & Security, Bilingual Documentation). Apogee's general rules and
tone are not written there: they come from the plugin's `rules/RULES.md` and `rules/SOUL.md`,
injected at every session start (ADR 0009).

---

## Migrate (`--migrate`)

For a project set up before 4.0, whose `CLAUDE.md` still carries Apogee's general sections
(typically "Critical Rules", "Communication Style", "Tool Usage Rules", "Coding Standards"), and
for any project whose `GEMINI.md` is not the current template. One plan and one confirmation
cover both files.

1. Read the project's `CLAUDE.md` and `GEMINI.md` (it may be missing), the plugin's rules
   (`${CLAUDE_PLUGIN_ROOT}/rules/RULES.md`, `${CLAUDE_PLUGIN_ROOT}/rules/SOUL.md`) and the
   current `GEMINI.md` template,
   `${CLAUDE_PLUGIN_ROOT}/skills/second-opinion/references/GEMINI.md`.
2. **`CLAUDE.md`.** Classify every line of its general sections: **toolkit** (restates something
   in RULES.md or SOUL.md, in any wording or version) or **project** (a fact, constraint or
   exception that belongs to this project only: a test command, a naming rule, "never touch
   `legacy/`", a deliberate deviation from a toolkit rule). No general sections: nothing to do
   in this file.
3. **`GEMINI.md`.** `agy` loads it on every call as rules that outrank the request, so a reading
   list in it is opened each time and a demand for a tool (the old Context7 line) draws a
   refusal headless. Compare it with the template; identical outside "Project notes": nothing
   to do. Otherwise classify what differs: **template** (the earlier template's text, unfilled
   `[placeholders]` included), **project** (a filled Project Overview, decisions, an operator
   model: these belong in `CLAUDE.md`), or **reviewer** (a constraint a reviewer must hold on
   every call, or a rule for the owner's interactive `agy` sessions, and no reading list: it
   goes under "Project notes"). A file the owner
   wrote from scratch is theirs: show the differences and offer to keep it as it is. Check each
   project line against `CLAUDE.md`: one it already states is dropped, one it contradicts goes
   into the plan as a question, not into the file.
4. Show the plan for both files: toolkit and template lines to drop, project lines to keep and
   where they go (Project Rules, Testing, …; a section `CLAUDE.md` lacks is created), reviewer
   lines for "Project notes", and a missing `GEMINI.md` to be created. Ask for confirmation;
   these are the user's files.
5. Write only what the plan changed. A `CLAUDE.md` that had general sections is rewritten into
   the scaffold layout (`${CLAUDE_PLUGIN_ROOT}/../../scaffold/CLAUDE.md` is not reachable from a
   project, so use the section list above), preserving every project line verbatim; sections
   that end up empty keep only their heading and a one-line comment. One without them keeps its
   own layout and only gains the lines moved from `GEMINI.md`. A `GEMINI.md` the plan replaces
   becomes a copy of the template, with the reviewer lines under "Project notes"; one that
   matched the template, or that the owner chose to keep, is not touched.
6. Report what was removed and what was kept, then go on to the gaps below.

### Gaps

What later Apogee versions added is missing from a project set up before them. First run the
Phase 1 finds the signs need: string catalogs, `.pen` files, the documentation for people and its
`sources:`, and the CI (`forge.py detect`). Then check each line; only an unset one goes into one
plan (Plan Mode, or inline with a confirmation), worded as its Phase 2 bullet says, and the
owner's answers run as Phase 3 runs them. The core docs, the submodules' `CLAUDE.md` and the brief
are not part of it: the project already has them.

| Setup | Set when | Unset |
|---|---|---|
| git-flow | `git config --get-regexp '^gitflow\.branch\.'` prints | offer `apogee:git-flow` init |
| Texts | no string catalogs, or `docs/apogee/texts/` holds the guide and glossary | Phase 2 "Texts" |
| Design | no `.pen` files, or `docs/apogee/design/design-system.md` exists | Phase 2 "Design" |
| Public docs | the root `CLAUDE.md` Project Rules has a `Public docs:` line | Phase 2 "Public docs" |
| CI | CI files exist | Phase 2 "CI" |
| Roadmap | `docs/apogee/roadmap/roadmap*.md` exists | Phase 2 "Roadmap" (`adopt`) |
| Linear | no roadmap, or `docs/apogee/roadmap/trackers.json` exists | `apogee:roadmap` step 9 of `new` |
| Beads block | no `trackers.json`, or it has `linear.beads_title` | set it in the owner's language, no question |
| Body sections | no `trackers.json`, or it has `linear.sections` | set its three headings in the owner's language, no question |
| Versioning | Project Rules has a `Versioning: plain`, `prerelease` or `build` line | Phase 2 "Versioning" (no "not now") |

A line also counts as set when Project Rules holds `<Setup>: not now` (`CI: not now`): the owner
declined it before. Each decline is recorded that way, by appending only that line to Project
Rules; nothing else in `CLAUDE.md` changes here. A setup that cannot run yet (no `origin` remote,
no forge recognised) records nothing, so it is asked again once it can. One the owner wants later
is run by its own skill. No `.beads/` is the installer's, not init's: name it in the report.
Nothing unset: say so in one line. Report what was set up and what was declined, then stop; the
rest of init does not run.


---

## Phase 1 — Research (parallel)

**A brief**, when given, is read first and in full: it is the owner's account of what the project
is for, for whom, the stack chosen and what was decided against. On a project with no code yet
(nothing tracked beyond the scaffold), the brief is the research: skip the code sub-agents below
and check only what the brief leaves to verify (a library or platform it names, through Context7).
With code, the brief adds intent the code cannot show; where they disagree, the code is what is,
and the difference goes into the plan.

Build an accurate picture of the project before writing anything. Dispatch sub-agents in parallel to
map: what the project is and does, the tech stack, the directory structure and entry points, and the
current status (read `git log` / open work). For unfamiliar libraries, frameworks, or platform
capabilities, use Context7 MCP first; WebSearch only if Context7 lacks coverage. Treat training data
as potentially stale.

Enumerate **first-level** git submodules (skip silently if there is no `.gitmodules`):

```bash
git config --file .gitmodules --get-regexp '^submodule\..*\.path$'
```

Each output line is `submodule.<name>.path <path>` — collect the `<path>` values. Do **not** recurse
into nested submodules.

Find the **front ends with user-facing text**: string catalogs (`*.strings`, `*.xcstrings`,
`strings.xml`, i18n JSON/YAML/TS locale files), their locales and source language, a brand book,
store listings, and whether `docs/apogee/texts/guide.md` and `docs/apogee/texts/glossary.md`
already exist (or an older tracked copy under `docs/texts/`, which `apogee:texts setup` moves).

Find the **designs**: `.pen` files (Pencil) and whether `docs/apogee/design/design-system.md`
already exists.

Find the **documentation for people**: `README.md`, `CHANGELOG.md`, and the docs under `docs/`
outside `docs/apogee/`, and whether they declare `sources:` (the contract `apogee:public-docs`
keeps them current by).

Find the **CI**: `python3 "${CLAUDE_PLUGIN_ROOT}/skills/ci/scripts/forge.py" detect` (it reads,
and caches a probed forge in the local git config: the forge of `origin`, the CI files present, whether its CLI or token is there), and the stack's
signal files from `${CLAUDE_PLUGIN_ROOT}/skills/ci/references/templates.md` "Which commands".

## Phase 2 — Plan (in Plan Mode)

Present, for approval:

- **Understanding** — a concise summary of what the project is, its stack, and its current state.
- **Fill plan** — which of the 4 core docs (`spec.md`, `project-structure.md`, `progress.md`,
  `deployment-infrastructure.md`) and the root `CLAUDE.md` you will create or refine.
- **Submodules** — the list of first-level submodule paths that will receive a flat `CLAUDE.md`. Mark
  any that already have one — those are **skipped** (never overwritten).
- **Texts** — when Phase 1 found user-facing text: the catalogs and locales found, and which
  `apogee:texts` mode Phase 3 runs: `setup` when `docs/apogee/texts/` has no guide, `glossary` when the
  guide exists but the glossary does not or lags behind the catalogs, none when both are current.
- **Design** — when Phase 1 found `.pen` files and no `docs/apogee/design/design-system.md`: the
  files found, and that Phase 3 runs `apogee:ui setup` (it needs the Pencil app open on them).
- **Public docs** — whether the project keeps documentation for people, a question for the owner
  in the plan: none yet (Phase 3 runs `apogee:public-docs discover` and lists what deserves a
  doc), docs without `sources:` (the same discover, to map each doc to the code it covers), docs
  with `sources:` (nothing to set up), or not wanted. A `Public docs:` line already in Project
  Rules is the decision: nothing to ask. The answer goes into the root `CLAUDE.md`
  (Project Rules: "Public docs: kept under `docs/` by `apogee:public-docs`" or "none"), so later
  sessions know the decision; `/apogee:finish` refreshes the docs that declare `sources:`.
- **CI** — the forge and what Phase 1 found. CI files present: nothing is written; what they run
  goes into `deployment-infrastructure.md`. None: a question for the owner in the plan, with the
  options of `apogee:ci` "setup" (CI on `develop`/`main`/`release`/`hotfix`, recommended; CI plus
  a release job on tags; not now), and for a Swift/Xcode stack the runner question there. No
  `origin` remote or no forge recognised: not now, and the plan says so. The owner's "not now"
  goes into Project Rules as `CI: not now`, so a later `--migrate` does not ask again; a missing
  remote or forge records nothing.
- **Brief** — when given: where it is kept (`docs/apogee/research/<date>-<slug>.md`) and what of
  it goes into `spec.md` and `CLAUDE.md`.
- **Versioning** — the scheme `/apogee:release` numbers releases by, a question for the owner
  with the inferred one first (`apogee:release` references/schemes.md, "No line yet"): `plain`
  (`a.b.c`), `prerelease` (alpha, beta, rc before the final), `build` (`a.b.c` plus the build
  number the App Store and Google Play order uploads by). The answer goes into the root
  `CLAUDE.md` Project Rules as `Versioning: <scheme>`. It has no "not now": every release needs
  a scheme, so the inferred one is the answer when the owner gives none.
- **Roadmap** — when `docs/apogee/roadmap/` has none: `apogee:roadmap new` with the brief on a
  project without code, `adopt` on one with code (the brief, if any, as added intent). A project
  with a roadmap: nothing.

For a large or unfamiliar codebase, optionally run `/apogee:second-opinion` on this plan to catch blind
spots. Then exit Plan Mode with the synthesized plan.

> If you are **not** in Plan Mode, present the same plan inline and ask for confirmation before writing.

## Phase 3 — Execute (after approval)

**Root docs + CLAUDE.md.** Read the `/apogee:update-docs` skill's "Create Missing Files" section
(`${CLAUDE_PLUGIN_ROOT}/skills/update-docs/SKILL.md`, the section only: invoking the skill starts
a separate agent that has not seen this research or the approved plan) and apply it here to
populate the core docs and fill the root `CLAUDE.md`'s project
sections from the actual codebase (project facts only, see "What goes into CLAUDE.md"). **A core doc is MISSING when it does not exist OR still carries the `apogee:scaffold-stub`
sentinel** (`setup.sh` scaffolds these template stubs — placeholders, not real docs). Treat a stub as
create-from-scratch: replace its entire content with researched project context and drop the sentinel;
refine only docs that lack it. Do not restate that skill's ownership/density rules here — defer to it (single source of
truth: each fact in exactly one doc; document only what can't be inferred from the code).

**Submodules (first-level, non-clobbering).** For each submodule path: if `<path>/CLAUDE.md` does
**not** already exist, create a **flat** one — minimal and self-contained:

- **Purpose** — 1–2 lines on what this submodule is and why the parent depends on it.
- **Structure** — only the non-obvious key dirs/entry points (skip what's clear from a glance).
- **Rules** — constraints specific to this submodule (build/test quirks, what not to touch).
- **Pointer** — a closing line: `Submodule of <parent-repo>; shared conventions live in the parent CLAUDE.md.`

Keep it short — a flat working file, not the full root template. Never overwrite an existing
`CLAUDE.md` in a submodule.

A submodule is its own git repo, so the parent's `.git/info/exclude` does not cover it. Nothing to
do by hand: the plugin's SessionStart hook re-asserts the AI-tooling exclude list (`CLAUDE.md`,
`GEMINI.md`, `docs/apogee/`, `.claude/`, `.beads/`, `.scratch/`) for the parent and every first-level
submodule at the start of each session, so a submodule `CLAUDE.md` created here stays out of git
from the next session on. Do not verify it, do not stage it, do not add it to `.gitignore`.

**Index.** `docs/apogee/README.md` is the index `/apogee:prime` reads. Drop its scaffold sentinel
and list whatever already exists under `docs/apogee/` beyond `ai-context/` (one line each); leave
the optional-directories table as guidance.

**Texts.** When the approved plan names a mode, load `apogee:texts` with the Skill tool in that
mode (`setup` or `glossary`) once the docs above are written. It asks the owner what the catalogs
cannot settle (register, disputed terms) and writes `docs/apogee/texts/`, local-only like the
rest of `docs/apogee/`.

**Public docs.** When the plan says the project keeps them, load `apogee:public-docs` with
`discover` and show its list; writing the docs (`gen`) is a unit of work the owner starts later.

**CI.** When the approved plan chose CI, load `apogee:ci` with `setup` and the chosen option. The
CI files are product: they go through a unit of work (`feature/ci`), which that skill opens and
`/apogee:finish` closes; init does not commit them itself.

**Design.** When the approved plan names it, load `apogee:ui` with `setup` after the texts step.
It reads the designs through the Pencil MCP server, asks the owner about mismatches and the state
policy, and writes the local map; Pencil not running: skip it and say so in the summary.

**Brief.** When given, it is kept before the docs are written, so nothing it says is lost to a
summary: copy it unchanged into `docs/apogee/research/<YYYY-MM-DD>-<slug>.md` under a frontmatter
of `status: done`, `started` and `finished` (today), `question: "Brief: <what the project is>"`,
and add its line to the index. `spec.md` and the root `CLAUDE.md` take its facts and decisions
(the product, users, stack, constraints) and name the note as their source; from then on they and
the roadmap are kept current, the note is not.

**Roadmap.** When the approved plan names it, load `apogee:roadmap` with the Skill tool after the
steps above: `new <path of the kept brief>` or `adopt`. Its questions (the MVP line, the target
versions, and the Linear project on a first `publish`) are the owner's, asked there.

**Finish.** Load the freshly written core docs (as `/apogee:prime` would) so the session continues
primed, then summarize what was created vs skipped (and any submodules left untouched).
---

**Notes / focus:** $ARGUMENTS

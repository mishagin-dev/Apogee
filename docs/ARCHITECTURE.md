# Apogee — Architecture

Apogee is a personal Claude Code toolkit, delivered as a **plugin + GitHub marketplace**. It started
from the [Claude Code Development Kit](https://github.com/peterkrueck/Claude-Code-Development-Kit)
and keeps a couple of its ideas; the rest is its own. Its job is to keep Claude Code coherent across sessions (durable
context + repeatable work loop) and to keep a disciplined workflow available via lifecycle hooks.
Since [ADR 0005](decisions/0005-enforcement-safety-only.md) those hooks mostly *inform* rather than
*block*: exactly two can refuse an action, and both defend outcomes that cannot be undone — a
secret leaving the machine, and anything reaching the production branch or a tag (ADR 0007).

## Three layers (the core model)

| Layer | What | Where it lives | Delivery |
|---|---|---|---|
| **Machinery** | hooks + workflow skills + the toolkit's rules and tone (`rules/RULES.md`, `rules/SOUL.md`) | `plugins/apogee/` | installed once, **enabled** per project (`enabledPlugins`) — never copied; the rules are injected at every session start ([ADR 0009](decisions/0009-rules-in-the-plugin.md)) |
| **Content** | `CLAUDE.md` (project facts, decisions and exceptions only), `GEMINI.md`, `docs/apogee/…` | `scaffold/` → host project | **copied** by `setup.sh`; owned by the project and never rewritten on update; kept out of git via the host's `.git/info/exclude` together with `.claude/` and `.beads/` (the plugin's `exclude-list.txt`, re-asserted every session start) — the repository holds code and project documentation only |
| **Preferences** | `language`, `defaultMode`, `effortLevel`, `env` | `~/.claude/settings.json` | stays global (can't be delivered per project) |
| **Per-project settings** | baseline `permissions.allow`, `plansDirectory`, `autoMemoryDirectory` | `TARGET/.claude/settings.local.json` | **written** (non-clobbering merge) by `setup.sh`; personal, git-excluded ([ADR 0002 Amendment](decisions/0002-plugin-not-global-hooks.md)) |

See [ADR 0002](decisions/0002-plugin-not-global-hooks.md) for why machinery is a plugin rather than
globally-wired hooks.

## Repository layout

```
Apogee/
├── .claude-plugin/marketplace.json   # marketplace "apogee" (GitHub: mishagin-dev/Apogee) → exposes the plugin
├── plugins/apogee/                   # THE PLUGIN (machinery)
│   ├── .claude-plugin/plugin.json    # name: apogee, version (hooks/hooks.json auto-loads by convention)
│   ├── rules/                        # SOUL.md (tone) + RULES.md (work loop, git, files, tools, code)
│   ├── hooks/
│   │   ├── hooks.json                # lifecycle wiring; all paths via ${CLAUDE_PLUGIN_ROOT}
│   │   ├── br/    # br-prime (agent guide)
│   │   ├── git/   # enforce-git-flow-skill (the only Bash gate) + unfinished-branch-nudge, lib/
│   │   └── core/  # security-scan (+ config/sensitive-patterns.json), cleanup, apogee-session-start,
│   │              #   plan-approved (mode question after a plan, br record)
│   ├── agents/    # scout (Haiku), worker (Sonnet), reviewer (Opus) to delegate to; rules-auditor,
│   │              #   test-runner, fact-checker, researcher, tester, tracker called by skills
│   ├── skills/    # update-docs, review-work, second-opinion, public-docs, readme, symfony-cli-workflow,
│   │              #   ide-tools, ai-clean-room, research, cleanup, lead, handoff, unattended, texts,
│   │              #   ui, qa, roadmap, ci, br, git-commit, git-flow
│   │              #   (qa, roadmap, ci, finish and update-docs carry scripts/, called by absolute path; roadmap.py: lint, status, start, estimate, actual,
│   │              #   done, through, and scope, link, item, ready, tick, audit for start/finish/run-plan, with its modules in
│   │              #   scripts/roadmap_lib/ (model, codes, lint, links, tracker, selftest); forge.py: detect,
│   │              #   status, wait, logs on GitHub, GitLab, Gitea, Forgejo, read-only, fails open;
│   │              #   worklog.py: begin, snapshot, record, history, span, backfill: how long work branches took)
│   │              #   + the entry points init, prime, plan-feature, start, finish, release, run-plan → /apogee:<name>
│   │              #   (skills, not commands/: Claude Code merged the two formats; user-only ones set
│   │              #   disable-model-invocation)
├── scaffold/                         # project CONTENT (copied per project)
│   ├── CLAUDE.md  GEMINI.md          # project-only CLAUDE.md template + agy convention file
│   └── docs/apogee/ai-context/       # {spec,project-structure,progress,deployment-infrastructure}.md
├── tests/     # hook units and sandbox smokes run by validate.sh; sandbox/lead-fanout.sh is the
│              # paid lead fan-out stand, run by hand; sandbox/qa-smoke.sh checks the qa scripts
│              # against a planted-bug fixture (--cli in validate.sh, --web and --explore by hand)
├── install.sh # online one-liner: temp clone for the templates + run setup.sh
├── setup.sh   # scaffold (copy) + enable plugin (link)
├── sync.sh    # re-scaffold new template files into an installed project
└── docs/      # THIS documentation
```

## Path portability

All hook commands in `hooks/hooks.json` reference scripts via `${CLAUDE_PLUGIN_ROOT}` so they resolve
from the marketplace cache regardless of where the plugin is installed. Python hooks anchor their
internal imports on `os.path.dirname(os.path.abspath(__file__))` (e.g. `enforce-git-flow-skill.py`
imports `hooks/git/lib/gitflow_common.py`), so relocation never breaks imports.

There are **no cross-group imports left**. `hooks/core/lib/` existed to share helpers between the br,
review, idea and git brackets; ADR 0005 removed every consumer but one per helper, so the directory
was dissolved and each survivor moved into — or was inlined by — the hook that actually uses it.
Only bring a shared lib back when a third consumer genuinely appears. `scripts/validate.sh` verifies
that every `${CLAUDE_PLUGIN_ROOT}` path in `hooks.json` still resolves.

## Self-gating (why global-enable is safe)

Every hook no-ops unless its trigger is present in the project:

- **`.beads/`** → `br-prime`.
- **`docs/apogee/` or `.beads/`** → `plan-approved`.
- **git-flow config** (`gitflow.branch.*`) → `enforce-git-flow-skill`, `unfinished-branch-nudge`.
- **any `mcp__` tool call, `WebFetch`, `WebSearch`, or an `agy` command via Bash** →
  `security-scan.sh` (the one unconditional hook).

So enabling the plugin globally behaves like the old global wiring — the machinery only engages in real
managed projects. A project is **Apogee-managed** when it has `docs/apogee/`; the tracker hooks
also need `.beads/`. Full catalog: [HOOKS.md](HOOKS.md).

## The work loop

One-time bootstrap: `/apogee:init` (research the codebase, fill `docs/apogee/ai-context` + root
`CLAUDE.md`, seed a flat `CLAUDE.md` in each first-level submodule). Then the recurring loop:

`/apogee:prime` (load the `docs/apogee` index + core docs) → `/apogee:start` → work, committed through
`apogee:git-commit` → `/apogee:finish`. `start`/`finish` are the only way a unit of work opens and
closes ([ADR 0008](decisions/0008-start-finish-units-of-work.md)): `feature`/`bugfix` (branch off
`develop`, finished into it and pushed), `hotfix` (branch off `main`, finish prepared for the
operator), `research` (a note in `docs/apogee/research/`, no branch). Releases are cut with
`/apogee:release`.

Nothing forces that order any more — the Stop gate that did was removed by ADR 0005 after it spent
more releases being repaired than it spent catching mistakes. `/apogee:finish` runs review, docs
and a clean-tree check before finishing a branch, which is where the check has teeth without
being able to wedge a session. For unattended runs, `/apogee:run-plan` drives the whole loop itself.

**Lead and solo** ([ADR 0010](decisions/0010-model-tiers.md)). The session model sets how the work
inside a unit is done.

- **Fable session: lead.** It splits a task into units and briefs `apogee:worker` (Sonnet) for
  each one. It scouts with `apogee:scout` (Haiku) and verifies every diff itself before
  committing.
- **Any other model: solo.** The session writes the code and sends only searches to `scout`.
- **`/apogee:lead`** forces the lead protocol on any model.

A `SubagentStart` hook gives the agents `RULES.md`; those working from a brief get it without the
main-session sections. `update-docs` runs as a forked Sonnet agent.

**Exploratory QA** ([ADR 0011](decisions/0011-qa-tool.md)). `/apogee:qa`, started only by the
user, tests the project's own app running locally.

- `sweep` and the replay of a finding are scripts with no model; `explore` sends one
  `apogee:tester` (Sonnet) per pair of profile and tour, one at a time by default.
- A tester's finding is a claim until its recorded steps replay in a clean session; `codify`
  turns confirmed ones into tests in the project's own suite.
- Every script is reached through one entry point, `skills/qa/scripts/apogee-qa`, called by its
  absolute path. The browser goes through the Playwright CLI wrapper only, which refuses to open
  or navigate to a non-local host (a link clicked in a page is not intercepted). Nothing is
  installed by the agent.
- The command-line driver runs against a fixture in `validate.sh`. The scripts of the web driver
  are covered by self-tests with a fake Playwright binary, not by a browser run; the web and the
  native drivers (iOS, tvOS, Android, Android TV, macOS) are written from documentation and say
  so until first run.

**Session handoff.** A task can move to a fresh session instead of a compacted one.
- `/apogee:handoff [name]` writes `docs/apogee/handoffs/<YYYY-MM-DD-HHMM>-<name>.md`: goal,
  state, decisions, dead ends, next step. Most sessions share the main checkout, so the file is
  keyed by name and time, not by checkout; the name defaults to a slug of the task.
- On `startup` and `/clear` the session-start hook injects the waiting handoff when it is the
  only fresh one and was written in this checkout, and warns when the branch or HEAD has moved;
  otherwise (several, another checkout, older than a week) it lists them for the user to pick.
- The pickup moves the file to `<stem>.picked-up.md`, so only one session resumes the task;
  picked-up files older than a week are deleted at session start.
- When to hand over is the user's call: no hook watches the context size.
- `/apogee:unattended` sets the rules for work without the user (decide and log instead of asking,
  set aside what is hard to undo) and ends with a handoff as the report.

## Tracker

Apogee standardizes on **`br` (beads_rust)** — the classic SQLite + JSONL architecture, single static
binary, git-JSONL sync. Rationale and revisit triggers: [ADR 0001](decisions/0001-tracker-beads-rust.md).

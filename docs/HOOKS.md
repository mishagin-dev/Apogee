# Apogee — Hook catalog

Every hook is wired in `plugins/apogee/hooks/hooks.json`, referenced via `${CLAUDE_PLUGIN_ROOT}`,
and fires only when the plugin is enabled. All of them **self-gate** (no-op unless the trigger
column is satisfied) and **fail open** (any parse/IO error exits 0, never blocking).

**Only two hooks can block anything** — see [ADR 0005](decisions/0005-enforcement-safety-only.md) for
why the other eleven gates were removed. The rest inject context: directives, reminders, priming.
Rules that used to be enforced now live in `plugins/apogee/rules/RULES.md` and the skills; they are still
rules, they just aren't walls.

## Blocking hooks (2)

| Event / matcher | Script (`hooks/…`) | Decision | Self-gate |
|---|---|---|---|
| `PreToolUse` / `mcp__.*`, `WebFetch`, `WebSearch`, `Bash` | `core/security-scan.sh` | **DENY** when the outbound payload contains a high-confidence credential | always for MCP and web tools; on `Bash` only for `agy` invocations |
| `PreToolUse` / `Bash` | `git/enforce-git-flow-skill.py` | **DENY** the production-branch wall (push/merge/tag touching `main` or tags, any force push); **DENY** `git flow release\|hotfix finish`; **DENY** an `APOGEE_RUN_PLAN=1`-tagged `feature\|bugfix finish` while the linked br epic has open steps | any repo with a `main`/`master` for the wall; git-flow config for the two git-flow rules |

**`security-scan.sh`** walks the entire `tool_input` (`jq -r '..|strings'`), one string value per
line, capped at 256 KB. Patterns live in `config/sensitive-patterns.json` and are high-confidence
only — vendor-prefixed tokens, PEM headers, credential-bearing URLs — plus a placeholder filter
applied to the matched token, so `postgres://user:password@localhost` and AWS's own
`AKIAIOSFODNN7EXAMPLE` stay quiet. This is precision over recall by design: a scanner that fires on
`password: str` gets switched off, and a switched-off scanner has zero recall. It covers every
surface this toolkit uses to hand data to an external service: MCP servers, `WebFetch`/`WebSearch`,
and the `agy` CLI (the second-opinion skill puts code inside the quoted prompt, which is part of the Bash
command string and therefore scanned). Other Bash commands are skipped. `--test` covers the pattern
cases and the `agy` detection.

**`enforce-git-flow-skill.py`** Rule 3 (ADR 0007) is the wall that makes autonomous pushing safe:
`develop` and work branches pass without a question; anything whose destination is the
production branch or a tag is refused, in any spelling the push parser understands (`main`,
`HEAD:main`, `feature/x:main`, `:main`, `--delete main`, a bare `git push` on `main`, `--tags`,
`refs/tags/…`, an existing tag by name, `--all`, `--mirror`, force), plus `git merge` on `main`
and `git tag <name>`. It applies in any repo with a `main`/`master`, git-flow or not. Rule 1
denies `git flow release|hotfix finish` for the same reason: the operator runs it.

Rule 2b is the one deliberate **fail-closed** path in the toolkit: if
`br` cannot be queried, a tagged autonomous finish is refused rather than allowed. It applies *only*
to commands tagged `APOGEE_RUN_PLAN=1` by `/apogee:run-plan`. An interactive finish gets no check at
all — a human is present, and the failure it guards (tracker drift) is one `br update` to fix. An
unattended loop has no such backstop, which is exactly the test ADR 0005 uses for what earns a gate:
*is the outcome irreversible, and is a human present to catch it.* `--test` covers all three rules;
`tests/smoke-run-plan.sh` drives the real script against real `br` + `git flow` sandboxes.

## Context hooks

| Event | Script | What it injects | Self-gate |
|---|---|---|---|
| `PostToolUse` / `ExitPlanMode` | `core/plan-approved.py` | Make the next call the question of how to carry the plan out (as usual, lead, `--team`, `--workflow`), with what each option gives and costs and a recommendation by the plan's shape, not the session model; skipped only after `--lead`, unattended, or in `/apogee:init`; with `.beads/`, record the plan in `br` first, and "as usual" in a git-flow repo is `/apogee:run-plan`; with a roadmap in `docs/apogee/roadmap/` as well, link each epic to its item through `roadmap.py link`. Silent when `tool_response` says the plan was not accepted | `docs/apogee/` or `.beads/` |
| `UserPromptSubmit` | `git/unfinished-branch-nudge.py` | Reminder (≤3/session) that a `feature/`/`bugfix/` branch is still open — or already merged into develop and just needs `/apogee:finish` to delete it | git-flow config + an open branch |
| `SessionStart` | `core/apogee-session-start.py --rules N` (N = 0, 1, 2) | Injects `rules/SOUL.md` + `rules/RULES.md` (every source: startup, resume, clear, compact, fork; ADR 0009), cut at headings into parts of at most 9000 characters, one per command: Claude Code keeps only 10,000 characters of one hook's output in context and shows a 2 KB preview of the rest. The self-test fails when the rules need more parts than hooks.json runs | `docs/apogee/` (here or in an ancestor) |
| `SessionStart` | `core/apogee-session-start.py` | Re-asserts the AI-tooling exclude list (`config/exclude-list.txt`) in `.git/info/exclude` for the repo root and each first-level submodule, silently; then, on `startup`/`clear`, a directive to load the context with `/apogee:prime` (skipped for `/apogee:init`; lead, plan-feature and run-plan run it themselves), a one-line `/apogee:cleanup` reminder when linked worktrees are prunable, idle with every commit pushed or merged, or five or more (no `du`, no `status`, a 2 s budget), a one-line roadmap reminder per `docs/apogee/roadmap/roadmap*.md` (days left to the milestone's deadline, past it, or ready and not released; none for a milestone not started or a file that does not parse), and the waiting handoff (`docs/apogee/handoffs/<date-time>-<name>.md`) when it is the only fresh one and was written in this checkout, with a warning when the branch or HEAD has moved since; the file is then moved to `<stem>.picked-up.md`, so one session picks it up. Otherwise (several, another checkout, older than a week) they are listed for the user to pick; picked-up files are deleted a week after pickup. | `docs/apogee/` (here or in an ancestor) for the excludes; `docs/apogee/` (here or in an ancestor) for the directive; `docs/apogee/` at the repo root for the reminder |
| `SubagentStart` (`apogee:` scout, worker, reviewer, rules-auditor, test-runner, fact-checker, researcher, tester, tracker, `general-purpose`, which also runs `context: fork` skills) | `core/apogee-session-start.py --subagent --rules N` (N = 0, 1, 2) | `rules/RULES.md` in parts (to scout, worker, test-runner, fact-checker, researcher, tester and tracker without the sections only the main session acts on: Work loop, Delegation, Tools, Texts and UI), under a subagent preamble (report to the main session, leave commits to it): a subagent does not see what SessionStart injected (ADR 0010) | `docs/apogee/` (here or in an ancestor) |
| `SessionStart`, `PreCompact` | `br/br-prime.sh` | `br robot-docs guide --no-db`, so beads context survives compaction | `.beads/` |
| `SessionEnd` | `core/cleanup-session.sh` | Removes the per-session files in `/tmp`: the unfinished-branch nudge counter | — |

Retired context hooks: `idea/idea-nudge.py` (the JetBrains MCP server and JetBrains' own plugin
describe their tools themselves; the one rule that mattered — load a schema with `ToolSearch`
first, use the tools only where the shell has no equivalent — is a line in `rules/RULES.md`
"Tools") and `core/notify.sh` (Claude Code's own `inputNeededNotifEnabled` setting plays the cue).

## Triggers (summary)

- **`.beads/`** → `br-prime`; `plan-approved` adds the `br` record, and the roadmap link when `docs/apogee/roadmap/roadmap*.md` exists.
- **git-flow config** → `enforce-git-flow-skill`, `unfinished-branch-nudge`.
- **`docs/apogee/`** → the rules injection, the handoff pickup, `plan-approved` (which also fires with `.beads/` alone).
- **`mcp__` tool call, `WebFetch`, `WebSearch`, `agy` via Bash** → `security-scan.sh`.

A project is **Apogee-managed** when it has `docs/apogee/`; the tracker hooks also need `.beads/`.

There are no escape-hatch environment variables. `BR_GATE_OFF`, `REVIEW_GATE_OFF`, `IDEA_GATE_OFF`
and `TOOL_LANG_OFF` were removed with the gates they disabled; nothing reads them.

## Configuration

None. `hooks/core/config/sensitive-patterns.json` is the scanner's pattern list; the former
`pipeline.json` is gone — `/apogee:run-plan` takes its cap from `$ARGUMENTS`; tests per epic are the ones covering its
changes, run the way the project's `CLAUDE.md` Testing section describes.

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
| `PostToolUse` / `ExitPlanMode` | `br/br-capture-gate.py` | Record the approved plan in `br` (epic + steps); in git-flow repos, hand execution to `/apogee:run-plan`. Silent when `tool_response` says the plan was not accepted | `.beads/` |
| `UserPromptSubmit` | `git/unfinished-branch-nudge.py` | Reminder (≤3/session) that a `feature/`/`bugfix/` branch is still open — or already merged into develop and just needs `/apogee:finish` to delete it | git-flow config + an open branch |
| `SessionStart` | `core/apogee-session-start.py --rules N` (N = 0, 1, 2) | Injects `rules/SOUL.md` + `rules/RULES.md` (every source: startup, resume, clear, compact, fork; ADR 0009), cut at headings into parts of at most 9000 characters, one per command: Claude Code keeps only 10,000 characters of one hook's output in context and shows a 2 KB preview of the rest. The self-test fails when the rules need more parts than hooks.json runs | `docs/apogee/` (here or in an ancestor) |
| `SessionStart` | `core/apogee-session-start.py` | Re-asserts the AI-tooling exclude list (`config/exclude-list.txt`) in `.git/info/exclude` for the repo root and each first-level submodule, silently; then, on `startup`/`clear`, a directive to run `/apogee:prime` in a managed project, a one-line `/apogee:cleanup` reminder when linked worktrees are prunable, idle with every commit pushed or merged, or five or more (no `du`, no `status`, a 2 s budget), and the handoff `docs/apogee/handoff.md` if one exists, with a warning when the branch or HEAD of the project root has moved since it was written; the file is then moved to `handoff.picked-up.md`, so one session picks it up | `docs/apogee/` (here or in an ancestor) for the excludes; `.beads/` + `docs/apogee/` for the directive; `docs/apogee/` at the repo root for the reminder |
| `SubagentStart` (`apogee:scout\|worker\|reviewer`, `general-purpose`, which also runs `context: fork` skills) | `core/apogee-session-start.py --subagent --rules N` (N = 0, 1, 2) | `rules/RULES.md` in parts, as for SessionStart, under a subagent preamble (report to the main session, leave commits to it): a subagent does not see what SessionStart injected (ADR 0010) | `docs/apogee/` (here or in an ancestor) |
| `UserPromptSubmit` | `core/handoff-nudge.py` | Once per session, when the context (the last main-chain turn's input + cache tokens, read from the transcript tail) reaches the soft threshold, the auto-compact window minus 200k: offer `/apogee:handoff` and `/clear` at the next natural break | `docs/apogee/` (here or in an ancestor) |
| `PostToolUse` | `core/handoff-nudge.py --tool` | Once per session, mid-turn, at the hard threshold (window minus 100k), counting the result just returned (characters / 3) on top of the transcript's last request: tells the agent to finish the step in hand, write the handoff and ask for `/clear`. A long autonomous turn would otherwise compact before Stop fires; Claude Code compacts some 25-30k below the window | `docs/apogee/` (here or in an ancestor) |
| `Stop` | `core/handoff-nudge.py --stop` | Once per session, at the hard threshold (window minus 100k), unless a handoff was written after the mid-turn notice: `decision: block`, so the agent writes the handoff itself before stopping and asks for `/clear`. Stop fires only after the agent finished responding, so no work is cut off; `stop_hook_active` prevents a loop | `docs/apogee/` (here or in an ancestor) |
| `PreCompact` | `core/handoff-nudge.py --precompact` | Stdout as compaction instructions: shape the summary as a handoff (goal, state, decisions, dead ends, next step). Never blocks: a blocked automatic compaction leaves the context to overflow | `docs/apogee/` (here or in an ancestor) |
| `SessionStart`, `PreCompact` | `br/br-prime.sh` | `br robot-docs guide --no-db`, so beads context survives compaction | `.beads/` |
| `SessionEnd` | `core/cleanup-session.sh` | Removes the per-session files in `/tmp`: the unfinished-branch nudge counter, the three handoff-nudge markers and the unattended mark | — |

Retired context hooks: `idea/idea-nudge.py` (the JetBrains MCP server and JetBrains' own plugin
describe their tools themselves; the one rule that mattered — load a schema with `ToolSearch`
first, use the tools only where the shell has no equivalent — is a line in `rules/RULES.md`
"Tools") and `core/notify.sh` (Claude Code's own `inputNeededNotifEnabled` setting plays the cue).

## Triggers (summary)

- **`.beads/`** → `br-capture-gate`, `br-prime`.
- **git-flow config** → `enforce-git-flow-skill`, `unfinished-branch-nudge`.
- **`docs/apogee/`** → the rules injection, `handoff-nudge`.
- **`mcp__` tool call, `WebFetch`, `WebSearch`, `agy` via Bash** → `security-scan.sh`.

A project is **Apogee-managed** when it has `.beads/` **and** `docs/apogee/` at the same root.

There are no escape-hatch environment variables. `BR_GATE_OFF`, `REVIEW_GATE_OFF`, `IDEA_GATE_OFF`
and `TOOL_LANG_OFF` were removed with the gates they disabled; nothing reads them.

## Configuration

`handoff-nudge` reads Claude Code's own `CLAUDE_CODE_AUTO_COMPACT_WINDOW` (`500k`, `1M`, a token
count; 200k when unset, which a 200k model reaches before it compacts near 170k; a 1M session
should set it, its own default being about 400k), so one number sets both the compaction and the handoff: soft offer at
window − 200k, forced handoff at window − 100k (a quarter of a window under 400k). A window set
only through `/autocompact` is invisible to hooks; set the variable in `~/.claude/settings.json`
`env` instead. In a session marked by the `apogee:unattended` skill (seen as a `Skill` tool call
by the `--tool` mode or as the typed `/apogee:unattended` by the prompt mode) the offer, the
mid-turn notice and the Stop block stay silent; only the PreCompact shaping remains. `hooks/core/config/sensitive-patterns.json` is the scanner's pattern list; the former
`pipeline.json` is gone — `/apogee:run-plan` takes its cap from `$ARGUMENTS`; tests per epic are the ones covering its
changes, run the way the project's `CLAUDE.md` Testing section describes.

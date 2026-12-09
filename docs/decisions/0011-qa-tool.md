# ADR 0011 — `apogee:qa`: exploratory QA with a tester agent, scripts and codified tests

**Status:** Accepted · **Date:** 2026-12-09

## Context

Tests written with a change cover what its author thought of. The operator asked for a tool that
looks for the rest: use the running app the way different users would, report bugs with proof,
and leave them behind as tests. It had to work for web apps, command-line programs and native
Swift and Kotlin apps (iOS, tvOS, Android, Android TV, macOS).

What the platform allows shaped the design:

- A plugin subagent ignores `mcpServers`, `hooks` and `permissionMode` in its definition, so a
  tester cannot bring its own browser server.
- The Playwright MCP server gives every subagent the same browser context and current tab
  (microsoft/playwright-mcp issue 1804, closed as not planned). Two testers would drive one page.
- The Playwright CLI (`playwright cli` in Playwright 1.59 and later, or the standalone
  `@playwright/cli`) has named sessions, each its own browser, and returns the accessibility
  tree as text. It has no bandwidth or CPU throttling.
- A plugin's `bin/` directory is on the Bash tool's `PATH`, which would give the scripts a short
  command name. But `claude plugin validate --strict` warns that claude.ai refuses a plugin with
  files in `bin/`, and whether `bin/` reaches a subagent's shell is not documented.
- `simctl` has no tap, typing or tree; `idb` adds them for simulators. `adb` covers Android
  phones and TV. Maestro has no stepwise CLI and no tvOS support.

Options rejected:

- **A third-party QA skill or agent catalog.** They bring their own conventions, install tools
  on their own, and none separates a claim from a reproduced bug.
- **An MCP server shipped with the plugin.** A second process to maintain, and it does not solve
  the shared-context problem for subagents.
- **Role-played personas** ("a user with dyslexia"). A model reading an accessibility tree does
  not experience the condition; findings written from the role cannot be checked.
- **A hook that runs QA at the finish.** A run is slow, costs tokens and needs a running app;
  neither question of ADR 0005 (irreversible, nobody present) is answered with yes.
- **Maestro as the mobile driver.** No command per step, so a tester cannot observe between
  actions; no tvOS.

## Decision

1. **One skill, started only by the user**: `/apogee:qa` with five modes. `setup` records how the
   app starts, signs in and resets (`docs/apogee/qa/config.md`); `cases` derives test cases;
   `sweep` is a mechanical pass; `explore` sends testers and ends with a report; `codify` writes
   tests. The skill sets `disable-model-invocation`.
2. **One agent, `apogee:tester`** (Sonnet, effort medium, a turn limit). It cannot edit, write,
   spawn agents or load skills. It runs one loop on every platform: observe, act, observe. It
   reports only checkable classes of failure (crash, unhandled error, 5xx, broken navigation,
   lost data, unreachable control, measured overflow, broken output contract), at most five per
   tour, each with recorded steps.
3. **Profiles × tours instead of personas.** A profile exists only if it changes the commands a
   tester runs or the environment the app runs in (narrow screen, keyboard only, D-pad only,
   forced colours, offline, first run, hostile input). A tour is the mission for one budget of
   actions. A profile a platform cannot apply is reported as not covered, never approximated.
4. **What can be a script is a script.** The sweep (`sweep.mjs`: same-origin GET crawl, console
   and page errors, failed requests, 4xx and 5xx, soft 404, dead links, broken images, overflow
   at 375 px, placeholder text) and the replay of a finding (`replay.py`: JSONL steps run without
   a shell, then an oracle on exit status or output) use no model. A tester's finding is a claim
   until its steps replay in a clean session; the report separates confirmed from unconfirmed.
5. **One entry point, `apogee-qa`**, next to the scripts (`skills/qa/scripts/apogee-qa`), called
   by its absolute path, which the skill gives every tester. Testers reach the browser only
   through `apogee-qa pw`, so the host guard on opening and navigation, the output directory and
   the session's binary apply to every call, and one allow rule covers a run: the path with its
   version directory
   replaced by `*`. The skill names the rules; the owner adds them. A `bin/` entry was built
   first and dropped: the strict validator's warning above outweighs a shorter command.
6. **Local only.** The scripts refuse to open, crawl or navigate to a host that is not loopback,
   `*.localhost` or `*.test` unless the config allows it (what the guard does not cover is under
   Consequences). Nothing is installed by the agent: a missing driver is named with
   its install command and the platform is reported as not covered.
7. **Credentials never reach a tester.** Sign-in is the project's own Playwright auth setup, an
   `auth_command` from the config, or a headed sign-in by the owner; the result is a seed state
   file, copied per session and removed after the run.
8. **Testers run one at a time by default.** They share the app's account and data. Parallel
   runs need separate accounts or read-only tours, declared in the config; native apps get one
   tester per device.
9. **Codify at the lowest layer that reproduces the bug, red first**, in the project's own
   framework and test directory. The skill adds no framework and no CI step; after that the
   tests live in the project's normal cycle.
10. **Drivers.** Web: the Playwright CLI through `pw.sh`. Command-line programs: `cli-sandbox.sh`
    (home, XDG directories and temp inside a throwaway directory). Android and Android TV: `adb`.
    iOS and tvOS: `simctl` plus `idb`. macOS: Peekaboo. Tauri and native Rust UI toolkits are
    out of scope.
11. **Storage** is `docs/apogee/qa/` (config, cases, one directory per run, sign-in state),
    local-only like the rest of the working memory. Only codified tests enter the repository.

## Consequences

- The tool adds one agent, one skill, and seven scripts behind one entry point, and no hook: the
  blocking surface of ADR 0005 is unchanged.
- **The native drivers ship unrun.** The operator chose to implement them from documentation and
  verify at first use. Each native reference says so at its top and marks every command
  without a confirmed source; the first run on a platform is expected to correct its reference.
- **The web driver was not run against a browser** on the machine it was written on (no
  Playwright installed). Its command set was checked against the Playwright 1.65.2 source and
  `@playwright/cli` 0.1.25; the scripts' pure logic is covered by their `--test` modes and the
  fixture under `tests/sandbox/qa-fixture/`.
- **Open until the first paid run** (`tests/sandbox/qa-smoke.sh --explore`): whether the allow
  rule with a wildcard for the version directory stops the prompts for a tester, the token cost
  of one tour, and the share of tester findings that fail to replay.
- The host guard on the browser covers the session's opening URL and explicit navigation
  commands. A click on a link that leaves the app is not intercepted; the driver reference tells
  the tester not to follow one. The guard prevents a mistake, it is not a sandbox.
- A project whose Playwright is older than 1.64 lacks the media-emulation commands; the wrapper
  then prefers a global `playwright-cli`, or reports which profiles cannot run.
- Version and changelog are not touched on the feature branch: `/apogee:release` writes both.

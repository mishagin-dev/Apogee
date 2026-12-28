---
name: qa
description: "Exploratory QA of the project's own app, running locally: write test cases, sweep a site mechanically for typical bugs, send tester agents through it under a profile and a tour, replay every finding before it is reported, and turn confirmed bugs into the project's automated tests. Web, command-line programs, and native iOS, tvOS, Android, Android TV and macOS apps. Started only by the user."
argument-hint: "[setup | cases [area] | sweep | explore [quick|full|branch|<profile:tour>...] | codify [finding...]]"
disable-model-invocation: true
---

# QA

Tests written with a change prove what the author thought of. This skill looks for the rest: it
uses the running app the way different users would, keeps only failures it can reproduce, and
leaves them behind as tests in the project's own suite. It never tests production, never installs
a tool, and never reports an opinion as a bug.

**Context from user:** $ARGUMENTS

## The project's files

All under `docs/apogee/qa/`, local to this machine. In a zone or linked worktree they are not
there: use the main checkout by absolute path (`git rev-parse --path-format=absolute
--git-common-dir`, its parent directory).

- `config.md`: how the app is started and reached, which platforms and drivers apply, how a
  session signs in, how state is reset, what may run in parallel. Written by `setup`.
- `cases/<area>.md`: test cases. `runs/<YYYY-MM-DD-HHMM>/`: one run's logs, findings, artefacts
  and `report.md`. `.state/seed/`: saved sign-in state, a secret.

Read `config.md` before every mode except `setup`. No config: run `setup` first.

## Pick the mode

| The task | Mode | Reference |
|---|---|---|
| No config yet, or the way the app runs changed | `setup` | [config-template.md](references/config-template.md) |
| Write or refresh test cases for an area | `cases [area]` | [cases.md](references/cases.md) |
| A fast mechanical pass for typical bugs | `sweep` | the platform's driver, [findings.md](references/findings.md) |
| Testers explore the app | `explore` | [profiles.md](references/profiles.md), [tours.md](references/tours.md), the driver, [findings.md](references/findings.md) |
| Turn confirmed bugs and key cases into tests | `codify` | [codify.md](references/codify.md) |

Drivers, one per platform: [web.md](references/web.md), [cli.md](references/cli.md),
[android.md](references/android.md) (phone and TV), [apple-sim.md](references/apple-sim.md) (iOS
and tvOS), [macos.md](references/macos.md). Read a reference when its mode starts, not before.
The web driver and the three native drivers were written from documentation and have not been
run against a browser or a device; each says so at its top. On a platform's first run, expect
to correct the reference and tell the user what changed.

## Limits that hold in every mode

- **Local only.** The app under test runs on this machine or a local emulator. The scripts
  refuse to open, crawl or navigate to a host that is not loopback, `*.localhost` or `*.test`
  unless the config lists it under allowed hosts; never add a production or shared staging host
  there. A link clicked inside a page is not intercepted: the guard catches a mistake, it is not
  a sandbox.
- **Destructive actions only on local test data**: deleting an account, paying, mass changes.
- **Nothing is installed.** A missing driver, package or permission is named with the command
  that would add it; adding it is the owner's decision. That platform is `NOT COVERED` in the
  report until then.
- **Secrets.** Test credentials live in an env file the config names (for example `.env.test`,
  kept out of git by the project); they are never read into the conversation, written under
  `docs/`, or passed to a tester. Sign-in state files, traces and request dumps hold live
  tokens: they stay under `.state/` or the run directory, and no tracing or header dump is made
  except to reproduce one finding.
- **Testers change nothing**: no source, no git state. Codified tests are written in `codify`,
  by the main session or a worker, never by a tester.
- **One entry point.** `apogee-qa` in this skill and its references stands for
  `${CLAUDE_PLUGIN_ROOT}/skills/qa/scripts/apogee-qa`: call it by that absolute path, and give
  the path to every tester in its brief. The browser, the sandbox and every script are reached
  only through it.

## setup

1. **Detect** the platforms from the project's files (a web framework or static site, a binary
   crate or script entry point, an Xcode project and its targets, a Gradle Android module, a TV
   manifest or target) and the drivers present: `apogee-qa pw detect`, `command -v adb idb
   peekaboo`, `xcrun simctl list devices booted`.
2. **Ask the owner** through `AskUserQuestion` (up to four questions per call, the most used
   first) what the files cannot settle: the start command and the URL that shows the app is
   ready; test accounts and where their credentials live; how a session signs in (the project's
   own Playwright auth setup, an `auth_command` that writes a state file, or a headed sign-in by
   the owner once); the command that resets test data; which simulator or emulator is the
   test one. Unattended: write the inferred answer with `[OWNER: confirm]`.
3. **Write `config.md`** from [config-template.md](references/config-template.md) and add its
   line to `docs/apogee/README.md`. Platforms without a driver are listed as `NOT COVERED` with
   the install command.
4. **Name the permission rules** a run needs so testers are not stopped by prompts:
   `Bash(<the apogee-qa path> *)`, with the version directory in that path, when it has one,
   replaced by `*` so the rule survives plugin updates; and per platform `Bash(adb *)`,
   `Bash(idb *)`, `Bash(xcrun simctl *)`, `Bash(peekaboo *)`. The owner adds them to
   `.claude/settings.local.json`; do not edit it.

## cases

[cases.md](references/cases.md). Map the area first (routes or screens, forms, states, roles,
data) from the code, and from the running app when it is up; then derive cases with the
techniques there. Cases are the input of `explore quick` and of `codify`; an area without cases
can still be explored.

## A run: how sweep and explore start and end

1. Make `runs/<YYYY-MM-DD-HHMM>/` with `artefacts/` and `findings/`.
2. `apogee-qa pw close-all` (sessions a broken run left); remove stale copies under any run's
   `.state/`.
3. `apogee-qa preflight <ready URL> <project root>`. `OURS`: use it. `FREE`: start the config's
   start command as a background shell task, wait for the ready URL, and remember that this run
   started it. `FOREIGN`: the port is held by something outside this checkout (another checkout,
   a container, another user's process; `unknown` when it cannot be told). Do not test it
   unasked: tell the user the process and its directory, and ask through `AskUserQuestion`
   whether it is this project's app (use it) or the run stops.
4. Sign in as the config says and copy the seed state into the run's `.state/`, one file per
   session; never share one file between two sessions.
5. At the end, whatever happened: close the sessions, stop the server only if this run started
   it, remove the run's `.state/`, restore every setting a profile changed.

## sweep

Web: `apogee-qa sweep --start <url>… --project <root>` with the config's ignore patterns,
not-found markers, allowed hosts and state file; its JSON goes to `runs/<run>/sweep.json`.
`not-covered` in the output is reported as that, with its reason. TV: the reachability walk in
the driver reference. Other platforms have no mechanical pass: say `NOT COVERED`, do not
improvise one. Write the report ([findings.md](references/findings.md) "The report").

## explore

1. **Sweep first** where the platform has one; pages it found broken go into every brief as
   known, so no tester spends its budget on them.
2. **Choose the pairs** of profile and tour ([profiles.md](references/profiles.md),
   [tours.md](references/tours.md)): `quick` is three pairs picked by risk from the cases and
   the areas with the most recent changes; `full` is every profile that applies to the platform,
   each with the tour that fits it best; `branch` covers only what the current branch's diff
   touches; or the pairs the user names. Say the choice in one line each before starting.
3. **One `apogee:tester` per pair, one at a time.** Testers share the app's data and account, so
   they run in turn; in parallel only where the config says the pairs use separate accounts or
   only read. Native: one tester per device, always. Call the agent with `subagent_type`, its call name and the
   brief only. The brief names: the driver reference and `findings.md` by absolute path
   (`${CLAUDE_PLUGIN_ROOT}/skills/qa/references/<file>`), the path `apogee-qa` stands for, the
   profile and the tour in full (copy
   their entries), the cases in scope, what the sweep found, the session, sandbox or device, the
   artefact directory, the budget (20 actions unless the user sets another), and the config's
   allowed hosts and forbidden actions.
4. **Record each result** as it returns: the log to `runs/<run>/tester-<n>.md`, each finding to
   `findings/F-<nn>.md` with its `F-<nn>.steps.jsonl`. A tester that was cut off or returned
   `BLOCKED` is recorded as `INCOMPLETE` with the reason, never as clean.
5. **Replay** every tester finding ([findings.md](references/findings.md) "Replay"), then
   **merge** duplicates. A finding is a claim until it replays.
6. **Report**: write `report.md`, then tell the user in the session's language: confirmed bugs
   by severity, what stayed unconfirmed, what was not covered and why.
7. **Offer, do not create.** Ask through `AskUserQuestion` which confirmed bugs become `br`
   issues (in a project with `.beads/`) or go straight to `/apogee:start bugfix <slug>`, and
   whether to `codify` them now.

## codify

[codify.md](references/codify.md). Input: confirmed findings of a run (by number, default all
of the last run) and the cases marked as key. Each becomes a test at the lowest layer that
reproduces it, in the project's own framework and test directory; it must fail before the fix
exists. The tests then live in the project's normal cycle: the tests of the change in
`apogee:review-work`, the full suite in the release and CI.

## In lead mode

The lead runs every mode itself: testers are this skill's agents, not units of work. Only
`codify` is delegated, one `apogee:worker` per finding or tight group, with the finding file,
its steps, `${CLAUDE_PLUGIN_ROOT}/skills/qa/references/codify.md` and the test file to write.

## Report

- The run directory and `report.md`; platforms run, and each `NOT COVERED` with its reason.
- Confirmed bugs by severity; unconfirmed findings; incomplete testers.
- Drivers as detected, and anything corrected in a driver reference on its first run.
- What the user chose to do with the bugs; tests written by `codify` and their state (failing
  as expected, or passing after a fix).

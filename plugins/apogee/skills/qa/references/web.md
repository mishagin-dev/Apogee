# Driver: web browser (Playwright CLI)

Not yet run against a browser (written 2026-12-09 on a machine with no Playwright; commands
checked against the Playwright 1.65.2 source and `@playwright/cli` 0.1.25). The first run is the
trial: correct this file from what it shows.

Commands marked "to confirm at first use" have no primary source read yet. When one fails, note
the failure and the working form in the run's driver notes.

## Requirements

- Every browser command goes through `apogee-qa pw run <session> <command> [args]`. Never call
  `playwright-cli` or `npx playwright` directly: the host guard, the output directory and the
  session's binary all depend on the wrapper. The session is opened and closed by the session
  that runs the skill, not by the tester; the brief names it.
- Either binary can drive it. The project's Playwright (`npx --no-install playwright cli`) has the
  CLI from 1.59; `--json` from 1.60; `find`, `open --mobile` and `open --device` from 1.62;
  `set-color-scheme`, `set-reduced-motion`, `set-forced-colors` and `set-contrast` from 1.64.
  The global `playwright-cli` (`@playwright/cli`) is the other option.
- `apogee-qa pw detect` prints `project <version>`, `global <version>` or `none`. Nothing is
  installed by the agent: on `none`, report `NOT COVERED: no Playwright CLI` and stop.
- A command the session's version lacks fails with exit 1: note it under Not covered.

## Start and reach the app

- The session is already open at the start URL when the brief arrives. Move with
  `apogee-qa pw run {session} goto <url>`; `goto` and `tab-new` accept local hosts only.
- `apogee-qa pw run {session} tab-list` shows the open tabs and which one is current.

## Observe

- `snapshot` prints the accessibility tree with a ref (`e3`) per element. `--depth <n>` limits
  it; `--filename <path>` writes it to a file instead. A ref is valid only for the latest
  snapshot: take a new one after any action that changes the page.
- After `goto` the output names a snapshot file under the output directory: read it.
- `find <text>` returns the matching nodes with context, without the whole tree
  (`find --regex <re>` for a pattern). Prefer it on large pages.
- `--json` (after the command) gives structured output. A tool error is
  `{"isError":true,"error":"..."}` with exit 1.

## Act

An element is a ref from the latest snapshot, a CSS selector, or a Playwright locator, as one
argument. A selector or locator must match exactly one element.

- Refs: `e15`. CSS: `"#main > button.submit"`. Locators: `"getByRole('button', { name: 'Submit' })"`
  and `"getByTestId('submit-button')"`.
- Recorded steps use locators or CSS, never refs (findings.md). `generate-locator <ref>` prints
  the locator for a ref. One recorded step:
  `{"driver": "pw", "args": ["click", "getByRole('button', { name: 'Checkout' })"]}`.
- `click <target> [button]`, `dblclick <target> [button]`, `hover <target>`.
- `fill <target> <text> [--submit]` replaces a field's value; `type <text> [--submit]` types
  into the focused element; `press <key>` (`Enter`, `Tab`, `ArrowLeft`, `a`).
- `select <target> <value>`, `check <target>`, `uncheck <target>`.
- `upload <absolute path>...` (the file chooser must be open; to confirm at first use).
- `dialog-accept [prompt text]`, `dialog-dismiss`: for `alert`, `confirm` and `prompt`.
- `go-back`, `go-forward`, `reload`, `goto <url>`, `resize <width> <height>`.
- `tab-new [url]`, `tab-select <index>`, `tab-close [index]`, `tab-list`.

## Screenshot

`screenshot --filename <artefact-dir>/<id>.png`: always an explicit path, never the default
name. `--full-page` when the finding is about layout; a ref or locator as the first argument
captures one element. Only on a finding or where a case step asks for one.

## Logs and crashes

- `console error` lists errors since the last navigation (the argument is the minimum level:
  `error`, `warning`, `info`, `debug`); `--all` covers the whole session.
- `requests --filter=<regex>` lists network requests whose URL matches (`--static` includes
  images and scripts); each has a number. `response-body <n>` prints the body of request `n`.
- A page crash shows as a failing command or a blank tree: record it as `crash` with the tool's
  message.
- Oracle for replay: the last step prints the evidence, then a `stdout` regex matches it:
  `{"driver": "pw", "args": ["console", "error"]}` then
  `{"expect": {"stdout": "TypeError: cart\\.items is undefined"}}`. For HTTP: `requests` with
  `--filter=/api/orders` and a regex on the status (line format: to confirm at first use).
- `eval` and `run-code` only read page state for an oracle. Never use them to navigate or to act.

## Profiles on this platform

Closing the session restores every setting below; a tester that changed one also undoes it.

| Profile | Set | Restore |
|---|---|---|
| `narrow-screen` | session opened with `--mobile` or `--device "<name>"`, or `resize 375 667` | `resize` back |
| `narrow-screen` 200% zoom | `resize` to half the width of the narrowest viewport | `resize` back |
| `dark` | `set-color-scheme dark` | `clear-color-scheme` |
| `high-contrast` | `set-forced-colors active`, `set-contrast more` | `clear-forced-colors`, `clear-contrast` |
| `reduced-motion` | `set-reduced-motion reduce` | `clear-reduced-motion` |
| `offline` | `network-state-set offline` | `network-state-set online` |
| `first-run` | the session was opened without `--state` | none |
| `unprivileged` | the session was opened with the state file of the least-privileged role | none |
| `keyboard-only` | `press` only (`Tab`, `Shift+Tab`, arrows, `Enter`, `Space`, `Escape`); never `click` | none |
| `large-text`, slow network, CPU throttling | NOT COVERED: the CLI has no such command | |

## Clean state

A new session name is a clean browser: the profile is in memory and nothing is kept after
`close`. A saved sign-in state covers cookies and localStorage, not sessionStorage. One state
file per session, never shared between sessions.

## Parallel runs

Sessions are separate browsers, so two testers do not collide in the browser (unlike the
Playwright MCP server, where subagents share one page). They still share the app's accounts and
data: the config decides whether testers may run at the same time.

## Known failures

- A stale ref (an error that names the ref): take a new `snapshot`, or use a locator.
- `pw.sh: session <s> was not opened through apogee-qa pw open`: report `BLOCKED`; the lead
  opens sessions.
- `the command comes first, its options after it`: write `pw run <s> <command> <options>`.
- `REFUSED <url>: ...`: the host is not local. Do not work around it.
- The guard checks `goto` and `tab-new` only. Do not follow a link that leaves the app's host.
  If a page did leave it, `go-back` and record the link as not covered.

## Codify target

The project's Playwright test suite. The finding's `pw` steps translate one to one into
`page.<locator>.<action>()`: `click getByRole('button', { name: 'Checkout' })` becomes
`await page.getByRole('button', { name: 'Checkout' }).click()`, `fill` into `.fill(text)`,
`goto` into `page.goto(url)`. The oracle becomes an `expect` on the console messages, the
response or the visible text.

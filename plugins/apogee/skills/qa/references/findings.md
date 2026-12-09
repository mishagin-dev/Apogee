# Findings: what counts, how one is written, replayed, merged and reported

## What is reportable

A finding is a failure of function or contract with evidence, not an opinion.

| Class | What it is | Typical evidence |
|---|---|---|
| `crash` | The app, a screen or the process dies | crash log, exit status, blank screen with a page error |
| `error` | An unhandled error the user did not cause | console error, stack trace, an error screen after a valid action |
| `http` | A 5xx, or a 4xx on a request the app itself made | status, method, path |
| `navigation` | A link, button or route leads nowhere or to the wrong place | dead link, no change after the action, a soft 404 |
| `data-loss` | Input or state is lost: a form cleared by Back, a doubled submit, a value saved differently | before and after values |
| `unreachable` | A control cannot be reached or operated in the profile (keyboard, D-pad, narrow screen) | the focus path, the tree row |
| `overflow` | Content is cut off or scrolls sideways at the profile's size | measured widths, a screenshot |
| `contract` | A CLI breaks its own contract: wrong exit status, output on the wrong stream, a documented flag that fails | command, status, first lines of output |

Not findings: missing features, wording and tone (`apogee:texts`), visual taste and spacing
(`apogee:ui`), slowness without a measured limit in the cases, anything on a page the brief lists
as already known from the sweep. "No findings" is a valid result of a tour.

Severity: `high` blocks a main scenario or loses data; `medium` breaks a secondary scenario or
has a workaround; `low` is cosmetic damage to function (a control reachable only the long way).

## How a finding is written

A tester returns each finding in this shape; the lead saves it as
`runs/<run>/findings/F-<nn>.md` and its steps as `F-<nn>.steps.jsonl`.

````markdown
### F-<nn> <what is broken, one line>

- class: <one of the table>
- severity: high | medium | low
- where: <URL, screen name or command>
- found by: <profile> × <tour>
- expected: <one line>
- actual: <one line>
- evidence: <artefact paths; quoted console, log or output lines, five at most>
- signature: <the stable part of the failure: the error message, `500 POST /api/orders`,
  `exit 2: unknown flag`>

```jsonl
{"driver": "pw", "args": ["goto", "http://localhost:3000/cart"]}
{"driver": "pw", "args": ["click", "getByRole('button', { name: 'Checkout' })"]}
{"driver": "pw", "args": ["console", "error"]}
{"expect": {"stdout": "TypeError: cart\\.items is undefined"}}
```
````

A finding whose proof needs eyes (a cut-off label, a focus ring that is not drawn) has the words
`needs judgement` instead of the block, and numbered prose steps.

## The steps format

One JSON object per line. Every line but the last is a step:

```json
{"driver": "<name>", "args": ["<argument>", "..."]}
```

| `driver` | Runs as | Notes |
|---|---|---|
| `pw` | `pw.sh run {session} <args>` | Playwright CLI commands, without the session flag |
| `sandbox` | `cli-sandbox.sh {sandbox} -- <args>` | the program under test and its arguments |
| `adb` | `adb -s {device} <args>` | |
| `idb` | `idb <args>` | put `--udid`, `{device}` in the arguments where the command takes it |
| `simctl` | `xcrun simctl <args>` | `{device}` in the arguments |
| `peekaboo` | `peekaboo <args>` | |

Arguments are passed as they are, with no shell: no pipes, no redirection, no `$(...)`. The
placeholders `{session}`, `{sandbox}` and `{device}` are replaced at replay, so steps never name
the session or device they were recorded on. Web steps target elements by locator or CSS, never
by a snapshot ref: refs do not survive a new session.

The last line is the oracle, checked against the last step:

```json
{"expect": {"exit": 2}}
{"expect": {"stdout": "<regex>"}}
{"expect": {"stderr": "<regex>"}}
```

Keys may be combined; all must hold. The oracle describes the **failure**: replay answers
`CONFIRMED` when the bug still shows. For a web console or network failure the last step is a
`pw` command that prints it (`console error`, `requests --filter=<regex>`) and the oracle is a
`stdout` match.

## Replay

Every tester finding is replayed before it reaches the report, one finding per fresh session or
sandbox, never in a batch:

1. The config's `reset_command`, when there is one, then its `auth_command` again.
2. A fresh session (`apogee-qa pw open replay-F<nn> <start URL> --out <run>/replay/F-<nn>`), a
   fresh sandbox directory, or the app relaunched from a clean state on a device.
3. `apogee-qa replay <run>/findings/F-<nn>.steps.jsonl --session replay-F<nn>` (or `--sandbox`,
   `--device`). It prints one line and exits with 0, 1 or 2:
   `CONFIRMED`, `UNCONFIRMED: <what differed>`, `ERROR: <why it could not run>`. A step the
   wrapper refused, and for every driver but `sandbox` a step before the last that exits
   non-zero, is an `ERROR`: the oracle is only checked when the steps before it ran. A `sandbox`
   step may fail on the way, since a failing program is what a CLI finding is about.
4. Close the session.

`UNCONFIRMED` findings stay in the report under their own heading with the evidence captured
when they were found; they are never dropped. `ERROR` is fixed (a step that names a ref, a
missing placeholder) and replayed once more. A `needs judgement` finding goes to one fresh
`apogee:tester` with its prose steps only and the question "does this still happen: yes or no,
with a screenshot".

Sweep findings are deterministic already and are not replayed.

## The sweep's JSON

`apogee-qa sweep` prints one object:

```json
{
  "status": "ok",
  "base": "http://localhost:3000",
  "pages": 14,
  "findings": [
    {
      "class": "http",
      "check": "response",
      "page": "http://localhost:3000/orders",
      "target": "http://localhost:3000/api/orders?page=2",
      "signature": "500 GET /api/orders",
      "detail": "status 500"
    }
  ]
}
```

`status` is `ok` or `not-covered` (then `reason` says why and `findings` is empty: no Playwright,
no browser, or a crawl that stopped before its end). `check` is
one of `console`, `pageerror`, `requestfailed`, `response`, `soft-404`, `dead-link`,
`broken-image`, `overflow`, `placeholder`; `class` is from the table above (`error` for
`console` and `pageerror`, `http` for `requestfailed` and `response`, `navigation` for
`soft-404`, `dead-link` and `broken-image`, `overflow`, and `error` for `placeholder`). `page`
is where it was seen, `target` what failed, `signature` the stable part without query strings,
ids or timestamps.

## Merging

Two findings are one when class, target and signature match after dropping query strings and
numeric ids from the target. The merged finding keeps the highest severity, every "found by",
and the shortest steps that replayed. A tester finding that matches a sweep finding is merged
into it and keeps the tester's steps.

## The report

`runs/<run>/report.md`, written after every `sweep` and `explore`:

```markdown
# QA run <YYYY-MM-DD HH:MM>

Scope: <mode and arguments>. Platforms: <run>. NOT COVERED: <platform: reason>, …
Drivers: <name and version as detected>.

| Tester | Profile × tour | Actions | Result |
|---|---|---|---|
| 1 | narrow-screen × money | 20 | 2 findings |
| 2 | keyboard-only × landmark | 14 | INCOMPLETE (turn limit) |

## Confirmed

| # | Severity | Class | Where | What | Found by |
|---|---|---|---|---|---|

## Unconfirmed

## Sweep

## Not run and why
```

Each confirmed row links its `findings/F-<nn>.md`. The summary shown to the user is in the
session's language; the files stay in English.

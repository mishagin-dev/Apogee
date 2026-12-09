# Driver: macOS desktop (`peekaboo`)

Not yet run against a device (written 2026-12-09 from documentation); the first run is the trial:
correct this file from what it shows.

Commands marked "to confirm at first use" have no primary source read yet.

## Requirements

- Peekaboo (the `peekaboo` CLI), installed by the owner.
- Screen Recording and Accessibility permissions, granted in System Settings to the terminal or
  editor that runs the session. A shell cannot grant them. Run `peekaboo permissions status` first;
  if either is missing, stop with `NOT COVERED: permissions`.
- The app is built and launched by the lead (`open -a <App>` or the built `.app` path).
- The tester acts on the owner's real desktop session. It touches only the app under test: never
  other windows, the Dock, Finder or System Settings, and never quits other apps.
- One tester at a time: nothing else can use the pointer meanwhile. The run is announced to the
  owner before it starts.

## Start and reach the app

The lead launches the app. The tester only checks it is running:
`peekaboo see --app <AppName> --json` returns elements, or the app is not up (stop and report).

## Observe

`peekaboo see --app <AppName> --json`: elements with roles, labels and ids. The JSON shape and any
size-limiting flags: to confirm at first use. If the output is large, filter it on stdin with
`python3 -c` to the fields a step needs (role, label, id, position) instead of reading it whole.

## Act

Argument forms for all three: to confirm at first use.

- `peekaboo click …`
- `peekaboo type …`
- `peekaboo press …`

## Screenshot

`screencapture -x <artefact-dir>/<id>.png`, or Peekaboo's own capture (to confirm at first use).
Only on a finding or a case step that asks for one.

## Logs and crashes

- `log show --last 5m --predicate 'process == "<AppName>"'`.
- Crash reports: `~/Library/Logs/DiagnosticReports/`.

## Profiles on this platform

| Profile | How |
|---|---|
| `keyboard-only` | Tab, Shift-Tab, Space, Return, Escape, menu shortcuts; no clicks |
| `narrow-screen` | resize the app's own window to its minimum, if Peekaboo has a window command (to confirm at first use) |
| `hostile-input` | strings through `peekaboo type` |
| `first-run` | the lead removes the app's container or defaults with a command named in the config |

NOT COVERED unless the owner sets them before the run: `dark`, `high-contrast`, `large-text` and
`reduced-motion`. The tester must not change these system-wide settings: they change the owner's
desktop.

## Clean state

The lead quits the app, removes its container or defaults with the config's command, and
relaunches it.

## Parallel runs

None.

## Known failures

- Permissions revoked after a terminal update: `peekaboo permissions status` first on every run.
- Elements without accessibility labels are invisible to `see`. Under the keyboard-only profile
  that is itself an `unreachable` finding candidate: take a screenshot as evidence.

## Codify target

XCUITest in a macOS UI test bundle, run with `xcodebuild test -destination 'platform=macOS' -only-testing:…`.
Unattended UI test runs need the owner to have enabled UI automation once
(`automationmodetool enable-automationmode-without-authentication`, run with sudo by the owner,
never by an agent). Mac Catalyst apps are tested as macOS, on the host.

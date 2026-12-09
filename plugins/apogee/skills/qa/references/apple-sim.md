# Driver: iOS and tvOS simulators (`simctl`, `idb`)

Not yet run against a device (written 2026-12-09 from documentation); the first run is the trial:
correct this file from what it shows.

Commands marked "to confirm at first use" have no primary source read yet. When one fails, note
the failure and the working form in the run's driver notes.

## Requirements

- Xcode with the simulator runtime. If `xcrun simctl` is not found because the active developer
  directory is the Command Line Tools, prefix commands with
  `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`, or the owner runs `xcode-select -s`.
  The tester never runs `xcode-select`.
- `idb` with `idb_companion`, for touch and the accessibility tree: `simctl` has no tap, no typing
  and no tree.
- A booted simulator with the app installed. The tester does not build or install.
- `{device}` is the simulator's UDID (`xcrun simctl list devices booted`).

`simctl` subcommands known to exist: `boot`, `shutdown`, `install`, `launch`, `terminate`,
`openurl`, `privacy`, `push`, `status_bar`, `location`, `keychain`, `erase`, `get_app_container`,
`io`, `spawn`, `ui`. Argument forms beyond the ones shown below: to confirm at first use.

## Start and reach the app

- Launch: `xcrun simctl launch {device} <bundle-id>`.
- Deep link: `xcrun simctl openurl {device} <url>`.

## Observe

iOS: `idb ui describe-all --udid {device} | apogee-qa tree idb`. Rows are
`n|role|label|id|x,y,w,h|flags`, in points. Accessibility reads work on simulators only.
Containers without a label, an id or an action are left out; `apogee-qa tree idb --all` prints
every node, for a control that is missing from the rows.

tvOS: the tree read failed in several idb versions (`describe-all` reported "no active integrated
display"; facebook/idb issue 981). Until a run shows it works, try it once; on an error take one
screenshot per step and read focus from the picture. This is the stated exception to the
screenshot rule.

## Act

iOS, per idb's documentation; flags beyond these: to confirm at first use.

- Tap: `idb ui tap <x> <y> --udid {device}`, at the centre of a row's frame, in points, not pixels.
- Text: `idb ui text '<text>' --udid {device}`.
- Swipe: `idb ui swipe <x1> <y1> <x2> <y2> --udid {device}`.
- Key: `idb ui key <HID usage code> --udid {device}`.
- Hardware button: `idb ui button HOME --udid {device}`; also `LOCK`, `SIDE_BUTTON`, `SIRI`.

tvOS has no touch.

- Remote: `idb ui remote <action> --udid {device}`, with `up`, `down`, `left`, `right`, `select`,
  `menu`, … (exact action names: to confirm at first use).
- Long press: `idb ui key` and `idb ui button` take `--duration` (to confirm at first use).

### tvOS reachability walk

The same idea as on Android TV, with remote presses and screenshots.

1. Screenshot the first screen; note the focused element.
2. Press `up`, `down`, `left`, `right`, each followed by a screenshot; note where focus went.
3. Findings: an element that cannot be reached by focus (`unreachable`); `menu` that does not leave
   the screen or loops (`navigation`); primary content outside the safe area, which is 60 pt top
   and bottom, 80 pt left and right (`overflow`). Apple: every element must be reachable by focus.

## Screenshot

`xcrun simctl io {device} screenshot <artefact-dir>/<id>.png`. Only on a finding or a case step
that asks for one, except tvOS (see Observe).

## Logs and crashes

- Live log, for a bounded time: `xcrun simctl spawn {device} log stream --predicate 'process == "<AppName>"'`
  (to confirm at first use; wrap it in `timeout` or read a fixed number of lines).
- Crash reports: `~/Library/Logs/DiagnosticReports/`, files named after the app.
- A crash also shows as the app leaving the foreground: the tree becomes the home screen.

## Profiles on this platform

Commands to confirm at first use unless stated. Every setting a profile changes is restored at the
end of the tour.

| Profile | Set | Restore |
|---|---|---|
| `dark` | `xcrun simctl ui {device} appearance dark` (in the local `simctl ui` help) | `… appearance light` |
| `high-contrast` | `xcrun simctl ui {device} increase_contrast enabled` (in the local help) | `… increase_contrast disabled` |
| `large-text` | `xcrun simctl ui {device} content_size accessibility-extra-large` (in the local help; without an argument it prints the current size: read it first) | `… content_size <the size read before>` |
| `narrow-screen` | the lead runs the tour on the smallest simulator the app supports | none |
| `first-run` | `xcrun simctl privacy {device} reset all <bundle-id>`, then the lead reinstalls; or `simctl erase` of a dedicated simulator | none |
| `dpad-only` | the only mode on tvOS | none |
| `impatient` | doubled taps, `idb ui button HOME` mid-flow, relaunch | none |
| `hostile-input` | strings through `idb ui text` | none |

Settings a tour may need besides the profile: permissions,
`xcrun simctl privacy {device} grant|revoke|reset <service> <bundle-id>`; location,
`xcrun simctl location {device} …`, restored with `… clear`.

NOT COVERED unless the first run finds a way: `reduced-motion` and VoiceOver (no `simctl ui`
option); `offline` (no `simctl` switch; use the project's own network-conditioning hook if it has
one, named in the config).

`simctl erase`: a dedicated simulator only, never the developer's everyday one (the config names it).

## Clean state

Soft reset: `xcrun simctl terminate {device} <bundle-id>`, then launch again. A data reset needs a
reinstall by the lead, or the app's own debug reset named in the config.

## Parallel runs

One tester per simulator. Several simulators run in parallel, each addressed by its UDID.

## Known failures

- tvOS tree read: see Observe.
- `idb` needs its companion running for the target; without it every `idb` command fails. Report
  `NOT COVERED: idb companion` rather than starting services.
- Coordinates are points, not screenshot pixels.
- A tree read right after an action can be stale: read again.

## Codify target

XCUITest in the project's UI test bundle (XCTest; `XCUIRemote` presses on tvOS). Run one test with
`xcodebuild test -scheme <S> -destination 'platform=iOS Simulator,id={device}' -only-testing:<Target>/<Class>/<method>`
(to confirm the exact form against the project's scheme). A logic bug goes to a unit test first.
Snapshot tests only if the project already has them. Maestro does not support tvOS.

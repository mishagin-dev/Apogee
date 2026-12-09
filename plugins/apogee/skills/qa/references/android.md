# Driver: Android phone and TV (`adb`)

Not yet run against a device (written 2026-12-09 from documentation); the first run is the trial:
correct this file from what it shows.

Commands marked "to confirm at first use" have no primary source read yet. When one fails, note
the failure and the working form in the run's driver notes.

## Requirements

- Android SDK platform-tools (`adb`), an emulator or device booted with the app installed.
- The tester never installs SDK components, creates AVDs or installs the app. Anything missing:
  report `NOT COVERED: <what is missing>` and stop; the skill's owner decides about installs.
- Every command names the device: `adb -s {device} …`, where `{device}` is a serial such as
  `emulator-5554` (`adb devices` lists them).

## Start and reach the app

- Launch: `adb -s {device} shell am start -n <package>/<activity>`.
- Deep link: `adb -s {device} shell am start -a android.intent.action.VIEW -d <uri>` (the `-d`
  form: to confirm at first use).
- Current screen: `adb -s {device} shell dumpsys activity activities | grep -i resumed` (to
  confirm at first use).

## Observe

1. `adb -s {device} shell rm -f /sdcard/qa-dump.xml`
2. `adb -s {device} shell uiautomator dump /sdcard/qa-dump.xml`
3. `adb -s {device} exec-out cat /sdcard/qa-dump.xml | apogee-qa tree android`

- Rows are `n|role|label|id|x,y,w,h|flags`. Act on a row by its number, label or id. Containers
  without a label, an id or an action are left out; `apogee-qa tree android --all` prints every
  node, for a control that is missing from the rows.
- The dumper waits for the UI to go idle (up to 10 s) and prints `ERROR: could not get idle state.`
  on animated screens. It can also exit 0 without writing the file, which is why step 1 deletes
  the old one. On `ERROR:` from `apogee-qa tree`, repeat the three steps, up to three times; then
  take a screenshot, read the screen from it, and say so in the result.
- `uiautomator dump --compressed` gives a shorter layout.
- `focused` and `selected` in the flags are how focus is read on TV.
- Jetpack Compose nodes show only through text and content description unless the app sets
  `testTagsAsResourceId`. Ids are then empty and labels are the locators.

## Act

All to confirm at first use. Coordinates are the centre of a row's bounds: `x + w/2`, `y + h/2`.

- Tap: `adb -s {device} shell input tap <x> <y>`.
- Text: `adb -s {device} shell input text '<text>'`; a space is `%s`. Non-ASCII is unreliable (see
  Known failures); hostile-input strings must be ones the shell command can carry.
- Swipe: `adb -s {device} shell input swipe <x1> <y1> <x2> <y2> [ms]`.
- Keys: `adb -s {device} shell input keyevent KEYCODE_BACK`; also `KEYCODE_HOME`, `KEYCODE_ENTER`, `KEYCODE_APP_SWITCH`.
- Long press: `adb -s {device} shell input keyevent --longpress <KEYCODE>`.
- TV: D-pad keys only: `KEYCODE_DPAD_UP`, `KEYCODE_DPAD_DOWN`, `KEYCODE_DPAD_LEFT`,
  `KEYCODE_DPAD_RIGHT`, `KEYCODE_DPAD_CENTER`, `KEYCODE_BACK`, `KEYCODE_MEDIA_PLAY_PAUSE`. Never
  `input tap`: a TV has no pointer.

### TV reachability walk

A mechanical walk on a TV device (Android TV app quality guidelines TV-DP, TV-DB, TV-OV; TV navigation guide).

1. Dump the first screen and record the focused row.
2. Press each D-pad direction in turn; re-dump after each press and record the focused row.
3. Findings (class `unreachable` unless stated):
   - no row is focused after a press;
   - a visible `clickable` row is never focused during the walk;
   - BACK does not leave the screen, or loops between two screens (`navigation`);
   - a labelled row's bounds touch the screen edge: cut off (`overflow`).

## Screenshot

`adb -s {device} exec-out screencap -p > <artefact-dir>/<id>.png`. Confirmed. Only on a finding, a
case step that asks for one, or the idle-state fallback.

## Logs and crashes

- Crash buffer: `adb -s {device} logcat -b crash -d`. Confirmed.
- Clear before a tour: `adb -s {device} logcat -c` (to confirm at first use).
- The app's own lines: `adb -s {device} logcat -d --pid=$(adb -s {device} shell pidof <package>)`
  (to confirm at first use).
- An ANR or crash dialog shows in the tree as a system dialog: a `crash` finding with the dialog's
  row and the crash buffer as evidence.

## Profiles on this platform

All commands to confirm at first use. Every setting a profile changes is restored at the end of
the tour, also when the tour stops early; read the old value first where a `get` exists.

| Profile | Set | Restore |
|---|---|---|
| `dark` | `adb -s {device} shell cmd uimode night yes` | `… night no` |
| `large-text` | `adb -s {device} shell settings put system font_scale 1.3` | `… font_scale 1.0` |
| `offline` | `adb -s {device} shell svc wifi disable`, `… svc data disable` | `… svc wifi enable`, `… svc data enable` |
| `first-run` | `adb -s {device} shell pm clear <package>`, then `… pm revoke <package> <permission>` per permission | none: the state is the point |
| `narrow-screen` | `adb -s {device} shell wm size <W>x<H>` and `… wm density <dpi>` | `… wm size reset`, `… wm density reset` |
| `dpad-only` (TV) | keys from Act, no taps | none |
| `impatient` | doubled taps, BACK mid-flow | none |
| `hostile-input` | strings through `input text` | none |

NOT COVERED: `high-contrast` and `reduced-motion` (no command read from a primary source yet).

## Clean state

`adb -s {device} shell pm clear <package>` (to confirm at first use), then start the app.

## Parallel runs

One tester per device. Several emulators run in parallel, each addressed by its serial. Confirmed.

## Known failures

- `ERROR: could not get idle state.` on animated screens: retry, then the screenshot fallback.
- Empty ids under Compose: use labels.
- `input text` and non-ASCII: unreliable. Do not report a mangled non-ASCII value as `data-loss`;
  note it as a driver limit.
- A dump taken mid-transition is stale: re-dump after every action.

## Codify target

The project's instrumented tests: Espresso, Compose UI test (`createComposeRule`), `UiDevice`
D-pad presses on TV. Run one test with
`adb shell am instrument -w -e class <pkg.Class>#<method> <test-pkg>/androidx.test.runner.AndroidJUnitRunner`
or the project's Gradle task. Where the bug is in logic, a lower layer first: a JVM unit test,
Robolectric, or a screenshot test, if the project already has them. Maestro flows only when the
project already uses Maestro.

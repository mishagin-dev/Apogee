# Profiles: who the tester is

A profile is a way of using the app that changes **what commands the tester runs or what
environment the app runs in**. That is the whole test of a profile: if it would only change the
tester's tone, it is not one. No profile asks the tester to imagine a condition it cannot
observe: a model reading an accessibility tree does not experience dyslexia or hearing loss, and
findings written from such role-play cannot be checked.

The driver reference of each platform says how a profile's setting is applied and restored
there; a profile a platform cannot apply is `NOT COVERED` on it, not approximated.

## Environment profiles

| Profile | What changes | Looks for | Platforms |
|---|---|---|---|
| `narrow-screen` | the smallest supported viewport, device or window; on web also 200% zoom (half the viewport width) | overflow, cut-off controls, content that needs sideways scrolling | web, android, ios, macos |
| `large-text` | the system's larger text size | clipped or overlapping text, controls pushed off screen | android, ios |
| `dark` | dark appearance | controls that disappear, unreadable states | web, android, ios, tvos |
| `high-contrast` | forced colours or increased contrast | information carried by colour alone, lost focus marks | web, ios, tvos |
| `reduced-motion` | the reduced-motion preference | flows that wait for an animation that never runs | web |
| `offline` | the network is cut mid-flow, then restored | lost input, endless spinners, actions that silently fail, no recovery | web, android |
| `first-run` | clean state, no saved sign-in, permissions denied | empty states that crash, onboarding dead ends, flows that assume a permission | all |
| `unprivileged` | the least-privileged role of the config | controls shown but refused, data of other roles visible, direct links past a check | web, native with roles |

## Input profiles

| Profile | How the tester acts | Looks for | Platforms |
|---|---|---|---|
| `keyboard-only` | no pointer: Tab, Shift+Tab, arrows, Enter, Space, Escape | unreachable controls, focus traps, no visible focus, wrong focus order | web, macos |
| `dpad-only` | the only input on TV: four directions, select, back, play/pause | the same, plus Back that loops or exits wrongly, no item in focus | tvos, android-tv |
| `impatient` | doubles every submit, repeats actions before the response, goes Back and Forward mid-flow, reloads during saves | doubled orders, lost or duplicated state, forms cleared by Back | all |
| `hostile-input` | boundary and malformed values in every field and argument: empty, very long, leading and trailing spaces, unicode and right-to-left text, markup and script strings, quotes and separators, paths with dashes and dots | crashes, unhandled errors, markup rendered instead of shown as text, 5xx on bad input | all |
| `novice` | reads nothing ahead: takes the first visible control, leaves optional fields empty, submits early | missing validation, errors without a way forward, defaults that fail | all |
| `expert` | shortcuts, deep links, bulk actions, the longest valid path, several tabs or instances | state that leaks between tabs, deep links past required steps | web, cli |

Markup strings in `hostile-input` are for the project's own local app only, to see whether input
is rendered as text; never aimed at another system.

## Choosing

- A profile is paired with one tour ([tours.md](tours.md)); the pair is what a tester runs.
- `explore quick` takes three pairs: the highest-risk area of the cases under `hostile-input` or
  `impatient`, one environment profile the project's users depend on (`narrow-screen` for a
  public site, `dpad-only` on TV), and `first-run`.
- `explore full` runs every profile the platform can apply, each once.
- Two profiles are never combined in one tester: a failure must point at one cause.

## Sources

The accessibility profiles follow the list of user needs in the GOV.UK accessibility personas
(alphagov/accessibility-personas; documentation under the Open Government Licence v3.0), reduced
here to the settings and inputs a tester can apply and measure. The personas themselves are not
reproduced or played.

# Verifying a screen against its frame

Two tiers. Tier 1 is fast and runs at the end of every `build`, as part of the unit's own
checks. Tier 2 starts the app and runs on request, and in the finish's tests of the change
(`apogee:review-work` step 1, for each screen in the map the branch changed; RULES.md "Test
your own work": slow checks run once per branch).

## Tier 1: structure, tokens, previews

1. **Every node accounted for.** Walk the snapshot's `frame.json`: each visible node maps to
   something in the diff (a component, a layout container, a text, an icon), and each instance of
   a component appears as many times as in the frame. A node left out is a deviation; an element
   in the diff with no node is an addition to justify or remove ([tells.md](tells.md)).
2. **Tokens.** In the diff of view and style files, search for visual literals: colours (hex,
   `rgb(`, `Color(red:`, `Color(0x`), spacing and padding, corner radii, font sizes, shadows. Each
   one must match a literal in the frame (not a variable); otherwise replace it with the mapped
   token, or with the code-only token of the same value the map lists. Not literals for this
   check: layout weights (`weight(1f)`, `flex: 1`), vector path
   coordinates, `0` and hairline `1`, minimum touch targets (44 pt, 48 dp), animation durations
   the platform defines. Then the reverse: framework defaults the map does not name
   (`bg-indigo-500`, `.secondary`, `colorScheme.tertiary`) count as literals.
3. **Previews**, where the project already renders components without the app: SwiftUI
   `#Preview` or snapshot tests (`swift-snapshot-testing`), Compose `@Preview` with Paparazzi or
   Roborazzi, web component tests or Storybook. Render the changed component and compare it with
   the frame's screenshot by eye: layout, hierarchy, colour roles. Where the project has none,
   say so; don't add the tool.

## Tier 2: the running app

A project that already compares screens with design exports (screenshot tests against a
`previews/` directory, a token-parity test) runs those: they are tier 2, and the steps below only
fill what they do not cover.

1. **The design side**: `reference.png` from the snapshot, plus the resolved values
   (`Print(Get(frameId, {depth: 10, resolveVariables: true, resolveInstances: true}))`).
2. **The app side**, at the frame's size, light and dark if the frame has both:
   - web: Playwright at the frame's width; next to the screenshot, read numbers rather than
     pixels: `getBoundingClientRect()` for size and position, `getComputedStyle()` for colour,
     font, radius, spacing of each element the frame names;
   - iOS: `xcrun simctl io booted screenshot <path>` on a simulator of the frame's size;
   - Android: `adb exec-out screencap -p > <path>`, and `adb exec-out uiautomator dump /dev/tty`
     for element bounds.
   Reaching the screen (sign-in, navigation, data) is the project's own test setup; without one,
   report that tier 2 could not reach the screen.
3. **Compare element by element**, by the frame's node names: position and size, colour, type
   (family, size, weight, line height), radius, spacing, which elements are present. Leave out:
   real data in place of placeholders, system chrome (status bar, home indicator, browser UI),
   safe-area insets, font rasterisation and anti-aliasing, scroll position. A pixel-diff
   percentage between a canvas export and a device screenshot measures those, not the build.

## Report

| # | Element (frame node) | Design | App | Severity |
|---|---|---|---|---|
| 1 | `Primary Button` / label | `$text-on-accent`, 15/600 | #FFFFFF, 15/500 | medium |

Severity: **high** a missing or extra element, a wrong colour role, broken layout; **medium** a
value off the token (weight, spacing step, radius); **low** a sub-pixel or rasterisation-level
difference worth a look. List what was not compared and why.

## A token-parity test

When the map lists "token parity: missing", the check to propose: export the variables once
(`Print(GetVariables())` into a tracked JSON next to the token source) and a test that resolves
each variable (following `$alias` references) and compares it with the token the code defines:
on the web, by reading `getComputedStyle` of a probe element styled with `var(--name)`; natively,
by a unit test over the generated colour and dimension constants. Variables whose code value
differs on purpose (a font stack for a font name) are listed in the test as exceptions. Proposing
it is the skill's job; adding it is the owner's call.

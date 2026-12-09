# Codify: findings and key cases become the project's tests

A bug found by exploring is fixed once and forgotten unless a test holds the line. `codify`
writes that test in the project's own framework and directory, so it runs wherever the project's
tests already run. It adds no framework, no dependency and no CI step.

## What is codified

- Confirmed findings of a run (`findings/F-<nn>.md` with a `CONFIRMED` replay), the ones the
  user picked or all of them.
- Cases marked key (`1K`, `2K`) in `docs/apogee/qa/cases/`, when they have no test yet.
- Not: unconfirmed findings, `needs judgement` findings without an agreed expected result,
  findings the user declined.

## The lowest layer that reproduces it

Read the code the finding points at before choosing. A bug seen in the browser is usually a bug
in a function.

| The cause is in | Write | Not |
|---|---|---|
| a pure rule: parsing, validation, a calculation, a state machine | a unit test of that function | a browser test that types into a form |
| the contract between layers: an endpoint, a query, a serialiser, a command's exit status | an integration or API test; for a CLI, a process-level test | a full UI journey |
| a component's own behaviour: a disabled state, a focus order, a cleared field | a component or view test | an end-to-end test through sign-in |
| the wiring only the running app shows: routing, navigation, focus across screens, the build | one UI or end-to-end test, as short as the steps allow | several tests of the same journey |

A UI test starts as close to the failure as the app allows (a deep link, a seeded state), uses
the same locators as the finding's steps (role and name, label, test id; never a position or a
generated class), and asserts one thing.

## Targets by platform

Use what the project has; the list says what to look for, not what to add.

| Platform | Unit and integration | UI layer |
|---|---|---|
| web | the project's runner (Vitest, Jest, pytest, …) | its Playwright or other browser suite; the finding's `pw` steps translate one to one |
| cli | the language's test runner; in Rust `assert_cmd`, `trycmd` or `snapbox`, snapshots, property tests where the input space is the bug; `bats` for shell | — |
| android, android-tv | JVM unit tests; Robolectric or screenshot tests where present | instrumented tests: Espresso, Compose UI test, `UiDevice` D-pad presses on TV |
| ios, tvos, macos | XCTest unit tests; snapshot tests where present | XCUITest in the project's UI test bundle (`XCUIRemote` on tvOS) |

A layer the project lacks (no UI test bundle, no browser suite): write the test at the layer
below if the bug can be held there; otherwise name the missing framework, what it would cost to
add, and leave the finding uncodified. Adding it is the owner's decision.

## Red first

1. Write the test from the finding's expected result, not from the current behaviour.
2. Run only that test, through `apogee:test-runner`. It must **fail**, and for the finding's
   reason. A test that passes against the bug tests something else: rewrite it.
3. Leave it failing only if the bug is being fixed on this branch. Otherwise mark it as an
   expected failure in the framework's own way (`test.fail`, `XCTExpectFailure`, `@Ignore` with
   the reason, `#[ignore]`), with the finding's number and, in a beads project, the issue id, so
   the suite stays green and the mark is removed by the fix.
4. A key case that passes today is simply a passing test; say so in the report.

## Where it goes

- The test file sits where the project's tests of that layer sit, named after what it protects
  (`checkout-keeps-address.spec.ts`), never after the QA run. A comment is needed only for what
  the code cannot say; the finding number goes in the test's name or its expected-failure mark.
- The project's Testing section in `CLAUDE.md` is left alone when its commands already pick the
  new file up. Only when no command covers that layer, propose the line to add and let the
  owner agree.
- Fixtures and seeded data follow the project's existing fixtures; no credentials in test code.
- Commit the tests through `apogee:git-commit` on the work branch, like any change; a finding is
  fixed through `/apogee:start bugfix <slug>`, with its test.

## Report

Per finding or case: the test file and name, the layer and why that layer, the state (failing
for the finding's reason, expected-failure with its mark, or passing), and what was left
uncodified with the reason.

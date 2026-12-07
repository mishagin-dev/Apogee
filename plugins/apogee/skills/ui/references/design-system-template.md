# Template: docs/apogee/design/design-system.md

`setup` writes the project's map from this template. Local to the machine (`docs/apogee/` is
kept out of git), so it may name local paths. Fill each section from what the design and the code
have; leave a section out rather than inventing it, and mark open points `[OWNER: ...]`.

````markdown
# Design system map

How this product's Pencil designs become code. Read before any UI change.

## Design files

| File | Covers | Pages or frames that are drafts |
|---|---|---|
| <path/to/mobile.pen> | <phone app, all brands> | <"Explorations" page> |

## Screens

| Frame (node id) | Screen in code | Front end |
|---|---|---|
| <Home (aB3xK)> | <HomeView.swift> | <iOS> |

## Tokens

One row per variable. A column per front end with the token that carries the same meaning; an
empty cell is a gap.

| Variable | Themes | Web | iOS | Android | Note |
|---|---|---|---|---|---|
| <$accent> | <light / dark> | <--accent> | <Color.accent> | <AppTheme.colors.accent> | |

Gaps: <variables with no token, and what was decided>.

Code-only tokens (no variable in the design; `build` maps the frame's literal values onto them):

| Token | Value | Front end |
|---|---|---|
| <--space-4> | <16px> | <web> |

Layout: <frames use auto layout / are positioned absolutely: spacing comes from positions>.
Design notes: <where designers write behaviour: comments, text beside the frames>.

## Components

| Pen component | Web | iOS | Android |
|---|---|---|---|
| <Primary Button> | <Button variant="primary"> | <PrimaryButton> | <PrimaryButton()> |

## State policy

What a screen does where its frame draws nothing. `build` follows this and asks only about states
it does not cover.

| State | Rule |
|---|---|
| Pressed / hover | <opacity token or the platform's default> |
| Focus | <focus ring token; web and TV> |
| Disabled | <disabled tokens> |
| Loading | <skeleton from the drawn layout / spinner in place of the action> |
| Empty | <the drawn empty-state frame, else text only, no illustration> |
| Error | <inline under the field / banner frame> |
| Dark theme | <from the variables' dark values; frames are drawn in light> |
| Long text | <wraps to two lines, then truncates; never shrinks the font> |

## Checks

| Check | How it runs | Status |
|---|---|---|
| Token parity (variables vs code tokens) | <test path> | <in place / missing> |
| Component or preview snapshots | <...> | <...> |
| Screenshots against frames | <...> | <...> |
````

---
name: ui
description: "Build and check app screens against the project's design, so the result matches the design instead of looking generated: implement a Pencil (.pen) frame in the project's own components and tokens (web, SwiftUI, Compose), verify the result against the frame, audit a screen for AI-look additions without redesigning it, and set up the project's design-system map. Load it without being asked before any change to a screen, component or style, including UI a feature or a fix adds on the way. Not for drawing designs in Pencil."
argument-hint: "[setup | build <frame> | verify <frame> | audit <screen>] [what]"
---

# UI

The owner designs; the agent builds what is drawn. A screen looks generated when the agent adds
what the design does not have (badges, glows, emoji icons, extra hints, decorative motion),
swaps the project's tokens for literals or framework defaults, or ships without comparing the
result with the frame. This skill prevents those three things; it never chooses an aesthetic.

**Context from user:** $ARGUMENTS

## The project's files

- `docs/apogee/design/design-system.md`: where the .pen files are, which frame is which screen,
  how each Pen variable maps to a token in each front end, the default state policy, the checks
  the project runs. Local to this machine; in a zone or linked worktree it is not there: read it
  from the main checkout by absolute path (`git rev-parse --path-format=absolute
  --git-common-dir`, its parent directory).
- The .pen files the map names, read only through the Pencil MCP server.

Read the map before every mode except `setup`. No map: run `setup` first; for a small change with
no frame, go on with [tells.md](references/tells.md) and the code's existing tokens, and say in
the report that the project has no map.

## Pick the mode

| The task | Mode | Reference |
|---|---|---|
| No map yet, or the design system changed | `setup` | [pencil.md](references/pencil.md), [design-system-template.md](references/design-system-template.md) |
| Implement a frame, or change a screen that has one | `build <frame>` | [pencil.md](references/pencil.md), [tells.md](references/tells.md), [verify.md](references/verify.md) |
| Compare a built screen with its frame | `verify <frame>` | [verify.md](references/verify.md) |
| A screen without a frame, or one that drifted | `audit <screen>` | [tells.md](references/tells.md) |
| A UI change with no frame (a banner, an empty state a fix adds) | no mode | the map's tokens and state policy, [tells.md](references/tells.md) |

Without a mode, infer it from the task. Read a reference when its mode starts, not before.

## Pencil MCP

Only the main session calls the Pencil server: the app shows one document at a time to all
callers, and `execute` runs writes as well as reads. Read-only here: [pencil.md](references/pencil.md)
lists the calls allowed and the ones never made. Before the first call, `read_skill()`, the files
it marks as required (`pen-schema.md`, `execute.md`) and its guide for code (`guide/code.md`, plus
`guide/tailwind.md` on a Tailwind project): what
the live server says wins over this skill's reference where the two differ on tool names or
calls. Its guide covers component extraction; this skill adds the rest.

## setup

1. **Find what exists.** The .pen files (`get_app_state` lists the open ones; ask the owner for
   the others), each front end's token source (CSS variables, Tailwind theme, Swift asset catalog
   or `Color` extension, Compose theme), its component library, and the checks that already
   compare code with the design (token tests, screenshot tests).
2. **Read the design system** through `execute`: `GetVariables()` with themes, the reusable
   components, the pages and their top-level frames ([pencil.md](references/pencil.md)).
3. **Map** each variable to the token of each front end with the same meaning; mark the ones
   with no token. Tokens with no variable (spacing scales, durations, hover shades are often
   code-only) get their own list in the map: `build` uses them for the frame's literal values.
   Read the frame's layout mode too: an absolutely positioned design gives spacing as positions,
   not `gap` or `padding`.
4. **Ask the owner** through `AskUserQuestion` (up to four questions per call, the most used
   first) what the files cannot settle: a mismatch between a variable and its token (which side is
   right), the default for each state the frames do not draw (pressed, hover, focus, disabled,
   loading, empty, error, dark theme, long text), the frames that are drafts. Unattended: write the
   inferred answer with `[OWNER: confirm]`.
5. **Write the map** from [design-system-template.md](references/design-system-template.md) and
   add its line to `docs/apogee/README.md`. Missing checks (a token-parity test, screenshot
   tests) are named in it; adding a tool or a dev dependency is the owner's decision.

## build

1. **Snapshot the frame** ([pencil.md](references/pencil.md) "Snapshot"): confirm the document
   with `get_app_state`, then write to `.scratch/ui-<frame>/` the frame's tree and the variables
   (`frame.json`, or one file per section), its picture (`reference.png`) and the design notes
   (`notes.md`). Later steps and workers read the snapshot, not the canvas.
2. **Plan before code.** List each node of the frame with the code it becomes: an existing
   component (search the code first), a new one, or plain layout; and each value with its token
   from the map. A value with no token, a component that is not in the code, a state the frame and
   the policy do not cover, a design note that is unclear, and visible copy that differs from the
   glossary are questions for the
   owner through `AskUserQuestion`, asked together before writing code. Never Plan Mode for this:
   leaving it runs the plan-approval hook.
3. **Build** in the project's framework and components. Values come from tokens only: no colour,
   spacing, radius, font size or shadow literal, and no framework default that bypasses the map
   (`bg-indigo-500`, `.foregroundStyle(.secondary)`, `MaterialTheme.colorScheme.tertiary`) unless
   the map names it. A literal value in the frame whose value a code token has takes that token:
   designs often carry no spacing variables and place elements by position, while the code has a
   spacing scale. A literal is kept only where the frame holds a literal and no token matches it;
   note each one. Nothing beyond the frame: [tells.md](references/tells.md) lists what
   agents add on their own.
4. **States** the frame does not draw follow the map's state policy; a new domain state the policy
   does not cover was asked in step 2.
5. **Text.** The frame sets the visible copy and its hierarchy; `apogee:texts` adds what the frame
   does not show: catalog keys, accessible names, plurals, locales. Load it before the first
   string.
6. **Fast verify** ([verify.md](references/verify.md) tier 1) before reporting.

## verify

[verify.md](references/verify.md): tier 1 (structure, tokens, previews) is fast and runs at the
end of every `build`; tier 2 (the running app against the frame's screenshot) runs on request,
and in the finish: `apogee:review-work` step 1 runs it for each screen in the map the branch
changed. The report is the deviation table there.

## audit

For a screen with no frame, or one that drifted from it. [tells.md](references/tells.md) for the
platform: remove what is decoration without a purpose, move near-miss values to the nearest
token. Never change the palette, the type families, the layout structure or the order of
sections; removing a container that carries layout is asked first. A tell found in the .pen
itself goes into the report; a comment on the canvas (`comments`) only after the owner agrees.

## In lead mode

Workers have no Skill tool and do not call the Pencil server. The lead takes the snapshot (build
step 1), asks the step 2 questions, and names in each UI unit's brief:

- `.scratch/ui-<frame>/` (`frame.json`, `reference.png`, `notes.md`) and the plan from step 2;
- the map, by absolute path in the main checkout;
- `${CLAUDE_PLUGIN_ROOT}/skills/ui/references/tells.md` and `verify.md` (tier 1);
- the `apogee:texts` files its "In lead mode" lists, when the unit writes text.

When verifying the unit, the lead runs tier 1 itself and reads the view diff against the
snapshot.

## Report

- What was built or changed, by frame and file.
- Each literal kept and why (the frame holds a literal); tokens missing from the map.
- States implemented from the policy, and the questions the owner answered.
- Verify: tier run, deviations by severity, what was not compared and why.
- Tells removed (`audit`) or found in the design.

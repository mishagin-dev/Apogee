---
name: prime
description: "Load core project context (docs/apogee/ai-context); --deploy also loads deployment-infrastructure.md."
argument-hint: "[--deploy] [task]"
---

# Prime Command

Load core context for the project.

**Usage:** `/apogee:prime [--deploy] [task]`

## Routing

`--deploy` anywhere in `$ARGUMENTS` (any case) sets deploy mode; the remaining words are the task.
`deployment-infrastructure.md` is large operational reference, read only in deploy mode;
`progress.md` is read only when no task is given. The paths below are plain text, not
`@`-references, because the harness would expand an `@`-mention unconditionally.

## Files to load (parallel — single message, multiple Read calls)

0. `docs/apogee/README.md` — the index of the working memory (which optional directories and
   files exist: domain notes, design system, research, prompts). Small; always load it. If it is
   still the scaffold stub, that only means nothing beyond `ai-context/` exists yet.
1. `docs/apogee/ai-context/spec.md`
2. `docs/apogee/ai-context/project-structure.md`
3. *(only if no task was given in `$ARGUMENTS`)* `docs/apogee/ai-context/progress.md`
4. *(only if `deploy_mode`)* `docs/apogee/ai-context/deployment-infrastructure.md`
5. *(only if `docs/apogee/roadmap/` holds `roadmap.md` or `roadmap-<track>.md`)* not a Read: in
   the same message, one Bash call per file,
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py" status docs/apogee/roadmap`
   with `--track <track>` for `roadmap-<track>.md`. Its one line is the plan: the current
   milestone, its target, days left, what is open. The roadmap files themselves are not read here;
   `/apogee:roadmap` reads them when the plan is the task.

**If a core doc is missing or still a scaffold stub** (it carries the `apogee:scaffold-stub` sentinel — `setup.sh` creates these placeholders), it isn't fatal — the project isn't initialized yet. **Do not load a stub as real context** (it's generic placeholder text): note which docs are absent or stub-only and suggest running `/apogee:init` to research the codebase and fill them, then continue with whatever real context is available.

## Response

After reading, briefly confirm:
- What this project is
- Current status and recent progress, immediate priorities or blockers — *only if `progress.md`
  was actually loaded (i.e. no task was given); don't claim to know this when it wasn't read*
- The roadmap line of each track, verbatim, when there is a roadmap: what comes next is there,
  not in `progress.md`
- Whether `--deploy` was active (or note it was skipped if the user might want infra context)
- Anything from the `docs/apogee/README.md` index that is relevant to the task (a domain note, the
  design system), so the user knows it was seen
- A handoff from a previous session, if the session-start hook injected one (it then moves
  `docs/apogee/handoffs/<stem>.md` to `<stem>.picked-up.md`) or the user picked one from its
  list: its task and Next step, which become the task unless the user gave another

Then process the user's request: $ARGUMENTS

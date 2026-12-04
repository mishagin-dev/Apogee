---
name: update-docs
description: Update project documentation after code changes. Maintains the 4 core docs/apogee files (spec, project-structure, progress, deployment-infrastructure) and CLAUDE.md. Run by /apogee:finish (and /apogee:run-plan) at the end of a unit of work, and by /apogee:init for initial creation; standalone only when the user asks. Skips small changes (see When to Skip).
argument-hint: "[base branch, default: develop] [note: decisions taken, blockers left]"
user-invocable: true
context: fork
model: sonnet
effort: high
background: false
---

# Update Docs — Documentation Maintenance

Keep project documentation synchronized with the current state of the code. Updates the core `docs/apogee/ai-context/` files and `CLAUDE.md` as needed.

## Core Documentation Principle

**Document current "is" state only — never reference legacy implementations or what changed.**

- Write as if the documentation is being read for the first time
- No "previously", "was changed from", "used to be", or "improved" language
- No migration notes or upgrade paths within the docs themselves
- If something was removed, remove it from docs — don't leave a "removed X" note

**Compress aggressively — the default for every line is DELETE.** A line earns its place only when
it encodes something an agent cannot derive from the code, the git log, or another core doc. Every
run prunes as much as it adds.

**Two memories, two owners.** `docs/apogee/` is project state for *any* agent that primes on it.
Claude Code's auto-memory (`.claude/memory/`) is *this* agent's own lessons and preferences. Don't
copy one into the other: a fact about the project goes here, a lesson about how to work with the
user goes to memory.

## When to Skip

Do NOT run this skill for:
- Bug fixes that don't change architecture or capabilities
- Small refactors (rename, extract method) that don't change behavior
- UI tweaks or styling changes
- Single file additions that don't affect project structure
- Performance optimizations without API changes
- Comment or documentation-only changes

## What NOT to Document

Claude Code can read files and grep code. Only document what **cannot be inferred from the code itself**:

| Don't document | Why | Instead |
|----------------|-----|---------|
| Standard language conventions | Claude already knows them | Only project-specific deviations |
| Response JSON examples | Claude reads actual source files | Request contract + error codes only |
| File-by-file descriptions | Claude can Glob and Read | Only non-obvious file purposes |
| Completed checklist items | Done = in git history | Remove from progress.md |
| ASCII art diagrams | Many lines, low value | Use compact tables |

**Density test:** Before adding content, ask: "Could Claude figure this out by reading the code?" If yes, don't document it.

## Process

### Step 1: Analyze What Changed

This skill runs as a separate agent: it sees the repository, not the conversation that called it.
Arguments: `$ARGUMENTS`. The first token, if it names a branch, is the base; the rest is the
caller's note on the decisions taken and the blockers left, which the diff cannot show. Use the
note for `progress.md` and `CLAUDE.md`; never invent rationale it does not give. In a beads project
(`.beads/` at the root), also read the epic linked to the branch (`br list --json`, its
`external_ref`) for the same purpose.

Base = the first argument if given; else `git config gitflow.branch.develop`; else `develop` if it
exists; else the merge-base with the default branch. Check what the branch changed, committed or
not:

```bash
git diff --stat <base>...HEAD
git log --oneline <base>..HEAD
git status --short
```

Identify what categories of change occurred:
- **New feature or capability** → update `spec.md`, possibly `progress.md`
- **New files or directories** → update `project-structure.md`
- **Deployment or infrastructure change** → update `deployment-infrastructure.md`
- **Milestone completed or status change** → update `progress.md`
- **New architecture decision or project rule** → update `CLAUDE.md`

### Step 2: Update Relevant Files

Only update files where the change is meaningful. The 4 core files and their ownership:

| File | What It Owns | Update When |
|------|-------------|-------------|
| `docs/apogee/ai-context/spec.md` | What the product does — features, API contracts, data flows | New feature, API change, behavior change |
| `docs/apogee/ai-context/project-structure.md` | File tree, tech stack, directory organization | New files/dirs, dependency changes, tech stack change |
| `docs/apogee/ai-context/progress.md` | What's done, what's next, blockers | Phase completed, new work started, status change |
| `docs/apogee/ai-context/deployment-infrastructure.md` | Hosting, accounts, secrets, CI/CD | Infrastructure change, new service, new secret |
| `CLAUDE.md` | This project's facts, decisions and own rules/exceptions (never Apogee's general rules) | New project rule, new decision, changed constraint |

### Step 3: Apply the Single Source of Truth Rule

Each fact lives in exactly ONE file. If you find the same information in multiple files, keep it in the primary owner and remove it from the others.

Examples:
- API endpoint details → `spec.md` (not CLAUDE.md)
- File naming conventions → `CLAUDE.md` (not project-structure.md)
- Deployment URLs → `deployment-infrastructure.md` (not spec.md)

### Step 4: Keep Docs Lean

Only document non-obvious complexity that can't be inferred from reading the code:
- Architecture decisions and their rationale
- Non-obvious constraints (e.g., "audio must never be stored")
- Cross-cutting concerns that span multiple files
- External service configurations

Do NOT document:
- What a function does (the code shows this)
- Standard framework patterns (the framework docs cover this)
- Obvious file purposes (e.g., "utils.ts contains utility functions")

### Step 5: Create Missing Files

A core doc is **missing** when it does not exist **or** still carries the `apogee:scaffold-stub` sentinel (`setup.sh` scaffolds these template stubs — placeholders, not real docs). For each missing doc — absent or an untouched stub — write it from scratch from the current codebase state (analyze code, tech stack, structure) and **drop the sentinel** when filling a stub. Don't "refine" a stub: its content is generic template guidance, not project context.

## Doc-Specific Rules

**progress.md:**
- Use absolute dates, never relative ("March 2026", not "last week")
- When marking items complete, DELETE the item (don't strike through) — the fix is in git history
- Keep completed phase summaries to a single table row (~10 words), not paragraphs
- Remove completed checklist items that have been done for 2+ weeks
- Security items: remove when fixed, keep only open issues

**spec.md:**
- Don't duplicate CLAUDE.md content (architecture decisions, project rules)
- Document request format + error codes + key behaviors — skip response examples
- Reference shared utility files by path, don't reproduce their content

**CLAUDE.md:**
- Project-only. Apogee's general rules and tone live in the plugin (`rules/RULES.md`,
  `rules/SOUL.md`, injected at session start) and are never copied into `CLAUDE.md`; write here
  only this project's facts, decisions and its own rules or exceptions to the toolkit's.
- Only rules that change Claude's behavior — if removing a line wouldn't cause Claude to do anything differently, delete it
- Not a reference doc: no test structure tables, no naming convention tables for standard patterns
- A rule that is clearly general (it would help every project, not just this one) is not written
  anywhere: name it in the report as "candidate for Apogee RULES.md: …" and leave the decision to
  the user, who adds it in the Apogee repository.

### Step 6: Index and hand-off

- `docs/apogee/README.md` is the index `/apogee:prime` reads. Every file under `docs/apogee/`
  other than `README.md` and `ai-context/` (a domain note, a research report, a design file, in
  `domain/`, `research/`, `reports/` or any other directory) has one line there: path, what it
  is, when to read it. Add the line for any that lacks one; a file without an index line is
  invisible to the next session. A directory of like files may share one line.
- Human-facing docs under `docs/` are not this skill's: `/apogee:finish` and `/apogee:run-plan`
  run `apogee:public-docs update` themselves, and it commits. Don't invoke it from here; if docs
  there declare `sources:`, say so in the report in one line.
- Never stage or commit anything.

## Bloat Check

After updating, silently check `progress.md`:
- Each completed phase row: ~10 words max in "What" column — trim immediately if longer
- No duplication with spec.md — if progress.md restates architecture details, delete and cross-reference
- Dead items: remove completed checklist items done 2+ weeks with no ongoing relevance

**Net-line audit.** These docs are local-only (git-excluded), so git cannot measure them: record
`wc -l` of each doc before editing and compare after. If this run added 10 or more lines and
deleted none, stop and re-read what you added: documentation that only grows is
documentation nobody prunes. Find the lines the additions made redundant, or justify to yourself
why none exist, before finishing.

Then check if CLAUDE.md would also benefit from an update based on the changes made.

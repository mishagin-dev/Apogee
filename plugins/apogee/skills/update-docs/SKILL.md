---
name: update-docs
description: Update project documentation after code changes. Maintains the 4 core docs/apogee files (spec, project-structure, progress, deployment-infrastructure) and the CLAUDE.md files, root and nested, removing what the change made false. Run by /apogee:finish (and /apogee:run-plan) at the end of a unit of work, and by /apogee:init for initial creation; standalone only when the user asks. Skips small changes (see When to Skip).
argument-hint: "[base branch, default: develop] [note: decisions taken, blockers left]"
user-invocable: true
context: fork
model: sonnet
effort: high
background: false
---

# Update Docs — Documentation Maintenance

Keep project documentation synchronized with the current state of the code. Updates the core `docs/apogee/ai-context/` files and the `CLAUDE.md` files, root and nested, as needed.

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

Whatever the list says, a branch that deleted or renamed a file or a directory
(`git diff --name-status --diff-filter=DR <base>...HEAD` prints a line) is not skipped: the docs
may still name what is gone. Run it for Step 3 alone, and say so in the note.

## What NOT to Document

Claude Code can read files and grep code. Only document what **cannot be inferred from the code itself**:

| Don't document | Why | Instead |
|----------------|-----|---------|
| Standard language conventions | Claude already knows them | Only project-specific deviations |
| Response JSON examples | Claude reads actual source files | Request contract + error codes only |
| File-by-file descriptions | Claude can list and read files | Only non-obvious file purposes |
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
| A nested `CLAUDE.md` (a subdirectory's or a submodule's) | The same, for that part of the project only | The branch changed files under its directory |

Nested files are found from the diff: for each changed path, every `CLAUDE.md` in its directory
and the directories above it, up to the root; in a superproject, a submodule the branch moved
counts as changed, with its own range (`git -C <path> diff --stat <its base>...HEAD`). A nested
file that does not exist is not created here.

### Step 3: Remove what the change made false

A doc goes stale without anyone editing it: the line "no crates yet" turns false the day the
first crate lands, in a diff that never touches the line. So read the docs against the diff, not
only the diff against the docs. In the files of Step 2, the root `CLAUDE.md` included:

1. **Names the diff touched.** For each directory, crate, module, command, flag or file the
   branch added, removed or renamed, search the docs for its name and for its parent's
   (`grep -n`). A line that says it does not exist, is planned, or lives elsewhere is rewritten
   to what is true now, or deleted.
2. **Words of stage.** `grep -n -i -E 'not yet|no .* yet|for now|later|deferred|until|todo|planned|temporar|currently|so far|at this stage'`
   in the `CLAUDE.md` files of Step 2. The words only point at lines to read; most hits are
   ordinary rules ("never push until the tests pass") and stay as they are. Only a line that
   describes how far the work has got is acted on, after a check against the code:
   - false now: rewrite it to what is true, or delete it;
   - still true, about the present state ("no Windows build yet"): move it to `progress.md`
     and leave in `CLAUDE.md` only the rule that holds whatever the stage, if there is one;
   - still true, about the plan ("deferred until M3", "h3 later"), in a project with a roadmap:
     the roadmap holds the plan and this skill writes none into `progress.md`. Delete the line
     when the roadmap says the same; otherwise leave it and name it in the report.

   `CLAUDE.md` is not in git in most projects: a line removed here cannot be recovered, so one
   whose kind is unclear is left and named in the report.
3. **Lists and cross-references.** A list of platforms, crates, services or carriers that the
   diff extended is kept in the file that owns it and referred to from the others (Step 4); a
   second copy found on the way is replaced by the reference, not updated. A reference to a section or a file ("see X in `core/CLAUDE.md`")
   is followed once: the target must exist and say it.
4. **Paths.** Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/update-docs/scripts/check-paths.py" --root <checkout>`,
   where `<checkout>` is the one the branch is checked out in (`git rev-parse --show-toplevel`).
   A zone worktree holds the code but not the local-only docs: there add
   `--docs <main checkout>` (the directory above `git rev-parse --path-format=absolute
   --git-common-dir`), and the docs themselves are edited in the main checkout. It lists, as
   `<file>:<line>: <path>`, paths these docs name that are not on disk; "nothing checked" means
   it found no doc, which is a wrong directory, not a clean result. A finding is a claim to
   check, not an order to edit: read the line first.
   - `(exists as <path>)` after it: the thing is there and the doc names it from another
     directory. Leave the line; write the full path only when the hint lists several places and
     the line does not say which is meant.
   - No hint: search for the file name first (`git ls-files '*/<name>'`). Not found: the commit
     that removed it is `git log -1 --format=%h --diff-filter=D -- <path>`, and
     `git show -M --name-status <commit>` shows whether it was renamed (an `R` line with the new
     path) or deleted. Correct the line, or delete it when the thing is gone.
   - A path that is right and simply not here (another machine, a build output, a file the
     project creates later, an example or a placeholder) is left alone.

   It reads every `CLAUDE.md` under the checkout, also ones this project does not own (a
   vendored package, a third-party submodule, a template). Outside the files of Step 2, edit
   only a file git ignores in its repository (`git -C <its directory> check-ignore -q
   CLAUDE.md`): that is the project's own local-only file. A tracked one is somebody's source:
   name the finding in the report and leave the file. The report gives the count fixed and names
   what was left and why.

Rewrite as "Core Documentation Principle" says: the current state, no "was", no note
that something changed. What cannot be settled from the code (two rules that disagree, a decision
the owner took) is not guessed: leave both lines and name them in the report.

### Step 4: Apply the Single Source of Truth Rule

Each fact lives in exactly ONE file. If you find the same information in multiple files, keep it in the primary owner and remove it from the others.

Examples:
- API endpoint details → `spec.md` (not CLAUDE.md)
- File naming conventions → `CLAUDE.md` (not project-structure.md)
- Deployment URLs → `deployment-infrastructure.md` (not spec.md)

### Step 5: Keep Docs Lean

Apply "What NOT to Document" and its density test to every line you add.

### Step 6: Create Missing Files

A core doc is **missing** when it does not exist **or** still carries the `apogee:scaffold-stub` sentinel (`setup.sh` scaffolds these template stubs — placeholders, not real docs). For each missing doc — absent or an untouched stub — write it from scratch from the current codebase state (analyze code, tech stack, structure) and **drop the sentinel** when filling a stub. Don't "refine" a stub: its content is generic template guidance, not project context.

## Doc-Specific Rules

**progress.md:**
- Use absolute dates, never relative ("March 2026", not "last week")
- When marking items complete, DELETE the item (don't strike through) — the fix is in git history
- Keep completed phase summaries to a single table row (~10 words), not paragraphs
- Remove completed checklist items that have been done for 2+ weeks
- Security items: remove when fixed, keep only open issues
- With a roadmap (`docs/apogee/roadmap/roadmap*.md`), the plan lives there: `Next Steps`,
  `Future Phases` and `Deferred Work` hold one line, "See `docs/apogee/roadmap/`", and no plan is
  written into them. What the diff finished is ticked by `/apogee:finish` through the roadmap's
  script, not here. Nothing under `docs/apogee/roadmap/` is edited by this skill, whatever the
  diff says: its criteria are frozen and its dates set once.

**spec.md:**
- Don't duplicate CLAUDE.md content (architecture decisions, project rules)
- Document request format + error codes + key behaviors — skip response examples
- Reference shared utility files by path, don't reproduce their content

**CLAUDE.md:**
- Project-only. Apogee's general rules and tone live in the plugin (`rules/RULES.md`,
  `rules/SOUL.md`, injected at session start) and are never copied into `CLAUDE.md`; write here
  only this project's facts, decisions and its own rules or exceptions to the toolkit's.
- Root and nested alike. A nested file holds only what is true of its own directory; what holds
  for the whole project stays in the root file and is not repeated below it.
- No stage of the work: RULES.md "A rules file holds what stays true", applied in Step 3.
- Only rules that change Claude's behavior — if removing a line wouldn't cause Claude to do anything differently, delete it
- Not a reference doc: no test structure tables, no naming convention tables for standard patterns
- A rule that is clearly general (it would help every project, not just this one) is not written
  anywhere: name it in the report as "candidate for Apogee RULES.md: …" and leave the decision to
  the user, who adds it in the Apogee repository.

### Step 7: Index and hand-off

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

After updating, apply the progress.md rules above once more to the whole file.

**Net-line audit.** These docs are local-only (git-excluded), so git cannot measure them: record
`wc -l` of each doc before editing and compare after. If this run added 10 or more lines and
deleted none, stop and re-read what you added: documentation that only grows is
documentation nobody prunes. Find the lines the additions made redundant, or justify to yourself
why none exist, before finishing.

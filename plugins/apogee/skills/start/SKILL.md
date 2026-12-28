---
name: start
description: "Open a unit of work the right way, and the only way work is opened in an Apogee project: feature or bugfix branch off an up-to-date develop, hotfix branch off main with its version, or a research note with no branch at all. Carries uncommitted changes along, links the br epic in beads projects, publishes the branch. Closed by /apogee:finish."
argument-hint: "[feature|bugfix|hotfix|research] <slug or description> [in <path>...] [read <path>...] [epic: <br id>] [item: <roadmap item | none>] [version: <x.y.z>]"
---

# Start

The entry point that `/apogee:finish` closes. Every unit of work goes through this pair, so the
rules that live in prose (base branch, naming, the br link, no work on `develop` or `main`) are
applied once, here, instead of remembered each time. The raw `git flow <type> start` commands are
this skill's internals; don't run them directly.

**Context from user:** $ARGUMENTS

---

## Parse the arguments

- **Type.** First token `feature`, `bugfix`, `hotfix` or `research` → that type. Absent → infer:
  a defect ("fix", "bug", "broken", "regression", a br issue of type `bug`) → `bugfix`; a question
  to answer rather than code to write ("investigate", "compare", "evaluate", "research", "which
  … should we") → `research`; otherwise `feature`. A hotfix is never inferred: it touches the
  production line, so it must be asked for by name.
- **Slug.** If the remaining text is already a slug (`[a-z0-9-]+`) use it. Otherwise derive one:
  lowercase, words joined by `-`, filler dropped, at most 40 characters. Show it in the report;
  don't ask for approval.
- **Epic.** `epic: <id>` names the br epic to link. Without it, in a beads project, look for an
  open epic whose slug or title matches (`br list --json`, `issue_type == "epic"`).
- **Item.** `item: <token>` names the roadmap item the work delivers: `F-03`, `ios:T-01`, or
  `none` for technical work. Without it, see "The roadmap item" below.
- **Zone** (feature/bugfix in a superproject). `in <path>...` names the submodules the work
  changes, `read <path>...` the ones it only builds against; a path may be a directory holding
  several (`in platform`). Present → open in a zone worktree (below). In a repository without
  submodules, `zone` alone asks for one: the branch in its own worktree, for branches that run
  side by side.
- **Version** (hotfix only). `version: <x.y.z>`, else the last final tag of the production
  branch with the patch number bumped (`git describe --tags --abbrev=0 --exclude '*-alpha.*'
  --exclude '*-beta.*' --exclude '*-rc.*' <production branch>`, so neither a pre-release tag nor
  the branch you stand on decides it), keeping its `v` prefix style. In the `build` scheme the
  finish raises the build number past every open branch's (`apogee:release` references/schemes.md). The hotfix branch is named
  after the version, as git-flow expects; the slug goes into the br epic title and the report.

---

## Pre-flight (branch types)

Skip for `research`.

1. **Git repo + git-flow.** `git rev-parse --is-inside-work-tree`, then
   `git config --get-regexp '^gitflow\.branch\.'`. Not git-flow → offer to initialise it (the
   `apogee:git-flow` skill's "Detect first": `main` + `develop`) and stop until the user agrees; never hand-roll `git checkout -b`.
2. **Where am I.** `git branch --show-current`.
   - On `develop` or the production branch: fine; for feature/bugfix, uncommitted changes
     (staged or not) travel to the new branch, which is exactly the fix for "I edited on develop
     by mistake". A hotfix start needs a clean tree (git-flow refuses otherwise): commit or stash
     first.
   - On another work branch **with** uncommitted changes: STOP. Those changes belong to that
     branch; commit them there (`apogee:git-commit`) or stash them deliberately first.
   - On another work branch with a clean tree: proceed.
3. **Open work.** `git branch --list 'feature/*' 'bugfix/*' 'hotfix/*'`. Any open → list them in the
   report. Parallel feature/bugfix branches are fine when their file sets are disjoint (RULES.md "Decompose"). A second
   open **hotfix** → STOP: git-flow allows one at a time; finish the open one first.
4. **Fresh base.** If a remote exists, bring the base (`develop` for feature/bugfix, the production
   branch for hotfix) level with `origin`: git-flow refuses to start from a base that is behind.
   - Base not checked out here: `git fetch origin <base>:<base>` (fast-forward only). Checked out
     in another worktree, git refuses that: `git fetch origin`, then
     `git -C <that worktree> merge --ff-only origin/<base>` (for `develop` only).
   - `develop` checked out: `git fetch origin`, then `git merge --ff-only origin/develop`.
   - Production branch checked out: switch to `develop` first (`git switch develop`), then
     `git fetch origin <prod>:<prod>`; a merge while the production branch is checked out is
     refused by the wall.

   A diverged base (the fetch or merge refuses) is left alone and reported; never rebase or
   reset here.

## The roadmap item (branch types)

Every branch of a project with a roadmap records which item it delivers, so `/apogee:finish`
ticks it and `/apogee:run-plan` knows what belongs to the current milestone. `roadmap.py` is
`python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py"`, run from the repository the
branch lives in; it finds the roadmap of the main checkout itself.

Decide the item before opening the branch, first match wins:

1. `item:` given → that.
2. The epic (given or matched) carries one: `roadmap.py item --epic <epicId>` prints it.
3. `bugfix` or `hotfix` → `none`.
4. `feature` → `roadmap.py scope --json`. It refuses with "there is no roadmap": skip this
   section and the link below. Otherwise ask one `AskUserQuestion`, four options: the two open
   items of the current milestone closest to the slug (must-haves first), "Add to the roadmap"
   (run `/apogee:roadmap add <description>`, then use the id it placed; `add` may leave the idea
   in `Later`, which `link` refuses: then the branch is linked `none` and the report says the idea
   is in `Later`), "Technical, no item" (`none`). The question text lists the other open items as `<item> <text>`, so the owner can
   type one under "Other". Unattended: the open item the slug plainly names, else `none`, and
   say so in the report.

---

## Open: feature / bugfix

```bash
git flow <type> start <slug>
git push -u origin <type>/<slug>        # only if a remote exists
```

## Open: feature / bugfix in a zone worktree (superproject, or branches side by side)

A superproject checkout has one `HEAD` and one index. Sessions that work in it in parallel move
them under each other: a `start` switches everyone's branch, a `git add` picks up another
session's submodule pins. A zone worktree gives the session its own: a linked worktree of the
superproject in which only the zone's submodules are populated, each a linked worktree of the
main checkout's own submodule repository (shared objects, branches and git-flow config, nothing
cloned, a few MB of sources; build directories start cold).

Without `in`, in a superproject whose `git worktree list` or recent `git log` shows other work
in flight, offer the zone with the submodules the task names; a single session needs none.

A repository without submodules has the same problem when one session runs several branches at
once (a lead's wave): one checkout holds one branch. There a zone is the branch in a linked
worktree and takes no paths. It is a full copy under `worktrees/`: run tests and builds inside
the worktree, since a recursive tool run from the main checkout (pytest, jest, grep) walks the
copies too.

```bash
bash "${CLAUDE_PLUGIN_ROOT}/skills/start/scripts/zone-worktree.sh" open <type>/<slug> <path>... [--read <path>...]
bash "${CLAUDE_PLUGIN_ROOT}/skills/start/scripts/zone-worktree.sh" open <type>/<slug>    # no submodules
```

Run from the main checkout, which stays on `develop` (pre-flight 2 does not apply to it). It
prints the worktree path, `<root>/worktrees/<slug>`; it refuses a submodule without git-flow or
not initialised. Several zones open in one call, separated by a lone `+`
(`open feature/a a + feature/b b --read a`), one after another and one path each: they all
write to the main checkout's `.git`, so parallel calls would race for its locks. Then, for each
zone, publish the branch in the superproject worktree and in each `in` submodule
(`git -C <path> push -u origin <type>/<slug>`). Without submodules: `open feature/a + feature/b`.

From here on, work only inside that worktree: absolute paths for Read/Edit/Write, `cd` or
`git -C` into it for commands. Pin a submodule in the superproject branch as you go
(`git add <path>`, through `apogee:git-commit`). The main checkout belongs to no session; don't
switch, commit or `submodule update` there. Inside the worktree the other submodules are
inactive and the zone's have `update=none`, so `git submodule update` (or `make sync`) is a
no-op there instead of repointing the shared repositories. Local-only notes (`docs/apogee/`,
`.scratch/`) stay in the main checkout, by absolute path: the worktree has none, and closing
refuses while it holds any. `/apogee:finish` closes it.

## Record the start (feature / bugfix)

Right after either form above, on the new branch (for a zone, inside each zone worktree):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/finish/scripts/worklog.py" begin
```

It records when the work started, so the finish can say how long it took. Not for research, hotfix
or release.

## Open: hotfix

```bash
git flow hotfix start <version>         # branches off the production branch
git push -u origin hotfix/<version>     # only if a remote exists
```

Starting a hotfix only creates a branch from `main`; nothing reaches `main` until the operator
runs the finish that `/apogee:finish` prepares (ADR 0007). Fix the defect with small commits on
this branch; the version bump and CHANGELOG are `/apogee:finish`'s job, not the first commit's.

## Open: research

No branch, no git. Hand over to `apogee:research` with `open <the question or slug>`: it creates
the dated note in `docs/apogee/research/`, links the tracker, and runs the research with deep
reasoning and a second opinion from `agy`. Code is not changed under a research item.

---

## Link the tracker (beads projects only)

Skip when there is no `.beads/` at the repo root.

- **Branch types.** Epic found or given: `br update <epicId> --external-ref <branch>
  --actor "${BR_ACTOR:-assistant}"`. No epic: create one (`br create "<title>" -t epic --slug
  <slug> --json`, a hotfix's title carrying its version) plus one child step, link it, then claim
  the step: `br update <stepId> --claim --actor "${BR_ACTOR:-assistant}"`.
- **Research.** Linked by `apogee:research`; skip here.
- Log it: `br comments add <id> --message "start: opened <branch>"`.

`br` never runs git and `.beads/` is local-only; nothing to commit here.

## Link the roadmap item

When an item was decided above: `roadmap.py link <item> --branch <branch>`, plus
`--epic <epicId>` in a beads project. It labels the epic and records the item in the branch's git
config. A refusal (an item of a done, shipped or dropped milestone, in `Later` or `Never`, unknown) is
shown to the owner; the branch stays open, and the item is decided again rather than written by
hand. An item in `Later` is moved into a milestone with `/apogee:roadmap add` first; until then
the branch is linked `none`.

**Linear.** After the link, when `docs/apogee/roadmap/links.json` exists in the main checkout,
bring Linear level the way `/apogee:finish` does, without asking: the `publish` steps 1–6 of
`${CLAUDE_PLUGIN_ROOT}/skills/roadmap/references/trackers.md` ("Who runs it"). The item's issue
moves to the team's started state (In Progress) now, not at the finish: an item recorded on an
open branch counts as started, with or without br. A failure goes into the report and stops
nothing.

---

## Report

Branch types only; a research item is reported by `apogee:research`. Five lines, no more:

- What was opened: `<type>/<slug>` off `<base>` at `<short sha>` (published or not).
- Uncommitted changes carried along, if any.
- Epic / issue linked, created, or none (not a beads project).
- Roadmap item linked (`<item>` or `none`), or no roadmap.
- Other open work, if any.

Then continue with the work. Commits go through `apogee:git-commit`; the unit is closed with
`/apogee:finish`. Nothing here needs confirmation: a branch is reversible with
`git flow <type> delete <name>`, a research file with `rm`.

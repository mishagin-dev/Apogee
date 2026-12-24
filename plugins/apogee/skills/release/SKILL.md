---
name: release
description: "Prepare a release: decide the version by the project's scheme (plain a.b.c, alpha/beta/rc pre-releases, or a build number for app stores), bump it in lockstep, refresh the CHANGELOG, run the validate gate, commit the prep, then hand the git-flow finish (or a pre-release tag) and the push to the operator."
argument-hint: "[<version>|major|minor|patch|alpha|beta|rc|M<n>]"
disable-model-invocation: true
---

# Release Command

Own a project's release lifecycle up to the finish: detect where its version lives, bump it (in
lockstep across every place found), refresh the CHANGELOG, gate on the project's test/validate
command, commit the release prep, write the release notes to a temp file, then **stop and hand
the finish to the operator**: it ends by printing the three commands the operator runs in a
terminal ([ADR 0007](../../../../docs/decisions/0007-production-branch-wall.md)).

**Context from user:** $ARGUMENTS

---

## Philosophy

A release keeps a small set of things in lockstep: wherever the version is declared (if
anywhere), the git annotated tag, and the `CHANGELOG.md` `## [x.y.z]` header. Where the version is
declared varies by project — Apogee's own release, for instance, keeps
`plugins/apogee/.claude-plugin/plugin.json` and the `apogee` entry of `.claude-plugin/marketplace.json` in lockstep;
plenty of projects (Go modules, a submodule tracked only by CHANGELOG + a README badge) don't
declare a version anywhere at all and rely on the tag alone. This command detects which case
applies instead of assuming one.

Same rule as `/apogee:finish`: if you're tempted to silently paper over a problem (a failing test gate, an
ambiguous version bump or version source, a dirty tree), STOP and surface it. A release is
semi-destructive once tagged — an easy mistake to avoid, an annoying one to unwind.

The finish and the push are **not** this command's to run. `git flow release|hotfix finish`
merges into `main` and tags; `git push origin main develop --tags` publishes it. Both are reserved
for the operator (ADR 0007), and the hook denies them to an agent, so don't attempt them, don't
ask for permission to run them, and don't look for a workaround (no manual `git merge`, no `git
tag`): prepare everything, print the commands, stop.

---

## $ARGUMENTS conventions

- An explicit version (`/apogee:release 1.9.0`) — skip the suggestion in Step 1, use this
  directly (still confirm with the user before bumping anything).
- A bump keyword (`/apogee:release major` / `minor` / `patch`) — apply to the last tag instead
  of the commit-scan suggestion.
- A stage (`/apogee:release alpha` / `beta` / `rc`) — a pre-release, in a project whose scheme is
  `prerelease` ([references/schemes.md](references/schemes.md)); in another scheme, STOP and say
  the scheme does not have pre-releases.
- A milestone (`/apogee:release M1`): the release is cut from the commit that milestone was built
  at, so work of later milestones already on `develop` stays out ("From a milestone" below).
- `hotfix` → not here: a hotfix is a unit of work, opened with `/apogee:start hotfix` and closed with
  `/apogee:finish`, which runs the same preparation from the shared reference.

If `$ARGUMENTS` is empty, run the normal suggestion flow in Step 1.

---

## Pre-flight

1. **Require git-flow.** Run:
   ```bash
   git config --get-regexp '^gitflow\.branch\.'
   ```
   Empty → STOP: this repo isn't git-flow-initialized; offer to initialise it (the `apogee:git-flow`
   skill's "Detect first": `main` + `develop`) first, then re-invoke this command.

2. **Base.** `gitflow.branch.develop` (fallback `develop`). `hotfix` in `$ARGUMENTS` → STOP and
   point at `/apogee:start hotfix`.

2b. **Scheme.** The `Versioning:` line of the root `CLAUDE.md` Project Rules: `plain`,
   `prerelease` or `build`. No line: infer, ask and write it as
   [references/schemes.md](references/schemes.md) "No line yet" says.

3. **Resume check.** Run `git branch --show-current`.
   - Already on a `release/<slug>` branch → **resume mid-flow**: skip Step 2 (don't re-`start`),
     pick up at Step 3 with `<version>` = the branch's slug
     (`release/1.9.0` → `1.9.0`). In the `prerelease` scheme the slug is the core, and which
     `<version>` it prepares (a pre-release in progress, the next of a stage, or the final) is
     [references/schemes.md](references/schemes.md) "Which version"; a new pre-release needs the
     clean tree of guardrail 4. Every step below is written to be idempotent for exactly
     this case — re-running this command on a partially-finished release branch must not
     duplicate a CHANGELOG section or create a redundant commit. Version-source detection
     (below) also re-runs on resume — it's read-only and cheap, and its result is needed by
     every later step regardless of how far a prior partial run got.
   - On a `hotfix/<slug>` branch → STOP: finish it with `/apogee:finish`.
   - On `develop`/`main`/anything else → proceed from Step 1 (fresh release). A `release/*`
     branch already open (`git branch --list 'release/*'`): git-flow allows one, so STOP and name
     it, except in the `prerelease` scheme, where [references/schemes.md](references/schemes.md)
     "On `develop`" says when to continue on it.

4. **Clean-tree guardrail** (only when starting fresh, not on resume — a resumed branch may
   legitimately have uncommitted manifest edits from a prior partial run, handled by later
   steps' idempotency). Dirty tree on a fresh start → STOP. Show `git status` + `git diff --stat`,
   offer: commit named files, discard, abort. **Never `git add -A` or `git add .`.**
5. **Version-source detection** — section A of
   [references/prepare-and-hand-over.md](references/prepare-and-hand-over.md). Read-only, re-run on resume.

---

## Step 1: Decide the version

Skip the SemVer-suggestion part of this step entirely on resume (version is already fixed by the
branch name) — but still show the Version-source detection summary below, since the user should
see it even on resume.

1. **Scan commits since the last final tag** (pre-release tags do not count;
   [references/schemes.md](references/schemes.md) "Final tags"):
   ```bash
   last=$(git describe --tags --abbrev=0 --exclude '*-alpha.*' --exclude '*-beta.*' --exclude '*-rc.*' 2>/dev/null)
   git log ${last:+$last..}HEAD --no-merges --format='%s'
   ```
   No tag yet → the whole history is scanned (first release).

2. **Suggest a SemVer bump** from the Conventional Commit subjects:
   - Any subject with `!` after the type/scope, or a `BREAKING CHANGE` footer → **major**.
   - Else any `feat:` subject → **minor**.
   - Else (`fix`, `perf`, `refactor`, `docs`, …) → **patch**.

3. **Resolve the target version:**
   - `$ARGUMENTS` has an explicit version → use it verbatim.
   - `$ARGUMENTS` has a bump keyword (`major`/`minor`/`patch`) → apply that bump to `last`
     instead of the scanned suggestion.
   - Otherwise → use the scanned suggestion.
   - A stage (`prerelease` scheme): the result is the core, and `<version>` is that stage's next
     pre-release of it ([references/schemes.md](references/schemes.md) "Which version"); the
     branch is still `release/<core>`.
   - Apply the tag-prefix style resolved in section A(d). Manifests and the CHANGELOG header
     always get the bare number (`1.9.0`); the reference names the two forms `<number>` and
     `<tag>`.

4. **Confirm with the user** before proceeding — this is a deliberate decision, not a
   rubber-stamp. Show:
   - The suggested version, the reasoning (which commit types drove it), and the commit subjects
     considered; the scheme, and in `build` the build number it will get.
   - What section A detected: which file(s) will be bumped (or "CHANGELOG + git tag only, no
     manifest found"), the tag-prefix style, and the README badge nudge if any.
   - When `docs/apogee/roadmap/roadmap.md` exists (in the main checkout of the project root), run
     `python3 "${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.py" status <that directory>` and
     show its line beside the suggestion: the milestone with its target version, days left or
     overdue, open must-haves and criteria. When the suggested version differs from the target
     (`--json`, `target`), say so in one line: the owner either picks the target here, or the
     release goes out under the derived number and `/apogee:roadmap check` notes the difference.
     It is shown, not enforced: the owner may release with criteria open, and nothing is
     re-run here (the gate in section D runs the suite once). The version number still comes from
     this step, never from the roadmap. After the release, `/apogee:roadmap check` records the tag
     on the milestone.
   - The same command lists the milestones `done` and not released, with the criteria the owner has
     to verify by hand: show them. When there is one and `develop` has moved on since its `built`
     commit, the confirmation also asks where to cut: from the newest `done` milestone
     (recommended while a milestone is in work), an earlier one, or `develop` as it is, unfinished
     work included.

---

## Step 2: Start the release branch

Skip if resuming (Pre-flight already detected the branch).

Via the **`apogee:git-flow` skill** (bundled with this plugin; if unavailable, run the `git flow` command
directly):
```
git flow release start <core>
```

`<core>` is the version without a pre-release suffix: the branch is the same for every
pre-release of it and for the final.

### From a milestone

`git flow release start` takes only a branch as its base, so a release of a `done` milestone is
branched by hand, the one place that is right; `git flow release finish` takes it as its own.
`<commit>` is the milestone's `commit` in `roadmap.py status --json` (`built`), and it replaces
`HEAD` in the scan of Step 1 (`git log ${last:+$last..}<commit> …`). It carries every earlier
milestone not released yet: name them all in Step 1, in the notes and in the report. The target
Step 1 compares with is this milestone's own, from its `built` entry, not the one of the
milestone in work; the same goes for the status line shown.

1. With several tracks, the track is asked when the argument does not name it (`ios:M1`), and
   `status` runs with `--track`. The milestone has no `built` entry → STOP: it is not `done`
   (`/apogee:roadmap close` closes it) or its release is recorded. `released_in` is set → STOP: that release already holds it. Another `release/*` branch is open
   → STOP and name it: git-flow finishes one at a time.
2. `git switch -c release/<core> <commit>`, then
   `git config branch.release/<core>.apogeeMilestone M<n>`: a resume that finds this key runs steps
   3 and 4 again before Step 3 of the shared steps; both skip what the branch already holds.
3. The last final tag is not in it (`git merge-base --is-ancestor <last> HEAD` fails: that release
   went out after the milestone was built) → `git merge --no-edit <last>`, which brings its
   version, CHANGELOG and fixes and nothing of the later milestones. A conflict → STOP and report.
4. **Fixes made since.** `git log <commit>..develop --no-merges --format='%h %s' --grep='^fix'`,
   without those the branch already holds. Any → `AskUserQuestion` (several may be chosen): which
   belong to this release, recommending those that repair what it contains; a fix of a later
   milestone's code stays out. Each chosen one, oldest first: `git cherry-pick -x <sha>`. A
   conflict → `git cherry-pick --abort`, and report that the fix needs the later work.

In section D of the reference, the base whose CI is read is `<commit>`.

---

## Steps 3–8: Prepare and hand over

Follow sections B–G of [references/prepare-and-hand-over.md](references/prepare-and-hand-over.md)
with `<type>` = `release`: bump, CHANGELOG, CI gate, prep commits, notes file in `$TMPDIR`, the
three operator commands, then stop. A pre-release hands over its tag instead of the finish
([references/schemes.md](references/schemes.md) "prerelease"). The finish, the tags and the push
are the operator's (ADR 0007).

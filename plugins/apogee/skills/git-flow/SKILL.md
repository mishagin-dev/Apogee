---
name: git-flow
description: "Command reference for the installed git flow binary (AVH Edition): init, start/finish/publish of feature and bugfix branches, and the release and hotfix commands that /apogee:start, /apogee:finish and /apogee:release run. Read it when one of those skills or the user needs a raw git flow command; units of work open and close through start and finish, releases through /apogee:release."
---

# Git Flow Skill

## Precondition — git repository required

This skill operates only inside a git repository. Before anything else, check:

!`git rev-parse --is-inside-work-tree 2>/dev/null && echo GIT_OK || echo NOT_A_GIT_REPO`

If the line above reads `NOT_A_GIT_REPO`, **stop immediately**: tell the user
this directory is not a git repository (offer `git init -b main`, then the initialisation under "Detect first"),
and run none of the commands below.

Drive Git Flow through the **installed `git flow` binary** (AVH Edition, resolved from `PATH`;
`git flow version` confirms it) — not hand-rolled `git merge`/`tag` sequences. The
binary reads branch names and prefixes from local `gitflow.*` git config and
performs the merge + tag + back-merge + branch-delete steps atomically.

Paths below are relative to the repo root.

## Detect first

Confirm the binary and the repo's configured model before touching branches:

```bash
git flow version
git flow config
git status -sb
```

`git flow config` is the source of truth for this repo's production branch,
develop branch, and prefixes. If it errors or `develop` is missing, the repo
is not yet gitflow-initialized. Initialise it with `main` as the production branch, never AVH's
bare `-d` default, which picks `master` on a repo without commits:

```bash
prod=main; git show-ref --verify --quiet refs/heads/main || ! git show-ref --verify --quiet refs/heads/master || prod=master
git config gitflow.branch.master "$prod"
git config gitflow.branch.develop develop
git flow init -d
```

An existing `master` (and no `main`) is respected; renaming it is the user's call.

> Check for remotes with `git remote`. If the output is empty, skip `publish`,
> `track`, and the `-p/--push` flags — they need an `origin`.

## Command map

In Apogee projects every unit of work is opened with `/apogee:start` and closed with
`/apogee:finish` (feature, bugfix, hotfix, research); releases are cut with `/apogee:release`.
The raw commands below are what those run: reference material, not something to call directly.

`<name>` is a slug (`PROJ-142-login`); `<version>` is a version (`2.4.0`).
`finish` operates on the current branch's type and, by default, **merges,
tags (release/hotfix), back-merges, and deletes the branch**.

| Action | Command |
|---|---|
| Start feature (off `develop`) | `git flow feature start <name>` |
| Finish feature → `develop` | `git flow feature finish <name>` |
| Keep feature branch after finish | `git flow feature finish -k <name>` |
| Force a merge commit | `git flow feature finish --no-ff <name>` |
| Switch to a feature | `git flow feature checkout <name>` |
| List / delete feature | `git flow feature list` · `git flow feature delete <name>` |
| Start bugfix (off `develop`) | `git flow bugfix start <name>` |
| Finish bugfix → `develop` | `git flow bugfix finish <name>` |
| Start release (off `develop`) | `git flow release start <version>` |
| Finish release (merge `main` + tag + back-merge) | `git flow release finish -m "<msg>" <version>` |
| Finish release without a tag | `git flow release finish -n -m "<msg>" <version>` |
| Start hotfix (off `main`) | `git flow hotfix start <version>` |
| Finish hotfix (merge `main` + tag + back-merge) | `git flow hotfix finish -m "<msg>" <version>` |
| Start support branch (off a base) | `git flow support start <version> <base>` |
| Preview underlying git commands | append `--showcommands` to any subcommand |

`release finish`/`hotfix finish` require a tag message — pass `-m "<msg>"`
(non-interactive) or they open an editor. `support` has only `start` (no finish).

## Guardrails

- **Clean tree before `finish`.** Commit or stash first; `finish` aborts on a
  dirty working tree.
- **`finish` deletes the branch by default.** Pass `-k` (or `--keeplocal`) to
  keep it; the change is already merged regardless.
- **Opt out of automation when needed.** `-n` (release: skip tag), `-b` /
  `--nobackmerge` (skip back-merge into develop).
- **Dry-run by reading, not running.** `--showcommands` prints each underlying
  `git` call so you can confirm the branch pair before it merges.
- **Submodules push first.** In a superproject, push a submodule's work branch *before* the
  superproject's, so the superproject never points at a submodule commit the remote lacks.
- **One logical change per branch.** Finish the branch you are on before starting
  the next feature/bugfix. Split a batch of fixes into separate branches, run them
  sequentially when their file sets overlap.
- **Never hand-roll what git-flow owns.** No `git checkout -b feature/...`, no
  `git merge` of a gitflow branch, no manual merge into the production branch —
  use `git flow <type> start|finish` so the tag and back-merge happen correctly.
- **Push policy and the production branch** are RULES.md "Git": `develop` and work branches are
  yours to push; `main`, tags and `release|hotfix finish` are the operator's, and the hook
  refuses them.

## beads link (CCDK / beads_rust projects)

In a beads project (a `.beads/` dir at the repo root), a git-flow work branch
maps **1:1 to a br epic** — one track == one epic == one feature/bugfix branch.
The link is a convention. Nothing enforces it since ADR 0005 removed the branch gate,
but `/apogee:run-plan` relies on it to know which epic a branch is finishing:

- **Name the branch after the epic slug.** The epic is created with
  `br create … --slug <id>`; start the branch as `git flow feature start <id>`
  (or `bugfix` for a bug track) so the branch is `feature/<id>`.
- **Record the branch on the epic** right after starting it:

  ```bash
  br update <epicId> --external-ref <branch> --actor "${BR_ACTOR:-assistant}"
  ```

  (`br` never runs git; setting `external_ref` is a plain metadata write. `.beads/` is
  local-only in Apogee projects, kept out of git via `.git/info/exclude`; `br sync
  --flush-only` keeps the JSONL current for backups, nothing is committed.)
- **All steps of the epic** (its `parent-child` children) are implemented and
  committed on that one branch, then merged together at `git flow feature finish`.
- **Before `finish`,** the epic's steps should all be closed in br — the branch
  is the unit that merges, so leaving steps open breaks the 1:1 link.

## Enforcement hook

`hooks/git/enforce-git-flow-skill.py` refuses three things: `git flow release|hotfix finish`;
anything that reaches the production branch or tags (push, merge while on it, `git tag`, and
force, `--all` or `--mirror` pushes), in any repo with a `main`/`master`; and a
`APOGEE_RUN_PLAN=1`-tagged feature/bugfix finish while its epic has open steps (fail-closed,
run-plan only). Why the other rules are not hooks: ADR 0005.

## Publishing the release

The operator publishes the Release after pushing the tag: `/apogee:release` prints that command
with the notes file it drafted (`release/references/prepare-and-hand-over.md`). There is no second
draft here.

## Troubleshooting

- **Binary behavior in doubt** — validate it in a throwaway sandbox:

  ```bash
  bash "${CLAUDE_PLUGIN_ROOT}/skills/git-flow/smoke.sh"
  ```

  It runs `init` + a feature round-trip + a release round-trip in a `mktemp -d`
  repo and prints `SMOKE OK`. Never touches your working tree.

- **Help/output is in Russian** (e.g. «Переключились на ветку…»): the host git
  is localized, so `git flow` status lines and `-h` text come out localized.
  The commands and flags are unchanged; `SMOKE OK` from the driver is the
  source of truth, not the chatter. Force English with `LC_ALL=C git flow …`.
- **`finish` opens vim** on a release/hotfix: you omitted `-m "<msg>"`. Re-run
  with an explicit message.
- **`Fatal: Not a gitflow-enabled repo yet`**: initialise as under "Detect first".
- **The production branch is `master`, not `main`**, in a repo initialised with bare `git flow
  init -d` on zero commits: `git branch -m master main && git config gitflow.branch.master main`
  (and, if it was pushed, `git push -u origin main` plus deleting the remote `master`, both the
  operator's).

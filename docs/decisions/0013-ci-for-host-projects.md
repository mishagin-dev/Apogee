# ADR 0013 — `apogee:ci`: CI for host projects on four forges, read through one script

**Status:** Accepted · **Date:** 2026-12-12

## Context

Apogee's own repository has a GitHub Actions workflow; the projects that use Apogee got nothing.
`/apogee:release`'s "CI gate" is a local run of the full suite, `/apogee:finish` pushes `develop`
without looking at what CI made of it, and `/apogee:init` neither notices CI nor offers it. The
owner's projects live on GitHub, GitLab, Gitea and Forgejo, self-hosted ones included.

What the forges allow shaped the design (research of 2026-12-12, checked live on public
instances the same day):

- The workflow files are nearly the same on GitHub, Gitea and Forgejo; GitLab has its own YAML.
  A minimal file per stack is a frame plus three to five lines of the project's own commands.
- Reading a run is where they differ: `gh` and `glab` with different states and JSON; Gitea has a
  GitHub-shaped Actions REST API that needs a token even for public repositories; Forgejo has its
  own run model, readable anonymously on public repositories, with job logs as plain text; both
  name a commit status's state `status`, not `state`. `tea` is archived and `fj` has no logs, so
  REST is the one reader for both.
- A self-hosted forge is told apart by anonymous requests: `/api/forgejo/v1/version` answers only
  on Forgejo, `/api/v1/version` on Gitea, every GitLab response carries `x-gitlab-meta`,
  GitHub Enterprise answers on `/api/v3/meta`.
- No forge's free plan protects deploy environments on private repositories. The operator alone
  creates tags (ADR 0007), so a deploy bound to a tag already follows a human release.
- A hosted macOS minute costs about ten times a Linux one on GitHub; GitLab offers macOS only on
  paid plans; Gitea and Forgejo have none.

## Decision

1. **A new skill, `apogee:ci`**, with `scripts/forge.py` and `references/templates.md`. The
   script is called by absolute path like `roadmap.py` (ADR 0011, 0012), with no `bin/`.
2. **`forge.py` only reads**, through `gh`, `glab` or the Gitea/Forgejo REST API:
   `detect`, `status [<ref>]`, `wait <ref>`, `logs <run>`. Every call prints one JSON object and
   exits 0, with `state` in `success | failure | pending | blocked | cancelled | none | unknown`.
   A missing CLI, login, token or host gives `"ok": false`, `state: unknown` and a `reason`: CI
   reading fails open everywhere. The latest run per workflow and event counts, so a rerun
   replaces the failure it retried. Gitea/Forgejo tokens come from `FORGEJO_TOKEN` or
   `GITEA_TOKEN`; without one the reads are anonymous. A self-hosted forge found by probing is
   remembered with its host in `git config apogee.forge`; `APOGEE_FORGE` overrides it, and
   `git config apogee.forgeurl` gives the web address when the remote's does not reach it.
3. **The CI file is assembled, not copied**: the frame of the forge, the steps of the stack, the
   project's own lint and test commands (its `CLAUDE.md`, a task-runner target, a manifest
   script, a tool default whose config exists; never an invented one). SHA pins, Dependabot for
   actions on GitHub, `contents: read`, `persist-credentials: false`, no `pull_request_target`.
   It is product: tracked and committed through a unit of work.
4. **Triggers follow git-flow**: push to `develop`, `main`, `release/**`, `hotfix/**`, plus pull
   requests when one is opened; feature and bugfix pushes run nothing, since `start` publishes
   every branch and the owner works without pull requests. The release job lives in its own file,
   on tags only, with notes from the version's `CHANGELOG.md` section, failing when it is
   missing.
5. **Where it is read**: `init` detects and offers (nothing written without the owner's choice);
   `finish` waits for the CI of `develop` in the background after the push; `release` reads the
   CI of the commit the release branch started from before the hand-over and, once the operator
   says the push is done, waits for the tag's run. A red run is the owner's call: a `bugfix` unit
   is offered, never a commit on `develop` or `main`; one rerun only when the log points at the
   infrastructure.
6. **No hook, no gate.** CI reading is guidance in the skills: `develop` is reversible and a human
   reads the report, and the tag that starts a release is the operator's. The blocking surface
   stays the two hooks of ADR 0005.
7. **CD is not generated.** A deploy job, when asked for, runs on the tag and on a manual dispatch
   with a tag for rollback; secrets are named for the owner to set, never read or written by the
   agent.

## Consequences

- One script holds the per-forge mapping; its self-test pins the shapes seen on 2026-12-12 and
  runs in `scripts/validate.sh`. GitHub, Forgejo and Gitea were read live; GitLab's mapping
  follows its documentation and is the first to check on a real project.
- A Gitea project without a token reads only the commit status: a state, but no run ids and no
  logs.
- The release hand-over keeps its local gate; the forge's CI is an addition, and a red base asks
  instead of stopping.
- Versioning schemes beyond `x.y.z` (pre-release suffixes, build numbers) are a separate decision;
  the release template already treats a `-` suffix as a prerelease.

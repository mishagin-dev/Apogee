---
name: ci
description: "CI of a host project on GitHub, GitLab, Gitea or Forgejo: set up a minimal CI and a release-on-tag job from the project's own commands, read what CI says about a commit (status, wait, the failed jobs' log tails) through one script that works the same on every forge, and act on a red run without guessing. Load it to add or change CI, when a run failed, or when someone asks whether CI is green; /apogee:finish, /apogee:release and /apogee:init call its script."
argument-hint: "[setup [ci | ci+release] | status [ref] | logs <run>]"
---

# CI

A host project's CI is two things for an agent: a file in the repository that runs the
project's checks, and a run whose result has to be read on whatever forge the project lives on.
The file is short; the reading is where agents go wrong (four APIs, different states, logs too
long for the context). So the reading is one script, and the file is assembled from the
project's own commands.

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ci/scripts/forge.py" detect | status <ref> | wait <ref> | logs <run>
```

Every call prints one JSON object and exits 0; `state` is one of
`success | failure | pending | blocked | cancelled | none | unknown`. `"ok": false` means the
script could not read (its `reason`: no `gh`/`glab`, not logged in, no token, host unreachable):
say the reason once and go on. A missing reader never blocks anything. `wait` polls until the
state is final (`failure` at once, the rest after a two-minute grace, since a push's runs appear
some seconds apart) or 25 minutes pass; run it with `run_in_background` (its 30-minute default
limit covers that) and take its line when the notification comes, never with `sleep`. The script
never writes to the forge: a rerun, a dispatch or a release is a visible command of its own.

Readers: GitHub through `gh`, GitLab through `glab` (both log in once with
`<cli> auth login --hostname <host>`), Gitea and Forgejo through their REST API with
`FORGEJO_TOKEN` or `GITEA_TOKEN` when set (a read-only personal token, set in the environment by
the owner), anonymously otherwise: public repositories read without one; Gitea's runs and logs
need it. A self-hosted host is recognised by anonymous probes and remembered with its host in
`git config apogee.forge` (the one local write); `APOGEE_FORGE=<github|gitlab|gitea|forgejo>`
overrides it. When the remote's address does not reach the web side (an SSH alias, a web port
other than 443), the owner sets `git config apogee.forgeurl https://host:port`.

## setup

Adds CI to a project that has none, or replaces a file the owner asked to redo. The files are
product: tracked, committed, reviewed like code.

1. **What is there.** `forge.py detect`: the forge and the CI files. A CI file already present
   is not overwritten: show what it runs, and change it only on the owner's request.
2. **The commands.** Read [references/templates.md](references/templates.md) "Which commands"
   and find the project's own lint and test commands: the project's `CLAUDE.md` Testing section
   first, then a task-runner target, a manifest script, a tool default whose config exists. A
   command that does not exist is not written. No test command at all: say so and write lint
   only, or nothing.
3. **Ask** through `AskUserQuestion`, unless the caller already has the answer (`/apogee:init`'s
   plan): CI on `develop`, `main`, `release/**`, `hotfix/**` (recommended); CI plus a release job
   on tags, notes from `CHANGELOG.md`; not now. Swift/Xcode adds the runner question: GitHub's
   macOS runner (about ten times the Linux price; the free allowance covers roughly a dozen
   15-minute builds a month), a self-hosted Mac runner (no minute cost, jobs only on `develop`,
   `main` and tags, never fork PRs), or Linux only for a SwiftPM package without Apple
   frameworks. Gitea/Forgejo: the runner label, unless an existing workflow names it.
4. **Open the unit**: `/apogee:start feature ci` (when the caller has not opened one).
5. **Write** the frame of the forge and the steps of the stack from templates.md, with the
   commands from step 2. Resolve every `uses:` tag to a SHA (templates.md "Hygiene"); on GitHub
   add `.github/dependabot.yml` for `github-actions` when none exists. Release job: only when
   chosen; the hand-over of `/apogee:release` then edits the release the job made instead of
   creating one.
6. **Check** with the linter that is installed (`actionlint`, `zizmor`, `glab ci lint`); none:
   name the one that would have checked it. Commit through `apogee:git-commit`, then
   `/apogee:finish`. The first push of `develop` after the finish starts the first run, and
   `/apogee:finish` watches it.
7. **Note** in `docs/apogee/ai-context/deployment-infrastructure.md` (local) the forge, the
   files, the runner and, for the release job, any secret it needs by name. Secrets are never
   read or set by the agent: print the command the owner runs (`gh secret set NAME <file`,
   `glab variable set NAME`, or the forge's settings page).

## When CI is red

The same steps whoever finds it (`/apogee:finish`, `/apogee:release`, a question):

1. `forge.py logs <run id>`: the tails of the failed jobs only. Find the **first** error, not
   the last line; a later failure is often its consequence.
2. Run the job's command locally (the `run:` line of the failed step). Reproduced: it is a
   defect, fixed in a unit of work, `/apogee:start bugfix ci-<slug>`, never by a commit on
   `develop` or `main`. Offered to the owner unless the session was asked to fix it.
3. Not reproduced and the log points at the infrastructure (network, runner lost, registry
   timeout, rate limit): rerun the failed jobs once (`gh run rerun <id> --failed`, the retry
   button on other forges) and wait again. Red a second time: treat it as a defect.
4. A red run on a tag is reported with its fix; anything that needs a new tag is the operator's
   (a hotfix or the next release). A tag is never moved or recreated.

`blocked` is a run waiting for a person (a manual job, an approval): report it, do not play it.

## status and logs

On request: `forge.py status <ref>` (default `HEAD`), one line per run with its link;
`forge.py logs <run>` for a red one, read as "When CI is red" says.

## CD

Not generated. A deploy runs on the tag (`push: tags`, plus a manual dispatch with a tag for a
rollback) and only there: the operator alone creates tags (ADR 0007), so every deploy follows a
human release, which is the guard the free plans of every forge lack. When the owner asks for a
deploy job, write it in that shape, with secrets as environment or repository secrets named in
the notes of setup step 7, and OIDC instead of a stored token where the forge and the target
support it.

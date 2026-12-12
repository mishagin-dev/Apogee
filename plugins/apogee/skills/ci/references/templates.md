# CI templates

The pieces `apogee:ci setup` assembles a project's CI from. A generated file is the frame of its
forge plus the steps of its stack, with the project's own commands in the `run:` lines. Versions
are as of 2026-12; the generator writes SHA pins, not these tags (Hygiene, below).

## Contents

- [Which commands](#which-commands): the project's commands, not invented ones
- [git-flow triggers](#git-flow-triggers)
- [GitHub Actions frame](#github-actions-frame), [Gitea and Forgejo](#gitea-and-forgejo), [GitLab CI frame](#gitlab-ci-frame)
- [Stack steps](#stack-steps)
- [Release on tag](#release-on-tag)
- [Hygiene](#hygiene)

## Which commands

A task-runner target wins over a manifest script, which wins over a tool default; a tool default
is written only when its config file or dev dependency is in the repository. A `ci` target
(`make ci`, `just ci`) is the best case: the job becomes one `run:` line.

| Signal | Stack | Lint | Test |
|---|---|---|---|
| `justfile`, `Taskfile.yml`, `Makefile` with `lint`/`test`/`check` targets | any | `just lint`, `task lint`, `make lint` | `just test`, `task test`, `make test` |
| `package.json` + lockfile (`package-lock.json`, `pnpm-lock.yaml`, `bun.lock`, `yarn.lock`) | Node | `scripts.lint`, `scripts.typecheck` | `scripts.test`, unless npm's placeholder `echo "Error: no test specified"` |
| `pyproject.toml` + `uv.lock` | Python | `[tool.ruff]` → `uv run ruff check .`; `[tool.mypy]` → `uv run mypy` | `[tool.pytest.ini_options]` or `tests/` → `uv run pytest` |
| `go.mod` | Go | `.golangci.yml` → golangci-lint action; else `go vet ./...` | `go test ./...` |
| `Cargo.toml` | Rust | `cargo clippy --all-targets -- -D warnings` | `cargo test` (`--workspace` with `[workspace]`) |
| `Package.swift`, `*.xcodeproj`, `*.xcworkspace` | Swift | `.swiftlint.yml` → `swiftlint` | `swift test`; `xcodebuild test -scheme <shared scheme>` (`xcodebuild -list -json`) |
| `gradlew` + `build.gradle(.kts)` | Kotlin/Android | `./gradlew lint`; `ktlintCheck`, `detekt` when configured | `./gradlew test` |
| `composer.json` (+ `symfony.lock`) | PHP/Symfony | `scripts.lint`/`scripts.cs`; else `php-cs-fixer`, `phpstan` from `require-dev` | `scripts.test`; else `vendor/bin/phpunit` |

The project's `CLAUDE.md` Testing section, when it names the commands, wins over the table.

## git-flow triggers

| Ref | Trigger | Runs |
|---|---|---|
| `develop`, `main`, `release/**`, `hotfix/**` | push | lint + test |
| `feature/*`, `bugfix/*` | a pull request, when one is opened | lint + test |
| tag `X.Y.Z`, `vX.Y.Z`, with `-rc.1` or `+45` | push of the tag | the release job, in its own file |

Feature and bugfix pushes run nothing by default: `/apogee:start` publishes every branch, and a
run per push spends minutes (macOS ten times as many) on work checked again once it reaches
`develop`. A project that wants them adds `'feature/**', 'bugfix/**'` to `push.branches`.

CI and release live in separate files: the operator pushes `main`, `develop` and the tag in one
command, and branch filters never match a tag ref, so the tag push does not run branch CI twice.

## GitHub Actions frame

`.github/workflows/ci.yml`:

```yaml
name: CI
on:
  push:
    branches: [develop, main, 'release/**', 'hotfix/**']
  pull_request:
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with: { persist-credentials: false }
      # stack steps
```

## Gitea and Forgejo

The GitHub frame with three changes:

- **Path**: `.forgejo/workflows/ci.yml` on Forgejo, `.gitea/workflows/ci.yml` on Gitea. Both
  also read `.github/workflows/` (Gitea's fallback is unverified, Forgejo's is documented); use
  the forge's own directory.
- **`runs-on`**: a label the instance's runner registered (`docker`, `ubuntu-latest` on
  Codeberg); hosted images do not exist. Ask the owner for the label, or read it from an
  existing workflow. No macOS runner is offered by these forges: a Swift job needs the owner's
  own runner on a Mac (Gitea Runner ships macOS builds, Forgejo Runner does not).
- **`uses:`** fully qualified, `https://github.com/actions/checkout@<sha>`: a short name resolves
  to github.com on Gitea and to data.forgejo.org on Forgejo, or to whatever the admin set.

`permissions:` is not documented on Forgejo and `environment:` is ignored on Gitea; neither is
relied on there.

## GitLab CI frame

`.gitlab-ci.yml`:

```yaml
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH && $CI_OPEN_MERGE_REQUESTS
      when: never
    - if: $CI_COMMIT_BRANCH =~ /^(develop|main|release\/.*|hotfix\/.*)$/
    - if: $CI_COMMIT_TAG
  auto_cancel:
    on_new_commit: interruptible
default:
  interruptible: true

check:
  image: node:24                      # the stack's image
  rules: [{ if: $CI_COMMIT_TAG, when: never }, { when: on_success }]
  script:
    - npm ci
    - npm test
```

Python: `image: ghcr.io/astral-sh/uv:python3.13-bookworm-slim`, `uv sync --locked`,
`uv run ruff check .`, `uv run pytest`. `rules:` only; `only/except` is legacy. A `when: manual`
inside `rules` blocks the pipeline until played (`allow_failure` defaults to false there): it
shows as `blocked` in `forge.py`.

## Stack steps

GitHub syntax; the same steps go under a Gitea/Forgejo frame with qualified `uses:`.

Node (pnpm: `pnpm/action-setup@v6` first, `cache: pnpm`; Bun: `oven-sh/setup-bun@v2`):

```yaml
      - uses: actions/setup-node@v7
        with: { node-version-file: package.json, cache: npm }
      - run: npm ci
      - run: npm run lint --if-present
      - run: npm test
```

Python:

```yaml
      - uses: astral-sh/setup-uv@v10
      - run: uv sync --locked
      - run: uv run ruff check .
      - run: uv run pytest
```

Go:

```yaml
      - uses: actions/setup-go@v7
        with: { go-version-file: go.mod }
      - uses: golangci/golangci-lint-action@v9    # only with .golangci.yml
      - run: go test ./...
```

Rust:

```yaml
      - uses: dtolnay/rust-toolchain@stable       # a SHA pin must be a commit on its master
        with: { components: 'clippy, rustfmt' }
      - uses: Swatinem/rust-cache@v2
      - run: cargo fmt --check
      - run: cargo clippy --all-targets -- -D warnings
      - run: cargo test
```

Swift (`runs-on: macos-26`; `ubuntu-latest` for a SwiftPM package with no Apple frameworks):

```yaml
      - run: swift test
      # an Xcode app:
      - run: |
          set -o pipefail
          xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 17' | xcbeautify
```

Kotlin/Android:

```yaml
      - uses: actions/setup-java@v6
        with: { distribution: temurin, java-version: 21 }
      - uses: gradle/actions/setup-gradle@v6
      - run: ./gradlew lint test
```

PHP/Symfony:

```yaml
      - uses: shivammathur/setup-php@v2
        with: { php-version: '8.5', tools: composer, coverage: none }
      - id: composer-cache
        run: echo "dir=$(composer config cache-files-dir)" >> "$GITHUB_OUTPUT"
      - uses: actions/cache@v6
        with:
          path: ${{ steps.composer-cache.outputs.dir }}
          key: ${{ runner.os }}-composer-${{ hashFiles('**/composer.lock') }}
      - run: composer install --prefer-dist --no-progress
      - run: vendor/bin/phpunit
```

The PHP version comes from `composer.json` `require.php`, the Java version from the Gradle
toolchain, Node and Go from their files: hard-code nothing the repository already states.

## Release on tag

The notes are the `## [X.Y.Z]` section of `CHANGELOG.md`, which `/apogee:release` writes before
the operator tags. The step fails when the section is missing, before anything is published. A
tag with `-` (`1.2.0-rc.1`) is a prerelease; `+45` alone is build metadata, not a prerelease.

Notes step (every forge; `GITHUB_REF_NAME` is `CI_COMMIT_TAG` on GitLab):

```yaml
      - name: Notes from CHANGELOG
        run: |
          set -euo pipefail
          v="${GITHUB_REF_NAME#v}"; v="${v%%+*}"
          awk -v v="$v" '
            /^## / { if (p) exit; s=$2; gsub(/[\[\]]/, "", s); if (s == v) { p=1; next } }
            p' CHANGELOG.md > notes.md
          [ -s notes.md ] || { echo "CHANGELOG.md has no section for $v"; exit 1; }
```

GitHub, `.github/workflows/release.yml` (`gh` is on hosted runners; no third-party action):

```yaml
name: Release
on:
  push:
    tags: ['[0-9]+.[0-9]+.[0-9]+*', 'v[0-9]+.[0-9]+.[0-9]+*']
permissions:
  contents: write
concurrency: { group: release-${{ github.ref }}, cancel-in-progress: false }
jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with: { persist-credentials: false }
      # notes step
      - run: gh release create "$GITHUB_REF_NAME" --title "$GITHUB_REF_NAME" --notes-file notes.md $PRE
        env:
          GH_TOKEN: ${{ github.token }}
          PRE: ${{ contains(github.ref_name, '-') && '--prerelease' || '' }}
```

When a project's `/apogee:release` already publishes the release with `gh release create` (its
hand-over prints that command), a release workflow replaces that line: the skill's
`prepare-and-hand-over.md` checks for one and prints `gh release edit` instead.

GitLab, a job in `.gitlab-ci.yml` (`release-cli` is deprecated; the `release:` keyword runs on
glab; GitLab has no prerelease flag):

```yaml
release:
  stage: deploy
  image: registry.gitlab.com/gitlab-org/cli:latest
  rules: [{ if: $CI_COMMIT_TAG }]
  script:
    - v="${CI_COMMIT_TAG#v}"; v="${v%%+*}"
    - awk -v v="$v" '/^## /{if(p)exit;s=$2;gsub(/[\[\]]/,"",s);if(s==v){p=1;next}} p' CHANGELOG.md > notes.md
    - test -s notes.md
  release:
    tag_name: $CI_COMMIT_TAG
    name: $CI_COMMIT_TAG
    description: ./notes.md
```

Gitea and Forgejo, the release step after the notes step (the run token is
`GITHUB_TOKEN`; `FORGEJO_TOKEN` too on Forgejo):

```yaml
      - run: |
          pre=false; case "$GITHUB_REF_NAME" in *-*) pre=true ;; esac
          jq -n --arg t "$GITHUB_REF_NAME" --rawfile b notes.md --argjson pre "$pre" \
             '{tag_name:$t,name:$t,body:$b,prerelease:$pre}' |
          curl -fsS -X POST -H "Authorization: token $TOKEN" -H 'Content-Type: application/json' \
               --data @- "$GITHUB_SERVER_URL/api/v1/repos/$GITHUB_REPOSITORY/releases"
        env: { TOKEN: '${{ secrets.GITHUB_TOKEN }}' }
```

Whether the run token may create releases depends on the instance's version and settings: the
first tag tells. A 403 there means a repository secret with a personal token
(`release` scope), named by the owner.

## Hygiene

- **SHA pins.** Resolve each `uses:` tag at generation time and write
  `owner/repo@<40-char sha> # vX.Y.Z`: `git ls-remote https://github.com/<owner>/<repo>
  refs/tags/<tag>` (an annotated tag lists its `^{}` line: take that one). Rolling tags
  (`setup-php@v2`, `rust-toolchain@stable`) are pinned the same way.
- **Dependabot keeps them current** on GitHub, `.github/dependabot.yml`:

  ```yaml
  version: 2
  updates:
    - package-ecosystem: github-actions
      directory: /
      schedule: { interval: weekly }
  ```

- `permissions: contents: read` at the top; `contents: write` on the release job only.
- `persist-credentials: false` on every checkout.
- Triggers `push` and `pull_request` only; never `pull_request_target` in a generated file.
- No `${{ github.event.* }}` (titles, branch names) inside `run:`; pass it through `env:`.
- Lint the file before committing when a linter is installed: `actionlint` (GitHub, Gitea,
  Forgejo), `zizmor` (security), `glab ci lint` (GitLab). Not installed: say which one would
  have checked it, don't install it.

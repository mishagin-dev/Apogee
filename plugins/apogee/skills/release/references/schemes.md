# Versioning schemes

A project numbers its releases one of three ways. The scheme is a project fact, kept as one line
in the root `CLAUDE.md` Project Rules: `Versioning: plain`, `Versioning: prerelease` or
`Versioning: build`. `/apogee:init` asks it; `/apogee:release` reads it.

| Scheme | Versions | Tag | For |
|---|---|---|---|
| `plain` | `1.4.0` | `1.4.0` | libraries, services, tools |
| `prerelease` | `1.4.0-alpha.1`, `-beta.2`, `-rc.1`, then `1.4.0` | each of them | software tried by users before it is final |
| `build` | `1.4.0` plus a build number `57` | `1.4.0` | App Store and Google Play apps |

The core is always numeric `a.b.c`, bumped from the commits as Step 1 of `/apogee:release` says.

## Final tags

A final tag is any version tag without a pre-release suffix. The last one, which the commit scan,
the CHANGELOG range and a hotfix's version count from, is

```bash
git describe --tags --abbrev=0 --exclude '*-alpha.*' --exclude '*-beta.*' --exclude '*-rc.*' [<branch>]
```

(only these three suffixes: a tag prefix like `release-` or `app-` has a hyphen too).

## No line yet

Infer, then ask once through `AskUserQuestion`, the inferred scheme first, and write the line:

- a build number found in section A of the shared reference (Xcode, Android, Flutter) →
  `build`; when the project also has pre-release tags, say that `build` does not make
  pre-releases;
- else a tag with a pre-release suffix, or a stage in the arguments (`/apogee:release beta`) →
  `prerelease`;
- otherwise `plain`.

A `Versioning:` line with any other value counts as no line. Unattended: take the inferred one,
write the line, and say so in the report.

## prerelease

Pre-releases live on the release branch, as git-flow intends: `release/1.4.0` is cut once, each
pre-release is a tag on it, and only the final `1.4.0` goes through `git flow release finish`
into `main`. `main` never carries a pre-release.

- **Which version.** On `release/<core>`:
  - an untagged pre-release in progress (the manifests or the top CHANGELOG section hold
    `<core>-<stage>.N` with no tag of that name) is resumed, whatever the arguments: say so, and
    ask before switching to another stage or the final;
  - else a stage → the next of that stage: `git fetch origin --tags` (when a remote exists),
    then `git tag --list '<prefix><core>-<stage>.*' | sort -V | tail -1`, N one more, or 1;
  - else no stage → the final `<core>`.

  Stages go forward only: `alpha` → `beta` → `rc`; a stage before the last one tagged (`alpha`
  after `rc.1`) → STOP and say so. `/apogee:finish` on a release branch applies the same rules.
- **On `develop`**, a stage cuts `release/<core>` and prepares `<core>-<stage>.N` there (N as
  above, so tags left by an abandoned branch are not reused). A `release/*` branch already open
  (git-flow allows one): switch to it when the tree is clean and its core is the one Step 1
  decided, else STOP and name it.
- **State of a pre-release.** Done: its tag exists. Prepared: its prep commits exist on the
  branch after the previous tag (`docs(changelog): Update for <version>`, and the bump when a
  manifest changed) and the tree is clean: print the hand-over again. Anything else, a failed
  gate included: run B–E of the shared reference again, which skip what is already done. A new
  pre-release on an open branch needs a clean tree first, as a fresh release does.
- **Fixes** found in a pre-release are committed on the branch through `apogee:git-commit`, before
  the next pre-release is prepared; the final finish merges them back into `develop`.
- **Manifests.** SemVer ones (`package.json`, `Cargo.toml`, `composer.json`, `VERSION`) take
  `<version>` as it is; `pyproject.toml` takes the PEP 440 form (`1.4.0a1`, `1.4.0b2`,
  `1.4.0rc1`); app manifests (`MARKETING_VERSION`, `versionName`, Flutter's name part) take the
  core: the App Store refuses a suffix, and the build number is what tells store builds apart.
  Each file is compared with `<version>` in its own form.
- **CHANGELOG.** Every pre-release gets its own `## [<version>]` section, for the commits since
  the previous tag of the series. The final `## [<core>]` covers everything since the last final
  tag; the pre-release sections stay below it as they are.
- **Hand-over of a pre-release** (in place of the finish), for the operator, with the SHA of the
  last prep commit, so the tag lands on the gated tree whatever the terminal has checked out:

  ```
  git tag -a <tag> -m "<version>" <sha>
  git push origin release/<core> <tag>
  ```

  then the release command of section F of the shared reference with `--prerelease` added (`gh
  release create <tag> --prerelease …`, or `gh release edit <tag> --prerelease …` when a release
  job publishes on tag push); a forge without that flag gets notes whose first line says it is a
  pre-release. Until the operator says the tag exists, make no commit on the branch (section F,
  "After the hand-over"). The branch stays open for the next stage or the final.

## build

The build number is what the stores order uploads by: an integer that must grow with every
upload and never go back, also across versions. The version is still `a.b.c` and the tag carries
no build number.

- **Where it lives**: `CURRENT_PROJECT_VERSION` in the build settings of the app and extension
  targets (not test targets) or an `.xcconfig`, `versionCode` in Android `build.gradle` or
  `build.gradle.kts`, the `+N` part of Flutter's `version:` in `pubspec.yaml`. A reference
  (`$(CURRENT_PROJECT_VERSION)` in an `Info.plist`, `$(FLUTTER_BUILD_NUMBER)`,
  `flutter.versionCode`) is not a place: the value is set where it points. Places with different
  values → STOP and list them.
- **The value**: the highest build number across `main`, `develop`, every open `release/*` and
  `hotfix/*` branch and the newest tag (`git show <ref>:<file>`), plus one. A release and a hotfix
  prepared side by side then never share a number.
- **Decided on its own**, not with the version: raise it unless this branch already holds a value
  above every other ref's (a re-run of the same release). A version set ahead of time
  (`MARKETING_VERSION` already `1.5.0` on `develop`) does not skip it, and a release whose number
  a hotfix overtook is raised again when it resumes.
- **Each release and hotfix** writes it in every place, in the version commit.
- **CI that sets the build number** (from the run number, `agvtool` in a workflow) owns it: when
  the CI files do that, the scheme is `plain` for this command, and the line says so
  (`Versioning: plain (build number set by CI)`).
- **Reports and notes** name both: `1.4.0 (57)`.

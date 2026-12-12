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

## No line yet

Infer, then ask once through `AskUserQuestion`, the inferred scheme first, and write the line:

- a tag with a pre-release suffix (`-alpha.`, `-beta.`, `-rc.`) → `prerelease`;
- a build number found in section A of the shared reference (Xcode, Android, Flutter) →
  `build`;
- otherwise `plain`.

Unattended: take the inferred one, write the line, and say so in the report.

## prerelease

Pre-releases live on the release branch, as git-flow intends: `release/1.4.0` is cut once, each
pre-release is a tag on it, and only the final `1.4.0` goes through `git flow release finish`
into `main`. `main` never carries a pre-release.

- **Stages** go forward only: `alpha` → `beta` → `rc`. `N` is one more than the highest existing
  tag of that stage for that core (`git tag --list '<prefix>1.4.0-beta.*'`), starting at 1. A
  stage before the last one released (`alpha` after `rc.1`) → STOP and say so.
- **`/apogee:release alpha|beta|rc`** on `develop` cuts `release/<core>` (the core from Step 1)
  and prepares `<core>-<stage>.1`; on an open `release/<core>` it prepares the next one there.
  Fixes found in a pre-release are committed on that branch through `apogee:git-commit`; the
  final finish merges them back into `develop`.
- **`/apogee:release`** without a stage, on a `release/<core>` with pre-release tags, prepares
  the final `<core>`. On `develop` it is a plain release with no pre-releases.
- **Done or not**: the pre-release `<version>` is done when its tag exists. Manifests already at
  `<version>` and no tag: the hand-over was printed and not yet run; print it again.
- **Manifests**: SemVer ones (`package.json`, `Cargo.toml`, `composer.json`, `VERSION`) take
  `<version>` as it is; `pyproject.toml` takes the PEP 440 form (`1.4.0a1`, `1.4.0b2`,
  `1.4.0rc1`); store manifests (`MARKETING_VERSION`, `versionName`, Flutter's name part) take the
  core only, since the stores refuse a suffix.
- **CHANGELOG**: a pre-release gets its own `## [<version>]` section, for the commits since the
  previous tag of the series. The final `## [<core>]` covers everything since the last final tag
  (pre-release tags excluded: `git describe --tags --abbrev=0 --exclude '*-*'`); the pre-release
  sections stay below it as they are.
- **Hand-over of a pre-release** (in place of the finish), for the operator:

  ```
  git tag -a <tag> -m "<version>"
  git push origin release/<core> <tag>
  gh release create <tag> --prerelease --notes-file "<notes path>" --verify-tag
  ```

  The release branch stays open for the next stage or the final. A tag is the operator's, like
  every tag (ADR 0007).

## build

The build number is what the stores order uploads by: an integer that must grow with every
upload and never go back, also across versions. The version is still `a.b.c` and the tag carries
no build number.

- **Where it lives**: `CURRENT_PROJECT_VERSION` (Xcode build settings, every configuration of
  every app and extension target, or an `.xcconfig`), `versionCode` (Android `build.gradle` or
  `build.gradle.kts`), the `+N` part of Flutter's `version:` in `pubspec.yaml`. Several places
  with different values → STOP and list them.
- **Each release and hotfix** sets it to the highest value found plus one, in every place, in the
  same commit as the version. A re-run that finds the version already bumped leaves the build
  number as it is.
- **CI that sets the build number** (from the run number, `agvtool` in a workflow) owns it: when
  the CI files do that, the scheme is `plain` for this command, and the line says so
  (`Versioning: plain (build number set by CI)`).
- **Reports and notes** name both: `1.4.0 (57)`.

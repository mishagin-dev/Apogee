# ADR 0014: Three versioning schemes for host projects

Status: accepted, 2026-12-12

## Context

`/apogee:release` knew one way to number a release: SemVer `a.b.c` from the commits, written into
whatever manifest declares a version. Host projects need two more. Some ship alpha, beta and
release-candidate builds to testers before the final; apps for the App Store and Google Play
carry a build number that must grow with every upload, across versions, and that the release
never touched. The owner prefers a numeric `a.b.c` core in every case.

## Decision

1. **Three schemes, one per project**: `plain` (`a.b.c`), `prerelease` (`a.b.c-alpha.N`,
   `-beta.N`, `-rc.N`, then `a.b.c`) and `build` (`a.b.c` plus a build number). The scheme is a
   project fact, one `Versioning:` line in the root `CLAUDE.md` Project Rules. `/apogee:init`
   asks it, `--migrate` asks it when the line is missing, and `/apogee:release` without a line
   infers it from the tags and manifests, asks once and writes it.
2. **Pre-releases are tags on the release branch.** `release/<core>` is cut once; each
   pre-release is an annotated tag on it, published with the branch; only the final goes through
   `git flow release finish` into `main`. `main` stays production. Stages go forward only; the
   final's CHANGELOG covers everything since the last final tag, and the commit scan for the bump
   ignores pre-release tags.
3. **Each manifest takes the form it allows**: SemVer manifests the full pre-release version,
   `pyproject.toml` its PEP 440 form, store manifests (`MARKETING_VERSION`, `versionName`) the
   core only.
4. **The build number rises by one with every release and hotfix**, from the highest value found
   in every place it is set (Xcode build settings, Android `versionCode`, Flutter's `+N`), in the
   version commit. The tag stays `a.b.c`. A CI that sets the build number itself owns it, and the
   project's scheme is then `plain`.
5. **Detection learns the app manifests** in every scheme: Xcode, Android and Flutter versions
   are bumped like any other manifest.
6. **The wall is unchanged** (ADR 0007): a pre-release tag and its push are printed for the
   operator, as the finish is.

## Consequences

- The release skill gains a reference, `schemes.md`; the shared preparation names what each
  scheme changes instead of branching everywhere.
- A hotfix's version is the last final tag with its patch bumped.
- Not covered: build numbers for uploads between releases (TestFlight builds from a branch),
  which belong to CD and are not generated (ADR 0013); combining pre-releases with a build
  number, until a project needs it.

## Rejected

- **Merging pre-releases into `main`**: `main` would carry untested builds, and every hotfix
  would start from one.
- **The build number in the tag** (`1.4.0+57`): SemVer build metadata is ignored for ordering,
  and the stores never read the tag.
- **A script for the bump**: the formats are edited by targeted replacements already, and the
  scheme rules are few; a script is worth it once a fourth format needs parsing.

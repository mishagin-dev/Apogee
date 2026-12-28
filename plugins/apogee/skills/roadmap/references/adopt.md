# Adopt: the as-is inventory of an existing project

`adopt` plans a project that already has code. The first milestone ships what works; nothing new
goes into it. The inventory below is what makes that possible. The grammar is
[format.md](format.md); the rest of the pipeline is the one in `SKILL.md`.

## The brief for `apogee:scout`

Call `apogee:scout` once, with `subagent_type`, its call name and the brief only. Read-only. The brief asks for,
with the file or command behind each line:

- `docs/apogee/ai-context/spec.md` and `progress.md`: the features and plans the project records.
- `CHANGELOG.md`: what was released and under which headings.
- Tags and their dates: `git tag --sort=-creatordate --format='%(refname:short) %(creatordate:short)'`.
- `git log --oneline <last tag>..HEAD`: what merged after the last release.
- Open work branches (`git branch --list 'feature/*' 'bugfix/*'`) and what each changes against
  `develop`.
- `br list --format json`, when `.beads/` exists: open and in-progress issues.
- Counts of `TODO` and `FIXME` by directory, not the lines.

It returns a list of features, each with its sources, not a judgement. A source it could not read
is named as such.

**A plan kept elsewhere.** When the owner already keeps the plan in Linear (`trackers.json`
names the project, or the owner says so), read it too: `apogee:tracker`, job `snapshot`
([trackers.md](trackers.md)). Its milestones and issues are the owner's plan: they feed the
inventory and the milestones, and an item that is one of those issues keeps its title, so the
first `publish` pairs them (`roadmap.py bind`) instead of making copies.

## The five as-is classes

Every feature of `analysis.md` carries `[as-is: <class>]`. Assign it from evidence, not from how
the code looks.

| Class | Evidence required |
|---|---|
| `shipped` | It is in a tagged release: the changelog entry or the code at that tag |
| `working-unreleased` | Merged after the last tag, and its tests pass (run them; a claim is not evidence) |
| `half-built` | Code exists, but no path a user can complete from start to finish |
| `planned` | Named in the docs or the tracker only; no code |
| `broken` | A failing test or a recorded known issue names it |

A feature with no evidence for a class is `planned` until someone shows otherwise. Two classes
fit: take the weaker one.

## Half-built work

List every `half-built` feature to the owner and ask for each, through `AskUserQuestion`:

1. **Finish in `M1`**: only when a must-have path of `M1` cannot work without it.
2. **Park**: move to a later milestone with a Deferred reason.
3. **Cut**: move to `Never` with a reason.

Recommend park by default: unfinished work is how an `M1` stops being a release.

## What goes into `M1`

`M1` ships what already works and adds no new feature: the `working-unreleased` features, the
`broken` ones that block them, and any finish chosen above. Its criteria prove that the existing
behaviour holds, not that something new exists. Every `planned` feature goes to a later milestone,
`Later` or `Never`; the later milestones are cut from them as in [slicing.md](slicing.md), and the
cut pass applies to `M1` as usual.

## Names, not versions

Milestones are named, never numbered after versions. A project at 5.5.0 gets `M1`, not "0.1.0"
or "5.6.0": the number of the release that ships `M1` is derived by `/apogee:release` and recorded
as `released-as` afterwards. The mode is `adopt` in the frontmatter, and `analysis.md` carries
`[as-is: …]` on every feature.

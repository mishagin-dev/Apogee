#!/usr/bin/env bash
# Tests of skills/roadmap/scripts/roadmap.py over tests/fixtures/roadmap: the clean pair lints
# clean, each other fixture breaks the rule its directory is named after (the part before a dot),
# and start/status/freeze work on a copy of the clean pair. Runs under /bin/bash (3.2 on macOS).
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/.." && pwd)
script="$repo_root/plugins/apogee/skills/roadmap/scripts/roadmap.py"
fixtures="$repo_root/tests/fixtures/roadmap"
sb=$(mktemp -d)
trap 'rm -rf "$sb"' EXIT

fail=0
out=""
rc=0

run() {  # run <command...>: sets out and rc without tripping set -e
  rc=0
  out=$("$@" 2>&1) || rc=$?
}

verdict() {  # verdict <label> <ok|bad>
  if [ "$2" = ok ]; then
    echo "ok   $1"
  else
    echo "FAIL $1"
    fail=1
  fi
}

expect_rc() {  # expect_rc <label> <exit code> <command...>
  local label=$1 want=$2
  shift 2
  run "$@"
  if [ "$rc" -eq "$want" ]; then verdict "$label" ok; else verdict "$label (exit $rc, wanted $want): $out" bad; fi
}

expect_line() {  # expect_line <label> <file> <exact line>
  if grep -qxF -- "$3" "$2"; then verdict "$1" ok; else verdict "$1 (no line '$3' in $(basename "$2"))" bad; fi
}

expect_rc "clean pair lints clean" 0 python3 "$script" lint "$fixtures/clean"
[ -z "$out" ] && verdict "clean pair prints nothing" ok || verdict "clean pair prints nothing: $out" bad

for dir in "$fixtures"/*/; do
  name=$(basename "$dir")
  case "$name" in clean|clean-*) continue ;; esac
  rule=${name%%.*}
  run python3 "$script" lint "$dir"
  if [ "$rc" -eq 1 ] && grep -q ": $rule: " <<<"$out"; then verdict "$name reports $rule" ok; else verdict "$name reports $rule (exit $rc): $out" bad; fi
done

work="$sb/work"
mkdir "$work"
cp "$fixtures/clean/analysis.md" "$fixtures/clean/roadmap.md" "$work/"
expect_rc "start M2 is refused while M1 is planned" 1 python3 "$script" start "$work" M2 --today 2026-12-14
cmp -s "$fixtures/clean/roadmap.md" "$work/roadmap.md" && verdict "a refused start writes nothing" ok || verdict "a refused start writes nothing" bad

expect_rc "start M1" 0 python3 "$script" start "$work" M1 --today 2026-12-14
expect_line "start sets status" "$work/roadmap.md" "- status: active"
expect_line "start sets started" "$work/roadmap.md" "- started: 2026-12-14"
expect_line "start sets deadline" "$work/roadmap.md" "- deadline: 2026-12-28"
expect_line "start sets the frontmatter deadline" "$work/roadmap.md" "deadline: 2026-12-28"
expect_line "start keeps the frontmatter current" "$work/roadmap.md" "current: M1"
grep -Eq '^- criteria-hash: [0-9a-f]{16}$' "$work/roadmap.md" && verdict "start sets criteria-hash" ok || verdict "start sets criteria-hash" bad
changed=$(diff "$fixtures/clean/roadmap.md" "$work/roadmap.md" | grep -c '^[<>]' || true)
[ "$changed" -eq 10 ] && verdict "start rewrites five lines only" ok || verdict "start rewrites five lines only ($changed diff lines)" bad
expect_rc "a started roadmap lints clean" 0 python3 "$script" lint "$work"
expect_rc "start M1 twice is refused" 1 python3 "$script" start "$work" M1 --today 2026-12-15
shipped="$sb/shipped"
mkdir "$shipped"
cp "$work/analysis.md" "$shipped/"
python3 -c 'import sys
text = open(sys.argv[1]).read()
m1, rest = text.split("## M2", 1)
m1 = m1.replace("- status: active", "- status: shipped").replace("- released-as:", "- released-as: 1.0.0")
m1 = m1.replace("- [ ] F-", "- [x] F-").replace("- [ ] T-", "- [x] T-")
open(sys.argv[2], "w").write(m1 + "## M2" + rest)' "$work/roadmap.md" "$shipped/roadmap.md"
expect_rc "start the next milestone after one shipped" 0 python3 "$script" start "$shipped" M2 --today 2027-01-05
expect_line "start moves the frontmatter to the next milestone" "$shipped/roadmap.md" "current: M2"
expect_rc "the next milestone lints clean" 0 python3 "$script" lint "$shipped"

# A milestone closed without a release, and the release that later goes out from its commit.
built="$sb/built"
mkdir "$built"
git -C "$built" init -q -b develop
git -C "$built" config user.email t@example.com
git -C "$built" config user.name t
git -C "$built" config commit.gpgsign false
git -C "$built" config tag.gpgsign false
git -C "$built" commit -q --allow-empty -m "milestone one"
sha=$(git -C "$built" rev-parse HEAD)
cp "$work/analysis.md" "$work/roadmap.md" "$built/"
expect_rc "done is refused while must-haves are open" 1 python3 "$script" done "$built" M1
cmp -s "$work/roadmap.md" "$built/roadmap.md" && verdict "a refused done writes nothing" ok || verdict "a refused done writes nothing" bad
python3 -c 'import sys
text = open(sys.argv[1]).read()
m1, rest = text.split("## M2", 1)
open(sys.argv[1], "w").write(m1.replace("- [ ] ", "- [x] ") + "## M2" + rest)' "$built/roadmap.md"
cp "$built/roadmap.md" "$sb/ticked.md"
git -C "$built" config gitflow.branch.develop trunk
expect_rc "done is refused when the develop branch is missing" 1 python3 "$script" done "$built" M1
git -C "$built" config gitflow.branch.develop develop
sed 's/^- target: 1.0.0$/- target: soon/' "$sb/ticked.md" > "$built/roadmap.md"
expect_rc "done is refused on a roadmap that does not lint" 1 python3 "$script" done "$built" M1
cp "$sb/ticked.md" "$built/roadmap.md"
expect_rc "done closes a milestone without a release" 0 python3 "$script" done "$built" M1
expect_line "done writes the commit" "$built/roadmap.md" "- built: $sha"
expect_line "done moves the frontmatter on" "$built/roadmap.md" "current: M2"
expect_rc "a roadmap with a done milestone lints clean" 0 python3 "$script" lint "$built"
expect_rc "the next milestone starts with nothing released" 0 python3 "$script" start "$built" M2 --today 2026-12-20
git -C "$built" commit -q --allow-empty -m "milestone two, in work"
run python3 "$script" status "$built" --today 2026-12-20
grep -qx 'M1 1.0.0 MVP: done, not released' <<<"$out" && verdict "status lists what waits for a release" ok || verdict "status: $out" bad
git -C "$built" tag -a 1.0.0-rc.1 -m rc "$sha"
git -C "$built" tag -a 1.0.0 -m 1.0.0 "$sha"
run python3 "$script" status "$built" --today 2026-12-20
grep -qx 'M1 1.0.0 MVP: done, released in 1.0.0, not recorded yet' <<<"$out" && verdict "status finds the final release by the commit" ok || verdict "status after the release: $out" bad

# A shipped milestone holds no unticked must-have: it moves, with a Deferred line, or the lint refuses.
open_must="$sb/open-must"
mkdir "$open_must"
cp "$shipped/analysis.md" "$open_must/"
sed 's/^- \[x\] F-04 /- [ ] F-04 /' "$shipped/roadmap.md" > "$open_must/roadmap.md"
run python3 "$script" lint "$open_must"
if [ "$rc" -eq 1 ] && grep -q ': shipped-open: ' <<<"$out"; then verdict "lint refuses an unticked must-have of a shipped milestone" ok; else verdict "lint, unticked must-have of a shipped milestone (exit $rc): $out" bad; fi

run python3 "$script" status "$work" --json --today 2026-12-17
summary=$(python3 -c 'import json, sys; d = json.loads(sys.stdin.read()); print(d["days_left"], d["frozen"])' <<<"$out")
[ "$summary" = "11 True" ] && verdict "status --json days_left and frozen" ok || verdict "status --json days_left and frozen ($summary)" bad
run python3 "$script" status "$work" --today 2026-12-17
[ "$out" = "M1 1.0.0 MVP: active, 11 days left, 5 must-haves and 3 criteria open" ] && verdict "status human line" ok || verdict "status human line: $out" bad

sed 's/returns 403/returns 404/' "$work/roadmap.md" > "$sb/edited.md"
mv "$sb/edited.md" "$work/roadmap.md"
run python3 "$script" lint "$work"
if [ "$rc" -eq 1 ] && grep -q ': criteria-frozen: ' <<<"$out"; then verdict "an edited criterion trips the freeze" ok; else verdict "an edited criterion trips the freeze (exit $rc): $out" bad; fi
awk '{ print } /^### Exceptions$/ && !done { print "- 2026-12-15 criterion reworded: the status code was wrong"; done = 1 }' "$work/roadmap.md" > "$sb/excused.md"
mv "$sb/excused.md" "$work/roadmap.md"
expect_rc "a dated Exceptions line alone does not clear the freeze" 1 python3 "$script" lint "$work"
expect_rc "except without a line of that day is refused" 1 python3 "$script" except "$work" M1 --today 2026-12-16
expect_rc "except records the reworded criteria" 0 python3 "$script" except "$work" M1 --today 2026-12-15
expect_rc "a recorded exception clears the freeze" 0 python3 "$script" lint "$work"
# started and budget are never excused: a changed one is refused by except, line of today or not.
cp "$work/roadmap.md" "$sb/roadmap.recorded"
sed 's/^- started: 2026-12-14$/- started: 2026-12-15/' "$sb/roadmap.recorded" > "$work/roadmap.md"
run python3 "$script" lint "$work"
if [ "$rc" -eq 1 ] && grep -q ': criteria-frozen: started or budget changed' <<<"$out"; then verdict "a changed started trips the freeze" ok; else verdict "a changed started trips the freeze (exit $rc): $out" bad; fi
run python3 "$script" except "$work" M1 --today 2026-12-15
if [ "$rc" -eq 1 ] && grep -q 'they never change' <<<"$out"; then verdict "except refuses a changed started, with a line dated today" ok; else verdict "except, changed started (exit $rc): $out" bad; fi
cp "$sb/roadmap.recorded" "$work/roadmap.md"
expect_rc "restoring started clears the freeze" 0 python3 "$script" lint "$work"

russian="$sb/russian"
mkdir "$russian"
cp "$fixtures/clean-ru/analysis.md" "$fixtures/clean-ru/roadmap.md" "$russian/"
expect_rc "a roadmap with Russian text lints clean" 0 python3 "$script" lint "$russian"
expect_rc "start M1 with Russian text" 0 python3 "$script" start "$russian" M1 --today 2026-12-14
expect_rc "a started Russian roadmap lints clean" 0 python3 "$script" lint "$russian"
run python3 "$script" status "$russian" --today 2026-12-17
[ "$out" = "M1 1.0.0 Основа: active, 11 days left, 5 must-haves and 3 criteria open" ] && verdict "status prints a Cyrillic name" ok || verdict "status prints a Cyrillic name: $out" bad
run python3 "$script" status "$russian" --json --today 2026-12-17
grep -qF '"name": "Основа"' <<<"$out" && verdict "status --json keeps Cyrillic readable" ok || verdict "status --json keeps Cyrillic readable: $out" bad

blocked="$sb/blocked"
mkdir "$blocked"
cp "$fixtures/scope-size/analysis.md" "$fixtures/scope-size/roadmap.md" "$blocked/"
expect_rc "start is refused on a roadmap that does not lint" 1 python3 "$script" start "$blocked" M1 --today 2026-12-14
grep -q '^- status: planned$' "$blocked/roadmap.md" && verdict "a refused lint writes nothing" ok || verdict "a refused lint writes nothing" bad

track="$sb/track"
mkdir "$track"
cp "$fixtures/clean/analysis.md" "$track/analysis.md"
cp "$fixtures/clean/roadmap.md" "$track/roadmap-ios.md"
expect_rc "lint --track reads roadmap-<track>.md" 0 python3 "$script" lint "$track" --track ios
expect_rc "lint without the track has no roadmap.md" 2 python3 "$script" lint "$track"
expect_rc "lint of a missing directory" 2 python3 "$script" lint "$sb/nowhere"
expect_rc "the self-test runs isolated, from another directory" 0 bash -c 'cd / && exec python3 -I "$1" --test' _ "$script"
ln -s "$script" "$sb/rm-link.py"
expect_rc "a symlink to the script finds its modules" 0 bash -c 'cd / && exec python3 -I "$@"' _ "$sb/rm-link.py" lint "$track" --track ios

# Two tracks over one analysis: the ios track places features of its own (F-101 to F-110), and each
# track lints clean beside the other. The same text in both tracks places every feature twice.
two="$sb/two"
mkdir "$two"
{
  sed -n '1,/^- F-10 /p' "$fixtures/clean/analysis.md"
  for n in 01 02 03 04 05 06 07 08 09 10; do echo "- F-1$n Feature $n of the second track"; done
  sed '1,/^- F-10 /d' "$fixtures/clean/analysis.md"
} > "$two/analysis.md"
cp "$fixtures/clean/roadmap.md" "$two/roadmap.md"
sed 's/F-\([0-9][0-9]\)/F-1\1/g' "$fixtures/clean/roadmap.md" > "$two/roadmap-ios.md"
expect_rc "two tracks: the main track lints clean" 0 python3 "$script" lint "$two"
expect_rc "two tracks: the ios track lints clean" 0 python3 "$script" lint "$two" --track ios
expect_rc "two tracks: start M1 of the ios track" 0 python3 "$script" start "$two" M1 --track ios --today 2026-12-14
expect_rc "two tracks: the main track still lints clean" 0 python3 "$script" lint "$two"
cp "$two/roadmap.md" "$two/roadmap-ios.md"
run python3 "$script" lint "$two" --track ios
if [ "$rc" -eq 1 ] && grep -q ': feature-placement: .*another track' <<<"$out"; then verdict "a feature placed in two tracks is refused" ok; else verdict "a feature placed in two tracks (exit $rc): $out" bad; fi

# An id appears once in a roadmap: T-01 again in M2 is refused, and names the first line.
dup="$sb/dup"
mkdir "$dup"
cp "$fixtures/clean/analysis.md" "$dup/"
awk '{ print } /^- \[ \] F-05 Roles/ { print "- [ ] ~T-01 Again" }' "$fixtures/clean/roadmap.md" > "$dup/roadmap.md"
run python3 "$script" lint "$dup"
if [ "$rc" -eq 1 ] && grep -q ': item-duplicate: T-01 is already placed on line ' <<<"$out"; then verdict "a T- id repeated in another milestone is refused" ok; else verdict "a repeated T- id (exit $rc): $out" bad; fi

# The join commands in a throwaway project: a git repository on a work branch, the started clean
# roadmap in docs/apogee/roadmap, and a stub br that keeps its epics in .beads/state.json.
proj="$sb/proj"
mkdir -p "$proj/docs/apogee/roadmap" "$proj/.beads" "$sb/bin"
git -C "$proj" init -q -b feature/sign-in
cp "$work/analysis.md" "$work/roadmap.md" "$proj/docs/apogee/roadmap/"
cat > "$sb/bin/br" <<'STUB'
#!/usr/bin/env python3
import json, sys
path = ".beads/state.json"
epics = json.load(open(path))
args = sys.argv[1:]
by_id = {e["id"]: e for e in epics}
if args[0] == "ready":
    print(json.dumps([e for e in epics if e["status"] != "closed"]))
elif args[0] == "list":
    # A list without `-t` also holds a slugged task, which `ready` and `audit` never see.
    task = [] if "-t" in args else [{"id": "proj-sign-in-zq4x", "title": "Sign in flow", "status": "open",
                                     "issue_type": "task", "labels": []}]
    print(json.dumps({"issues": epics + task, "has_more": False}))
elif args[:3] == ["config", "get", "issue_prefix"]:
    print(json.dumps({"key": "issue_prefix", "value": "proj"}))
elif args[0] == "show":
    print(json.dumps([by_id[args[1]]] if args[1] in by_id else []))
elif args[:2] == ["label", "add"]:
    by_id[args[2]]["labels"].append(args[4])
elif args[:2] == ["label", "remove"]:
    by_id[args[2]]["labels"].remove(args[4])
json.dump(epics, open(path, "w"))
STUB
chmod +x "$sb/bin/br"
echo '[{"id": "e1", "title": "Sign in", "status": "open", "labels": []},
       {"id": "e2", "title": "Roles", "status": "open", "labels": ["roadmap:F-05"]},
       {"id": "e3", "title": "Loose", "status": "open", "labels": []}]' > "$proj/.beads/state.json"

in_proj() { (cd "$proj" && PATH="$sb/bin:$PATH" python3 "$script" "$@"); }

run in_proj scope
[ "$(head -n 1 <<<"$out")" = "M1 1.0.0 MVP: active" ] && verdict "scope names the milestone and its target" ok || verdict "scope: $out" bad
grep -qxF -- "- [ ] F-01 Sign in for one seeded admin" <<<"$out" && verdict "scope lists the items" ok || verdict "scope lists the items: $out" bad
expect_rc "link the current branch" 0 in_proj link F-01
[ "$(git -C "$proj" config --get branch.feature/sign-in.apogeeRoadmap)" = F-01 ] && verdict "link writes the branch config" ok || verdict "link writes the branch config" bad
run in_proj item
[ "$out" = F-01 ] && verdict "item reads the branch config" ok || verdict "item reads the branch config: $out" bad
expect_rc "link an epic" 0 in_proj link F-01 --epic e1
grep -qF '"roadmap:F-01"' "$proj/.beads/state.json" && verdict "link labels the epic through br" ok || verdict "link labels the epic through br" bad
expect_rc "link develop is refused" 1 in_proj link F-01 --branch develop
expect_rc "link an item in Never is refused" 1 in_proj link F-10
run in_proj link F-09 --branch feature/dashboard
if [ "$rc" -eq 1 ] && grep -q '/apogee:roadmap add' <<<"$out"; then verdict "link an item in Later is refused, and says how to move it" ok; else verdict "link an item in Later (exit $rc): $out" bad; fi
run in_proj ready --json
groups=$(python3 -c 'import json, sys; d = json.loads(sys.stdin.read()); print(*[",".join(e["id"] for e in d[k]) for k in ("run", "deferred", "unlinked")], d["halt"])' <<<"$out")
[ "$groups" = "e1 e2 e3 []" ] && verdict "ready splits run, deferred and unlinked" ok || verdict "ready: $groups" bad
expect_rc "through records the end of the plan" 0 python3 "$script" through "$proj/docs/apogee/roadmap" M1
expect_rc "a roadmap with a recorded plan lints clean" 0 python3 "$script" lint "$proj/docs/apogee/roadmap"
run in_proj ready
grep -qx 'then build M1 (plan through M1): e1' <<<"$out" && verdict "ready says what follows" ok || verdict "ready says what follows: $out" bad
run in_proj tick --epic e1
[ "$out" = "not yet: epic e1 is open" ] && verdict "tick waits for the epic to close" ok || verdict "tick waits: $out" bad
run in_proj tick F-01
if [ "$out" = "not yet: F-01 still has open epics e1" ] && grep -qxF -- "- [ ] F-01 Sign in for one seeded admin" "$proj/docs/apogee/roadmap/roadmap.md"; then verdict "tick without --epic waits for the open epic" ok; else verdict "tick without --epic: $out" bad; fi
sed 's/"id": "e1", "title": "Sign in", "status": "open"/"id": "e1", "title": "Sign in", "status": "closed"/' "$proj/.beads/state.json" > "$sb/state.json"
mv "$sb/state.json" "$proj/.beads/state.json"
run in_proj tick --epic e1
[ "$out" = "ticked F-01 in M1" ] && verdict "tick a closed epic" ok || verdict "tick a closed epic: $out" bad
expect_line "tick writes the box" "$proj/docs/apogee/roadmap/roadmap.md" "- [x] F-01 Sign in for one seeded admin"
expect_rc "a ticked roadmap lints clean" 0 python3 "$script" lint "$proj/docs/apogee/roadmap"
run in_proj audit
[ "$out" = "epic e3 is not linked: Loose" ] && verdict "audit names the unlinked epic" ok || verdict "audit: $out" bad
# The br path of the title check: the stub's prefix and slugged task, read from the project of the
# directory given, wherever lint runs from.
cp "$proj/docs/apogee/roadmap/roadmap.md" "$sb/roadmap.good"
sed 's/^\(- \[.\] F-01 .*\)$/\1 (proj-zq4x)/' "$sb/roadmap.good" > "$proj/docs/apogee/roadmap/roadmap.md"
run env PATH="$sb/bin:$PATH" python3 "$script" lint "$proj/docs/apogee/roadmap"
if [ "$rc" -eq 1 ] && grep -q 'names proj-zq4x' <<<"$out"; then verdict "lint refuses a br id shortened to prefix and hash" ok; else verdict "lint, shortened br id (exit $rc): $out" bad; fi
sed 's/^\(- \[.\] F-01 .*\)$/\1 (proj-data)/' "$sb/roadmap.good" > "$proj/docs/apogee/roadmap/roadmap.md"
run env PATH="$sb/bin:$PATH" python3 "$script" lint "$proj/docs/apogee/roadmap"
[ "$rc" -eq 0 ] && verdict "lint passes the prefix before an ordinary word" ok || verdict "lint, prefix and word (exit $rc): $out" bad
cp "$sb/roadmap.good" "$proj/docs/apogee/roadmap/roadmap.md"
rm -r "$proj/.beads"
expect_rc "link an epic without beads" 2 in_proj link F-01 --epic e1

# The tracker view, without beads: sync writes the operations, a results file stands in for the
# tracker agent, record remembers them, and the next sync has nothing left to send.
rm_dir="$proj/docs/apogee/roadmap"
expect_rc "sync without trackers.json is refused" 1 in_proj sync
expect_rc "sync --check before sync is refused" 1 in_proj sync --check
echo '{"linear": {"team": "T", "projects": {"main": "P"}}}' > "$rm_dir/trackers.json"
expect_rc "sync without a beads block title is refused" 1 in_proj sync
echo '{"linear": {"team": "T", "projects": {"main": "P"}, "beads_title": "Links"}}' > "$rm_dir/trackers.json"
expect_rc "sync without body sections is refused" 1 in_proj sync
echo '{"linear": {"team": "T", "projects": {"main": "P"}, "beads_title": "Links",
            "sections": {"result": "Result", "done": "Done when", "check": "How to check"}}}' > "$rm_dir/trackers.json"
run in_proj sync
grep -q '^write .*item-F-01.md: item F-01 ' <<<"$out" && verdict "sync names the bodies to write" ok || verdict "sync names the bodies: $out" bad
expect_rc "sync --check refuses bodies not written" 1 in_proj sync --check
# The operations are stale once the roadmap's text changes after sync wrote them.
cp "$rm_dir/roadmap.md" "$sb/roadmap.fresh"
sed 's/^\(- \[.\] F-01 .*\)$/\1 changed/' "$sb/roadmap.fresh" > "$rm_dir/roadmap.md"
run in_proj sync --check
if [ "$rc" -eq 1 ] && grep -q 'roadmap or its tracker files changed' <<<"$out"; then verdict "sync --check refuses operations older than the roadmap" ok; else verdict "sync --check, stale (exit $rc): $out" bad; fi
cp "$sb/roadmap.fresh" "$rm_dir/roadmap.md"
cp "$rm_dir/trackers.json" "$sb/trackers.fresh"
sed 's/"beads_title": "Links"/"beads_title": "Other"/' "$sb/trackers.fresh" > "$rm_dir/trackers.json"
run in_proj sync --check
if [ "$rc" -eq 1 ] && grep -q 'tracker files changed' <<<"$out"; then verdict "sync --check refuses operations older than trackers.json" ok; else verdict "sync --check, stale trackers (exit $rc): $out" bad; fi
cp "$sb/trackers.fresh" "$rm_dir/trackers.json"
# A plan number in an item's line is refused by lint and by sync, which leaves ops.json as it was.
cp "$rm_dir/roadmap.md" "$sb/roadmap.good"
cp "$rm_dir/sync/ops.json" "$sb/ops.good"
sed 's/^\(- \[.\] F-01 .*\)$/\1 (R38)/' "$sb/roadmap.good" > "$rm_dir/roadmap.md"
expect_rc "lint refuses a plan number in an item line" 1 python3 "$script" lint "$rm_dir"
expect_rc "sync refuses a plan number in an item line" 1 in_proj sync
grep -q 'names R38' <<<"$out" && verdict "sync names the code to reword" ok || verdict "sync names the code to reword: $out" bad
cmp -s "$sb/ops.good" "$rm_dir/sync/ops.json" && verdict "a refused sync leaves ops.json as it was" ok || verdict "a refused sync leaves ops.json as it was" bad
cp "$sb/roadmap.good" "$rm_dir/roadmap.md"
python3 -c 'import json, sys
ops = json.load(open(sys.argv[1]))
sys.exit(0 if ops["resolve"] == {"team": "T", "projects": ["P"]} else 1)' "$rm_dir/sync/ops.json" \
  && verdict "a first sync asks for the team and the project UUIDs" ok || verdict "a first sync: resolve" bad
# What the tracker agent writes: the UUIDs it looked up, then one result per operation.
python3 -c 'import json, sys
ops = json.load(open(sys.argv[1]))["ops"]
results = {op["key"]: {"id": "L-%d" % n} for n, op in enumerate(ops)}
for n, op in enumerate(ops):
    if not op["key"].startswith("milestone:"):
        results[op["key"]]["uuid"] = "u-%d" % n
results["resolved"] = {"team": "team-uuid", "projects": {"P": "proj-uuid"}, "issues": {}}
json.dump(results, open(sys.argv[2], "w"))' "$rm_dir/sync/ops.json" "$rm_dir/sync/results.json"
expect_rc "record the results" 0 in_proj record
python3 -c 'import json, sys
links = json.load(open(sys.argv[1]))
ok = links["linear_ids"] == {"team": {"T": "team-uuid"}, "projects": {"P": "proj-uuid"}} \
    and all(e["uuid"].startswith("u-") for kind in ("items", "steps") for e in links[kind].values()) \
    and all("uuid" not in e for e in links["milestones"].values())
sys.exit(0 if ok else 1)' "$rm_dir/links.json" \
  && verdict "record remembers the UUIDs and the resolved team and project" ok || verdict "record remembers the UUIDs" bad
run in_proj sync
[ "$out" = "Linear is level with the roadmap" ] && verdict "sync after record has nothing to send" ok || verdict "sync after record: $out" bad
# A br slug standing alone in an item's line is refused like any other token of technical shape,
# and allowed word by word with `term add`.
mkdir "$proj/.beads"
echo '[]' > "$proj/.beads/state.json"
cp "$rm_dir/roadmap.md" "$sb/roadmap.good"
sed 's/^\(- \[.\] F-01 .*\)$/\1 sign-in/' "$sb/roadmap.good" > "$rm_dir/roadmap.md"
run in_proj sync
if [ "$rc" -eq 1 ] && grep -q 'names sign-in' <<<"$out" && grep -q 'roadmap.py term add sign-in' <<<"$out"; then verdict "sync refuses a br slug alone in an item line, and says how to allow it" ok; else verdict "sync, slug alone (exit $rc): $out" bad; fi
expect_rc "term add the slug" 0 in_proj term add sign-in
expect_rc "sync passes once the slug is a term" 0 in_proj sync
expect_rc "term remove the slug" 0 in_proj term remove sign-in
cp "$sb/roadmap.good" "$rm_dir/roadmap.md"

# One verdict for lint, sync and sync --check: each bad title is refused by each command, and
# sync --check refuses it whatever ops.json holds (none, one with no fingerprint, a fresh one).
expect_rc "sync on the good roadmap" 0 in_proj sync
cp "$rm_dir/sync/ops.json" "$sb/ops.fresh"
set_ops() {  # set_ops <absent|nohash|fresh>
  case "$1" in
    absent) rm -f "$rm_dir/sync/ops.json" ;;
    nohash) echo '{"ops": []}' > "$rm_dir/sync/ops.json" ;;
    fresh) cp "$sb/ops.fresh" "$rm_dir/sync/ops.json" ;;
  esac
}
for bad in "(R38)" "(proj-zq4x)" "sign-in"; do
  sed "s/^\(- \[.\] F-01 .*\)\$/\1 $bad/" "$sb/roadmap.good" > "$rm_dir/roadmap.md"
  word=$(tr -d '()' <<<"$bad")
  for cell in "lint" "sync" "sync --check absent" "sync --check nohash" "sync --check fresh"; do
    case "$cell" in
      lint) run in_proj lint "$rm_dir" ;;
      sync) set_ops fresh; run in_proj sync ;;
      *) set_ops "${cell##* }"; run in_proj sync --check ;;
    esac
    if [ "$rc" -eq 1 ] && grep -q "names $word" <<<"$out"; then verdict "$bad is refused by $cell" ok; else verdict "$bad by $cell (exit $rc): $out" bad; fi
  done
done
cp "$sb/roadmap.good" "$rm_dir/roadmap.md"
set_ops nohash
run in_proj sync --check
if [ "$rc" -eq 1 ] && grep -q 'run roadmap.py sync again' <<<"$out"; then verdict "an ops.json without a fingerprint is stale" ok; else verdict "sync --check, ops.json without a fingerprint (exit $rc): $out" bad; fi
set_ops fresh

# Terms: a soft token is allowed by name, a br id never, and the sync output says what was allowed today.
sed 's/^\(- \[.\] F-01 .*\)$/\1 (R38)/' "$sb/roadmap.good" > "$rm_dir/roadmap.md"
expect_rc "term add refuses a br id" 1 in_proj term add proj-zq4x
expect_rc "term add refuses a word that needs no term" 1 in_proj term add ordinary
expect_rc "term add a plan number" 0 in_proj term add R38
run in_proj term list
grep -q '^R38 [0-9-]*$' <<<"$out" && verdict "term list shows the term" ok || verdict "term list: $out" bad
expect_rc "lint passes with the term" 0 in_proj lint "$rm_dir"
run in_proj sync
if [ "$rc" -eq 0 ] && grep -qxF 'terms allowed today: R38' <<<"$out"; then verdict "sync passes with the term and names it" ok; else verdict "sync with a term (exit $rc): $out" bad; fi
expect_rc "term remove, the word given twice" 0 in_proj term remove R38 R38
expect_rc "lint refuses again without the term" 1 in_proj lint "$rm_dir"
expect_rc "sync refuses again without the term" 1 in_proj sync
# What only the project itself knows: a file git tracks and a tracker key that links.json holds.
echo x > "$proj/main.rs"
git -C "$proj" add main.rs
sed 's/^\(- \[.\] F-01 .*\)$/\1 in main.rs/' "$sb/roadmap.good" > "$rm_dir/roadmap.md"
run in_proj lint "$rm_dir"
if [ "$rc" -eq 1 ] && grep -q 'names main.rs' <<<"$out" && ! grep -q 'term add' <<<"$out"; then verdict "lint refuses a tracked file, with no term offered" ok; else verdict "lint, tracked file (exit $rc): $out" bad; fi
expect_rc "sync refuses a tracked file" 1 in_proj sync
run in_proj term add main.rs
if [ "$rc" -eq 1 ] && grep -q 'a file of the project' <<<"$out"; then verdict "term add refuses a tracked file" ok; else verdict "term add, tracked file (exit $rc): $out" bad; fi
git -C "$proj" rm -q --cached main.rs
rm "$proj/main.rs"
key=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["items"]["F-01"]["linear"].split("-")[0])' "$rm_dir/links.json")
sed "s/^\(- \[.\] F-01 .*\)$/\1 ($key-99)/" "$sb/roadmap.good" > "$rm_dir/roadmap.md"
run in_proj lint "$rm_dir"
if [ "$rc" -eq 1 ] && grep -q "names $key-99" <<<"$out"; then verdict "lint refuses an id of the tracker links.json names" ok; else verdict "lint, tracker id (exit $rc): $out" bad; fi
run in_proj term add "$key-99"
if [ "$rc" -eq 1 ] && grep -q 'a tracker id' <<<"$out"; then verdict "term add refuses a tracker id" ok; else verdict "term add, tracker id (exit $rc): $out" bad; fi
cp "$sb/roadmap.good" "$rm_dir/roadmap.md"
rm -r "$proj/.beads"
# The YouTrack update after finish keeps its own pair of files: sync, --check and record never read them.
echo '{"ops": [{"key": "youtrack:TG-7", "tool": "youtrack.add_issue_comment", "args": {}}]}' > "$rm_dir/sync/yt-ops.json"
echo '{"youtrack:TG-7": {"id": "TG-7"}}' > "$rm_dir/sync/yt-results.json"
run in_proj sync
[ "$rc" -eq 0 ] && [ "$out" = "Linear is level with the roadmap" ] && verdict "a yt-results.json does not stop sync" ok || verdict "sync beside yt-results.json (exit $rc): $out" bad
expect_rc "sync --check ignores the YouTrack files" 0 in_proj sync --check
run in_proj record
if [ "$rc" -eq 1 ] && grep -q 'no sync/results.json' <<<"$out" && [ -f "$rm_dir/sync/yt-results.json" ]; then verdict "record leaves yt-results.json alone" ok; else verdict "record beside yt-results.json (exit $rc): $out" bad; fi
rm "$rm_dir/sync/yt-ops.json" "$rm_dir/sync/yt-results.json"
# An item recorded on a branch that exists is in progress; once the branch is gone it is not.
git -C "$proj" config branch.feature/sign-in.apogeeRoadmap F-02
git -C "$proj" -c user.name=t -c user.email=t@example.com commit -q --allow-empty -m start
run in_proj sync
python3 -c 'import json, sys
ops = json.load(open(sys.argv[1]))["ops"]
sys.exit(0 if any(o["key"].endswith("F-02") and o["args"].get("state") == {"type": "started"} for o in ops) else 1)' "$rm_dir/sync/ops.json" \
  && verdict "sync moves the item of an open branch to started" ok || verdict "sync, open branch: $out" bad
python3 -c 'import json, sys
doc = json.load(open(sys.argv[1]))
uuid = json.load(open(sys.argv[2]))["items"]["F-02"]["uuid"]
op = next(o for o in doc["ops"] if o["key"].endswith("F-02"))
sys.exit(0 if op["args"]["issue"] == {"id": uuid} and doc["resolve"] == {} else 1)' "$rm_dir/sync/ops.json" "$rm_dir/links.json" \
  && verdict "the next sync writes the recorded UUID and has nothing to resolve" ok || verdict "the next sync: UUIDs" bad
git -C "$proj" checkout -q -b other
git -C "$proj" branch -q -D feature/sign-in
run in_proj sync
[ "$out" = "Linear is level with the roadmap" ] && verdict "sync forgets a deleted branch" ok || verdict "sync, deleted branch: $out" bad
expect_rc "yt on an item" 0 in_proj yt F-02 TG-7
grep -qF '"youtrack": "TG-7"' "$rm_dir/links.json" && verdict "yt writes links.json" ok || verdict "yt writes links.json" bad
python3 -c 'import json, sys
links = json.load(open(sys.argv[1]))
names = {k: m["name"] for k, m in links["milestones"].items()}
issues = [{"id": e["linear"], "milestone": names[e["milestone"]]} for e in links["items"].values()]
issues.append({"id": "MIS-99", "title": "Idea", "milestone": None})
json.dump({"issues": issues}, open(sys.argv[2], "w"))' "$rm_dir/links.json" "$rm_dir/sync/snapshot.json"
run in_proj pull
[ "$out" = "new: MIS-99 Idea" ] && verdict "pull reports a new issue" ok || verdict "pull: $out" bad
python3 -c 'import json, sys
snapshot = json.load(open(sys.argv[1]))
snapshot["milestones"] = [{"id": "ms-x", "name": "Someday"}]
json.dump(snapshot, open(sys.argv[1], "w"))' "$rm_dir/sync/snapshot.json"
run in_proj bind
[ "$out" = "$(printf 'unpaired Linear milestone ms-x Someday\nunpaired Linear issue MIS-99 Idea')" ] \
  && verdict "bind lists what it cannot pair" ok || verdict "bind: $out" bad
[ -f "$rm_dir/sync/bind.json" ] && verdict "bind writes sync/bind.json" ok || verdict "bind writes sync/bind.json" bad
run in_proj bind --apply
[ "$out" = "nothing to pair" ] && verdict "bind --apply with no pairs" ok || verdict "bind --apply: $out" bad

# The optional estimate, from a roadmap written before it existed to the estimate beside the fact.
est="$sb/estimate"
mkdir "$est"
git -C "$est" init -q -b develop
git -C "$est" config user.email t@example.com
git -C "$est" config user.name t
git -C "$est" config commit.gpgsign false
git -C "$est" commit -q --allow-empty -m "milestone one"
cp "$fixtures/clean/analysis.md" "$fixtures/clean/roadmap.md" "$est/"
expect_rc "a roadmap without an estimate lints clean as it is" 0 python3 "$script" lint "$est"
expect_rc "actual is refused without an estimate" 1 python3 "$script" actual "$est" M1 --agents 3h --span "a -> b" --why x
expect_rc "estimate refuses a fraction of an hour" 1 python3 "$script" estimate "$est" M1 --agents 2.5h --owner 1h \
  --waiting none --developer 6d --basis "calculated: ten steps counted"
cmp -s "$fixtures/clean/roadmap.md" "$est/roadmap.md" && verdict "a refused estimate writes nothing" ok || verdict "a refused estimate writes nothing" bad
expect_rc "estimate on a planned milestone" 0 python3 "$script" estimate "$est" M1 --agents 2-4h --owner 1-2h \
  --waiting "store review, 1-3d" --developer 6-12d --basis "similar: two earlier milestones"
expect_line "estimate opens the section" "$est/roadmap.md" "### Estimate"
expect_line "estimate writes the value" "$est/roadmap.md" "- agents: 2-4h"
run python3 "$script" start "$est" M1 --today 2026-12-14
[ "$rc" -eq 0 ] && [ -z "$out" ] && verdict "start of an estimated milestone prints no note" ok || verdict "start, estimated (exit $rc): $out" bad
expect_rc "a started milestone is not re-estimated" 1 python3 "$script" estimate "$est" M1 --agents 3h --owner 1h \
  --waiting none --developer 6d --basis "calculated: again"
grep -q -- '--revise' <<<"$out" && verdict "the refusal names --revise" ok || verdict "the refusal: $out" bad
expect_rc "estimate --revise on a started milestone" 0 python3 "$script" estimate "$est" M1 --revise "two items added" --agents 3-6h --today 2026-12-20
expect_line "the revision is dated" "$est/roadmap.md" "- revised: 2026-12-20 agents 3-6h: two items added"
expect_line "the first estimate stays" "$est/roadmap.md" "- agents: 2-4h"
expect_rc "a revision leaves the freeze clean" 0 python3 "$script" lint "$est"
expect_rc "actual on a started milestone" 0 python3 "$script" actual "$est" M1 --agents 3h --span "2026-12-20 10:00 -> 13:05" \
  --developer 8-10d --why "the review found one defect"
expect_rc "the actual leaves the freeze clean" 0 python3 "$script" lint "$est"
python3 -c 'import sys
text = open(sys.argv[1]).read()
m1, rest = text.split("## M2", 1)
open(sys.argv[1], "w").write(m1.replace("- [ ] ", "- [x] ") + "## M2" + rest)' "$est/roadmap.md"
expect_rc "done keeps the estimate" 0 python3 "$script" done "$est" M1
expect_rc "the done milestone lints clean" 0 python3 "$script" lint "$est"
run python3 "$script" status "$est" --today 2026-12-20
grep -qxF '  estimate: agents 2-4h, owner 1-2h, waiting store review, 1-3d, developer 6-12d (similar)' <<<"$out" \
  && verdict "status shows the estimate" ok || verdict "status, estimate: $out" bad
grep -qxF '  revised: agents 3-6h (2026-12-20: two items added)' <<<"$out" \
  && verdict "status shows the revision under it" ok || verdict "status, revised: $out" bad
grep -qxF '  actual: agents 3h, 2026-12-20 10:00 -> 13:05; developer 8-10d; why: the review found one defect' <<<"$out" \
  && verdict "status shows the actual beside it" ok || verdict "status, actual: $out" bad
run python3 "$script" status "$est" --json --today 2026-12-20
summary=$(python3 -c 'import json, sys
d = json.loads(sys.stdin.read())
e = d["built"][0]["estimate"]
print(d["estimate"], e["waiting"], e["in_force"]["agents"], len(e["revised"]))' <<<"$out")
[ "$summary" = "None store review, 1-3d 3-6h 1" ] && verdict "status --json carries the estimate" ok || verdict "status --json estimate ($summary)" bad
run python3 "$script" start "$est" M2 --today 2026-12-21
grep -qx 'note: M2 has no estimate: its budget of 14d rests on nothing recorded' <<<"$out" \
  && verdict "start notes a milestone with no estimate" ok || verdict "start note (exit $rc): $out" bad

exit "$fail"

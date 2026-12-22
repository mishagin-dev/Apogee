"""The tracker view: the operations that publish the roadmap, the checks of their text, and the
pull, record and bind steps."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from .model import (
    ANSWER_BY, AS_IS, BACKTICKED, FEATURE_LINE, ITEM_ID, LINK_KINDS, QUESTION_LINE, Line, Refusal,
    ScopeItem, parse_scope, split_blocks, split_lines,
)
from .codes import Context, advice, body_codes, refused
from .links import Item, Project, all_epics, labelled_non_epics


# The tracker view. The roadmap stays the source of truth; Linear is published from it, and
# pull only reports what the owner changed there. links.json remembers what was published, so a
# publish sends the difference and never rewrites a body the owner may have edited. The script
# writes the operations; the apogee:tracker agent runs them through MCP and writes the results.


TRACKERS_FILE = "trackers.json"


SYNC_DIR = "sync"
LINEAR_IDS = "linear_ids"
# Linear's tools take UUIDs only. A UUID links.json holds is written into the operation; one it
# lacks is a placeholder the tracker agent resolves first and returns in results.json.
TEAM_REF = "@team"
PROJECT_REF = "@project:"
ISSUE_REF = "@issue:"
DEPENDENCY_LINE = re.compile(rf"^- ({ITEM_ID}) needs (.+)$")
STEP_STATES = {"closed": "completed", "tombstone": "completed", "in_progress": "started"}


def safe_name(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9-]+", "-", key).strip("-")


def analysis_section(analysis: str, title: str) -> List[Line]:
    _, blocks = split_blocks(split_lines(analysis), "## ")
    section = next((b for b in blocks if b.title("## ") == title), None)
    return section.entries() if section else []


def dependencies(analysis: str) -> Dict[str, List[str]]:
    """`- F-03 needs F-01, F-02` lines of the analysis's Dependencies section."""
    needs: Dict[str, List[str]] = {}
    for line in analysis_section(analysis, "Dependencies"):
        match = DEPENDENCY_LINE.match(line.text)
        if match:
            needs[match.group(1)] = re.findall(ITEM_ID, match.group(2))
    return needs


def due_questions(analysis: str, milestone_num: int) -> List[str]:
    """The open `- Q-01 <question> ... answer by: M2` lines whose milestone is this one or an earlier one."""
    due = []
    for line in analysis_section(analysis, "Open questions"):
        match = QUESTION_LINE.match(line.text)
        answer = ANSWER_BY.search(match.group(2)) if match else None
        if match and answer and int(answer.group(1)) <= milestone_num:
            rest = match.group(2)
            question = " ".join(f"{rest[:answer.start()]} {rest[answer.end():]}".split()).strip(" .,;:")
            due.append(f"{match.group(1)} {question} (answer by M{answer.group(1)})")
    return due


def existing_work(analysis: str) -> set:
    """The features an `adopt` analysis records as already built: they may have no epic at all."""
    found = set()
    for line in analysis.splitlines():
        match, tag = FEATURE_LINE.match(line), AS_IS.search(line)
        if match and tag and tag.group(1).strip() in ("shipped", "working-unreleased"):
            found.add(match.group(1))
    return found


def item_state(done: bool, epics: List[Dict[str, Any]]) -> str:
    """`epics` may hold labelled tasks and bugs too: they have no steps."""
    if done:
        return "completed"
    moving = any(e.get("status") in ("in_progress", "closed") or
                 any(s.get("status") in ("in_progress", "closed") for s in e.get("steps", [])) for e in epics)
    return "started" if moving else "unstarted"


SECTION_KEYS = ("result", "done", "check")


def body_sections(linear: Dict[str, Any]) -> Dict[str, str]:
    """The headings of an item body (`result`, `done`, `check`) from `linear.sections`."""
    sections = linear.get("sections")
    sections = sections if isinstance(sections, dict) else {}
    found = {key: str(sections.get(key) or "").strip() for key in SECTION_KEYS}
    if not all(found.values()):
        raise Refusal(f"{TRACKERS_FILE} needs linear.sections with result, done and check: the headings of an "
                      "item body (Result, Done when, How to check), in the owner's language")
    return found


def inputs_fingerprint(project: Project, config: Dict[str, Any]) -> str:
    """What `sync_plan` reads from files: the tracks' texts, analysis.md, trackers.json and links.json.
    A change in any of them makes the operations written from the old ones stale. The terms are not
    among them: no operation depends on one, and the titles are judged anew on every run."""
    inputs = {"texts": project.texts, "analysis": project.analysis, "trackers": config, "links": project.links}
    text = json.dumps(inputs, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def known_id(links: Dict[str, Any], part: str, name: str) -> Optional[str]:
    """The UUID links.json remembers for a team or project name."""
    return ((links.get(LINEAR_IDS) or {}).get(part) or {}).get(name)


def team_ref(links: Dict[str, Any], team: str) -> str:
    return known_id(links, "team", team) or TEAM_REF


def project_ref(links: Dict[str, Any], name: str) -> str:
    return known_id(links, "projects", name) or f"{PROJECT_REF}{name}"


def issue_ref(entry: Dict[str, Any]) -> str:
    """An issue published before UUIDs were kept has none: its identifier is resolved once."""
    return entry.get("uuid") or f"{ISSUE_REF}{entry['linear']}"


def placeholders(value: Any) -> Iterator[str]:
    """Every string that starts with `@`, at any depth of an operation's arguments."""
    if isinstance(value, str):
        if value.startswith("@"):
            yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from placeholders(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from placeholders(inner)


def resolve_needs(ops: List[Dict[str, Any]], team: str) -> Dict[str, Any]:
    """What the tracker agent resolves to UUIDs before it runs `ops`: the placeholders they use."""
    found = [p for op in ops for p in placeholders(op.get("args"))]
    needs: Dict[str, Any] = {
        "team": team if TEAM_REF in found else None,
        "projects": sorted({p[len(PROJECT_REF):] for p in found if p.startswith(PROJECT_REF)}),
        "issues": sorted({p[len(ISSUE_REF):] for p in found if p.startswith(ISSUE_REF)}),
    }
    return {key: value for key, value in needs.items() if value}


def sync_plan(project: Project, config: Dict[str, Any], epics: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """The Linear operations that bring the published view level with the roadmap, and what the
    tracker agent resolves to UUIDs first (`resolve`).

    An argument `@<key>` is the UUID another operation of the same run created; `@file:<path>` is a
    body the main session writes before the run, relative to the sync directory; `@team`,
    `@project:<name>` and `@issue:<identifier>` are UUIDs the agent resolves, once. A br task or bug
    that carries an item's roadmap label links the item like an epic does, without sub-issues."""
    linear = config.get("linear") or {}
    team, projects = linear.get("team"), linear.get("projects") or {}
    if not team or not projects:
        raise Refusal(f"{TRACKERS_FILE} needs linear.team and linear.projects (track -> Linear project)")
    beads_title = str(linear.get("beads_title") or "").strip()
    if not beads_title:
        raise Refusal(f"{TRACKERS_FILE} needs linear.beads_title: the title of the collapsed block that "
                      "names the br ids, in the owner's language")
    body_sections(linear)
    labelled = labelled_non_epics(project.br) if project.br is not None else {}
    youtrack_url = str((config.get("youtrack") or {}).get("url") or "").rstrip("/")
    published = {kind: dict(project.links.get(kind, {})) for kind in LINK_KINDS}
    needs = dependencies(project.analysis)
    ops: List[Dict[str, Any]] = []
    bodies: List[Dict[str, Any]] = []
    notes: List[str] = []
    unlinked: List[str] = []
    built = existing_work(project.analysis)
    in_scope: set = set()
    # A feature is placed once across the tracks, so a blocker may sit in another track's Scope.
    placed_in = {scope.id: other_track for other_track, rm in project.roadmaps.items()
                 for other in rm.milestones for scope in parse_scope(other.entries("Scope"))[0]}

    def ref(kind: str, key: str) -> str:
        known = published[kind].get(key)
        if not (known and known.get("linear")):
            return f"@{kind[:-1]}:{key}"
        return issue_ref(known) if kind == "items" else known["linear"]

    team_id = team_ref(project.links, team)
    for track in project.tracks:
        if track not in projects:
            notes.append(f"track {track} has no Linear project in {TRACKERS_FILE}; not published")
            continue
        linear_project = project_ref(project.links, projects[track])
        for m in project.roadmaps[track].milestones:
            key, name = f"{track}:{m.id}", f"{m.value('target')} — {m.name}".strip(" —")
            known = published["milestones"].get(key)
            if known is None:
                body = f"milestone-{safe_name(key)}.md"
                ops.append({"key": f"milestone:{key}", "tool": "linear.CreateProjectMilestone",
                            "args": {"project": {"id": linear_project}, "name": name, "description": f"@file:{body}"},
                            "record": {"name": name}})
                bodies.append({"file": body, "kind": "milestone", "milestone": key, "name": name})
            elif known.get("name") != name:
                ops.append({"key": f"milestone:{key}", "tool": "linear.UpdateProjectMilestone",
                            "args": {"projectMilestone": {"id": known["linear"]}, "name": name},
                            "record": {"name": name}})
        for m in project.roadmaps[track].milestones:
            milestone_key = f"{track}:{m.id}"
            # A dropped milestone's items keep the body they have: none is asked for.
            full = m.value("status") not in ("planned", "dropped")
            dropped = m.value("status") == "dropped"
            for scope in parse_scope(m.entries("Scope"))[0]:
                item = Item(track, scope.id)
                in_scope.add(item.token)
                item_epics = epics.get(item.token, [])
                steps = {s.get("id") for e in item_epics for s in e["steps"]}
                tasks = [t for t in labelled.get(item.token, []) if t["id"] not in steps]
                state = "canceled" if dropped and not scope.done else item_state(scope.done, item_epics + tasks)
                if full and not scope.done and m.value("status") != "shipped" and scope.id not in built \
                        and not tasks and not any(e.get("id") for e in item_epics):
                    unlinked.append(item.token)
                blocked = sorted(Item(placed_in[other], other).token for other in needs.get(scope.id, [])
                                 if other in placed_in)
                youtrack = published["items"].get(item.token, {}).get("youtrack")
                block = {"title": beads_title, "text": beads_text(item_epics, tasks)}
                ops += item_ops(item, scope, state, milestone_key, full, blocked, youtrack, youtrack_url,
                                team_id, linear_project, published, ref, bodies, block)
                for epic_info in item_epics:
                    for step in epic_info["steps"]:
                        ops += step_ops(step, item, milestone_key, team_id, linear_project, published, ref, bodies,
                                        {"title": beads_title, "text": str(step.get("id"))}, state == "canceled")
    if project.br is not None and unlinked:
        notes.insert(0, f"{', '.join(unlinked)}: no br epic linked, so the beads block stays empty and the full "
                     "body has no epic to draw on; link the epic that does the work (roadmap.py link <item> "
                     "--epic <id>) and run sync again, or say in the report that there is none")
    for token, known in sorted(published["items"].items()):
        if known.get("linear") and token not in in_scope:
            notes.append(f"{token} ({known['linear']}) is no longer in a milestone's scope; "
                         "move or cancel it in Linear if that is what the roadmap means")
    return {"ops": ops, "resolve": resolve_needs(ops, team), "bodies": bodies, "notes": notes}


def beads_text(epics: List[Dict[str, Any]], tasks: Optional[List[Dict[str, Any]]] = None) -> str:
    """The br ids an item covers, one line per epic: `<epic>; <epic>.1, .2`, a step's shared prefix
    shortened after its first mention; then one line per labelled task or bug."""
    lines = []
    for epic_info in sorted((e for e in epics if e.get("id")), key=lambda e: str(e["id"])):
        epic_id = str(epic_info["id"])
        steps: List[str] = []
        for step in epic_info["steps"]:
            step_id = str(step.get("id"))
            short = steps and step_id.startswith(f"{epic_id}.")
            steps.append(step_id[len(epic_id):] if short else step_id)
        lines.append(f"{epic_id}; {', '.join(steps)}" if steps else epic_id)
    lines += sorted(str(task["id"]) for task in tasks or [])
    return "\n".join(lines)


def with_block(ops: List[Dict[str, Any]], block: Dict[str, str], first: bool = False) -> List[Dict[str, Any]]:
    """The tracker writes `block` as the description's collapsed beads section; nothing else of
    the description changes unless the operation sends one. The first block written into an
    issue published before blocks existed also replaces its old `Links` section."""
    for op in ops:
        op["block"] = {**block, "replaces": "Links"} if first else block
        op["record"]["beads"] = block["text"]
    return ops


def item_ops(item: Item, scope: ScopeItem, state: str, milestone_key: str, full: bool, blocked: List[str],
             youtrack: Optional[str], youtrack_url: str, team: str, linear_project: str,
             published: Dict[str, Dict[str, Any]], ref: Callable[[str, str], str],
             bodies: List[Dict[str, Any]], block: Dict[str, str]) -> List[Dict[str, Any]]:
    """An item of a milestone not started yet gets a short body; its full body is asked for once the
    milestone starts, since its scope still moves until then. Entries without `body` count as full.
    The beads block is rewritten whenever the item's epics change, and with any new body."""
    known = published["items"].get(item.token)
    milestone = ref("milestones", milestone_key)
    record = {"title": scope.text, "milestone": milestone_key, "state": state, "blocked_by": blocked}
    if state == "canceled":
        # Only a dropped milestone's item is sent as canceled; the mark tells `pull` the roadmap did it.
        record["dropped"] = True
    body = f"item-{safe_name(item.token)}.md"
    length = "full" if full else "short"
    if known is None or not known.get("linear"):
        bodies.append({"file": body, "kind": "item", "item": item.token, "title": scope.text,
                       "milestone": milestone_key, "youtrack": youtrack, "length": length})
        record["body"] = length
        args: Dict[str, Any] = {"team": {"id": team}, "project": {"id": linear_project}, "title": scope.text,
                                "milestone": {"id": milestone}, "state": {"type": state},
                                "description": f"@file:{body}"}
        if blocked:
            args["relationships"] = [{"isBlockedBy": ref("items", other)} for other in blocked]
        if youtrack and youtrack_url:
            args["links"] = [{"url": f"{youtrack_url}/issue/{youtrack}", "title": f"YouTrack {youtrack}"}]
            record["youtrack_linked"] = True
        return with_block([{"key": f"item:{item.token}", "tool": "linear.CreateIssue", "args": args, "record": record}], block)
    args = {"issue": {"id": issue_ref(known)}}
    if known.get("title") != scope.text:
        args["title"] = scope.text
    if known.get("milestone") != milestone_key:
        args["milestone"] = {"id": milestone}
    if known.get("state") != state:
        args["state"] = {"type": state}
    new_blockers = [other for other in blocked if other not in (known.get("blocked_by") or [])]
    if new_blockers:
        args["issueRelations"] = [{"isBlockedBy": ref("items", other)} for other in new_blockers]
    if youtrack and youtrack_url and not known.get("youtrack_linked"):
        args["links"] = [{"url": f"{youtrack_url}/issue/{youtrack}", "title": f"YouTrack {youtrack}"}]
        record["youtrack_linked"] = True
    if full and known.get("body") == "short":
        bodies.append({"file": body, "kind": "item", "item": item.token, "title": scope.text,
                       "milestone": milestone_key, "youtrack": youtrack, "length": "full", "replaces": "short"})
        args["description"] = f"@file:{body}"
        record["body"] = "full"
    ops = [{"key": f"item:{item.token}", "tool": "linear.UpdateIssue", "args": args, "record": record}]
    if "description" in args or known.get("beads") != block["text"]:
        return with_block(ops, block, first="beads" not in known)
    return [] if len(args) == 1 else ops


def step_ops(step: Dict[str, Any], item: Item, milestone_key: str, team: str, linear_project: str,
             published: Dict[str, Dict[str, Any]], ref: Callable[[str, str], str],
             bodies: List[Dict[str, Any]], block: Dict[str, str], canceled: bool = False) -> List[Dict[str, Any]]:
    """A sub-issue carries its item's milestone: Linear does not take it from the parent. Under a
    canceled item (`canceled`) a step that is not closed is canceled, a closed one stays completed,
    and a step never published is not created.

    Its title and description are written for the owner, in their language, into a body file
    (`# <title>`, then the description); br's English step title never reaches Linear. A step
    published before that (it has no `body`) is written once more: links.json holds what sync
    sent, not Linear's title, so a rename made in Linear before the upgrade is not seen and goes
    with it. One paired by `bind` is the owner's text (`body: owner`) and is left alone. Its beads block
    names its br step."""
    step_id = str(step.get("id"))
    state = STEP_STATES.get(str(step.get("status")), "unstarted")
    if canceled:
        if step_id not in published["steps"]:
            return []
        state = state if state == "completed" else "canceled"
    record = {"item": item.token, "title": step.get("title"), "state": state, "milestone": milestone_key,
              "body": "written"}
    body = f"step-{safe_name(step_id)}.md"
    text = {"title": f"@title:{body}", "description": f"@rest:{body}"}
    entry = {"file": body, "kind": "step", "item": item.token, "title": step.get("title")}
    known = published["steps"].get(step_id)
    if known is None:
        bodies.append(entry)
        return with_block([{"key": f"step:{step_id}", "tool": "linear.CreateIssue", "record": record,
                            "args": {"team": {"id": team}, "project": {"id": linear_project}, **text,
                                     "parent": {"id": ref("items", item.token)},
                                     "milestone": {"id": ref("milestones", milestone_key)},
                                     "state": {"type": state}}}], block)
    args: Dict[str, Any] = {"issue": {"id": issue_ref(known)}}
    if known.get("milestone") != milestone_key:
        args["milestone"] = {"id": ref("milestones", milestone_key)}
    if known.get("state") != state:
        args["state"] = {"type": state}
    if "body" not in known:
        bodies.append({**entry, "length": "rewrite"})
        args.update(text)
    else:
        record["body"] = known["body"]
    ops = [{"key": f"step:{step_id}", "tool": "linear.UpdateIssue", "args": args, "record": record}]
    if "description" in args or known.get("beads") != block["text"]:
        return with_block(ops, block)
    return [] if len(args) == 1 else ops


BODY_REF = re.compile(r"^@(file|title|rest):(.+)$")


SCRIPT_GROUPS = {"HIRAGANA": "CJK", "KATAKANA": "CJK"}
OWNER_SHARE = 0.3


def script_shares(text: str) -> Dict[str, float]:
    """The share of `text`'s letters in each writing system (LATIN, CYRILLIC, CJK, ...). Code spans
    are skipped, since commands stay in their own script; Japanese kana count with the kanji."""
    counts: Dict[str, int] = {}
    for ch in BACKTICKED.sub(" ", text):
        name = unicodedata.name(ch, "") if ch.isalpha() else ""
        if name:
            group = SCRIPT_GROUPS.get(name.split()[0], name.split()[0])
            counts[group] = counts.get(group, 0) + 1
    total = sum(counts.values())
    return {k: v / total for k, v in counts.items()}


def script_of(text: str) -> Optional[str]:
    shares = script_shares(text)
    return max(shares, key=lambda k: shares[k]) if shares else None


def titled_files(ops: List[Dict[str, Any]]) -> List[str]:
    """The body files whose first line is a sub-issue's title."""
    matches = (BODY_REF.match(value) for op in ops for value in op.get("args", {}).values() if isinstance(value, str))
    return [m.group(2) for m in matches if m and m.group(1) == "title"]


LEADING_MARKS = re.compile(r"^(?:[\s#*_>|+-]|\d+[.)])*")


def heading_text(heading: str) -> str:
    return heading.strip().rstrip(":").strip().lower()


def starts_with(line: str, heading: str) -> bool:
    """`line` opens with the whole word(s) of `heading`: `Resulting` does not open with `Result`,
    `Result_` (an emphasis mark) does."""
    return line.startswith(heading) and not line[len(heading):][:1].isalnum()


def has_heading(text: str, heading: str, others: Iterable[str] = ()) -> bool:
    """Some line starts with `heading` once its list marker, table bar and markdown marks are left
    off. A line that opens with a longer heading of `others` that begins with this one is that one's."""
    wanted = heading_text(heading)
    longer = [o for o in map(heading_text, others) if o != wanted and o.startswith(wanted)]
    for line in text.splitlines():
        line = LEADING_MARKS.sub("", line).lower()
        if starts_with(line, wanted) and not any(starts_with(line, o) for o in longer):
            return True
    return False


def item_body_problems(name: str, text: str, length: str, sections: Dict[str, str]) -> List[str]:
    """A full item body has every section, a short one the result."""
    wanted = [sections["result"]] if length == "short" else [sections[key] for key in SECTION_KEYS]
    return [f"{name}: no \"{heading}\" section; a {length} body has {', '.join(wanted)}"
            for heading in wanted if not has_heading(text, heading, sections.values())]


def sub_issue_problems(name: str, text: str) -> List[str]:
    """A sub-issue file is `# <title>` and then its description."""
    lines = text.splitlines()
    if not re.match(r"#\s+\S", lines[0]):
        return [f"{name}: the first line must be \"# <title>\""]
    if not any(line.strip() for line in lines[1:]):
        return [f"{name}: no text after the title"]
    return []


def check_bodies(ops: List[Dict[str, Any]], read: Callable[[str], Optional[str]], owner_script: Optional[str],
                 ctx: Context, sections: Dict[str, str]) -> List[str]:
    """What stops a run: a body file missing or empty, written in another script than the roadmap,
    an item body without its sections, a sub-issue without title or text, a sub-issue's title with
    a token of technical shape, or a body naming an id, a plan number or a step number the owner
    never reads (the last two unless they sit in a code span or a term allows them)."""
    titled = set(titled_files(ops))
    lengths: Dict[str, str] = {}
    files: List[str] = []
    problems: List[str] = []
    for op in ops:
        args = op.get("args", {})
        for key, value in args.items():
            match = BODY_REF.match(value) if isinstance(value, str) else None
            if match:
                if match.group(2) not in files:
                    files.append(match.group(2))
                if key == "description" and match.group(1) == "file" and op.get("key", "").startswith("item:"):
                    lengths[match.group(2)] = str(op.get("record", {}).get("body"))
    for name in files:
        text = (read(name) or "").strip()
        if not text:
            problems.append(f"{name}: not written")
            continue
        # Product names keep their own script, so a body in the owner's language may still be
        # mostly Latin; only one with little of the owner's script is refused.
        if owner_script and script_shares(text).get(owner_script, 0.0) < OWNER_SHARE:
            problems.append(f"{name}: written in {script_of(text)}, the roadmap is in {owner_script}")
        if lengths.get(name) in ("full", "short"):
            problems += item_body_problems(name, text, lengths[name], sections)
        if name in titled:
            problems += sub_issue_problems(name, text)
        rest = text
        if name in titled:
            first, _, rest = text.partition("\n")
            found = refused(first.lstrip("# "), ctx)
            if found:
                problems.append(f"{name}: the title line {advice(found)}")
        # A code span excuses a plan or step number only; an id of br, the tracker or the roadmap is
        # a reference to work wherever it stands.
        ids, shapes = body_codes(rest, ctx)
        if ids:
            problems.append(f"{name}: names {', '.join(ids)}; ids go only into the beads block, which the script adds")
        if shapes:
            problems.append(f"{name}: names {', '.join(shapes)}; a reference to work is left out, a literal name "
                            f"(a product, a key) goes inside backticks, or is allowed: roadmap.py term add {' '.join(shapes)}")
    return problems


def as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def remember_ids(links: Dict[str, Any], team: Dict[str, str], projects: Dict[str, str]) -> None:
    """Adds the team and project UUIDs an agent resolved to `links`' top level, replacing `linear_ids`."""
    if team or projects:
        known = as_dict(links.get(LINEAR_IDS))
        links[LINEAR_IDS] = {"team": {**as_dict(known.get("team")), **team},
                             "projects": {**as_dict(known.get("projects")), **projects}}


def record_results(links: Dict[str, Any], ops: List[Dict[str, Any]], results: Dict[str, Any],
                   team: Optional[str] = None) -> Tuple[Dict[str, Any], List[str]]:
    """links.json after a run: every operation that returned an id is remembered with what it sent,
    and with the issue's UUID when it came back. `results["resolved"]` (the UUIDs the agent looked
    up: the team named `team`, projects, issues) is kept even when operations failed."""
    merged = {kind: dict(links.get(kind, {})) for kind in LINK_KINDS}
    merged.update({k: v for k, v in links.items() if k not in merged})
    failed: List[str] = []
    for op in ops:
        kind, _, key = op["key"].partition(":")
        if f"{kind}s" not in LINK_KINDS:
            failed.append(f"{op['key']}: not a Linear operation of sync, not recorded")
            continue
        result = results.get(op["key"]) or {}
        if not result.get("id"):
            failed.append(f"{op['key']}: {result.get('error') or 'not run'}")
            continue
        section = merged[f"{kind}s"]
        entry = {**section.get(key, {}), **op.get("record", {}), "linear": result["id"]}
        if kind != "milestone" and result.get("uuid"):
            entry["uuid"] = result["uuid"]
        if kind == "item" and "blocked_by" in op.get("record", {}):
            entry["blocked_by"] = sorted(set(section.get(key, {}).get("blocked_by") or []) | set(op["record"]["blocked_by"]))
        section[key] = entry
    resolved = as_dict(results.get("resolved"))
    uuids = as_dict(resolved.get("issues"))
    for kind in ("items", "steps"):
        merged[kind] = {key: {**entry, "uuid": uuids[entry["linear"]]} if entry.get("linear") in uuids else entry
                        for key, entry in merged[kind].items()}
    team_uuid = resolved.get("team")
    remember_ids(merged, {team: team_uuid} if team and team_uuid else {}, as_dict(resolved.get("projects")))
    return merged, failed


def pull_diff(links: Dict[str, Any], snapshot: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """What the owner changed in Linear: an item moved to another milestone, canceled or gone,
    and issues nobody published. Titles and bodies are Linear's own and are not compared. A
    cancellation the roadmap itself published (a dropped milestone's item, marked `dropped` in
    links.json by sync alone) is not the owner's."""
    issues = {str(i.get("id")): i for i in snapshot.get("issues") or []}
    milestones = {key: m.get("name") for key, m in (links.get("milestones") or {}).items()}
    by_name = {name: key for key, name in milestones.items()}
    known_ids = {e.get("linear") for kind in ("items", "steps") for e in (links.get(kind) or {}).values()}
    diff: Dict[str, List[Dict[str, Any]]] = {"moved": [], "canceled": [], "gone": [], "new": []}
    for token, entry in sorted((links.get("items") or {}).items()):
        issue = issues.get(str(entry.get("linear")))
        if issue is None:
            diff["gone"].append({"item": token, "linear": entry.get("linear")})
            continue
        if issue.get("status_type") == "canceled" and not (entry.get("state") == "canceled" and entry.get("dropped")):
            diff["canceled"].append({"item": token, "linear": entry.get("linear")})
        now = issue.get("milestone")
        if now != milestones.get(entry.get("milestone")):
            diff["moved"].append({"item": token, "linear": entry.get("linear"), "from": entry.get("milestone"),
                                  "to": by_name.get(now) or now})
    for issue_id, issue in issues.items():
        if issue_id not in known_ids and not issue.get("parent"):
            diff["new"].append({"linear": issue_id, "title": issue.get("title"),
                                "milestone": by_name.get(issue.get("milestone")) or issue.get("milestone")})
    return diff


def format_pull(diff: Dict[str, List[Dict[str, Any]]]) -> str:
    lines = [f"moved: {e['item']} ({e['linear']}) {e['from']} -> {e['to'] or 'no milestone'}" for e in diff["moved"]]
    lines += [f"canceled: {e['item']} ({e['linear']})" for e in diff["canceled"]]
    lines += [f"gone: {e['item']} ({e['linear']})" for e in diff["gone"]]
    lines += [f"new: {e['linear']} {e['title']}" + (f" in {e['milestone']}" if e["milestone"] else "") for e in diff["new"]]
    return "\n".join(lines) or "Linear and the roadmap agree"


def with_item_link(project: Project, token: str, key: str, value: str) -> Tuple[Item, Dict[str, Any]]:
    item = project.parse_item(token)
    if item is None or project.place(item).where == "missing":
        raise Refusal(f"{token} is not an item of the roadmap; place it with /apogee:roadmap add first")
    links = {**project.links, "items": dict(project.links.get("items", {}))}
    links["items"][item.token] = {**links["items"].get(item.token, {}), key: value}
    return item, links


def set_linear(project: Project, token: str, issue_id: str) -> Tuple[Dict[str, Any], List[str]]:
    """An issue the owner created in Linear becomes the item's: the next sync updates its structure."""
    item, links = with_item_link(project, token, "linear", issue_id)
    if project.links.get("items", {}).get(item.token, {}).get("linear") != issue_id:
        links["items"][item.token].pop("uuid", None)
    return links, [f"{item.token} is published as {issue_id}"]


def set_youtrack(project: Project, token: str, issue_id: str) -> Tuple[Dict[str, Any], List[str]]:
    item, links = with_item_link(project, token, "youtrack", issue_id)
    done = [f"{item.token} carries YouTrack {issue_id}"]
    if project.br is not None:
        for e in all_epics(project.br):
            if item.label in (e.get("labels") or []) and f"yt:{issue_id}" not in (e.get("labels") or []):
                project.br(["label", "add", str(e.get("id")), "-l", f"yt:{issue_id}"])
                done.append(f"epic {e.get('id')} labelled yt:{issue_id}")
    return links, done


def same_title(text: Any) -> str:
    return " ".join(re.sub(r"[^\w.]+", " ", str(text or "")).split()).casefold()


def known_state(status_type: Any) -> str:
    """Linear's status type in the terms sync writes; a backlog issue counts as not started."""
    return {"completed": "completed", "started": "started", "canceled": "canceled"}.get(str(status_type), "unstarted")


def unique_pairs(left: Dict[str, List[str]]) -> Dict[str, str]:
    """Keys that matched exactly one candidate, where that candidate matched no other key."""
    taken: Dict[str, int] = {}
    for candidates in left.values():
        for c in candidates:
            taken[c] = taken.get(c, 0) + 1
    return {key: c[0] for key, c in left.items() if len(c) == 1 and taken[c[0]] == 1}


def bind_plan(project: Project, snapshot: Dict[str, Any], epics: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Pairs an already filled Linear project with the roadmap before the first publish, so
    nothing is created twice: milestones by target version or name, issues by title, sub-issues
    by title under a paired issue. Only one-to-one matches are proposed; the rest is listed."""
    published = {kind: dict(project.links.get(kind, {})) for kind in LINK_KINDS}
    linear_milestones = [m for m in snapshot.get("milestones") or []
                         if m.get("id") not in {e.get("linear") for e in published["milestones"].values()}]
    issues = [i for i in snapshot.get("issues") or []
              if i.get("id") not in {e.get("linear") for k in ("items", "steps") for e in published[k].values()}]
    top = [i for i in issues if not i.get("parent")]

    wanted_m: Dict[str, List[str]] = {}
    wanted_i: Dict[str, List[str]] = {}
    titles: Dict[str, str] = {}
    for track in project.tracks:
        for m in project.roadmaps[track].milestones:
            key = f"{track}:{m.id}"
            if key in published["milestones"]:
                continue
            target = m.value("target")
            version = re.compile(rf"(?<![\d.]){re.escape(target)}(?![\d.])") if target else None
            names = {same_title(m.name), same_title(f"{target} {m.name}")}
            wanted_m[key] = [lm["id"] for lm in linear_milestones
                             if same_title(lm.get("name")) in names or (version and version.search(str(lm.get("name"))))]
            for scope in parse_scope(m.entries("Scope"))[0]:
                token = Item(track, scope.id).token
                if published["items"].get(token, {}).get("linear"):
                    continue
                titles[token] = scope.text
                wanted_i[token] = [i["id"] for i in top if same_title(i.get("title")) == same_title(scope.text)]
    items = unique_pairs(wanted_i)
    issue_of = {**{t: e["linear"] for t, e in published["items"].items() if e.get("linear")}, **items}

    wanted_s: Dict[str, List[str]] = {}
    for token, parent in issue_of.items():
        children = [i for i in issues if i.get("parent") == parent]
        for epic_info in epics.get(token, []):
            for step in epic_info["steps"]:
                step_id = str(step.get("id"))
                if step_id not in published["steps"]:
                    names_it = re.compile(rf"(?<![\w.-]){re.escape(step_id)}(?![\w-])")
                    wanted_s[step_id] = [c["id"] for c in children if names_it.search(str(c.get("description") or ""))
                                         or same_title(c.get("title")) == same_title(step.get("title"))]
    milestones, steps = unique_pairs(wanted_m), unique_pairs(wanted_s)
    paired = set(items.values()) | set(steps.values())
    return {
        "milestones": milestones, "items": items, "steps": steps,
        "left": {
            "roadmap_milestones": [k for k in wanted_m if k not in milestones],
            "roadmap_items": [{"item": t, "title": titles[t]} for t in wanted_i if t not in items],
            "linear_milestones": [{"id": m["id"], "name": m.get("name")} for m in linear_milestones
                                  if m["id"] not in milestones.values()],
            "linear_issues": [{"id": i["id"], "title": i.get("title"), "parent": i.get("parent")}
                              for i in issues if i["id"] not in paired and (not i.get("parent") or i.get("parent") in issue_of.values())],
        },
    }


def format_bind(plan: Dict[str, Any]) -> str:
    lines = [f"milestone {k} = {v}" for k, v in plan["milestones"].items()]
    lines += [f"item {k} = {v}" for k, v in plan["items"].items()]
    lines += [f"step {k} = {v}" for k, v in plan["steps"].items()]
    left = plan["left"]
    lines += [f"unpaired roadmap milestone {k}" for k in left["roadmap_milestones"]]
    lines += [f"unpaired roadmap item {e['item']} {e['title']}" for e in left["roadmap_items"]]
    lines += [f"unpaired Linear milestone {e['id']} {e['name']}" for e in left["linear_milestones"]]
    lines += [f"unpaired Linear issue {e['id']} {e['title']}" + (f" under {e['parent']}" if e["parent"] else "")
              for e in left["linear_issues"]]
    return "\n".join(lines) or "Linear holds nothing to pair"


def with_uuid(entry: Dict[str, Any], issue: Dict[str, Any]) -> Dict[str, Any]:
    """`entry` carries the snapshot issue's UUID; one it held for another issue is dropped."""
    entry = {k: v for k, v in entry.items() if k != "uuid"}
    return {**entry, "uuid": issue["uuid"]} if issue.get("uuid") else entry


def bind_apply(project: Project, snapshot: Dict[str, Any], pairs: Dict[str, Any],
               epics: Dict[str, List[Dict[str, Any]]]) -> Tuple[Dict[str, Any], List[str]]:
    """links.json with the pairs of sync/bind.json, as the owner confirmed them. Each entry holds
    what Linear has now, so the next sync changes only what differs from the roadmap. The snapshot's
    issue UUIDs and project UUIDs are kept with them."""
    links = {**project.links, **{kind: dict(project.links.get(kind, {})) for kind in LINK_KINDS}}
    milestones = {m.get("id"): m for m in snapshot.get("milestones") or []}
    issues = {i.get("id"): i for i in snapshot.get("issues") or []}
    keys = {f"{track}:{m.id}" for track in project.tracks for m in project.roadmaps[track].milestones}
    step_item = {str(s.get("id")): token for token, infos in epics.items() for info in infos for s in info["steps"]}
    done: List[str] = []
    for key, linear_id in (pairs.get("milestones") or {}).items():
        if key not in keys or linear_id not in milestones:
            raise Refusal(f"milestone pair {key} = {linear_id}: not in the roadmap or not in the snapshot")
        links["milestones"][key] = {"linear": linear_id, "name": milestones[linear_id].get("name")}
        done.append(f"milestone {key} is {linear_id}")
    by_name = {e.get("name"): key for key, e in links["milestones"].items()}
    for token, linear_id in (pairs.get("items") or {}).items():
        item = project.parse_item(token)
        if item is None or project.place(item).where == "missing" or linear_id not in issues:
            raise Refusal(f"item pair {token} = {linear_id}: not in the roadmap or not in the snapshot")
        issue = issues[linear_id]
        links["items"][item.token] = with_uuid(
            {**links["items"].get(item.token, {}), "linear": linear_id, "title": issue.get("title"),
             "milestone": by_name.get(issue.get("milestone")), "state": known_state(issue.get("status_type")),
             "blocked_by": []}, issue)
        done.append(f"item {item.token} is {linear_id}")
    for step_id, linear_id in (pairs.get("steps") or {}).items():
        if step_id not in step_item or linear_id not in issues:
            raise Refusal(f"step pair {step_id} = {linear_id}: not a step of a linked epic or not in the snapshot")
        issue = issues[linear_id]
        links["steps"][step_id] = with_uuid(
            {"linear": linear_id, "item": step_item[step_id], "title": issue.get("title"), "body": "owner",
             "state": known_state(issue.get("status_type")), "milestone": by_name.get(issue.get("milestone"))}, issue)
        done.append(f"step {step_id} is {linear_id}")
    remember_ids(links, {}, as_dict(snapshot.get("projects")))
    return links, done


def stale_ops(ops: Dict[str, Any], project: Project, config: Dict[str, Any]) -> bool:
    """Operations without a fingerprint, or with another one than the files give now, are stale."""
    return ops.get("inputs_hash") != inputs_fingerprint(project, config)

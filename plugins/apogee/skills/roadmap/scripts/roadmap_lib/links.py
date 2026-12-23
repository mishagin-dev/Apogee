"""The join of the roadmap with br epics and git branches: the project view, link, tick, ready
and audit."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple

from .model import (
    CONFIG_KEY, FINISHED, ITEM_TOKEN, NONE, PRERELEASE_TAG, ROADMAP_DIR, ROADMAP_FILE,
    ROADMAP_LABEL, TAG_VERSION, THROUGH, InputError, Milestone, Refusal, Roadmap, ScopeItem,
    first_open, milestone_label, parse_date, parse_roadmap, parse_scope, read_file, replace_lines,
    roadmap_name, split_lines, tail_entries,
)
from .lint import unclaimed_tag


# The join between the roadmap and the work: br epics carry one roadmap label, work branches the
# item in their git config. Only this section knows the spelling of either.

Br = Callable[[List[str]], Any]
Git = Callable[[List[str]], Optional[str]]
CLOSED = ("closed", "tombstone")


class Item(NamedTuple):
    track: str
    id: str

    @property
    def token(self) -> str:
        return self.id if self.track == "main" else f"{self.track}:{self.id}"

    @property
    def label(self) -> str:
        return f"roadmap:{self.id}" if self.track == "main" else f"roadmap-{self.track}:{self.id}"


def token_of(item: Optional[Item]) -> str:
    return item.token if item else NONE


def label_of(item: Optional[Item]) -> str:
    return item.label if item else f"roadmap:{NONE}"


def roadmap_labels(epic: Dict[str, Any]) -> List[str]:
    return [label for label in epic.get("labels") or [] if ROADMAP_LABEL.match(label)]


def item_of_label(label: str) -> Optional[Item]:
    match = ROADMAP_LABEL.match(label)
    if match is None or match.group(2) == NONE:
        return None
    return Item(match.group(1) or "main", match.group(2))


def closed(epic: Dict[str, Any]) -> bool:
    return epic.get("status") in CLOSED


class Place(NamedTuple):
    where: str  # "scope", "Later", "Never" or "missing"
    milestone: Optional[Milestone]
    scope: Optional[ScopeItem]
    current: bool  # the milestone is the first one not finished

    @property
    def open(self) -> bool:
        """In the scope of a milestone not done, shipped or dropped: the only place work can still land."""
        return self.milestone is not None and self.milestone.value("status") not in FINISHED

    def describe(self) -> str:
        if self.milestone is not None:
            m = self.milestone
            return f"{m.id} {m.value('target')} ({m.value('status')})".replace("  ", " ")
        return "no milestone, Later or Never" if self.where == "missing" else self.where


@dataclass
class Project:
    dir: str
    texts: Dict[str, str]
    br: Optional[Br]
    tag_after: Callable[[str], Optional[str]]
    links: Dict[str, Any] = field(default_factory=dict)
    analysis: str = ""
    release_of: Callable[[str, str], Optional[str]] = lambda commit, track: None
    roadmaps: Dict[str, Roadmap] = field(init=False)

    def __post_init__(self) -> None:
        self.roadmaps = {track: parse_roadmap(text) for track, text in self.texts.items()}

    @property
    def tracks(self) -> List[str]:
        return sorted(self.texts)

    def tag_for(self, track: str, m: Milestone) -> Optional[str]:
        """The newest tag since `m` started that is not the release of an earlier milestone."""
        started = m.value("started")
        if not parse_date(started):
            return None
        return unclaimed_tag(self.tag_after(started), m, self.roadmaps[track].milestones,
                             lambda commit: self.release_of(commit, track))

    def default_track(self) -> str:
        if "main" in self.texts:
            return "main"
        if len(self.texts) == 1:
            return self.tracks[0]
        if not self.texts:
            raise Refusal(f"there is no roadmap in {self.dir}")
        raise Refusal(f"name the track as <track>:<id>, one of {', '.join(self.tracks)}")

    def parse_item(self, token: str) -> Optional[Item]:
        if token == NONE:
            return None
        match = ITEM_TOKEN.match(token)
        if match is None:
            raise Refusal(f"{token!r} is not an item: '<id>', '<track>:<id>' or 'none'")
        track = match.group(1) or self.default_track()
        if track not in self.texts:
            raise Refusal(f"there is no {roadmap_name(track)} in {self.dir}")
        return Item(track, match.group(2))

    def place(self, item: Item) -> Place:
        rm = self.roadmaps.get(item.track)
        if rm is None:
            return Place("missing", None, None, False)
        current = first_open(rm.milestones)
        for m in rm.milestones:
            found = next((s for s in parse_scope(m.entries("Scope"))[0] if s.id == item.id), None)
            if found:
                return Place("scope", m, found, m is current)
        for name, _, item_id in tail_entries(rm):
            if item_id == item.id:
                return Place(name, None, None, False)
        return Place("missing", None, None, False)

    def need_br(self) -> Br:
        if self.br is None:
            raise InputError("this needs br, and the project has no .beads/")
        return self.br


def git_runner(cwd: str) -> Git:
    def call(args: List[str]) -> Optional[str]:
        try:
            result = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return None
        return result.stdout.strip() if result.returncode == 0 else None
    return call


def br_runner(root: str) -> Br:
    def call(args: List[str]) -> Any:
        shown = "br " + " ".join(args)
        try:
            result = subprocess.run(["br", *args], cwd=root, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            raise InputError(f"{shown}: {exc}")
        if result.returncode != 0:
            raise InputError(f"{shown}: {result.stderr.strip() or f'exit {result.returncode}'}")
        if "--json" not in args:
            return None
        try:
            return json.loads(result.stdout)
        except ValueError:
            raise InputError(f"{shown} did not print JSON")
    return call


def issues(data: Any) -> List[Dict[str, Any]]:
    """`br ready` and `br show` print a list, `br list` an object with an `issues` list."""
    if isinstance(data, dict):
        data = data.get("issues")
    if not isinstance(data, list):
        raise InputError("br printed JSON of an unexpected shape")
    return [entry for entry in data if isinstance(entry, dict)]


def show_epic(br: Br, epic_id: str) -> Dict[str, Any]:
    found = issues(br(["show", epic_id, "--json"]))
    if not found:
        raise Refusal(f"there is no epic {epic_id}")
    return found[0]


def all_epics(br: Br) -> List[Dict[str, Any]]:
    return issues(br(["list", "-t", "epic", "--json", "-a", "--limit", "0"]))


def project_root(git: Git) -> Optional[str]:
    """The main checkout of the project: the superproject's for a submodule, the common one for a
    linked worktree."""
    superproject = git(["rev-parse", "--show-superproject-working-tree"])
    if superproject:
        git = git_runner(superproject)
    common = git(["rev-parse", "--path-format=absolute", "--git-common-dir"])
    return os.path.dirname(common) if common else None


def read_tracks(directory: str) -> Dict[str, str]:
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return {}
    texts: Dict[str, str] = {}
    for name in names:
        match = ROADMAP_FILE.match(name)
        if match:
            texts[match.group(1) or "main"] = read_file(os.path.join(directory, name))
    return texts


def load_project(directory: Optional[str], git: Git) -> Project:
    root = project_root(git)
    if directory is None:
        if root is None:
            raise InputError("not inside a git repository; pass --dir")
        directory = os.path.join(root, ROADMAP_DIR)
    beads = root is not None and os.path.isdir(os.path.join(root, ".beads"))
    tags_in = root or directory
    analysis_path = os.path.join(directory, "analysis.md")
    texts = read_tracks(directory)
    return Project(directory, texts, br_runner(root) if beads and root else None,
                   lambda started: git_tag_after(tags_in, started),
                   read_json(os.path.join(directory, LINKS_FILE), {}),
                   read_file(analysis_path) if os.path.isfile(analysis_path) else "",
                   lambda commit, track: git_release_of(tags_in, commit, set(texts) - {track}))


def current_branch(git: Git) -> str:
    name = git(["symbolic-ref", "--short", "-q", "HEAD"])
    if not name:
        raise Refusal("not on a branch; pass --branch")
    return name


def scope_info(project: Project, track: str, milestone_id: Optional[str] = None) -> Dict[str, Any]:
    rm = project.roadmaps.get(track)
    if rm is None:
        raise Refusal(f"there is no {roadmap_name(track)} in {project.dir}")
    current = first_open(rm.milestones)
    if milestone_id:
        current = next((m for m in rm.milestones if m.id == milestone_id), None)
        if current is None:
            raise Refusal(f"there is no milestone {milestone_id}")
    if current is None:
        raise Refusal("every milestone is done, shipped or dropped")
    return {
        "track": track,
        "current": current.id,
        "name": current.name,
        "target": current.value("target") or None,
        "status": current.value("status"),
        "tag_after_start": project.tag_for(track, current),
        "items": [{"item": Item(track, s.id).token, "text": s.text, "must": not s.nice, "done": s.done,
                   "linear": project.links.get("items", {}).get(Item(track, s.id).token, {}).get("linear")}
                  for s in parse_scope(current.entries("Scope"))[0]],
    }


def format_scope(info: Dict[str, Any]) -> str:
    lines = [f"{milestone_label(info)}: {info['status']}"]
    for entry in info["items"]:
        box = "x" if entry["done"] else " "
        linear = f" ({entry['linear']})" if entry.get("linear") else ""
        lines.append(f"- [{box}] {'' if entry['must'] else '~'}{entry['item']} {entry['text']}{linear}")
    return "\n".join(lines)


def link(project: Project, git: Git, token: str, epic_id: Optional[str], branch: Optional[str]) -> List[str]:
    item = project.parse_item(token)
    if item is not None:
        place = project.place(item)
        if place.where == "Later":
            raise Refusal(f"{item.token} is in Later; move it into a milestone with /apogee:roadmap add first, "
                          "or link none")
        if not place.open:
            raise Refusal(f"{item.token} is in {place.describe()}; link an item of a milestone not done, shipped "
                          "or dropped, or none")
    name = None
    if branch or not epic_id:
        name = branch or current_branch(git)
        fixed = {git(["config", "--get", f"gitflow.branch.{key}"]) for key in ("develop", "master")}
        if name in fixed | {"main", "master", "develop"}:
            raise Refusal(f"{name} is not a work branch; a link belongs to a feature, bugfix or hotfix branch")
    done: List[str] = []
    if epic_id:
        br = project.need_br()
        epic = show_epic(br, epic_id)
        label = label_of(item)
        for old in roadmap_labels(epic):
            if old != label:
                br(["label", "remove", epic_id, "-l", old])
        if label not in roadmap_labels(epic):
            br(["label", "add", epic_id, "-l", label])
        done.append(f"epic {epic_id} labelled {label}")
        youtrack = project.links.get("items", {}).get(token_of(item), {}).get("youtrack") if item else None
        if youtrack and f"yt:{youtrack}" not in (epic.get("labels") or []):
            br(["label", "add", epic_id, "-l", f"yt:{youtrack}"])
            done.append(f"epic {epic_id} labelled yt:{youtrack}")
    if name:
        if git(["config", f"branch.{name}.{CONFIG_KEY}", token_of(item)]) is None:
            raise InputError(f"git config could not record the item on {name}")
        done.append(f"branch {name} records {token_of(item)}")
    return done


def item_of_branch(git: Git, branch: Optional[str]) -> str:
    return git(["config", "--get", f"branch.{branch or current_branch(git)}.{CONFIG_KEY}"]) or ""


def item_of_epic(project: Project, epic_id: str) -> str:
    labels = roadmap_labels(show_epic(project.need_br(), epic_id))
    return token_of(item_of_label(labels[0])) if labels else ""


def advance(project: Project, track: str) -> Optional[Dict[str, Any]]:
    """What a run does with the track's milestone once no ready epic is left: `build` (its epics
    are open, so what is not ready is blocked), `close`, `start`, or `stop` with the reason. None
    without a recorded plan of whole milestones: such a run closes and starts nothing."""
    rm = project.roadmaps[track]
    through = rm.front.get(THROUGH, (None, ""))[1] if rm.front else ""
    last = next((m for m in rm.milestones if m.id == through), None)
    if last is None:
        return None
    current = first_open(rm.milestones)
    entry: Dict[str, Any] = {"track": track, "milestone": current.id if current else None, "through": last.id}
    if current is None or current.num > last.num:
        return {**entry, "action": "stop", "why": f"the plan ends with {last.id}"}
    if current.value("status") == "planned":
        return {**entry, "action": "start"}
    scope = parse_scope(current.entries("Scope"))[0]
    labels = {Item(track, s.id).label for s in scope}
    waiting = [e.get("id") for e in all_epics(project.need_br()) if not closed(e) and e.get("status") != "tombstone"
               and labels & set(e.get("labels") or [])]
    if waiting:
        return {**entry, "action": "build", "epics": waiting}
    missing = [s.id for s in scope if not s.nice and not s.done]
    if missing:
        return {**entry, "action": "stop", "why": f"open must-haves with no open epic: {', '.join(missing)}"}
    return {**entry, "action": "close"}


def ready_info(project: Project) -> Dict[str, Any]:
    epics = issues(project.need_br()(["ready", "-t", "epic", "--json"]))
    info: Dict[str, Any] = {"roadmap": bool(project.texts), "halt": [], "warnings": [],
                            "run": [], "deferred": [], "unlinked": [], "stale": [], "advance": []}
    used: set = set()
    for epic in epics:
        entry: Dict[str, Any] = {"id": epic.get("id"), "title": epic.get("title")}
        labels = roadmap_labels(epic)
        if not project.texts:
            info["run"].append(entry)
            continue
        if not labels:
            info["unlinked"].append(entry)
            continue
        if len(labels) > 1:
            info["stale"].append({**entry, "why": f"more than one roadmap label: {', '.join(labels)}"})
            continue
        item = item_of_label(labels[0])
        entry["item"] = token_of(item)
        if item is None:
            info["run"].append(entry)
            continue
        if item.track not in project.texts:
            info["stale"].append({**entry, "why": f"there is no {roadmap_name(item.track)}"})
            continue
        used.add(item.track)
        place = project.place(item)
        if place.open and place.current:
            info["run"].append(entry)
        elif place.open or place.where == "Later":
            info["deferred"].append({**entry, "where": place.describe()})
        else:
            info["stale"].append({**entry, "why": f"the item is in {place.describe()}"})
    planned = {track: plan for track in project.tracks if (plan := advance(project, track))}
    info["advance"] = list(planned.values())
    for track in sorted(used):
        if planned.get(track, {}).get("action") == "start":
            continue
        prefix = "" if track == "main" else f"{track}: "
        current = first_open(project.roadmaps[track].milestones)
        if current is None:
            info["halt"].append(f"{prefix}every milestone is done, shipped or dropped; plan the next one with /apogee:roadmap")
        elif current.value("status") == "planned":
            info["halt"].append(f"{prefix}{current.id} is not started; run /apogee:roadmap check")
        else:
            tag = project.tag_for(track, current)
            if tag:
                info["warnings"].append(f"{prefix}tag {tag} was created after {current.id} started; "
                                        "/apogee:roadmap check asks whether it shipped the milestone")
    return info


def format_ready(info: Dict[str, Any]) -> str:
    lines = [f"halt: {reason}" for reason in info["halt"]]
    lines += [f"warning: {text}" for text in info["warnings"]]
    for group in ("run", "deferred", "unlinked", "stale"):
        for entry in info[group]:
            detail = entry.get("where") or entry.get("why") or ""
            item = f" [{entry['item']}]" if "item" in entry else ""
            lines.append(f"{group}: {entry['id']}{item} {entry['title']}" + (f" — {detail}" if detail else ""))
    for entry in info["advance"]:
        detail = entry.get("why") or ", ".join(map(str, entry.get("epics", [])))
        lines.append(f"then {entry['action']} {entry['milestone'] or entry['through']} (plan through {entry['through']})"
                     + (f": {detail}" if detail else ""))
    return "\n".join(lines) or "no ready epics"


def open_labelled(br: Br) -> Dict[str, List[str]]:
    """Item token -> ids of the open br issues other than epics that carry its roadmap label: the
    item is not done while one is."""
    found = {token: [str(i["id"]) for i in labelled if not closed(i)]
             for token, labelled in labelled_non_epics(br).items()}
    return {token: ids for token, ids in found.items() if ids}


def tick(project: Project, token: Optional[str], epic_id: Optional[str]) -> Tuple[str, Optional[Tuple[str, str]]]:
    """The message, and the track and new text when something is to be written."""
    if epic_id:
        br = project.need_br()
        epic = show_epic(br, epic_id)
        if token is None:
            labels = roadmap_labels(epic)
            if not labels:
                return f"epic {epic_id} has no roadmap label: nothing to tick", None
            token = token_of(item_of_label(labels[0]))
        if not closed(epic):
            return f"not yet: epic {epic_id} is {epic.get('status')}", None
    elif token is None:
        raise InputError("name the item, or pass --epic")
    item = project.parse_item(token)
    if item is None:
        return "technical work: nothing to tick", None
    place = project.place(item)
    if place.milestone is None or place.scope is None:
        raise Refusal(f"{item.token} is in {place.describe()}, not in a milestone's scope; nothing was written")
    m = place.milestone
    if not place.open:
        raise Refusal(f"{item.token} is in {place.describe()}, which is finished; nothing was written")
    unread = ""
    if project.br is not None:
        try:
            siblings = [e.get("id") for e in all_epics(project.br)
                        if item.label in (e.get("labels") or []) and e.get("id") != epic_id and not closed(e)]
            others = open_labelled(project.br).get(item.token, [])
        except InputError as error:
            # With --epic, br was already read above. Without it the tick never needed br, so a
            # database that cannot be read does not stop it: the message says what was not checked.
            if epic_id:
                raise
            siblings, others = [], []
            unread = f"; warning: br could not be read ({error}), so open epics of {item.token} were not checked"
        if siblings or others:
            kinds = [f"{kind} {', '.join(map(str, ids))}" for kind, ids in (("epics", siblings), ("issues", others)) if ids]
            return f"not yet: {item.token} still has open {' and '.join(kinds)}", None
    if place.scope.done:
        return f"{item.token} is already ticked in {m.id}", None
    text = project.texts[item.track]
    line = split_lines(text)[place.scope.line - 1].text
    message = f"ticked {item.token} in {m.id}{unread}"
    youtrack = project.links.get("items", {}).get(item.token, {}).get("youtrack")
    if youtrack:
        message += f"; youtrack {youtrack}"
    if not place.current:
        current = first_open(project.roadmaps[item.track].milestones)
        message += f"; warning: {m.id} is planned, so develop holds work ahead of {current.id if current else 'the current one'}"
    return message, (item.track, replace_lines(text, {place.scope.line: line.replace("- [ ] ", "- [x] ", 1)}))


def audit_info(project: Project) -> Dict[str, Any]:
    epics = [e for e in all_epics(project.need_br()) if e.get("status") != "tombstone"]
    info: Dict[str, List[Any]] = {"tick": [], "open_behind_ticked": [], "orphan": [], "unlinked": [],
                                  "technical_closed": [], "in_finished": []}
    starts = [first_open(rm.milestones) for rm in project.roadmaps.values()]
    since = min((m.value("started") for m in starts if m and parse_date(m.value("started"))), default="")
    groups: Dict[str, Tuple[Item, List[Dict[str, Any]]]] = {}
    open_others = open_labelled(project.need_br())
    for epic in epics:
        labels = roadmap_labels(epic)
        if not labels and not closed(epic):
            info["unlinked"].append({"id": epic.get("id"), "title": epic.get("title")})
        for label in labels:
            item = item_of_label(label)
            if item is None:
                if closed(epic) and since and str(epic.get("closed_at") or "")[:10] >= since:
                    info["technical_closed"].append({"id": epic.get("id"), "title": epic.get("title")})
            elif project.place(item).where == "missing":
                info["orphan"].append({"id": epic.get("id"), "label": label})
            else:
                groups.setdefault(label, (item, []))[1].append(epic)
    for item, group in groups.values():
        place = project.place(item)
        ids = [e.get("id") for e in group]
        still_open = [e.get("id") for e in group if not closed(e)]
        if place.milestone is not None and not place.open:
            if still_open:
                info["in_finished"].append({"item": item.token, "milestone": place.milestone.id,
                                            "status": place.milestone.value("status"), "epics": still_open,
                                            "done": bool(place.scope and place.scope.done)})
            continue
        if place.scope is None:
            continue
        if place.scope.done and still_open:
            info["open_behind_ticked"].append({"item": item.token, "epics": still_open})
        elif not place.scope.done and not still_open and item.token not in open_others:
            info["tick"].append({"item": item.token, "epics": ids})
    return info


def format_audit(info: Dict[str, Any]) -> str:
    lines = [f"tick {e['item']}: its epics {', '.join(e['epics'])} are closed" for e in info["tick"]]
    lines += [f"{e['item']} is ticked but epics {', '.join(e['epics'])} are open" for e in info["open_behind_ticked"]]
    lines += [f"{e['item']} is ticked in {e['milestone']}, which is {e['status']}, but epics {', '.join(e['epics'])} are "
              "still open behind a delivered item: close them or relabel them" if e["done"] else
              f"{e['item']} is in {e['milestone']}, which is {e['status']}, but epics {', '.join(e['epics'])} are open: "
              "move the item to a later milestone with a Deferred line" for e in info["in_finished"]]
    lines += [f"epic {e['id']}: {e['label']} names no item of the roadmap" for e in info["orphan"]]
    lines += [f"epic {e['id']} is not linked: {e['title']}" for e in info["unlinked"]]
    lines += [f"technical work closed in the current milestone: {e['id']} {e['title']}" for e in info["technical_closed"]]
    return "\n".join(lines) or "br and the roadmap agree"


def labelled_non_epics(br: Br) -> Dict[str, List[Dict[str, Any]]]:
    """Item token -> the br issues other than epics that carry its roadmap label (`id`, `type`, `status`)."""
    found: Dict[str, List[Dict[str, Any]]] = {}
    for issue in issues(br(["list", "--json", "-a", "--limit", "0"])):
        if issue.get("issue_type") in (None, "epic") or issue.get("status") == "tombstone":
            continue
        for item in (item_of_label(label) for label in roadmap_labels(issue)):
            if item is not None:
                found.setdefault(item.token, []).append(
                    {"id": issue.get("id"), "type": issue.get("issue_type"), "status": issue.get("status")})
    return found


def epics_by_item(project: Project) -> Dict[str, List[Dict[str, Any]]]:
    """Each item's epics with their steps (`steps`: id, title, status), when the project has br."""
    if project.br is None:
        return {}
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for summary in all_epics(project.br):
        items = [item_of_label(label) for label in roadmap_labels(summary)]
        tokens = [i.token for i in items if i is not None]
        if not tokens or summary.get("status") == "tombstone":
            continue
        full = show_epic(project.br, str(summary.get("id")))
        steps = [d for d in full.get("dependents") or [] if d.get("dependency_type") == "parent-child"]
        epic_info = {**summary, "steps": steps}
        for token in tokens:
            grouped.setdefault(token, []).append(epic_info)
    return grouped


def branch_items(git: Git) -> List[str]:
    """Items recorded on a work branch that still exists: work on them has begun, with or without br.

    git-flow deletes a branch and its config at the finish, so only open work is listed."""
    found = []
    for line in (git(["config", "--get-regexp", rf"^branch\..*\.{CONFIG_KEY.lower()}$"]) or "").splitlines():
        key, _, token = line.partition(" ")
        name = key[len("branch."):-len(f".{CONFIG_KEY}")]
        if token and token != NONE and git(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"]):
            found.append(token)
    return found


def with_open_branches(epics: Dict[str, List[Dict[str, Any]]], tokens: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Adds an in-progress entry, with no steps, for each item an open branch delivers."""
    merged = {token: list(entries) for token, entries in epics.items()}
    for token in tokens:
        merged.setdefault(token, []).append({"status": "in_progress", "steps": []})
    return merged


LINKS_FILE = "links.json"


def read_json(path: str, default: Any) -> Any:
    if not os.path.isfile(path):
        return default
    try:
        return json.loads(read_file(path))
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")


def write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def newest_tag_after(listing: str, started: str) -> Optional[str]:
    first = next((line for line in listing.strip().split("\n") if not PRERELEASE_TAG.search(line.rpartition(" ")[0])), "")
    if not first:
        return None
    name, _, created = first.rpartition(" ")
    return name if name and created > started else None


def git_tag_after(directory: str, started: str) -> Optional[str]:
    try:
        result = subprocess.run(
            ["git", "-C", directory, "for-each-ref", "--sort=-creatordate",
             "--format=%(refname:short) %(creatordate:short)", "refs/tags"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return newest_tag_after(result.stdout, started) if result.returncode == 0 else None


def release_tag(listing: str, other_tracks: Iterable[str]) -> Optional[str]:
    """The first final version tag of `listing` whose prefix does not name another track."""
    foreign = set(other_tracks)
    for name in listing.splitlines():
        version = TAG_VERSION.search(name)
        if version and not PRERELEASE_TAG.search(name) and name[:version.start()].removesuffix("v").strip("-_/@") not in foreign:
            return name
    return None


def git_release_of(directory: str, commit: str, other_tracks: Iterable[str]) -> Optional[str]:
    """The first final tag that holds `commit`: the release a milestone built there went out in."""
    return release_tag(git_runner(directory)(["tag", "--contains", commit, "--sort=creatordate"]) or "", other_tracks)


def sibling_texts(directory: str, track: str) -> List[str]:
    """The roadmaps of the directory's other tracks: a feature is placed once across all of them."""
    return [text for name, text in read_tracks(directory).items() if name != track]

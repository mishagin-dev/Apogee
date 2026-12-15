#!/usr/bin/env python3
"""roadmap: check and advance the roadmap files of a project.

Usage: roadmap.py lint <dir> [--track NAME]
       roadmap.py status <dir> [--track NAME] [--json] [--today YYYY-MM-DD]
       roadmap.py start <dir> <milestone-id> [--track NAME] [--today YYYY-MM-DD]
       roadmap.py except <dir> <milestone-id> [--track NAME] [--today YYYY-MM-DD]
       roadmap.py scope [--dir DIR] [--track NAME] [--json]
       roadmap.py link <item> [--epic ID] [--branch NAME] [--dir DIR]
       roadmap.py item [--branch NAME | --epic ID] [--dir DIR]
       roadmap.py ready [--dir DIR] [--json]
       roadmap.py tick [<item>] [--epic ID] [--dir DIR]
       roadmap.py audit [--dir DIR] [--json]
       roadmap.py sync [--dir DIR] [--json | --check]
       roadmap.py record [--dir DIR]
       roadmap.py pull [--dir DIR] [--json]
       roadmap.py bind [--dir DIR] [--json] [--apply]
       roadmap.py yt <item> <issue-id> [--dir DIR]
       roadmap.py linear <item> <issue-id> [--dir DIR]
       roadmap.py --test

<dir> holds analysis.md and roadmap.md (roadmap-<track>.md for a track other than main). The
grammar is in skills/roadmap/references/format.md; every rule marked [lint] there is a rule id here.
  lint    one finding per line, `<file>:<line>: <rule-id>: <message>`; exit 1 when there is any;
          a feature is placed once across all the tracks of <dir>
  status  the current milestone: one human line, or the JSON object with --json
  start   refuses unless the milestone is planned, every earlier one is shipped or dropped and
          lint is clean; then writes status, started, deadline and criteria-hash into the
          milestone and current and deadline into the frontmatter, and nothing else; prints a note
          for each open question whose `answer by` is this milestone or an earlier one
  except  after a criterion of an active milestone changed and an Exceptions line dated today
          says why: records the new criteria-hash, so the next change trips the freeze again

The other commands join the roadmap to the work: an <item> is `<id>` (main track, or the only
one), `<track>:<id>`, or `none` for technical work. Without --dir they find
docs/apogee/roadmap/ in the main checkout of the project the current directory belongs to, and
ask `br` only when that project has .beads/.
  scope   the current milestone and its scope items
  link    labels a br epic `roadmap:<id>` (`roadmap-<track>:<id>`, `roadmap:none`), replacing its
          other roadmap label, and records the item in the branch's git config
          (branch.<name>.apogeeRoadmap): with --branch, or on the current branch without --epic
  item    prints the item recorded for a branch, or carried by an epic's label, or nothing
  ready   the ready epics split into run, deferred, unlinked and stale, and what halts a run
  tick    ticks the item's scope line; with --epic only once that epic is closed and no other
          open epic carries the same label (else "not yet", exit 0)
  audit   where br and the roadmap disagree
  sync    writes sync/ops.json, the Linear operations that publish what changed since links.json,
          and names the bodies to write for new issues and milestones (trackers.json configures it);
          --check refuses a run whose bodies are missing, in another script or naming an id
  record  merges sync/results.json, written by the apogee:tracker agent, into links.json
  pull    compares sync/snapshot.json, Linear as the agent read it, with links.json
  bind    before the first publish to a filled Linear project: pairs its milestones, issues and
          sub-issues with the roadmap into sync/bind.json; --apply writes those pairs to links.json
  yt      records a YouTrack issue on an item and labels its epics yt:<id>
  linear  records an issue the owner created in Linear as the item's, after pull
Exit 2 on bad usage, an unreadable file or a failing tool.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, NoReturn, Optional, Tuple

FIELD_ORDER = ("status", "target", "released-as", "budget", "started", "deadline", "criteria-hash", "depends")
STATUSES = ("planned", "active", "ready", "shipped", "dropped")
FINISHED = ("shipped", "dropped")  # terminal: no work lands there any more
LINK_KINDS = ("milestones", "items", "steps")
AS_IS_VALUES = ("shipped", "working-unreleased", "half-built", "planned", "broken")
MODES = ("new", "adopt")
MILESTONE_SECTIONS = ("Scope", "Deferred", "Release criteria", "Risks", "Exceptions")
TAIL_SECTIONS = ("Later", "Never")
MUST_MAX = 5
CRITERIA_MIN, CRITERIA_MAX = 2, 7
BUDGET_MAX = 42
EXTENSION_NUM, EXTENSION_DEN = 5, 4

ITEM_ID = r"[FT]-\d{2,}"
CHECKBOX = r"- \[([ x])\] "
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HASH_RE = re.compile(r"^(?:[0-9a-f]{8}){1,2}$")
BUDGET_RE = re.compile(r"^(\d+)d$")
FRONT_KEY = re.compile(r"^([a-z-]+):[ \t]*(.*)$")
FIELD_RE = re.compile(r"^- ([a-z-]+):[ \t]*(.*)$")
MILESTONE_START = re.compile(r"^## M(\d+)\b(.*)$")
MILESTONE_HEADING = re.compile(r"^## M\d+ ([^:]+): \S")
MILESTONE_REF = re.compile(r"^M(\d+)$")
FEATURE_LINE = re.compile(r"^- (F-\d{2,}) \S")
AS_IS = re.compile(r"\[as-is: ([^\]]*)\]")
SCOPE_ITEM = re.compile(rf"^{CHECKBOX}(~?)({ITEM_ID}) \S")
DEFERRED_ITEM = re.compile(rf"^- ({ITEM_ID}) .+ → ([^\s:]+): \S")
CRITERION = re.compile(rf"^{CHECKBOX}.+?\. (cmd|manual): (.+)$")
CMD_BODY = re.compile(r"^`[^`]+`$")
MANUAL_BODY = re.compile(r"^.+ → .+$")
# A code span: an inline one stays on its line, a fenced block runs from three backticks to three.
BACKTICKED = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
KEYWORD = re.compile(r"\b(?:cmd|manual): ")
RISK_ITEM = re.compile(r"^- .+\. (?:mitigate|accept): \S")
EXCEPTION_ITEM = re.compile(r"^- (\d{4}-\d{2}-\d{2}) \S")
TAIL_ITEM = re.compile(rf"^- ({ITEM_ID}) \S")
NEVER_REASON = re.compile(r": \S")
CHECKBOX_PREFIX = re.compile(r"^-\s*(?:\[[ x]\]\s*)?")
CRITERION_BOX = re.compile(rf"^{CHECKBOX}")
TARGET_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
TAG_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)$")
PRERELEASE_TAG = re.compile(r"-(?:alpha|beta|rc)\.")  # ADR 0014: only a final tag ships a milestone
QUESTION_LINE = re.compile(r"^- (Q-\d{2,}) (.+)$")
ANSWER_BY = re.compile(r"[\s(\[]*answer by:\s*M(\d+)[\s)\]]*")
ROADMAP_FILE = re.compile(r"^roadmap(?:-([a-z0-9][a-z0-9-]*))?\.md$")
ITEM_TOKEN = re.compile(rf"^(?:([a-z0-9][a-z0-9-]*):)?({ITEM_ID})$")
ROADMAP_LABEL = re.compile(rf"^roadmap(?:-([a-z0-9][a-z0-9-]*))?:(none|{ITEM_ID})$")
NONE = "none"
CONFIG_KEY = "apogeeRoadmap"
ROADMAP_DIR = os.path.join("docs", "apogee", "roadmap")


class InputError(Exception):
    pass


class Refusal(Exception):
    pass


class Line(NamedTuple):
    no: int
    text: str


class Finding(NamedTuple):
    file: str
    line: int
    rule: str
    message: str


class BrKnown(NamedTuple):
    """What the project's br databases know: every issue id and each database's id prefix."""
    ids: List[str]
    prefixes: List[str]


NO_BR = BrKnown([], [])

Add = Callable[[int, str, str], None]


@dataclass
class Block:
    head: Line
    body: List[Line] = field(default_factory=list)

    def title(self, prefix: str) -> str:
        return self.head.text[len(prefix):].strip()

    def entries(self) -> List[Line]:
        return [line for line in self.body if line.text.strip()]


@dataclass
class Milestone:
    head: Line
    num: int
    name: str
    fields: List[Tuple[Line, str, str]]
    stray: List[Line]
    sections: Dict[str, Block]

    @property
    def id(self) -> str:
        return f"M{self.num}"

    def value(self, key: str) -> str:
        return next((value for _, k, value in self.fields if k == key), "")

    def line_of(self, key: str) -> int:
        return next((line.no for line, k, _ in self.fields if k == key), self.head.no)

    def entries(self, section: str) -> List[Line]:
        block = self.sections.get(section)
        return block.entries() if block else []


@dataclass
class Roadmap:
    front: Optional[Dict[str, Tuple[Line, str]]]
    milestones: List[Milestone]
    tails: Dict[str, Block]
    unknown: List[Line]


class ScopeItem(NamedTuple):
    line: int
    done: bool
    nice: bool
    id: str
    text: str


class Deferral(NamedTuple):
    line: int
    id: str
    target: str


def split_lines(text: str) -> List[Line]:
    return [Line(no, raw.rstrip("\r")) for no, raw in enumerate(text.split("\n"), 1)]


def split_blocks(lines: List[Line], prefix: str) -> Tuple[List[Line], List[Block]]:
    preamble: List[Line] = []
    blocks: List[Block] = []
    for line in lines:
        if line.text.startswith(prefix):
            blocks.append(Block(line))
        elif blocks:
            blocks[-1].body.append(line)
        else:
            preamble.append(line)
    return preamble, blocks


def parse_date(value: str) -> Optional[date]:
    if not DATE_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def parse_budget(value: str) -> Optional[int]:
    match = BUDGET_RE.match(value)
    return int(match.group(1)) if match else None


def parse_version(value: str, pattern: "re.Pattern[str]" = TARGET_RE) -> Optional[Tuple[int, int, int]]:
    match = pattern.search(value)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else None


def plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def normalized_criteria(lines: List[str]) -> str:
    return "\n".join(CHECKBOX_PREFIX.sub("", line.strip()).strip() for line in lines)


def criteria_hash(lines: List[str]) -> str:
    return digest(normalized_criteria(lines))


def freeze_hash(lines: List[str], started: str, budget: str) -> str:
    """Sixteen hex characters: the criteria (all that older versions wrote), then `started` and
    `budget`, which never move, while a criterion moves by `roadmap.py except`."""
    return criteria_hash(lines) + digest(f"started: {started}\nbudget: {budget}")


def current_freeze(m: Milestone) -> str:
    return freeze_hash([line.text for line in m.entries("Release criteria")], m.value("started"), m.value("budget"))


def parse_frontmatter(lines: List[Line]) -> Tuple[Optional[Dict[str, Tuple[Line, str]]], List[Line]]:
    if not lines or lines[0].text != "---":
        return None, lines
    for index in range(1, len(lines)):
        if lines[index].text == "---":
            front: Dict[str, Tuple[Line, str]] = {}
            for line in lines[1:index]:
                match = FRONT_KEY.match(line.text)
                if match:
                    front[match.group(1)] = (line, match.group(2).strip())
            return front, lines[index + 1:]
    return None, lines


def parse_milestone(block: Block, number: int) -> Milestone:
    heading = MILESTONE_HEADING.match(block.head.text)
    name = heading.group(1).strip() if heading else ""
    preamble, parts = split_blocks(block.body, "### ")
    fields: List[Tuple[Line, str, str]] = []
    stray: List[Line] = []
    for line in preamble:
        if not line.text.strip():
            continue
        match = FIELD_RE.match(line.text)
        if match:
            fields.append((line, match.group(1), match.group(2).strip()))
        else:
            stray.append(line)
    sections = {part.title("### "): part for part in parts}
    return Milestone(block.head, number, name, fields, stray, sections)


def parse_roadmap(text: str) -> Roadmap:
    front, body = parse_frontmatter(split_lines(text))
    _, blocks = split_blocks(body, "## ")
    milestones: List[Milestone] = []
    tails: Dict[str, Block] = {}
    unknown: List[Line] = []
    for block in blocks:
        start = MILESTONE_START.match(block.head.text)
        if start:
            milestones.append(parse_milestone(block, int(start.group(1))))
        elif block.title("## ") in TAIL_SECTIONS:
            tails[block.title("## ")] = block
        else:
            unknown.append(block.head)
    return Roadmap(front, milestones, tails, unknown)


def parse_scope(entries: List[Line]) -> Tuple[List[ScopeItem], List[Line]]:
    items: List[ScopeItem] = []
    bad: List[Line] = []
    for line in entries:
        match = SCOPE_ITEM.match(line.text)
        if match:
            text = line.text[match.end(3):].strip()
            items.append(ScopeItem(line.no, match.group(1) == "x", bool(match.group(2)), match.group(3), text))
        else:
            bad.append(line)
    return items, bad


def parse_deferred(entries: List[Line]) -> Tuple[List[Deferral], List[Line]]:
    items: List[Deferral] = []
    bad: List[Line] = []
    for line in entries:
        match = DEFERRED_ITEM.match(line.text)
        if match:
            items.append(Deferral(line.no, match.group(1), match.group(2)))
        elif line.text.strip() != "- none":
            bad.append(line)
    return items, bad


def first_open(milestones: List[Milestone]) -> Optional[Milestone]:
    return next((m for m in milestones if m.value("status") not in FINISHED), None)


def check_analysis(lines: List[Line], mode: Optional[str], add: Add) -> Dict[str, int]:
    _, blocks = split_blocks(lines, "## ")
    features = next((b for b in blocks if b.title("## ") == "Features"), None)
    ids: Dict[str, int] = {}
    if features is None:
        return ids
    for line in features.entries():
        if line.text.strip() == "- none":
            continue
        match = FEATURE_LINE.match(line.text)
        if not match:
            add(line.no, "feature-id", "a feature line is '- F-<two or more digits> <text>'")
            continue
        feature = match.group(1)
        if feature in ids:
            add(line.no, "feature-id", f"{feature} is already defined on line {ids[feature]}")
        else:
            ids[feature] = line.no
        check_as_is(line, feature, mode, add)
    return ids


def check_as_is(line: Line, feature: str, mode: Optional[str], add: Add) -> None:
    tag = AS_IS.search(line.text)
    if mode == "adopt":
        if tag is None:
            add(line.no, "as-is-tag", f"{feature} needs an [as-is: ...] tag in adopt mode")
        elif tag.group(1) not in AS_IS_VALUES:
            add(line.no, "as-is-tag", f"as-is must be one of {', '.join(AS_IS_VALUES)}")
    elif mode == "new" and tag is not None:
        add(line.no, "as-is-tag", f"{feature} has an [as-is: ...] tag, which new mode does not use")


def check_frontmatter(rm: Roadmap, add: Add) -> Optional[str]:
    if rm.front is None:
        add(1, "frontmatter", "the file must open with a --- frontmatter block")
        return None
    mode_line, mode = rm.front.get("mode", (Line(1, ""), ""))
    if mode not in MODES:
        add(mode_line.no, "frontmatter", f"mode must be one of {', '.join(MODES)}")
    current = first_open(rm.milestones)
    mirrors = {
        "current": current.id if current else "",
        "deadline": current.value("deadline") if current else "",
    }
    for key, expected in mirrors.items():
        line, value = rm.front.get(key, (Line(1, ""), None))
        if value != expected:
            add(line.no, f"frontmatter-{key}", f"{key} is {value!r}, the body says {expected!r}")
    line, value = rm.front.get("ready-since", (Line(1, ""), None))
    ready = current is not None and current.value("status") == "ready"
    if value is None or (ready and parse_date(value) is None) or (not ready and value != ""):
        add(line.no, "frontmatter-ready-since", "ready-since is a date while the milestone is ready, empty otherwise")
    return mode if mode in MODES else None


def check_status_order(milestones: List[Milestone], add: Add) -> None:
    blocker: Optional[Milestone] = None
    for m in milestones:
        status = m.value("status")
        if status not in STATUSES:
            add(m.line_of("status"), "status-value", f"status must be one of {', '.join(STATUSES)}")
        if blocker is None:
            blocker = m if status not in FINISHED else None
        elif status in ("active", "ready", *FINISHED):
            add(m.line_of("status"), "status-order",
                f"{m.id} is {status} but {blocker.id} before it is not shipped or dropped")


def check_target_order(milestones: List[Milestone], add: Add) -> None:
    previous: Optional[Tuple[str, Tuple[int, int, int]]] = None
    released: Optional[Tuple[str, Tuple[int, int, int]]] = None
    for m in milestones:
        target = parse_version(m.value("target"))
        if target is None:
            continue
        line = m.line_of("target")
        if previous and target <= previous[1]:
            add(line, "target-order", f"target {m.value('target')} is not above {previous[0]}'s target")
        status = m.value("status")
        if status == "shipped":
            shipped_as = parse_version(m.value("released-as"), TAG_VERSION)
            if shipped_as and (released is None or shipped_as > released[1]):
                released = (m.id, shipped_as)
        elif status != "dropped" and released and target <= released[1]:
            add(line, "target-order",
                f"target {m.value('target')} is not above {released[0]}'s release; raise the target")
        previous = (m.id, target)


def check_fields(m: Milestone, add: Add) -> None:
    for line in m.stray:
        add(line.no, "fields", "expected a '- key: value' field line")
    keys = [key for _, key, _ in m.fields]
    if keys != list(FIELD_ORDER):
        add(m.head.no, "fields", f"fields must be {', '.join(FIELD_ORDER)} in this order, found {', '.join(keys) or 'none'}")


def check_values(m: Milestone, add: Add) -> None:
    status = m.value("status")
    if status in STATUSES:
        released = m.value("released-as")
        if (status == "shipped") != bool(released):
            add(m.line_of("released-as"), "released-as", "released-as is set if and only if the milestone is shipped")
    if parse_version(m.value("target")) is None:
        add(m.line_of("target"), "target", "target is the version the milestone is planned to ship as, X.Y.Z")
    budget = parse_budget(m.value("budget"))
    if budget is None or not 1 <= budget <= BUDGET_MAX:
        add(m.line_of("budget"), "budget", f"budget is '<n>d' with n from 1 to {BUDGET_MAX}")
    check_dates(m, status, budget, add)
    check_depends(m, add)


def check_dates(m: Milestone, status: str, budget: Optional[int], add: Add) -> None:
    if status not in STATUSES:
        return
    planned = status == "planned"
    # A milestone dropped before it started has none of these three; one dropped after keeps them.
    unstarted = status == "dropped" and not m.value("started")
    for key in ("started", "deadline"):
        value = m.value(key)
        if planned and value:
            add(m.line_of(key), "dates", f"{key} is empty while the milestone is planned")
        elif not planned and not (unstarted and not value) and parse_date(value) is None:
            add(m.line_of(key), "dates", f"{key} must be a YYYY-MM-DD date while the milestone is {status}")
    stored = m.value("criteria-hash")
    if planned and stored:
        add(m.line_of("criteria-hash"), "criteria-hash", "criteria-hash is empty while the milestone is planned")
    elif not planned and not (unstarted and not stored) and not HASH_RE.match(stored):
        add(m.line_of("criteria-hash"), "criteria-hash", "criteria-hash is sixteen hex characters (eight in older files), written by 'roadmap.py start'")
    span = deadline_span(m)
    if span is not None and budget is not None:
        if span < budget:
            add(m.line_of("deadline"), "deadline", "deadline is earlier than started + budget")
        elif span * EXTENSION_DEN > budget * EXTENSION_NUM:
            add(m.line_of("deadline"), "deadline", "deadline is later than started + budget x 1.25")


def deadline_span(m: Milestone) -> Optional[int]:
    started, deadline = parse_date(m.value("started")), parse_date(m.value("deadline"))
    if started is None or deadline is None:
        return None
    return (deadline - started).days


def check_depends(m: Milestone, add: Add) -> None:
    value = m.value("depends")
    if value == "none":
        return
    for ref in (part.strip() for part in value.split(",")):
        match = MILESTONE_REF.match(ref)
        if not match or not 1 <= int(match.group(1)) < m.num:
            add(m.line_of("depends"), "depends", "depends is 'none' or earlier milestone ids, comma-separated")
            return


def check_scope(m: Milestone, add: Add) -> List[ScopeItem]:
    items, bad = parse_scope(m.entries("Scope"))
    for line in bad:
        add(line.no, "scope-item", "a scope line is '- [ ] [~]<F-nn|T-nn> <text>'")
    must = sum(1 for item in items if not item.nice)
    status = m.value("status")
    # A shipped milestone may have moved every must-have out by Deferred lines.
    lowest = 0 if status == "shipped" else 1
    if "Scope" in m.sections and status != "dropped" and not lowest <= must <= MUST_MAX:
        add(m.sections["Scope"].head.no, "scope-size", f"a milestone has {lowest} to {MUST_MAX} must-haves, this one has {must}")
    if status == "shipped":
        for item in items:
            if not item.nice and not item.done:
                add(item.line, "shipped-open",
                    f"{item.id} is an unticked must-have of a shipped milestone: move it to a later milestone "
                    f"with a Deferred line ('- {item.id} <text> → M<n>: <reason>'), or tick it")
    return items


def check_deferred(m: Milestone, milestones: List[Milestone], add: Add) -> List[Deferral]:
    items, bad = parse_deferred(m.entries("Deferred"))
    for line in bad:
        add(line.no, "deferred", "a deferred line is '- <id> <text> → <target>: <reason>' or '- none'")
    later = {other.num for other in milestones if other.num > m.num}
    for item in items:
        ref = MILESTONE_REF.match(item.target)
        if item.target not in TAIL_SECTIONS and not (ref and int(ref.group(1)) in later):
            add(item.line, "deferred-target", f"the target of {item.id} is a later milestone, Later or Never")
    return items


def check_criteria(m: Milestone, musts: int, add: Add) -> None:
    entries = m.entries("Release criteria")
    if "Release criteria" not in m.sections:
        return
    if not CRITERIA_MIN <= len(entries) <= CRITERIA_MAX:
        add(m.sections["Release criteria"].head.no, "criteria-count",
            f"a milestone has {CRITERIA_MIN} to {CRITERIA_MAX} release criteria, this one has {len(entries)}")
    needed = math.ceil(musts / 3)
    if len(entries) < needed:
        add(m.sections["Release criteria"].head.no, "criteria-coverage",
            f"{musts} must-haves need at least {needed} release criteria, this one has {len(entries)}")
    for line in entries:
        if not criterion_ok(line.text):
            add(line.no, "criterion-form",
                "a criterion is '- [ ] <statement>. cmd: `<command>`' or '... manual: <step> → <result>', one of the two")


def criterion_ok(text: str) -> bool:
    if len(KEYWORD.findall(BACKTICKED.sub("", text))) != 1:
        return False
    match = CRITERION.match(text)
    if not match:
        return False
    body = CMD_BODY if match.group(2) == "cmd" else MANUAL_BODY
    return bool(body.match(match.group(3)))


def check_risks_exceptions(m: Milestone, add: Add) -> None:
    risks = m.entries("Risks")
    if "Risks" in m.sections and not risks:
        add(m.sections["Risks"].head.no, "risks-empty", "a milestone names at least one risk")
    for line in risks:
        if not RISK_ITEM.match(line.text):
            add(line.no, "risk-form", "a risk line is '- <risk>. mitigate: <how>' or '... accept: <why>'")
    for line in m.entries("Exceptions"):
        match = EXCEPTION_ITEM.match(line.text)
        if not match or parse_date(match.group(1)) is None:
            add(line.no, "exception-form", "an exception line starts with a YYYY-MM-DD date")


def check_freeze(m: Milestone, add: Add) -> None:
    started = parse_date(m.value("started"))
    stored = m.value("criteria-hash")
    if m.value("status") == "planned" or started is None:
        return
    # Each change is excused by its own record, so a later silent change trips the rule again:
    # criteria by `roadmap.py except` re-hashing them, a deadline by a line naming that deadline.
    if HASH_RE.match(stored) and "Release criteria" in m.sections:
        now = current_freeze(m)
        if stored[:8] != now[:8]:
            add(m.line_of("criteria-hash"), "criteria-frozen",
                f"the release criteria changed since they were recorded; write an Exceptions line dated "
                f"today, then run roadmap.py except <dir> {m.id}")
        if len(stored) == 16 and stored[8:] != now[8:]:
            add(m.line_of("criteria-hash"), "criteria-frozen",
                "started or budget changed since they were recorded; they never change: restore the "
                "recorded values, no Exceptions line excuses it")
    span, budget = deadline_span(m), parse_budget(m.value("budget"))
    deadline = m.value("deadline")
    if (span is not None and budget is not None and span > budget
            and not any(dated_since(line.text, started) and deadline in line.text for line in m.entries("Exceptions"))):
        add(m.line_of("deadline"), "deadline-extended",
            "deadline is later than started + budget; record an Exceptions line dated on or after started "
            "that names the new deadline")


def exception_date(text: str) -> Optional[date]:
    match = EXCEPTION_ITEM.match(text)
    return parse_date(match.group(1)) if match else None


def dated_since(text: str, started: date) -> bool:
    when = exception_date(text)
    return when is not None and when >= started


def except_text(text: str, milestone_id: str, today: date) -> Tuple[str, str]:
    """Records the changed criteria of an active milestone once an Exceptions line dated today says why."""
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    status = target.value("status")
    if status == "ready":
        raise Refusal(f"{milestone_id} is ready: it returns to active through /apogee:roadmap check "
                      "before its criteria change")
    if status != "active":
        raise Refusal(f"{milestone_id} is {status}; only a started milestone records an exception")
    stored, recorded = target.value("criteria-hash"), current_freeze(target)
    if len(stored) == 16 and HASH_RE.match(stored) and stored[8:] != recorded[8:]:
        raise Refusal(f"started or budget of {milestone_id} changed since they were recorded: they never change, "
                      "restore the recorded values")
    if not any(exception_date(line.text) == today for line in target.entries("Exceptions")):
        raise Refusal(f"{milestone_id} has no Exceptions line dated {today.isoformat()}: write what changed and why first")
    if recorded == stored:
        return text, f"the criteria of {milestone_id} are as recorded; nothing to do"
    return (replace_lines(text, {target.line_of("criteria-hash"): f"- criteria-hash: {recorded}"}),
            f"recorded the criteria of {milestone_id}")


def check_tails(rm: Roadmap, add: Add) -> Dict[str, List[Tuple[int, str]]]:
    placed: Dict[str, List[Tuple[int, str]]] = {}
    for name in TAIL_SECTIONS:
        block = rm.tails.get(name)
        if block is None:
            add(1, "tail-missing", f"the roadmap ends with a '## {name}' section, '- none' when empty")
            continue
        placed[name] = []
        for line in block.entries():
            if line.text.strip() == "- none":
                continue
            match = TAIL_ITEM.match(line.text)
            if not match or (name == "Never" and not NEVER_REASON.search(line.text)):
                add(line.no, "tail-form", "a Later line is '- <id> <text>', a Never line '- <id> <text>: <reason>'")
            if match:
                placed[name].append((line.no, match.group(1)))
    return placed


def placed_ids(rm: Roadmap) -> List[str]:
    """Every id a roadmap places: in a Scope, in Later or in Never. A Deferred line is a pointer."""
    ids: List[str] = []
    for m in rm.milestones:
        ids += [item.id for item in parse_scope(m.entries("Scope"))[0]]
    for block in rm.tails.values():
        for line in block.entries():
            match = TAIL_ITEM.match(line.text)
            if match:
                ids.append(match.group(1))
    return ids


def check_placement(scopes: Dict[int, List[ScopeItem]], deferrals: Dict[int, List[Deferral]],
                    tails: Dict[str, List[Tuple[int, str]]], analysis: Dict[str, int],
                    add_analysis: Add, add_roadmap: Add, elsewhere: Optional[List[str]] = None,
                    history: Iterable[int] = ()) -> None:
    """A feature is placed once across all the tracks of the directory: `elsewhere` lists what the
    other tracks place. A Deferred line of a milestone in `history` (shipped or dropped) is not checked."""
    places: Dict[str, List[Tuple[int, str]]] = {}
    for num, items in scopes.items():
        for item in items:
            places.setdefault(item.id, []).append((item.line, f"the Scope of M{num}"))
    for name, entries in tails.items():
        for line_no, item_id in entries:
            places.setdefault(item_id, []).append((line_no, name))
    mentions = [(spots[0][0], item_id) for item_id, spots in places.items()]
    mentions += [(d.line, d.id) for items in deferrals.values() for d in items]
    for line_no, item_id in mentions:
        if item_id.startswith("F-") and item_id not in analysis:
            add_roadmap(line_no, "feature-unknown", f"{item_id} is not a feature of the analysis")
    for item_id, spots in places.items():
        if item_id not in analysis:
            for extra_line, where in spots[1:]:
                add_roadmap(extra_line, "item-duplicate", f"{item_id} is already placed on line {spots[0][0]}, "
                            f"in {spots[0][1]}; an id appears once in a roadmap")
    for feature, line_no in analysis.items():
        spots = places.get(feature, [])
        other = (elsewhere or []).count(feature)
        if not spots and not other:
            add_analysis(line_no, "feature-placement", f"{feature} is in no Scope, Later or Never of the roadmap")
        for extra_line, where in spots[1:]:
            add_roadmap(extra_line, "feature-placement", f"{feature} is placed again in {where}; once is allowed")
        if spots and other:
            add_roadmap(spots[0][0], "feature-placement",
                        f"{feature} is also placed in another track's roadmap; once across the tracks is allowed")
    skipped = set(history)
    for num, items in deferrals.items():
        if num not in skipped:
            for item in items:
                check_deferral_placement(item, scopes, tails, add_roadmap)


def check_deferral_placement(item: Deferral, scopes: Dict[int, List[ScopeItem]],
                             tails: Dict[str, List[Tuple[int, str]]], add: Add) -> None:
    ref = MILESTONE_REF.match(item.target)
    if ref and int(ref.group(1)) in scopes:
        found = any(s.id == item.id for s in scopes[int(ref.group(1))])
    elif item.target in tails:
        found = any(i == item.id for _, i in tails[item.target])
    else:
        return
    if not found:
        add(item.line, "deferred-placement", f"{item.id} is deferred to {item.target} but is not placed there")


def check_milestone_sections(m: Milestone, add: Add) -> None:
    for name in MILESTONE_SECTIONS:
        if name not in m.sections:
            add(m.head.no, "section-missing", f"the milestone has no '### {name}' section")


def lint_texts(analysis_text: str, roadmap_text: str, analysis_name: str, roadmap_name: str,
               known: BrKnown = NO_BR, siblings: Iterable[str] = ()) -> List[Finding]:
    """`siblings` are the texts of the other tracks' roadmaps: a feature is placed once across all of them."""
    findings: List[Finding] = []

    def adder(file: str) -> Add:
        return lambda line, rule, message: findings.append(Finding(file, line, rule, message))

    add_a, add_r = adder(analysis_name), adder(roadmap_name)
    rm = parse_roadmap(roadmap_text)
    mode = check_frontmatter(rm, add_r)
    features = check_analysis(split_lines(analysis_text), mode, add_a)
    for line in rm.unknown:
        add_r(line.no, "milestone-heading", "a roadmap heading is '## M<n> <name>: <goal>', '## Later' or '## Never'")
    check_status_order(rm.milestones, add_r)
    check_target_order(rm.milestones, add_r)
    scopes: Dict[int, List[ScopeItem]] = {}
    deferrals: Dict[int, List[Deferral]] = {}
    history: List[int] = []
    for index, m in enumerate(rm.milestones, 1):
        if not MILESTONE_HEADING.match(m.head.text):
            add_r(m.head.no, "milestone-heading", "a milestone heading is '## M<n> <name>: <goal>'")
        if m.num != index:
            add_r(m.head.no, "milestone-id", f"milestone ids run M1, M2, ... in file order; expected M{index}, found {m.id}")
        check_milestone_sections(m, add_r)
        check_fields(m, add_r)
        check_values(m, add_r)
        items = check_scope(m, add_r)
        if m.value("status") != "shipped":
            check_titles(m, items, add_r, known)
        if m.value("status") in FINISHED:
            history.append(m.num)
        scopes[m.num] = items
        deferrals[m.num] = check_deferred(m, rm.milestones, add_r)
        check_criteria(m, sum(1 for item in items if not item.nice), add_r)
        check_risks_exceptions(m, add_r)
        check_freeze(m, add_r)
    tails = check_tails(rm, add_r)
    elsewhere = [item_id for text in siblings for item_id in placed_ids(parse_roadmap(text))]
    check_placement(scopes, deferrals, tails, features, add_a, add_r, elsewhere, history)
    order = {analysis_name: 0, roadmap_name: 1}
    return sorted(findings, key=lambda f: (order[f.file], f.line))


# The frontmatter lines start rewrites: after a milestone ships they still name it, and lint says so.
START_REWRITES = {"frontmatter-current", "frontmatter-deadline", "frontmatter-ready-since"}


def start_text(text: str, milestone_id: str, today: date) -> str:
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    if target.value("status") != "planned":
        raise Refusal(f"{milestone_id} is {target.value('status')}, only a planned milestone starts")
    unfinished = next((m for m in rm.milestones if m.num < target.num and m.value("status") not in FINISHED), None)
    if unfinished is not None:
        raise Refusal(f"{unfinished.id} is not shipped or dropped yet")
    deadline = (today + timedelta(days=parse_budget(target.value("budget")) or 0)).isoformat()
    criteria = freeze_hash([line.text for line in target.entries("Release criteria")],
                           today.isoformat(), target.value("budget"))
    changes = {
        target.line_of("status"): "- status: active",
        target.line_of("started"): f"- started: {today.isoformat()}",
        target.line_of("deadline"): f"- deadline: {deadline}",
        target.line_of("criteria-hash"): f"- criteria-hash: {criteria}",
    }
    if rm.front is None or "current" not in rm.front or "deadline" not in rm.front:
        raise Refusal("the frontmatter needs current and deadline lines")
    changes[rm.front["current"][0].no] = f"current: {milestone_id}"
    changes[rm.front["deadline"][0].no] = f"deadline: {deadline}"
    if "ready-since" in rm.front:
        changes[rm.front["ready-since"][0].no] = "ready-since:"
    return replace_lines(text, changes)


def replace_lines(text: str, changes: Dict[int, str]) -> str:
    """Rewrite whole lines by number, keeping each line's CR and every other byte."""
    raw = text.split("\n")
    for line_no, content in changes.items():
        raw[line_no - 1] = content + ("\r" if raw[line_no - 1].endswith("\r") else "")
    return "\n".join(raw)


def status_info(text: str, track: str, today: date, tag: Callable[[str], Optional[str]]) -> Dict[str, Any]:
    rm = parse_roadmap(text)
    current = first_open(rm.milestones)
    if current is None:
        raise Refusal("every milestone is shipped or dropped")
    items, _ = parse_scope(current.entries("Scope"))
    boxes = [CRITERION_BOX.match(line.text) for line in current.entries("Release criteria")]
    started, deadline = parse_date(current.value("started")), parse_date(current.value("deadline"))
    ready_since = rm.front.get("ready-since", (Line(0, ""), ""))[1] if rm.front else ""
    return {
        "track": track,
        "current": current.id,
        "name": current.name,
        "target": current.value("target") or None,
        "status": current.value("status"),
        "started": started.isoformat() if started else None,
        "deadline": deadline.isoformat() if deadline else None,
        "days_left": (deadline - today).days if deadline else None,
        "ready_since": ready_since or None,
        "scope": {
            "must_open": sum(1 for i in items if not i.nice and not i.done),
            "must_done": sum(1 for i in items if not i.nice and i.done),
            "nice_open": sum(1 for i in items if i.nice and not i.done),
        },
        "criteria": {
            "open": sum(1 for b in boxes if b and b.group(1) == " "),
            "done": sum(1 for b in boxes if b and b.group(1) == "x"),
        },
        "frozen": current.value("status") != "planned",
        "tag_after_start": tag(started.isoformat()) if started else None,
    }


def format_status(info: Dict[str, Any]) -> str:
    left = info["days_left"]
    if left is None:
        when = "not started"
    elif left >= 0:
        when = f"{left} {plural(left, 'day', 'days')} left"
    else:
        when = f"{-left} {plural(-left, 'day', 'days')} overdue"
    must, crit = info["scope"]["must_open"], info["criteria"]["open"]
    return (f"{milestone_label(info)}: {info['status']}, {when}, "
            f"{must} {plural(must, 'must-have', 'must-haves')} and {crit} {plural(crit, 'criterion', 'criteria')} open")


def milestone_label(info: Dict[str, Any]) -> str:
    target = f" {info['target']}" if info.get("target") else ""
    return f"{info['current']}{target} {info['name']}"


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


def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")


def roadmap_name(track: str) -> str:
    return "roadmap.md" if track == "main" else f"roadmap-{track}.md"


def sibling_texts(directory: str, track: str) -> List[str]:
    """The roadmaps of the directory's other tracks: a feature is placed once across all of them."""
    return [text for name, text in read_tracks(directory).items() if name != track]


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
    current: bool  # the milestone is the first one not shipped

    @property
    def open(self) -> bool:
        """In the scope of a milestone that has not shipped or been dropped: the only place work can still land."""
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
    roadmaps: Dict[str, Roadmap] = field(init=False)

    def __post_init__(self) -> None:
        self.roadmaps = {track: parse_roadmap(text) for track, text in self.texts.items()}

    @property
    def tracks(self) -> List[str]:
        return sorted(self.texts)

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
        for name in TAIL_SECTIONS:
            block = rm.tails.get(name)
            for line in block.entries() if block else []:
                match = TAIL_ITEM.match(line.text)
                if match and match.group(1) == item.id:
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
    return Project(directory, read_tracks(directory), br_runner(root) if beads and root else None,
                   lambda started: git_tag_after(tags_in, started),
                   read_json(os.path.join(directory, LINKS_FILE), {}),
                   read_file(analysis_path) if os.path.isfile(analysis_path) else "")


def current_branch(git: Git) -> str:
    name = git(["symbolic-ref", "--short", "-q", "HEAD"])
    if not name:
        raise Refusal("not on a branch; pass --branch")
    return name


def scope_info(project: Project, track: str) -> Dict[str, Any]:
    rm = project.roadmaps.get(track)
    if rm is None:
        raise Refusal(f"there is no {roadmap_name(track)} in {project.dir}")
    current = first_open(rm.milestones)
    if current is None:
        raise Refusal("every milestone is shipped or dropped")
    started = current.value("started")
    return {
        "track": track,
        "current": current.id,
        "name": current.name,
        "target": current.value("target") or None,
        "status": current.value("status"),
        "tag_after_start": project.tag_after(started) if parse_date(started) else None,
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
            raise Refusal(f"{item.token} is in {place.describe()}; link an item of a milestone not shipped or "
                          "dropped, or none")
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


def ready_info(project: Project) -> Dict[str, Any]:
    epics = issues(project.need_br()(["ready", "-t", "epic", "--json"]))
    info: Dict[str, Any] = {"roadmap": bool(project.texts), "halt": [], "warnings": [],
                            "run": [], "deferred": [], "unlinked": [], "stale": []}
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
    for track in sorted(used):
        prefix = "" if track == "main" else f"{track}: "
        current = first_open(project.roadmaps[track].milestones)
        if current is None:
            info["halt"].append(f"{prefix}every milestone is shipped or dropped; plan the next one with /apogee:roadmap")
        elif current.value("status") == "planned":
            info["halt"].append(f"{prefix}{current.id} is not started; run /apogee:roadmap check")
        else:
            tag = project.tag_after(current.value("started")) if parse_date(current.value("started")) else None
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
    if epic_id:
        siblings = [e.get("id") for e in all_epics(project.need_br())
                    if item.label in (e.get("labels") or []) and e.get("id") != epic_id and not closed(e)]
        others = open_labelled(project.need_br()).get(item.token, [])
        if siblings or others:
            kind = "issues" if others else "epics"
            return f"not yet: {item.token} still has open {kind} {', '.join(map(str, siblings + others))}", None
    place = project.place(item)
    if place.milestone is None or place.scope is None:
        raise Refusal(f"{item.token} is in {place.describe()}, not in a milestone's scope; nothing was written")
    m = place.milestone
    if not place.open:
        raise Refusal(f"{item.token} is in {place.describe()}, which has shipped or been dropped; nothing was written")
    if place.scope.done:
        return f"{item.token} is already ticked in {m.id}", None
    text = project.texts[item.track]
    line = split_lines(text)[place.scope.line - 1].text
    message = f"ticked {item.token} in {m.id}"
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


# The tracker view. The roadmap stays the source of truth; Linear is published from it, and
# pull only reports what the owner changed there. links.json remembers what was published, so a
# publish sends the difference and never rewrites a body the owner may have edited. The script
# writes the operations; the apogee:tracker agent runs them through MCP and writes the results.

TRACKERS_FILE = "trackers.json"
LINKS_FILE = "links.json"
SYNC_DIR = "sync"
DEPENDENCY_LINE = re.compile(rf"^- ({ITEM_ID}) needs (.+)$")
STEP_STATES = {"closed": "completed", "tombstone": "completed", "in_progress": "started"}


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


def existing_work(analysis: str) -> set:
    """The features an `adopt` analysis records as already built: they may have no epic at all."""
    found = set()
    for line in analysis.splitlines():
        match, tag = FEATURE_LINE.match(line), AS_IS.search(line)
        if match and tag and tag.group(1).strip() in ("shipped", "working-unreleased"):
            found.add(match.group(1))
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
    A change in any of them makes the operations written from the old ones stale."""
    inputs = {"texts": project.texts, "analysis": project.analysis, "trackers": config, "links": project.links}
    text = json.dumps(inputs, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def sync_plan(project: Project, config: Dict[str, Any], epics: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """The Linear operations that bring the published view level with the roadmap.

    An argument `@<key>` is the id another operation of the same run created; `@file:<path>` is a
    body the main session writes before the run, relative to the sync directory. A br task or bug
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
        return known["linear"] if known else f"@{kind[:-1]}:{key}"

    for track in project.tracks:
        if track not in projects:
            notes.append(f"track {track} has no Linear project in {TRACKERS_FILE}; not published")
            continue
        linear_project = projects[track]
        for m in project.roadmaps[track].milestones:
            key, name = f"{track}:{m.id}", f"{m.value('target')} — {m.name}".strip(" —")
            known = published["milestones"].get(key)
            if known is None:
                body = f"milestone-{safe_name(key)}.md"
                ops.append({"key": f"milestone:{key}", "tool": "linear.save_milestone",
                            "args": {"project": linear_project, "name": name, "description": f"@file:{body}"},
                            "record": {"name": name}})
                bodies.append({"file": body, "kind": "milestone", "milestone": key, "name": name})
            elif known.get("name") != name:
                ops.append({"key": f"milestone:{key}", "tool": "linear.save_milestone",
                            "args": {"project": linear_project, "id": known["linear"], "name": name},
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
                                team, linear_project, published, ref, bodies, block)
                for epic_info in item_epics:
                    for step in epic_info["steps"]:
                        ops += step_ops(step, item, milestone_key, team, linear_project, published, ref, bodies,
                                        {"title": beads_title, "text": str(step.get("id"))}, state == "canceled")
    if project.br is not None and unlinked:
        notes.insert(0, f"{', '.join(unlinked)}: no br epic linked, so the beads block stays empty and the full "
                     "body has no epic to draw on; link the epic that does the work (roadmap.py link <item> "
                     "--epic <id>) and run sync again, or say in the report that there is none")
    for token, known in sorted(published["items"].items()):
        if known.get("linear") and token not in in_scope:
            notes.append(f"{token} ({known['linear']}) is no longer in a milestone's scope; "
                         "move or cancel it in Linear if that is what the roadmap means")
    return {"ops": ops, "bodies": bodies, "notes": notes}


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
        args: Dict[str, Any] = {"team": team, "project": linear_project, "title": scope.text, "milestone": milestone,
                                "state": state, "description": f"@file:{body}"}
        if blocked:
            args["blockedBy"] = [ref("items", other) for other in blocked]
        if youtrack and youtrack_url:
            args["links"] = [{"url": f"{youtrack_url}/issue/{youtrack}", "title": f"YouTrack {youtrack}"}]
            record["youtrack_linked"] = True
        return with_block([{"key": f"item:{item.token}", "tool": "linear.save_issue", "args": args, "record": record}], block)
    args = {"id": known["linear"]}
    if known.get("title") != scope.text:
        args["title"] = scope.text
    if known.get("milestone") != milestone_key:
        args["milestone"] = milestone
    if known.get("state") != state:
        args["state"] = state
    new_blockers = [other for other in blocked if other not in (known.get("blocked_by") or [])]
    if new_blockers:
        args["blockedBy"] = [ref("items", other) for other in new_blockers]
    if youtrack and youtrack_url and not known.get("youtrack_linked"):
        args["links"] = [{"url": f"{youtrack_url}/issue/{youtrack}", "title": f"YouTrack {youtrack}"}]
        record["youtrack_linked"] = True
    if full and known.get("body") == "short":
        bodies.append({"file": body, "kind": "item", "item": item.token, "title": scope.text,
                       "milestone": milestone_key, "youtrack": youtrack, "length": "full", "replaces": "short"})
        args["description"] = f"@file:{body}"
        record["body"] = "full"
    ops = [{"key": f"item:{item.token}", "tool": "linear.save_issue", "args": args, "record": record}]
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
        return with_block([{"key": f"step:{step_id}", "tool": "linear.save_issue", "record": record,
                            "args": {"team": team, "project": linear_project, **text,
                                     "parentId": ref("items", item.token),
                                     "milestone": ref("milestones", milestone_key), "state": state}}], block)
    args: Dict[str, Any] = {"id": known["linear"]}
    if known.get("milestone") != milestone_key:
        args["milestone"] = ref("milestones", milestone_key)
    if known.get("state") != state:
        args["state"] = state
    if "body" not in known:
        bodies.append({**entry, "length": "rewrite"})
        args.update(text)
    else:
        record["body"] = known["body"]
    ops = [{"key": f"step:{step_id}", "tool": "linear.save_issue", "args": args, "record": record}]
    if "description" in args or known.get("beads") != block["text"]:
        return with_block(ops, block)
    return [] if len(args) == 1 else ops


BODY_REF = re.compile(r"^@(file|title|rest):(.+)$")
ITEM_IN_TEXT = re.compile(rf"(?<![\w-]){ITEM_ID}(?![\w-])")
# A br hash written without its prefix: four to eight characters with letters and digits both, so
# it cannot be a word (`abc`) or a number (`100`).
BR_HASH = r"(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{4,8}"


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


def br_parts(issue_id: str, prefixes: List[str]) -> Optional[Tuple[str, str, str, str]]:
    """A br id `<prefix>-[<slug>-]<hash>[.<n>...]` as (prefix, slug, hash, steps), or None when it
    starts with no known prefix."""
    prefix = max((p for p in prefixes if issue_id.startswith(p + "-")), key=len, default=None)
    if prefix is None:
        return None
    base, dot, tail = issue_id[len(prefix) + 1:].partition(".")
    slug, _, hash_part = base.rpartition("-")
    return prefix, slug, hash_part, dot + tail


def br_mentions(issue_id: str, prefixes: List[str]) -> Tuple[List[str], str]:
    """The ways people write a br id: its full id, `<prefix>-<hash>` when it has a slug, its hash
    with the step numbers when there are steps, and a hash alone when it cannot be a word or a
    number (`BR_HASH`); and its slug when that is several words, which names the id only together
    with one of the other forms (`real-time` is an ordinary phrase). An id of no known prefix is
    written in full only."""
    parts = br_parts(issue_id, prefixes)
    if parts is None:
        return [issue_id], ""
    prefix, slug, hash_part, steps = parts
    forms = [issue_id]
    if slug:
        forms.append(f"{prefix}-{hash_part}{steps}")
    if (steps and not hash_part.isdigit()) or re.fullmatch(BR_HASH, hash_part):
        forms.append(hash_part + steps)
    return forms, slug if "-" in slug else ""


def ids_in(text: str, known: BrKnown) -> List[str]:
    """Item ids and br ids in `text`, each br id by any form of `br_mentions`. An epic's id inside
    its step's (`zlg9` in `zlg9.3`) is not a mention of the epic."""
    def named(token: str) -> bool:
        return re.search(rf"(?<![\w.-]){re.escape(token)}(?![\w-]|\.\d)", text) is not None

    found = set(ITEM_IN_TEXT.findall(text))
    for i in known.ids:
        forms, slug = br_mentions(i, known.prefixes)
        by_form = {form for form in forms if named(form)}
        found |= by_form
        if by_form and slug and named(slug):
            found.add(slug)
    return sorted(found)


# What a title the owner reads must not carry even when no br database knows it: a step id written
# by its hash (`cxi5.17.1.12`, two levels or more, so a version like `v1.2` passes), a plan's own
# number (`E5`, `S7`, `W4`, `R38`: any capital letter and up to three digits), a source file name.
# A br id with its prefix is told from a hyphenated word (`full-1080p`) only by the prefix, so that
# check needs the prefixes `br` knows.
DOTTED_STEP = re.compile(rf"(?<![\w.-]){BR_HASH}(?:\.\d+){{2,}}(?![\w-])")
PLAN_NUMBER = re.compile(r"(?<![\w.-])[A-Z]\d{1,3}(?![\w-]|\.\d)")
FILE_NAME = re.compile(r"(?<![\w.-])([\w-]+)\.(py|rs|ts|tsx|js|jsx|swift|kt|go|sh|rb|php|java|md|json|toml|ya?ml)(?![\w-])")


def title_codes(text: str, known: BrKnown, files: bool = True) -> List[str]:
    """The codes in a title: the ids `ids_in` finds, any `<known prefix>-<hash>`, and what is a
    code by shape alone. `Node.js` and its kind are product names, not files. A body passes
    `files=False`: it may name a file."""
    found = set(ids_in(text, known)) | {m.group(0) for m in DOTTED_STEP.finditer(text)}
    found |= {m.group(0) for m in PLAN_NUMBER.finditer(text)}
    if files:
        found |= {m.group(0) for m in FILE_NAME.finditer(text) if not (m.group(2) == "js" and m.group(1)[0].isupper())}
    if known.prefixes:
        hashes = {(p, h) for p, _, h, _ in filter(None, (br_parts(i, known.prefixes) for i in known.ids))}
        alternatives = "|".join(re.escape(p) for p in known.prefixes)
        for m in re.finditer(rf"(?<![\w.-])({alternatives})-([a-z0-9]{{3,8}})(?:\.\d+)*(?![\w-])", text):
            if any(c.isdigit() for c in m.group(2)) or (m.group(1), m.group(2)) in hashes:
                found.add(m.group(0))
    return sorted(found)


def check_titles(m: Milestone, items: List[ScopeItem], add: Add, known: BrKnown) -> None:
    """An item's line is its Linear issue's title and the milestone's name its Linear name."""
    for line_no, text, what in [(m.head.no, m.name, "milestone name")] + [(i.line, i.text, i.id) for i in items]:
        codes = title_codes(text, known)
        if codes:
            add(line_no, "title-code", f"{what} names {', '.join(codes)}; it is a title in Linear, read by a "
                "person: say what it is in words, the ids go to the beads block")


def check_op_titles(ops: List[Dict[str, Any]], known: BrKnown) -> List[str]:
    """A title or milestone name sent as a literal string comes from the roadmap's own line, so a
    code there is refused with the line to fix."""
    problems = []
    for op in ops:
        for key, value in op.get("args", {}).items():
            if key in ("title", "name") and isinstance(value, str) and not BODY_REF.match(value):
                found = title_codes(value, known)
                if found:
                    where = "the milestone's heading" if key == "name" else "the item's line"
                    problems.append(f"{op.get('key')}: the {key} \"{value}\" names {', '.join(found)}; it is {where} "
                                    "in the roadmap: reword it there, then roadmap.py sync again")
    return problems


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
                 known: BrKnown, sections: Dict[str, str]) -> List[str]:
    """What stops a run: a title with a code (`check_op_titles`), a body file missing or empty,
    written in another script than the roadmap, an item body without its sections, a sub-issue
    without title or text, or a body naming a code (an item id, a br id, a plan number, a step
    number) the owner never reads, unless it sits in a code span."""
    titled: set = set()
    lengths: Dict[str, str] = {}
    files: List[str] = []
    problems = check_op_titles(ops, known)
    for op in ops:
        args = op.get("args", {})
        for key, value in args.items():
            match = BODY_REF.match(value) if isinstance(value, str) else None
            if match:
                if match.group(2) not in files:
                    files.append(match.group(2))
                if match.group(1) == "title":
                    titled.add(match.group(2))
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
        # A code span excuses what is a code by shape only (`A4`, a command); an id br or the
        # roadmap knows is a reference to work wherever it stands.
        known_ids = set(ids_in(text, known))
        by_shape = set(title_codes(BACKTICKED.sub(" ", text), known, files=False))
        if name in titled:
            first = text.splitlines()[0].lstrip("# ")
            known_ids |= set(ids_in(first, known))
            by_shape |= set(title_codes(first, known))
        if known_ids:
            problems.append(f"{name}: names {', '.join(sorted(known_ids))}; "
                            "ids go only into the beads block, which the script adds")
        if by_shape - known_ids:
            problems.append(f"{name}: names {', '.join(sorted(by_shape - known_ids))}; a reference to work is left "
                            "out, a literal name (a product, a key) goes inside backticks")
    return problems


def record_results(links: Dict[str, Any], ops: List[Dict[str, Any]], results: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """links.json after a run: every operation that returned an id is remembered with what it sent."""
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
        if kind == "item" and "blocked_by" in op.get("record", {}):
            entry["blocked_by"] = sorted(set(section.get(key, {}).get("blocked_by") or []) | set(op["record"]["blocked_by"]))
        section[key] = entry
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


def bind_apply(project: Project, snapshot: Dict[str, Any], pairs: Dict[str, Any],
               epics: Dict[str, List[Dict[str, Any]]]) -> Tuple[Dict[str, Any], List[str]]:
    """links.json with the pairs of sync/bind.json, as the owner confirmed them. Each entry holds
    what Linear has now, so the next sync changes only what differs from the roadmap."""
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
        links["items"][item.token] = {**links["items"].get(item.token, {}), "linear": linear_id,
                                      "title": issue.get("title"), "milestone": by_name.get(issue.get("milestone")),
                                      "state": known_state(issue.get("status_type")), "blocked_by": []}
        done.append(f"item {item.token} is {linear_id}")
    for step_id, linear_id in (pairs.get("steps") or {}).items():
        if step_id not in step_item or linear_id not in issues:
            raise Refusal(f"step pair {step_id} = {linear_id}: not a step of a linked epic or not in the snapshot")
        issue = issues[linear_id]
        links["steps"][step_id] = {"linear": linear_id, "item": step_item[step_id], "title": issue.get("title"),
                                   "body": "owner", "state": known_state(issue.get("status_type")),
                                   "milestone": by_name.get(issue.get("milestone"))}
        done.append(f"step {step_id} is {linear_id}")
    return links, done


def iso_date(value: str) -> date:
    parsed = parse_date(value)
    if parsed is None:
        raise argparse.ArgumentTypeError(f"{value!r} is not a YYYY-MM-DD date")
    return parsed


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        print(f"roadmap.py: {message}", file=sys.stderr)
        sys.exit(2)


def build_parser() -> Parser:
    parser = Parser(prog="roadmap.py", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    for name in ("lint", "status", "start", "except"):
        sub = commands.add_parser(name)
        sub.add_argument("dir")
        if name in ("start", "except"):
            sub.add_argument("milestone")
        sub.add_argument("--track", default="main")
        if name != "lint":
            sub.add_argument("--today", type=iso_date, default=None)
        if name == "status":
            sub.add_argument("--json", action="store_true")
    for name in ("scope", "link", "item", "ready", "tick", "audit", "sync", "record", "pull", "bind", "yt", "linear"):
        sub = commands.add_parser(name)
        if name in ("link", "yt", "linear"):
            sub.add_argument("item")
        if name in ("yt", "linear"):
            sub.add_argument("issue")
        if name == "tick":
            sub.add_argument("item", nargs="?")
        sub.add_argument("--dir", default=None)
        if name in ("link", "item", "tick"):
            sub.add_argument("--epic", default=None)
        if name in ("link", "item"):
            sub.add_argument("--branch", default=None)
        if name == "scope":
            sub.add_argument("--track", default=None)
        if name in ("scope", "ready", "audit", "sync", "pull", "bind"):
            sub.add_argument("--json", action="store_true")
        if name == "bind":
            sub.add_argument("--apply", action="store_true")
        if name == "sync":
            sub.add_argument("--check", action="store_true")
    return parser


def run_lint(args: argparse.Namespace) -> int:
    analysis_path = os.path.join(args.dir, "analysis.md")
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    findings = lint_texts(read_file(analysis_path), read_file(roadmap_path), analysis_path, roadmap_path,
                          all_br_known(git_runner(args.dir)), sibling_texts(args.dir, args.track))
    for finding in findings:
        print(f"{finding.file}:{finding.line}: {finding.rule}: {finding.message}")
    return 1 if findings else 0


def run_status(args: argparse.Namespace) -> int:
    text = read_file(os.path.join(args.dir, roadmap_name(args.track)))
    info = status_info(text, args.track, args.today or date.today(), lambda started: git_tag_after(args.dir, started))
    print(json.dumps(info, ensure_ascii=False) if args.json else format_status(info))
    return 0


def run_start(args: argparse.Namespace) -> int:
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    analysis_path = os.path.join(args.dir, "analysis.md")
    text = read_file(roadmap_path)
    analysis = read_file(analysis_path)
    findings = [f for f in lint_texts(analysis, text, analysis_path, roadmap_path,
                                      all_br_known(git_runner(args.dir)), sibling_texts(args.dir, args.track))
                if f.rule not in START_REWRITES]
    if findings:
        for finding in findings:
            print(f"{finding.file}:{finding.line}: {finding.rule}: {finding.message}")
        raise Refusal("lint is not clean; nothing was written")
    updated = start_text(text, args.milestone, args.today or date.today())
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    for question in due_questions(analysis, int(args.milestone[1:])):
        print(f"note: open question {question}: answer it before the work that needs it")
    return 0


def run_except(args: argparse.Namespace) -> int:
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    updated, message = except_text(read_file(roadmap_path), args.milestone, args.today or date.today())
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    print(message)
    return 0


def report(info: Dict[str, Any], as_json: bool, human: Callable[[Dict[str, Any]], str]) -> None:
    print(json.dumps(info, ensure_ascii=False) if as_json else human(info))


def run_scope(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    report(scope_info(project, args.track or project.default_track()), args.json, format_scope)
    return 0


def run_link(args: argparse.Namespace) -> int:
    git = git_runner(os.getcwd())
    print("\n".join(link(load_project(args.dir, git), git, args.item, args.epic, args.branch)))
    return 0


def run_item(args: argparse.Namespace) -> int:
    git = git_runner(os.getcwd())
    if args.epic:
        token = item_of_epic(load_project(args.dir, git), args.epic)
    else:
        token = item_of_branch(git, args.branch)
    if token:
        print(token)
    return 0


def run_ready(args: argparse.Namespace) -> int:
    report(ready_info(load_project(args.dir, git_runner(os.getcwd()))), args.json, format_ready)
    return 0


def run_tick(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    message, change = tick(project, args.item, args.epic)
    if change is not None:
        track, text = change
        with open(os.path.join(project.dir, roadmap_name(track)), "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    print(message)
    return 0


def run_audit(args: argparse.Namespace) -> int:
    report(audit_info(load_project(args.dir, git_runner(os.getcwd()))), args.json, format_audit)
    return 0


def sync_path(project: Project, name: str) -> str:
    return os.path.join(project.dir, SYNC_DIR, name)


def run_sync(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    config = read_json(os.path.join(project.dir, TRACKERS_FILE), None)
    if config is None:
        raise Refusal(f"there is no {TRACKERS_FILE} in {project.dir}; /apogee:roadmap publish sets it up")
    if args.check:
        return run_sync_check(project, config)
    if os.path.isfile(sync_path(project, "results.json")):
        raise Refusal("sync/results.json holds a run not recorded yet; roadmap.py record first, "
                      "or the issues it created would be created again")
    epics = with_open_branches(epics_by_item(project), branch_items(git_runner(os.getcwd())))
    plan = sync_plan(project, config, epics)
    problems = check_op_titles(plan["ops"], all_br_known(git_runner(os.getcwd())))
    if problems:
        raise Refusal("\n".join(problems))
    write_json(sync_path(project, "ops.json"), {"ops": plan["ops"], "inputs_hash": inputs_fingerprint(project, config)})
    plan["ops_file"] = sync_path(project, "ops.json")
    plan["bodies"] = [{**b, "file": sync_path(project, b["file"])} for b in plan["bodies"]]
    report(plan, args.json, format_sync)
    return 0


def roadmap_script(project: Project) -> Optional[str]:
    """The owner's script, read from what the roadmap says to a person: milestone names and items."""
    texts = [m.name for track in project.tracks for m in project.roadmaps[track].milestones]
    texts += [scope.text for track in project.tracks for m in project.roadmaps[track].milestones
              for scope in parse_scope(m.entries("Scope"))[0]]
    return script_of(" ".join(texts))


def all_br_known(git: Git) -> BrKnown:
    """Every issue id and id prefix of every br database of the project: the root's and each
    submodule's, since a code from any of them is one the owner never reads. A database br cannot
    read is skipped."""
    root = project_root(git)
    if root is None:
        return NO_BR
    paths = (git(["config", "--file", os.path.join(root, ".gitmodules"), "--get-regexp", r"\.path$"]) or "").split("\n")
    ids: List[str] = []
    prefixes: set = set()
    for path in [root] + [os.path.join(root, line.split(" ", 1)[1]) for line in paths if " " in line]:
        if os.path.isdir(os.path.join(path, ".beads")):
            br = br_runner(path)
            try:
                found = [str(e["id"]) for e in issues(br(["list", "--json", "-a", "--limit", "0"])) if e.get("id")]
            except InputError:
                continue
            ids += found
            try:
                config = br(["config", "get", "issue_prefix", "--json"])
            except InputError:
                config = None
            prefix = config.get("value") if isinstance(config, dict) else None
            if not (isinstance(prefix, str) and prefix):
                # No configured prefix: the one all the ids share.
                shared = {i.split("-", 1)[0] for i in found if "-" in i}
                prefix = shared.pop() if len(shared) == 1 and all("-" in i for i in found) else None
            if prefix:
                prefixes.add(prefix)
    return BrKnown(ids, sorted(prefixes))


def stale_ops(ops: Dict[str, Any], project: Project, config: Dict[str, Any]) -> bool:
    """Operations written by an older version carry no fingerprint and are not judged stale."""
    return "inputs_hash" in ops and ops["inputs_hash"] != inputs_fingerprint(project, config)


def run_sync_check(project: Project, config: Dict[str, Any]) -> int:
    ops = read_json(sync_path(project, "ops.json"), None)
    if ops is None:
        raise Refusal("there is no sync/ops.json: run roadmap.py sync first")
    if stale_ops(ops, project, config):
        raise Refusal("the roadmap or its tracker files changed since sync wrote the operations: "
                      "run roadmap.py sync again")
    sections = body_sections(config.get("linear") or {})

    def read(name: str) -> Optional[str]:
        try:
            with open(sync_path(project, name), encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return None

    known = all_br_known(git_runner(os.getcwd()))
    problems = check_bodies(ops["ops"], read, roadmap_script(project), known, sections)
    if problems:
        raise Refusal("\n".join(problems + ["fix the files, then run roadmap.py sync --check again"]))
    print("the bodies are ready to run")
    return 0


def format_sync(plan: Dict[str, Any]) -> str:
    if not plan["ops"]:
        return "\n".join(plan["notes"] + ["Linear is level with the roadmap"])
    lines = [f"{len(plan['ops'])} operations in {plan['ops_file']}"]
    lines += [f"write {b['file']}: {b['kind']} {b.get('item') or b.get('milestone')} {b.get('title') or b.get('name')}"
              + (f" ({b['length']})" if b.get("length") else "") for b in plan["bodies"]]
    return "\n".join(lines + plan["notes"])


def run_record(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    ops = read_json(sync_path(project, "ops.json"), {"ops": []})["ops"]
    results = read_json(sync_path(project, "results.json"), None)
    if results is None:
        raise Refusal("there is no sync/results.json: the tracker agent has not run the operations")
    links, failed = record_results(project.links, ops, results)
    write_json(os.path.join(project.dir, LINKS_FILE), links)
    os.remove(sync_path(project, "results.json"))
    print(f"recorded {len(ops) - len(failed)} of {len(ops)} operations")
    for line in failed:
        print(f"failed {line}")
    return 1 if failed else 0


def run_pull(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    snapshot = read_json(sync_path(project, "snapshot.json"), None)
    if snapshot is None:
        raise Refusal("there is no sync/snapshot.json: the tracker agent writes it first")
    report(pull_diff(project.links, snapshot), args.json, format_pull)
    return 0


def run_bind(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    snapshot = read_json(sync_path(project, "snapshot.json"), None)
    if snapshot is None:
        raise Refusal("there is no sync/snapshot.json: the tracker agent writes it first")
    if args.apply:
        pairs = read_json(sync_path(project, "bind.json"), None)
        if pairs is None:
            raise Refusal("there is no sync/bind.json: run bind without --apply first")
        links, done = bind_apply(project, snapshot, pairs, epics_by_item(project))
        write_json(os.path.join(project.dir, LINKS_FILE), links)
        print("\n".join(done) or "nothing to pair")
        return 0
    plan = bind_plan(project, snapshot, epics_by_item(project))
    write_json(sync_path(project, "bind.json"), plan)
    report(plan, args.json, format_bind)
    return 0


def run_yt(args: argparse.Namespace) -> int:
    project = load_project(args.dir, git_runner(os.getcwd()))
    links, done = (set_youtrack if args.command == "yt" else set_linear)(project, args.item, args.issue)
    write_json(os.path.join(project.dir, LINKS_FILE), links)
    print("\n".join(done))
    return 0


COMMANDS: Dict[str, Callable[[argparse.Namespace], int]] = {
    "lint": run_lint, "status": run_status, "start": run_start, "except": run_except, "scope": run_scope, "link": run_link,
    "item": run_item, "ready": run_ready, "tick": run_tick, "audit": run_audit, "sync": run_sync,
    "record": run_record, "pull": run_pull, "bind": run_bind, "yt": run_yt, "linear": run_yt,
}


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except InputError as exc:
        print(f"roadmap.py: {exc}", file=sys.stderr)
        return 2
    except Refusal as exc:
        print(f"roadmap.py: {exc}", file=sys.stderr)
        return 1


ANALYSIS = """# Analysis: t

## Goals
- G-01 g

## Features
- F-01 One
- F-02 Two
- F-03 Three

## Components
- none

## Dependencies
- none

## Risks
- none

## Open questions
- none
"""

ROADMAP = """---
project: t
track: main
mode: new
current: M1
deadline:
ready-since:
---
# Roadmap

## M1 Core: a user can do one thing
- status: planned
- target: 1.0.0
- released-as:
- budget: 10d
- started:
- deadline:
- criteria-hash:
- depends: none

### Scope
- [ ] F-01 One
- [ ] ~T-01 Check

### Deferred
- F-02 Two → M2: later

### Release criteria
- [ ] It works. cmd: `make test`
- [ ] It shows. manual: open the page → it renders

### Risks
- It breaks. accept: fine

### Exceptions

## M2 More: a user can do two things
- status: planned
- target: 1.1.0
- released-as:
- budget: 10d
- started:
- deadline:
- criteria-hash:
- depends: M1

### Scope
- [ ] F-02 Two

### Deferred
- F-03 Three → Never: no one asked

### Release criteria
- [ ] It works. cmd: `make test`
- [ ] It shows. manual: open the page → it renders

### Risks
- It breaks. accept: fine

### Exceptions

## Later
- none

## Never
- F-03 Three: no one asked
"""

TODAY = date(2026, 12, 14)

# A second track over the same analysis: it places the two features the main roadmap leaves out.
ANALYSIS_TWO = ANALYSIS.replace("- F-03 Three\n", "- F-03 Three\n- F-04 Four\n- F-05 Five\n")
ROADMAP_IOS = re.sub(r"^- F-03 Three.*$", "- none",
                     ROADMAP.replace("F-01 One", "F-04 Four").replace("F-02 Two", "F-05 Five"), flags=re.M)


# (rule id, text replaced once, replacement, "a" for the analysis or "r" for the roadmap, whether
# the roadmap is the base with M1 started on TODAY)
LINT_CASES: List[Tuple[str, str, str, str, bool]] = [
    ("feature-id", "- F-02 Two\n", "- F-02 Two\n- F-2 Short\n", "a", False),
    ("feature-id", "- F-02 Two\n", "- F-02 Two\n- F-02 Again\n", "a", False),
    ("as-is-tag", "- F-01 One", "- F-01 One [as-is: planned]", "a", False),
    ("as-is-tag", "mode: new", "mode: adopt", "r", False),
    ("frontmatter", "mode: new", "mode: maybe", "r", False),
    ("frontmatter", "---\nproject", "project", "r", False),
    ("frontmatter-current", "current: M1", "current: M2", "r", False),
    ("frontmatter-deadline", "deadline:\nready-since:", "deadline: 2026-12-28\nready-since:", "r", False),
    ("frontmatter-ready-since", "ready-since:", "ready-since: 2026-12-20", "r", False),
    ("milestone-heading", "## M2 More: a user", "## M2 More", "r", False),
    ("milestone-heading", "## Later", "## Notes\n\n## Later", "r", False),
    ("milestone-id", "## M2 More", "## M3 More", "r", False),
    ("section-missing", "### Exceptions\n\n## Later", "## Later", "r", False),
    ("fields", "- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: none",
     "- started:\n- budget: 10d\n- deadline:\n- criteria-hash:\n- depends: none", "r", False),
    ("status-value", "- status: planned\n- target: 1.1.0\n- released-as:\n- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: M1",
     "- status: paused\n- target: 1.1.0\n- released-as:\n- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: M1", "r", False),
    ("status-order", "- status: planned\n- target: 1.1.0\n- released-as:\n- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: M1",
     "- status: shipped\n- target: 1.1.0\n- released-as: 1.0.0\n- budget: 10d\n- started: 2026-12-01\n- deadline: 2026-12-11\n- criteria-hash: 00000000\n- depends: M1", "r", False),
    ("released-as", "- released-as:", "- released-as: 1.0.0", "r", False),
    ("budget", "- budget: 10d", "- budget: 50d", "r", False),
    ("dates", "- started:", "- started: 2026-12-14", "r", False),
    ("dates", "- started: 2026-12-14", "- started: 14.12.2026", "r", True),
    ("criteria-hash", "- criteria-hash: ", "- criteria-hash: zz", "r", True),
    ("deadline", "- deadline: 2026-12-24", "- deadline: 2026-12-23", "r", True),
    ("deadline", "- deadline: 2026-12-24", "- deadline: 2026-12-30", "r", True),
    ("depends", "- depends: M1", "- depends: M2", "r", False),
    ("scope-item", "- [ ] ~T-01 Check", "- [ ] ~T-01 Check\n- [ ] no id", "r", False),
    ("scope-size", "- [ ] ~T-01 Check", "- [ ] ~T-01 Check\n- [ ] T-02 a\n- [ ] T-03 b\n- [ ] T-04 c\n- [ ] T-05 d\n- [ ] T-06 e", "r", False),
    ("deferred", "→ M2: later", "-> M2: later", "r", False),
    ("deferred-target", "→ M2: later", "→ M9: later", "r", False),
    ("deferred-placement", "→ M2: later", "→ Later: later", "r", False),
    ("criterion-form", "It works. cmd: `make test`", "It works.", "r", False),
    ("criterion-form", "It works. cmd: `make test`", "It works. cmd: `make test` manual: look → ok", "r", False),
    ("criterion-form", "open the page → it renders", "open the page", "r", False),
    ("criteria-count", "- [ ] It shows. manual: open the page → it renders\n", "", "r", False),
    ("criteria-coverage", "- [ ] ~T-01 Check", "- [ ] T-02 a\n- [ ] T-03 b\n- [ ] T-04 c\n- [ ] T-05 d\n- [ ] T-06 e\n- [ ] T-07 f", "r", False),
    ("risks-empty", "- It breaks. accept: fine\n", "", "r", False),
    ("risk-form", "- It breaks. accept: fine", "- It breaks.", "r", False),
    ("exception-form", "### Exceptions\n", "### Exceptions\n- no date here\n", "r", False),
    ("criteria-frozen", "It works. cmd: `make test`", "It works. cmd: `make check`", "r", True),
    ("criteria-frozen", "- started: 2026-12-14", "- started: 2026-12-13", "r", True),
    ("criteria-frozen", "- budget: 10d", "- budget: 11d", "r", True),
    ("deadline-extended", "- deadline: 2026-12-24", "- deadline: 2026-12-26", "r", True),
    ("tail-missing", "\n## Never\n- F-03 Three: no one asked\n", "\n", "r", False),
    ("tail-form", "- F-03 Three: no one asked\n", "- F-03 Three\n", "r", False),
    ("item-duplicate", "- [ ] F-02 Two", "- [ ] F-02 Two\n- [ ] ~T-01 Again", "r", False),
    ("item-duplicate", "## Later\n- none", "## Later\n- T-01 Again", "r", False),
    ("feature-placement", "- [ ] F-01 One\n", "", "r", False),
    ("feature-placement", "## Later\n- none", "## Later\n- F-01 One", "r", False),
    ("feature-unknown", "## Later\n- none", "## Later\n- F-99 Ghost", "r", False),
    ("target", "- target: 1.0.0", "- target: 1.0", "r", False),
    ("target", "- target: 1.0.0", "- target: v1.0.0", "r", False),
    ("target-order", "- target: 1.1.0", "- target: 0.9.0", "r", False),
    ("target-order", "- target: 1.1.0", "- target: 1.0.0", "r", False),
]


def epic(epic_id: str, status: str = "open", labels: Optional[List[str]] = None, closed_at: str = "") -> Dict[str, Any]:
    return {"id": epic_id, "title": f"Epic {epic_id}", "status": status, "labels": list(labels or []),
            "closed_at": closed_at or None}


def fake_br(epics: List[Dict[str, Any]]) -> Br:
    """The four br calls the script makes, over an in-memory list of epics."""
    def call(args: List[str]) -> Any:
        by_id = {e["id"]: e for e in epics}
        if args[0] == "ready":
            return [e for e in epics if not closed(e)]
        if args[0] == "list":
            kind = args[args.index("-t") + 1] if "-t" in args else None
            return {"issues": [e for e in epics if ("-a" in args or not closed(e))
                               and kind in (None, e.get("issue_type", "epic"))], "has_more": False}
        if args[0] == "show":
            return [by_id[args[1]]] if args[1] in by_id else []
        if args[:2] == ["label", "add"]:
            by_id[args[2]]["labels"].append(args[4])
        elif args[:2] == ["label", "remove"]:
            by_id[args[2]]["labels"].remove(args[4])
        return None
    return call


def fake_git(branch: Optional[str], config: Dict[str, str]) -> Git:
    def call(args: List[str]) -> Optional[str]:
        if args[0] == "symbolic-ref":
            return branch
        if args[:2] == ["config", "--get"]:
            return config.get(args[2])
        if args[0] == "config" and len(args) == 3:
            config[args[1]] = args[2]
            return ""
        return None
    return call


def self_test_links(started: str, shipped: str, check: Callable[[str, object, object], None]) -> None:
    def project(texts: Dict[str, str], epics: List[Dict[str, Any]], tag: Optional[str] = None) -> Project:
        return Project("dir", texts, fake_br(epics), lambda since: tag)

    def refused(label: str, action: Callable[[], object]) -> None:
        try:
            action()
            check(label, "done", "refused")
        except Refusal:
            pass

    main_only = project({"main": started}, [])
    info = scope_info(main_only, "main")
    check("scope", (info["current"], info["target"], info["status"], info["items"]), ("M1", "1.0.0", "active", [
        {"item": "F-01", "text": "One", "must": True, "done": False, "linear": None},
        {"item": "T-01", "text": "Check", "must": False, "done": False, "linear": None},
    ]))
    check("scope human", format_scope(info), "M1 1.0.0 Core: active\n- [ ] F-01 One\n- [ ] ~T-01 Check")
    linked = Project("dir", {"main": started}, fake_br([]), lambda since: None,
                     {"items": {Item("main", "F-01").token: {"linear": "MIS-7"}}})
    check("scope names the Linear issue", format_scope(scope_info(linked, "main")).splitlines()[1],
          "- [ ] F-01 One (MIS-7)")
    check("item of main", main_only.parse_item("F-01"), Item("main", "F-01"))
    check("item none", main_only.parse_item("none"), None)
    refused("item of a missing track", lambda: main_only.parse_item("ios:F-01"))
    refused("item of bad shape", lambda: main_only.parse_item("F1"))
    tracks = project({"ios": started, "web": started}, [])
    refused("bare item with two tracks", lambda: tracks.parse_item("F-01"))
    check("item of a track", (tracks.parse_item("ios:F-01").label, tracks.parse_item("ios:F-01").token),
          ("roadmap-ios:F-01", "ios:F-01"))
    check("bare item with one track", project({"ios": started}, []).parse_item("F-01"), Item("ios", "F-01"))
    check("label round trip", (item_of_label("roadmap-ios:F-01"), item_of_label("roadmap:none"), item_of_label("x")),
          (Item("ios", "F-01"), None, None))

    epics = [epic("e1", labels=["roadmap:F-02", "area"])]
    linked = project({"main": started}, epics)
    config: Dict[str, str] = {}
    check("link an epic", link(linked, fake_git("feature/one", config), "F-01", "e1", None), ["epic e1 labelled roadmap:F-01"])
    check("link replaces the roadmap label", epics[0]["labels"], ["area", "roadmap:F-01"])
    check("link an epic leaves the branch alone", config, {})
    check("link a branch", link(linked, fake_git("feature/one", config), "F-01", None, None), ["branch feature/one records F-01"])
    check("item of a branch", item_of_branch(fake_git("feature/one", config), None), "F-01")
    check("item of an unlinked branch", item_of_branch(fake_git("feature/two", config), None), "")
    link(linked, fake_git("feature/one", config), "none", "e1", "feature/one")
    check("link none", (epics[0]["labels"], config["branch.feature/one.apogeeRoadmap"]), (["area", "roadmap:none"], "none"))
    def listing_git(args: List[str]) -> Optional[str]:
        if args[:2] == ["config", "--get-regexp"]:
            return ("branch.feature/live.apogeeroadmap F-01\nbranch.feature/gone.apogeeroadmap F-02\n"
                    "branch.bugfix/x.apogeeroadmap none")
        return "sha" if args[-1] in ("refs/heads/feature/live", "refs/heads/bugfix/x") else None

    check("items of open branches", branch_items(listing_git), ["F-01"])
    check("an open branch starts its item",
          item_state(False, with_open_branches({}, ["F-01"]).get("F-01", [])), "started")
    check("no branch, no epic: not started", item_state(False, with_open_branches({}, []).get("F-01", [])), "unstarted")
    check("item of an epic", (item_of_epic(linked, "e1"), item_of_epic(project({"main": started}, [epic("e2")]), "e2")), ("none", ""))
    refused("link an item in Never", lambda: link(linked, fake_git("feature/one", {}), "F-03", None, None))
    refused("link an item of a shipped milestone", lambda: link(project({"main": shipped}, []), fake_git("feature/one", {}), "F-01", None, None))
    in_later = project({"main": started.replace("## Later\n- none", "## Later\n- T-09 Idea")}, [])

    def refusal(action: Callable[[], object]) -> str:
        try:
            action()
        except Refusal as exc:
            return str(exc)
        return "done"

    check("link refuses an item in Later and says how to move it",
          refusal(lambda: link(in_later, fake_git("feature/one", {}), "T-09", None, None)),
          "T-09 is in Later; move it into a milestone with /apogee:roadmap add first, or link none")
    refused("link an item of a dropped milestone",
            lambda: link(project({"main": started.replace("- status: active", "- status: dropped", 1)}, []),
                         fake_git("feature/one", {}), "F-01", None, None))
    refused("link develop", lambda: link(linked, fake_git("develop", {}), "F-01", None, None))
    refused("link off a branch", lambda: link(linked, fake_git(None, {}), "F-01", None, None))

    pool = [epic("a", labels=["roadmap:F-01"]), epic("b", labels=["roadmap:F-02"]), epic("c"),
            epic("d", labels=["roadmap:none"]), epic("e", labels=["roadmap:F-03"]), epic("f", labels=["roadmap:F-09"]),
            epic("g", status="closed", labels=["roadmap:F-01"])]
    ready = ready_info(project({"main": started}, pool))
    check("ready groups", {k: [e["id"] for e in ready[k]] for k in ("run", "deferred", "unlinked", "stale")},
          {"run": ["a", "d"], "deferred": ["b"], "unlinked": ["c"], "stale": ["e", "f"]})
    check("ready halts nothing", (ready["halt"], ready["warnings"]), ([], []))
    check("ready deferred where", ready["deferred"][0]["where"], "M2 1.1.0 (planned)")
    check("ready halts before start", ready_info(project({"main": ROADMAP}, pool))["halt"],
          ["M1 is not started; run /apogee:roadmap check"])
    check("ready warns about a tag", len(ready_info(project({"main": started}, pool, "5.6.0"))["warnings"]), 1)
    check("ready without a roadmap runs all", [e["id"] for e in ready_info(project({}, pool))["run"]], list("abcdef"))
    check("ready human", format_ready(ready).split("\n")[0], "run: a [F-01] Epic a")

    def ticked(text: Optional[Tuple[str, str]]) -> List[str]:
        return [line for line in (text[1] if text else "").split("\n") if line.startswith("- [x]")]

    one = [epic("e1", labels=["roadmap:F-01"])]
    check("tick an open epic", tick(project({"main": started}, one), None, "e1"), ("not yet: epic e1 is open", None))
    two = [epic("e1", "closed", ["roadmap:F-01"]), epic("e2", labels=["roadmap:F-01"])]
    check("tick with a sibling open", tick(project({"main": started}, two), None, "e1"),
          ("not yet: F-01 still has open epics e2", None))
    two[1]["status"] = "closed"
    message, change = tick(project({"main": started}, two), None, "e1")
    check("tick a closed epic", (message, ticked(change)), ("ticked F-01 in M1", ["- [x] F-01 One"]))
    check("tick keeps every other line", sum(a != b for a, b in zip(started.split("\n"), change[1].split("\n"))) if change else -1, 1)
    check("tick an unlabelled epic", tick(project({"main": started}, [epic("e9", "closed")]), None, "e9")[1], None)
    check("tick none", tick(main_only, "none", None), ("technical work: nothing to tick", None))
    done = started.replace("- [ ] F-01 One", "- [x] F-01 One")
    check("tick twice", tick(project({"main": done}, []), "F-01", None), ("F-01 is already ticked in M1", None))
    message, change = tick(main_only, "F-02", None)
    check("tick ahead", (message.startswith("ticked F-02 in M2; warning"), ticked(change)), (True, ["- [x] F-02 Two"]))
    refused("tick an item in Never", lambda: tick(main_only, "F-03", None))
    refused("tick an unknown item", lambda: tick(main_only, "F-42", None))
    refused("tick in a shipped milestone", lambda: tick(project({"main": shipped}, []), "F-01", None))

    drift = [epic("e1", "closed", ["roadmap:F-01"]), epic("e2", "closed", ["roadmap:F-02"]),
             epic("e3", labels=["roadmap:T-01"]), epic("e4", labels=["roadmap:F-77"]), epic("e5"),
             epic("e6", "closed", ["roadmap:none"], "2026-12-15T10:00:00Z"),
             epic("e7", "closed", ["roadmap:none"], "2026-12-01T10:00:00Z")]
    report_ = audit_info(project({"main": started.replace("- [ ] ~T-01 Check", "- [x] ~T-01 Check")}, drift))
    check("audit", report_, {
        "tick": [{"item": "F-01", "epics": ["e1"]}, {"item": "F-02", "epics": ["e2"]}],
        "open_behind_ticked": [{"item": "T-01", "epics": ["e3"]}],
        "orphan": [{"id": "e4", "label": "roadmap:F-77"}],
        "unlinked": [{"id": "e5", "title": "Epic e5"}],
        "technical_closed": [{"id": "e6", "title": "Epic e6"}],
        "in_finished": [],
    })
    lost = audit_info(project({"main": shipped}, [epic("e1", labels=["roadmap:F-01"])]))
    check("audit names an open epic of an item in a shipped milestone",
          (lost["in_finished"], lost["tick"]),
          ([{"item": "F-01", "milestone": "M1", "status": "shipped", "epics": ["e1"], "done": False}], []))
    check("audit leaves a closed epic of a shipped milestone alone",
          audit_info(project({"main": shipped}, [epic("e1", "closed", ["roadmap:F-01"])]))["in_finished"], [])
    check("audit says what to do with it", format_audit(lost).splitlines()[0],
          "F-01 is in M1, which is shipped, but epics e1 are open: move the item to a later milestone "
          "with a Deferred line")
    delivered = audit_info(project({"main": shipped.replace("- [ ] F-01 One", "- [x] F-01 One")}, [epic("e1", labels=["roadmap:F-01"])]))
    check("audit says what to do with an open epic behind a ticked item of a shipped milestone",
          (delivered["in_finished"][0]["done"], format_audit(delivered)),
          (True, "F-01 is ticked in M1, which is shipped, but epics e1 are still open behind a delivered item: "
                 "close them or relabel them"))
    in_dropped =started.replace("- status: active", "- status: dropped", 1)
    check("audit names an open epic of an item in a dropped milestone too",
          [e["status"] for e in audit_info(project({"main": in_dropped}, [epic("e1", labels=["roadmap:F-01"])]))["in_finished"]],
          ["dropped"])
    check("audit agrees", format_audit(audit_info(project({"main": started}, []))), "br and the roadmap agree")

    def with_bug(status: str) -> List[Dict[str, Any]]:
        return [epic("e1", "closed", ["roadmap:F-01"]), {**epic("b1", status, ["roadmap:F-01"]), "issue_type": "bug"}]

    check("tick waits for an open labelled bug",
          tick(project({"main": started}, with_bug("open")), None, "e1"), ("not yet: F-01 still has open issues b1", None))
    check("tick goes once the labelled bug is closed",
          tick(project({"main": started}, with_bug("closed")), None, "e1")[0], "ticked F-01 in M1")
    check("audit does not propose a tick while a labelled bug is open, and does once it is closed",
          (audit_info(project({"main": started}, with_bug("open")))["tick"],
           audit_info(project({"main": started}, with_bug("closed")))["tick"]),
          ([], [{"item": "F-01", "epics": ["e1"]}]))


def self_test_tracker(started: str, check: Callable[[str, object, object], None]) -> None:
    ru = "\u0428\u0430\u0433 \u0433\u043e\u0442\u043e\u0432"  # Cyrillic text, kept out of the file by the language policy
    sections = {"result": "Result", "done": "Done when", "check": "How to check"}
    config = {"linear": {"team": "T", "projects": {"main": "P"}, "beads_title": ru, "sections": sections},
              "youtrack": {"url": "https://yt.example/"}}
    analysis = ANALYSIS.replace("## Dependencies\n- none", "## Dependencies\n- F-02 needs F-01")
    e1 = {**epic("e1", "in_progress", ["roadmap:F-01"]),
          "dependents": [{"id": "e1.1", "title": "Step", "status": "closed", "dependency_type": "parent-child"},
                         {"id": "e9", "title": "Blocked", "status": "open", "dependency_type": "blocks"}]}

    def project(text: str, links: Dict[str, Any]) -> Project:
        return Project("dir", {"main": text}, fake_br([e1]), lambda since: None, links, analysis)

    check("dependencies", dependencies(analysis), {"F-02": ["F-01"]})
    first = sync_plan(project(started, {}), config, epics_by_item(project(started, {})))
    by_key = {op["key"]: op for op in first["ops"]}
    check("sync creates everything", sorted(by_key), sorted([
        "milestone:main:M1", "milestone:main:M2", "item:F-01", "item:T-01", "item:F-02", "step:e1.1"]))
    check("sync milestone name", by_key["milestone:main:M1"]["args"]["name"], "1.0.0 — Core")
    check("sync item args", {k: by_key["item:F-01"]["args"][k] for k in ("title", "milestone", "state", "description")},
          {"title": "One", "milestone": "@milestone:main:M1", "state": "started", "description": "@file:item-F-01.md"})
    check("sync blocked by", by_key["item:F-02"]["args"]["blockedBy"], ["@item:F-01"])
    across = Project("dir", {"main": started, "ios": ROADMAP_IOS}, None, lambda since: None, {},
                     ANALYSIS_TWO.replace("## Dependencies\n- none", "## Dependencies\n- F-04 needs F-01, F-03"))
    two_tracks = {"linear": {**config["linear"], "projects": {"main": "P", "ios": "Q"}}}
    across_ops = {op["key"]: op for op in sync_plan(across, two_tracks, {})["ops"]}
    check("a blocker placed in another track is named with that track, one placed in none is left out",
          (across_ops["item:ios:F-04"]["args"]["blockedBy"], across_ops["item:ios:F-04"]["record"]["blocked_by"]),
          (["@item:F-01"], ["F-01"]))
    check("sync step", tuple(by_key["step:e1.1"]["args"][k] for k in ("parentId", "milestone", "state")),
          ("@item:F-01", "@milestone:main:M1", "completed"))
    check("sync bodies", sorted(b["file"] for b in first["bodies"]),
          ["item-F-01.md", "item-F-02.md", "item-T-01.md", "milestone-main-M1.md", "milestone-main-M2.md", "step-e1-1.md"])
    check("sync step text comes from its body file",
          (by_key["step:e1.1"]["args"]["title"], by_key["step:e1.1"]["args"]["description"]),
          ("@title:step-e1-1.md", "@rest:step-e1-1.md"))
    check("sync beads blocks", {k: op.get("block", {}).get("text") for k, op in by_key.items() if k.startswith(("item", "step"))},
          {"item:F-01": "e1; e1.1", "item:T-01": "", "item:F-02": "", "step:e1.1": "e1.1"})
    check("beads block shortens step ids", beads_text([{"id": "p-pjv", "steps": [{"id": "p-pjv.2"}, {"id": "p-pjv.3"}]},
                                                       {"status": "in_progress", "steps": []}]), "p-pjv; p-pjv.2, .3")
    try:
        sync_plan(project(started, {}), {"linear": {"team": "T", "projects": {"main": "P"}}}, {})
        check("sync without a beads title", "planned", "refused")
    except Refusal:
        pass
    for label, missing in (("sync without sections", None), ("sync with a section missing", {"result": "Result"})):
        try:
            sync_plan(project(started, {}), {"linear": {**config["linear"], "sections": missing}}, {})
            check(label, "planned", "refused")
        except Refusal:
            pass
    results = {op["key"]: {"id": f"L-{n}"} for n, op in enumerate(first["ops"])}
    links, failed = record_results({}, first["ops"], results)
    e2 = {**epic("e2", "open", ["roadmap:F-01"]),
          "dependents": [{"id": "e2.1", "title": "More", "status": "open", "dependency_type": "parent-child"}]}
    later = Project("dir", {"main": started}, fake_br([e1, e2]), lambda since: None, links, analysis)
    relinked = {op["key"]: op for op in sync_plan(later, config, epics_by_item(later))["ops"]}
    check("an epic linked later rewrites only the item's beads block",
          (relinked["item:F-01"]["args"], relinked["item:F-01"]["block"]["text"], sorted(relinked)),
          ({"id": results["item:F-01"]["id"]}, "e1; e1.1\ne2; e2.1", ["item:F-01", "step:e2.1"]))
    full_body = f"**Result:** {ru}{{}}\n**Done when:** {ru}\n**How to check:** {ru}"
    files = {"step-e1-1.md": f"# {ru}\n\n{ru}.", "item-F-01.md": full_body.format(" F-01."),
             "item-T-01.md": "", "item-F-02.md": "**Result:** done", "milestone-main-M1.md": f"{ru} e1.",
             "milestone-main-M2.md": f"{ru} {ru} iOS App Store TestFlight", "step-e2-1.md": f"# S2 {ru} S3\n{ru} e1x."}
    check("sync check", check_bodies(first["ops"] + [{"args": {"title": "@title:step-e2-1.md"}}], files.get,
                                     "CYRILLIC", BrKnown(["e1", "e1.1", "e2.1"], []), sections),
          ["milestone-main-M1.md: names e1; ids go only into the beads block, which the script adds",
           "item-F-01.md: names F-01; ids go only into the beads block, which the script adds",
           "item-T-01.md: not written",
           "item-F-02.md: written in LATIN, the roadmap is in CYRILLIC",
           "step-e2-1.md: names S2, S3; a reference to work is left out, a literal name (a product, a key) goes "
           "inside backticks"])
    coded = [{"key": "item:F-02", "args": {"title": "Export (core-zlg9, F-01)", "description": "@file:none.md"}},
             {"key": "milestone:main:M2", "args": {"name": "1.1.0 — Sync zlg9.3"}},
             {"key": "item:T-01", "args": {"id": "L-1", "title": "Check v2 in 2026"}}]
    known = BrKnown(["core-stand-caddyfile-zlg9", "core-stand-caddyfile-zlg9.3", "core-abc", "core-export-ab1c"],
                    ["core"])
    sample = BrKnown(["core-zlg9", "core-zlg9.3", "core-abc"], ["core"])
    check("sync check refuses ids in titles and milestone names",
          check_bodies(coded, {"none.md": ru}.get, "CYRILLIC", sample, sections),
          ["item:F-02: the title \"Export (core-zlg9, F-01)\" names F-01, core-zlg9; it is the item's line in the "
           "roadmap: reword it there, then roadmap.py sync again",
           "milestone:main:M2: the name \"1.1.0 — Sync zlg9.3\" names zlg9.3; it is the milestone's heading in the "
           "roadmap: reword it there, then roadmap.py sync again"])
    def body_item(length: str) -> List[Dict[str, Any]]:
        return [{"key": "item:F-09", "args": {"description": "@file:b.md"}, "record": {"body": length}}]

    def body_step() -> List[Dict[str, Any]]:
        return [{"key": "step:s1", "args": {"title": "@title:b.md", "description": "@rest:b.md"}}]

    def body_problems(ops: List[Dict[str, Any]], text: str) -> List[str]:
        return check_bodies(ops, {"b.md": text}.get, None, sample, sections)

    marked = "**Result:** a\n## Done when\n- b\n> _How to check_\n1. c"
    check("a full body with every section, in bold, as a heading or quoted, passes",
          body_problems(body_item("full"), marked), [])
    check("a full body lacks a section",
          body_problems(body_item("full"), "**Result:** a\n## Done when\n- b"),
          ['b.md: no "How to check" section; a full body has Result, Done when, How to check'])
    check("a short body needs the result only",
          (body_problems(body_item("short"), "Result: a"), body_problems(body_item("short"), "Done when: a")),
          ([], ['b.md: no "Result" section; a short body has Result']))
    check("a section name inside a sentence is not a heading",
          body_problems(body_item("short"), "The result is a"), ['b.md: no "Result" section; a short body has Result'])
    check("a sub-issue is a title and a text",
          (body_problems(body_step(), "# Title\ntext"), body_problems(body_step(), "Title\ntext"),
           body_problems(body_step(), "#Title\ntext"), body_problems(body_step(), "# Title\n\n")),
          ([], ['b.md: the first line must be "# <title>"'], ['b.md: the first line must be "# <title>"'],
           ['b.md: no text after the title']))
    ids_message = "b.md: names {}; ids go only into the beads block, which the script adds"
    shape_message = ("b.md: names {}; a reference to work is left out, a literal name (a product, a key) goes "
                     "inside backticks")
    check("a plan number or a prefixed br hash in a body is refused, in the message for what is a code by shape",
          body_problems(body_item("short"), "Result: see R38 and core-zz9q"), [shape_message.format("R38, core-zz9q")])
    check("the same in a code span passes, and so does a file name",
          body_problems(body_item("short"), "Result: type `R38` or `core-zz9q`, edit deploy.py"), [])
    check("an id br knows is refused in a code span too, with the message for ids",
          body_problems(body_item("short"), "Result: run `core-zlg9` and `R38`, see F-01"),
          [ids_message.format("F-01, core-zlg9")])
    check("a fenced block is a code span, an unpaired backtick or a span over a line break is not",
          (body_problems(body_item("short"), "Result: a\n```\nR38\nE5\n```"),
           body_problems(body_item("short"), "Result: a ` R38"),
           body_problems(body_item("short"), "Result: a `x\nR38 y` E5")),
          ([], [shape_message.format("R38")], [shape_message.format("E5, R38")]))
    check("a sub-issue's title keeps the file name rule, its text does not",
          (body_problems(body_step(), "# Edit deploy.py\ntext"), body_problems(body_step(), "# Edit\ntext in deploy.py")),
          ([shape_message.format("deploy.py")], []))
    check("a heading may be a list item, a numbered line or a table row, and must be a whole word",
          [has_heading(t, "Result") for t in ("- **Result:** a", "1. Result", "2) Result", "| Result | a |",
                                               "* __Result__", "Resulting mess", "a Result")],
          [True, True, True, True, True, False, False])
    check("a configured trailing colon is ignored, and a heading that begins another is not satisfied by it",
          (has_heading("Done when: a", "Done when:"),
           has_heading("Done check: a", "Done", ["Done", "Done check"]), has_heading("Done: a", "Done", ["Done", "Done check"]),
           has_heading("Done check: a", "Done check", ["Done", "Done check"])),
          (True, False, True, True))
    check("a criterion with a code span still counts its keywords outside the span",
          (criterion_ok("- [ ] Runs. cmd: `make test`"), criterion_ok("- [ ] Runs. cmd: `a cmd: b`")), (True, True))
    check("a milestone body has no sections to check",
          body_problems([{"key": "milestone:main:M1", "args": {"description": "@file:b.md"}}], "text"), [])
    check("a short br hash that could be a word or a number is not looked for alone",
          ids_in("abc, mp3, 100 and core-abc", BrKnown(["core-abc", "core-mp3", "core-100"], ["core"])),
          ["core-abc"])
    check("an epic and its step named apart are both reported",
          ids_in("core-zlg9 and core-zlg9.3", sample), ["core-zlg9", "core-zlg9.3"])
    check("a bare br hash is reported", ids_in("see zlg9", sample), ["zlg9"])
    check("an id of no known prefix is matched in full only",
          ids_in("see zlg9, core-zlg9", BrKnown(["core-zlg9"], [])), ["core-zlg9"])
    reported = f"CI ops {ru}: stand-caddyfile (core-zlg9) (E5), S7, W4, R38, cxi5.17.1.12, deploy.py"
    check("a title's codes are found by shape, and by the forms people shorten a br id to",
          title_codes(reported, known),
          ["E5", "R38", "S7", "W4", "core-zlg9", "cxi5.17.1.12", "deploy.py", "stand-caddyfile"])
    check("the full id, its slug and its hash with a step number are found",
          title_codes("core-stand-caddyfile-zlg9, stand-caddyfile, zlg9.3, ab1c", known),
          ["ab1c", "core-stand-caddyfile-zlg9", "stand-caddyfile", "zlg9.3"])
    check("a step named in full is not also its epic",
          title_codes("core-stand-caddyfile-zlg9.3", known), ["core-stand-caddyfile-zlg9.3"])
    check("a slug alone is an ordinary phrase, named only together with its id",
          (title_codes("stand-caddyfile", known), ids_in("real-time and core-q7xk", BrKnown(["core-real-time-q7xk"], ["core"]))),
          ([], ["core-q7xk", "real-time"]))
    check("a known prefix before a word is not a code, before a hash it is",
          (title_codes("core-data, app-store, api-keys", BrKnown(["core-abc", "app-xyz"], ["core", "app"])),
           title_codes("core-zz9q", BrKnown(["core-abc", "app-xyz"], ["core", "app"]))),
          ([], ["core-zz9q"]))
    check("without anything known a hyphenated word is not a br id",
          title_codes("stand-caddyfile, core-zlg9", NO_BR), [])
    check("words, versions, products and numbers in a title are not codes",
          title_codes("pre-release, sha-256, e-mail, python3.12, iOS 17.2, Wi-Fi 6, v1.2.3, E2E, B2B, K8s, "
                      "x86-64, full-1080p, iphone-15pro, galaxy-s24, Node.js, Next.js, export", known), [])
    check("an epic and its step in one title are both named",
          title_codes("core-zlg9 and core-zlg9.3", sample), ["core-zlg9", "core-zlg9.3"])
    check("sync check refuses a plan number in a title",
          check_bodies([{"key": "item:F-01", "args": {"title": "Export (R38)"}}], {}.get, None, NO_BR, sections),
          ["item:F-01: the title \"Export (R38)\" names R38; it is the item's line in the roadmap: reword it there, "
           "then roadmap.py sync again"])
    check("sync refuses a literal title with a code and lets an op without one pass",
          check_op_titles([{"key": "item:F-01", "args": {"title": "Export (R38)"}},
                           {"key": "item:F-02", "args": {"id": "L-2", "state": "started"}}], NO_BR),
          ["item:F-01: the title \"Export (R38)\" names R38; it is the item's line in the roadmap: reword it "
           "there, then roadmap.py sync again"])

    def unlinked_note(proj: Project, epics: Dict[str, List[Dict[str, Any]]]) -> List[str]:
        return [n.split(":")[0] for n in sync_plan(proj, config, epics)["notes"] if "no br epic" in n]

    linked_none = Project("dir", {"main": started}, fake_br([]), lambda since: None, {}, analysis)
    built = Project("dir", {"main": started}, fake_br([]), lambda since: None, {},
                    analysis.replace("- F-01 ", "- F-01 [as-is: working-unreleased] ", 1))
    check("the note leaves out an item with an epic, and counts an open branch alone as none",
          unlinked_note(linked_none, with_open_branches(epics_by_item(project(started, {})), ["T-01"])), ["T-01"])
    check("the note leaves out a feature recorded as already built", unlinked_note(built, {}), ["T-01"])
    task = {**epic("p-t1", "open", ["roadmap:T-01"]), "issue_type": "task"}
    on_task = Project("dir", {"main": started}, fake_br([task]), lambda since: None, {}, analysis)
    check("an item labelled on a task is linked: the note names the one with no label only",
          [n.split(": ")[0] for n in sync_plan(on_task, config, epics_by_item(on_task))["notes"] if "br" in n],
          ["F-01"])
    moving = {**epic("p-t2", "in_progress", ["roadmap:T-01"]), "issue_type": "bug"}
    on_bug = Project("dir", {"main": started}, fake_br([e1, task, moving]), lambda since: None, {}, analysis)
    planned = sync_plan(on_bug, config, epics_by_item(on_bug))
    planned_ops = {op["key"]: op for op in planned["ops"]}
    check("a labelled task or bug counts: state, beads block, no sub-issue, no note",
          (planned_ops["item:T-01"]["args"]["state"], planned_ops["item:T-01"]["block"]["text"],
           sorted(k for k in planned_ops if k.startswith("step")), [n for n in planned["notes"] if "T-01" in n]),
          ("started", "p-t1\np-t2", ["step:e1.1"], []))
    check("labelled issues follow the epics in the beads block",
          beads_text([{"id": "e1", "steps": []}], [{"id": "a-1"}]), "e1\na-1")
    check("only an open task leaves the item unstarted",
          {op["key"]: op["args"]["state"] for op in sync_plan(on_task, config, epics_by_item(on_task))["ops"]
           if op["key"] == "item:T-01"}, {"item:T-01": "unstarted"})
    in_steps = {**epic("e1.1", "closed", ["roadmap:F-01"]), "issue_type": "task"}
    on_step = Project("dir", {"main": started}, fake_br([e1, in_steps]), lambda since: None, {}, analysis)
    stepped = {op["key"]: op for op in sync_plan(on_step, config, epics_by_item(on_step))["ops"]}
    check("a labelled issue that is a step of the item's epic is not listed twice",
          stepped["item:F-01"]["block"]["text"], "e1; e1.1")
    stale = project(started, {})
    fresh = {"ops": [], "inputs_hash": inputs_fingerprint(stale, config)}
    changed = {"linear": {**config["linear"], "beads_title": "Other"}}
    check("operations of the same inputs are current, of changed ones stale, of an older version are not judged",
          (stale_ops(fresh, stale, config), stale_ops(fresh, project(started.replace("One", "Uno"), {}), config),
           stale_ops(fresh, stale, changed), stale_ops(fresh, project(started, {"items": {}}), config),
           stale_ops(fresh, Project("dir", {"main": started}, None, lambda since: None, {}, analysis + "\n"), config),
           stale_ops({"ops": []}, stale, config)), (False, True, True, True, True, False))
    check("sync names the items of a started milestone with no epic",
          [n for n in sync_plan(linked_none, config, {})["notes"] if "no br epic" in n],
          ["F-01, T-01: no br epic linked, so the beads block stays empty and the full body has no epic to "
           "draw on; link the epic that does the work (roadmap.py link <item> --epic <id>) and run sync again, "
           "or say in the report that there is none"])
    check("script groups Japanese", script_of("\u3072\u3089\u30ab\u30bf\u6f22"), "CJK")
    check("script skips code spans", script_of(f"{ru} `make test` {ru}"), "CYRILLIC")
    old_step = json.loads(json.dumps(links))
    del old_step["steps"]["e1.1"]["body"]
    rewrite = sync_plan(project(started, old_step), config, epics_by_item(project(started, old_step)))
    check("a step published with br's title is written once more",
          ([(op["key"], op["args"].get("title")) for op in rewrite["ops"]], [(b["file"], b.get("length")) for b in rewrite["bodies"]]),
          ([("step:e1.1", "@title:step-e1-1.md")], [("step-e1-1.md", "rewrite")]))
    moved = json.loads(json.dumps(old_step))
    moved["steps"]["e1.1"]["title"] = "Older br title"
    check("an old step is written once more after its br title changed",
          [b.get("length") for b in sync_plan(project(started, moved), config, epics_by_item(project(started, moved)))["bodies"]],
          ["rewrite"])
    pre_blocks = json.loads(json.dumps(links))
    del pre_blocks["items"]["F-01"]["beads"]
    check("the first beads block replaces the old Links section",
          [op.get("block") for op in sync_plan(project(started, pre_blocks), config, epics_by_item(project(started, pre_blocks)))["ops"]],
          [{"title": ru, "text": "e1; e1.1", "replaces": "Links"}])
    check("record all", (failed, links["items"]["F-01"]["linear"], links["steps"]["e1.1"]["item"]),
          ([], results["item:F-01"]["id"], "F-01"))
    check("sync after record is level", sync_plan(project(started, links), config, epics_by_item(project(started, links)))["ops"], [])
    check("sync bodies are short for a milestone not started", {b["item"]: b["length"] for b in first["bodies"] if b["kind"] == "item"},
          {"F-01": "full", "T-01": "full", "F-02": "short"})
    m2_started = started.replace("- status: planned", "- status: active", 1)
    upgrade = sync_plan(project(m2_started, links), config, epics_by_item(project(m2_started, links)))
    check("sync asks for the full body once the milestone starts",
          ([(op["key"], op["args"].get("description")) for op in upgrade["ops"]],
           [(b["item"], b["length"], b.get("replaces")) for b in upgrade["bodies"]]),
          ([("item:F-02", "@file:item-F-02.md")], [("F-02", "full", "short")]))
    upgraded, _ = record_results(links, upgrade["ops"], {op["key"]: {"id": links["items"]["F-02"]["linear"]} for op in upgrade["ops"]})
    check("sync after the full body is level", sync_plan(project(m2_started, upgraded), config, epics_by_item(project(m2_started, upgraded)))["ops"], [])
    done = started.replace("- [ ] F-01 One", "- [x] F-01 One")
    again = sync_plan(project(done, links), config, epics_by_item(project(done, links)))["ops"]
    check("sync sends only the change", [(op["key"], op["args"]) for op in again],
          [("item:F-01", {"id": results["item:F-01"]["id"], "state": "completed"})])
    partial, failed = record_results({}, first["ops"], {"item:F-01": {"id": "L-1"}, "item:T-01": {"error": "boom"}})
    check("record a partial run", (len(failed), "F-01" in partial["items"], "T-01" in partial["items"]), (5, True, False))
    foreign, failed = record_results({}, [{"key": "youtrack:TG-1", "record": {}}, first["ops"][2]],
                                     {"youtrack:TG-1": {"id": "TG-1"}, first["ops"][2]["key"]: {"id": "L-1"}})
    check("record skips an operation key it does not know and reports it",
          (failed, sorted(foreign["items"])), (["youtrack:TG-1: not a Linear operation of sync, not recorded"], ["F-01"]))
    dropped = started.replace("- status: active", "- status: dropped", 1).replace("- [ ] F-01 One", "- [x] F-01 One")
    gone = sync_plan(project(dropped, {}), config, epics_by_item(project(dropped, {})))
    check("sync cancels what a dropped milestone did not finish and leaves a ticked item",
          {op["key"]: op["args"]["state"] for op in gone["ops"] if op["key"].startswith("item:")},
          {"item:F-01": "completed", "item:T-01": "canceled", "item:F-02": "unstarted"})
    check("a dropped milestone asks for no full body",
          {b["item"]: b["length"] for b in gone["bodies"] if b["kind"] == "item"},
          {"F-01": "short", "T-01": "short", "F-02": "short"})
    sent, _ = record_results({}, gone["ops"], {op["key"]: {"id": f"L-{n}"} for n, op in enumerate(gone["ops"])})
    names_sent = {key: m["name"] for key, m in sent["milestones"].items()}
    entry = sent["items"]["T-01"]
    canceled_view = {"issues": [{"id": entry["linear"], "milestone": names_sent[entry["milestone"]], "status_type": "canceled"}]}
    owner_canceled = {**sent, "items": {"T-01": {**entry, "state": "started"}}}
    check("pull does not report a cancellation the roadmap published, and does report the owner's",
          ([e["item"] for e in pull_diff({**sent, "items": {"T-01": entry}}, canceled_view)["canceled"]],
           [e["item"] for e in pull_diff(owner_canceled, canceled_view)["canceled"]]),
          ([], ["T-01"]))
    unmarked = {k: v for k, v in entry.items() if k != "dropped"}
    check("sync marks the cancellation it sends, and pull reports a canceled entry without the mark",
          (entry.get("dropped"), unmarked["state"],
           [e["item"] for e in pull_diff({**sent, "items": {"T-01": unmarked}}, canceled_view)["canceled"]]),
          (True, "canceled", ["T-01"]))
    e3 = {**epic("e3", "open", ["roadmap:F-01"]),
          "dependents": [{"id": f"e3.{n}", "title": f"S{n}", "status": status, "dependency_type": "parent-child"}
                         for n, status in ((1, "open"), (2, "closed"), (3, "open"))]}

    def with_steps(text: str, known_links: Dict[str, Any]) -> Project:
        return Project("dir", {"main": text}, fake_br([e3]), lambda since: None, known_links, analysis)

    live = sync_plan(with_steps(started, {}), config, epics_by_item(with_steps(started, {})))
    seen, _ = record_results({}, live["ops"], {op["key"]: {"id": f"L-{n}"} for n, op in enumerate(live["ops"])})
    del seen["steps"]["e3.3"]
    dropped_open = started.replace("- status: active", "- status: dropped", 1)
    cut = {op["key"]: op for op in sync_plan(with_steps(dropped_open, seen), config,
                                             epics_by_item(with_steps(dropped_open, seen)))["ops"]}
    check("under a canceled item an open published step is canceled, a closed one stays and an unpublished one is not created",
          ({k: op["args"]["state"] for k, op in cut.items() if k.startswith("step:")}, cut["item:F-01"]["args"]["state"]),
          ({"step:e3.1": "canceled"}, "canceled"))
    try:
        sync_plan(project(started, {}), {}, {})
        check("sync without config", "planned", "refused")
    except Refusal:
        pass

    tracked, done_lines = set_youtrack(project(started, links), "F-01", "TG-1")
    check("yt on an item", (tracked["items"]["F-01"]["youtrack"], done_lines[-1]), ("TG-1", "epic e1 labelled yt:TG-1"))
    linked = sync_plan(project(started, tracked), config, epics_by_item(project(started, tracked)))["ops"]
    check("sync links YouTrack", [op["args"].get("links") for op in linked],
          [[{"url": "https://yt.example/issue/TG-1", "title": "YouTrack TG-1"}]])
    adopted, _ = set_linear(project(started, {}), "T-01", "MIS-99")
    check("linear adopts an issue", [(op["key"], sorted(op["args"])) for op in sync_plan(
        project(started, adopted), config, {})["ops"] if op["key"] == "item:T-01"],
          [("item:T-01", ["id", "milestone", "state", "title"])])
    check("tick names YouTrack", tick(project(started, tracked), "F-01", None)[0], "ticked F-01 in M1; youtrack TG-1")

    names = {key: m["name"] for key, m in links["milestones"].items()}
    snapshot = {"issues": [
        {"id": links["items"]["F-01"]["linear"], "milestone": names["main:M2"], "status_type": "started"},
        {"id": links["items"]["T-01"]["linear"], "milestone": names["main:M1"], "status_type": "canceled"},
        {"id": links["steps"]["e1.1"]["linear"], "milestone": None, "parent": links["items"]["F-01"]["linear"]},
        {"id": "MIS-99", "title": "Idea", "milestone": names["main:M2"]},
    ]}
    diff = pull_diff(links, snapshot)
    check("pull", ([(e["item"], e["to"]) for e in diff["moved"]], [e["item"] for e in diff["canceled"]],
                   [e["item"] for e in diff["gone"]], [(e["linear"], e["milestone"]) for e in diff["new"]]),
          ([("F-01", "main:M2")], ["T-01"], ["F-02"], [("MIS-99", "main:M2")]))
    check("pull agrees", format_pull(pull_diff(links, {"issues": [
        {"id": e["linear"], "milestone": names[e["milestone"]]} for e in links["items"].values()]})),
          "Linear and the roadmap agree")

    filled = {"milestones": [{"id": "ms-a", "name": "1.0.0 First release"}, {"id": "ms-b", "name": "More"},
                             {"id": "ms-c", "name": "Someday"}],
              "issues": [{"id": "MIS-1", "title": "one!", "milestone": "1.0.0 First release", "status_type": "backlog"},
                         {"id": "MIS-2", "title": ru, "parent": "MIS-1", "status_type": "completed",
                          "description": f"{ru}.\n\n>>> {ru}\ne1.1\n>>>"},
                         {"id": "MIS-3", "title": "Extra", "parent": "MIS-1"},
                         {"id": "MIS-4", "title": "Check"}, {"id": "MIS-5", "title": "Check"},
                         {"id": "MIS-6", "title": "Unrelated"}]}
    fresh = project(started, {})
    plan = bind_plan(fresh, filled, epics_by_item(fresh))
    check("bind pairs", (plan["milestones"], plan["items"], plan["steps"]),
          ({"main:M1": "ms-a", "main:M2": "ms-b"}, {"F-01": "MIS-1"}, {"e1.1": "MIS-2"}))
    check("bind leaves ambiguity", ([e["item"] for e in plan["left"]["roadmap_items"]],
                                    [e["id"] for e in plan["left"]["linear_issues"]],
                                    [e["id"] for e in plan["left"]["linear_milestones"]]),
          (["T-01", "F-02"], ["MIS-3", "MIS-4", "MIS-5", "MIS-6"], ["ms-c"]))
    bound, lines = bind_apply(fresh, filled, {**plan, "items": {**plan["items"], "T-01": "MIS-4"}}, epics_by_item(fresh))
    check("bind apply", (bound["items"]["F-01"]["milestone"], bound["items"]["F-01"]["state"], len(lines)),
          ("main:M1", "unstarted", 5))
    after = sync_plan(project(started, bound), config, epics_by_item(project(started, bound)))["ops"]
    check("sync after bind creates only the rest", sorted((op["key"], "id" in op["args"]) for op in after), [
        ("item:F-01", True), ("item:F-02", False), ("item:T-01", True),
        ("milestone:main:M1", True), ("milestone:main:M2", True), ("step:e1.1", True)])
    check("sync after bind gives a sub-issue its milestone", [op["args"] for op in after if op["key"] == "step:e1.1"],
          [{"id": "MIS-2", "milestone": "ms-a"}])
    check("sync after bind keeps bodies", [b["file"] for b in sync_plan(
        project(started, bound), config, epics_by_item(project(started, bound)))["bodies"]], ["item-F-02.md"])
    check("bind on a bound project", bind_plan(project(started, bound), filled, {})["items"], {})
    try:
        bind_apply(fresh, filled, {"items": {"F-01": "MIS-404"}}, {})
        check("bind apply of an unknown issue", "applied", "refused")
    except Refusal:
        pass


def run_self_test() -> int:
    import contextlib
    import io
    import tempfile

    failures: List[str] = []

    def check(label: str, got: object, want: object) -> None:
        if got != want:
            failures.append(f"FAIL {label}: got {got!r}, want {want!r}")

    def rules(analysis: str, roadmap: str) -> List[str]:
        return [f.rule for f in lint_texts(analysis, roadmap, "analysis.md", "roadmap.md")]

    def run(argv: List[str]) -> Tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exit_:
                code = int(exit_.code or 0)
        return code, out.getvalue() + err.getvalue()

    started = start_text(ROADMAP, "M1", TODAY)
    check("base lints clean", rules(ANALYSIS, ROADMAP), [])
    check("started base lints clean", rules(ANALYSIS, started), [])
    check("lint refuses a code in an item line and a milestone heading",
          rules(ANALYSIS, ROADMAP.replace("- [ ] F-01 One", "- [ ] F-01 One (deploy.py)").replace("## M1 Core:", "## M1 Core E5:")),
          ["title-code", "title-code"])
    check("crlf lints clean", rules(ANALYSIS, ROADMAP.replace("\n", "\r\n")), [])

    for rule, old, new, file, is_started in LINT_CASES:
        base = started if is_started else ROADMAP
        source = ANALYSIS if file == "a" else base
        label = f"lint {rule} ({old[:24]!r})"
        if old not in source:
            failures.append(f"FAIL {label}: the case text is not in the base")
            continue
        mutated = source.replace(old, new, 1)
        found = rules(mutated, base) if file == "a" else rules(ANALYSIS, mutated)
        check(label, rule in found, True)
    adopt = re.sub(r"^(- F-\d+ .*)$", r"\1 [as-is: planned]", ANALYSIS, flags=re.M)
    check("adopt with tags is clean", rules(adopt, ROADMAP.replace("mode: new", "mode: adopt")), [])
    ready = started.replace("- status: active", "- status: ready").replace("ready-since:", "ready-since: 2026-12-20")
    check("ready with ready-since is clean", rules(ANALYSIS, ready), [])
    check("ready without ready-since", "frontmatter-ready-since" in rules(ANALYSIS, ready.replace("ready-since: 2026-12-20", "ready-since:")), True)
    extension = started.replace("- deadline: 2026-12-24", "- deadline: 2026-12-26").replace("\ndeadline: 2026-12-24", "\ndeadline: 2026-12-26")
    excused = extension.replace("### Exceptions\n", "### Exceptions\n- 2026-12-20 extended to 2026-12-26: the vendor is late\n", 1)
    check("extension without a line", rules(ANALYSIS, extension), ["deadline-extended"])
    check("extension with a dated line", rules(ANALYSIS, excused), [])
    stale = excused.replace("- 2026-12-20", "- 2026-12-01")
    check("exception dated before started", rules(ANALYSIS, stale), ["deadline-extended"])
    def raises(call: Callable[[], object]) -> bool:
        try:
            call()
        except Refusal:
            return True
        return False

    again = excused.replace("extended to 2026-12-26", "extended to 2026-12-25")
    check("a second silent extension", rules(ANALYSIS, again), ["deadline-extended"])
    unnamed = extension.replace("### Exceptions\n", "### Exceptions\n- 2026-12-20 one extension: the vendor is late\n", 1)
    check("an extension line without the new deadline", rules(ANALYSIS, unnamed), ["deadline-extended"])
    reworded = started.replace("It works. cmd: `make test`", "It works. cmd: `make check`")
    noted = reworded.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 make check replaced make test: renamed\n", 1)
    check("a changed criterion with a line, not recorded", rules(ANALYSIS, noted), ["criteria-frozen"])
    recorded, _ = except_text(noted, "M1", date(2026, 12, 16))
    check("except records the criteria", rules(ANALYSIS, recorded), [])
    check("a second silent criteria change", rules(ANALYSIS, recorded.replace("make check", "make verify")), ["criteria-frozen"])
    check("except without a line of today", raises(lambda: except_text(noted, "M1", date(2026, 12, 17))), True)
    check("except unchanged", except_text(started.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 none\n", 1),
                                          "M1", date(2026, 12, 16))[1], "the criteria of M1 are as recorded; nothing to do")

    check("parse_date valid", parse_date("2026-12-14"), TODAY)
    check("parse_date invalid day", parse_date("2026-02-30"), None)
    check("parse_date wrong shape", parse_date("14.12.2026"), None)
    check("budget", (parse_budget("14d"), parse_budget("14"), parse_budget("d")), (14, None, None))
    check("plural", (plural(1, "day", "days"), plural(0, "day", "days")), ("day", "days"))

    criteria = ["- [ ] It works. cmd: `make test`", "- [ ] It shows. manual: open the page → it renders"]
    check("hash literal", criteria_hash(criteria), "6ba3f674")
    check("hash ignores the checkbox and whitespace", criteria_hash([criteria[0].replace("[ ]", "[x]"), f"  {criteria[1]}  "]), "6ba3f674")
    check("hash notices an edit", criteria_hash([criteria[0].replace("test", "check"), criteria[1]]) != "6ba3f674", True)
    check("hash notices a removal", criteria_hash(criteria[:1]) != "6ba3f674", True)
    check("hash joins with newlines", criteria_hash(["A", "B"]), "23519a43")
    check("freeze hash is the criteria hash, then the started and budget digest",
          (freeze_hash(criteria, "2026-12-14", "10d"), freeze_hash(criteria, "2026-12-15", "10d"),
           freeze_hash(criteria, "2026-12-14", "11d"),
           freeze_hash([criteria[0].replace("[ ]", "[x]"), criteria[1]], "2026-12-14", "10d")),
          ("6ba3f674d512ad86", "6ba3f6742990df00", "6ba3f674f073e3f1", "6ba3f674d512ad86"))
    check("start writes the sixteen-hex form", "- criteria-hash: 6ba3f674d512ad86" in started, True)
    legacy = started.replace("- criteria-hash: 6ba3f674d512ad86", "- criteria-hash: 6ba3f674")
    check("a criteria-only hash of an older version still lints clean, and still trips on a criterion",
          (rules(ANALYSIS, legacy), rules(ANALYSIS, legacy.replace("make test", "make check"))), ([], ["criteria-frozen"]))

    def moved(text: str, old: str, new: str) -> str:
        return (text.replace(old, new, 1).replace("- deadline: 2026-12-24", "- deadline: 2026-12-26")
                .replace("\ndeadline: 2026-12-24", "\ndeadline: 2026-12-26"))

    on_started = moved(started, "- started: 2026-12-14", "- started: 2026-12-16")
    on_budget = moved(started, "- budget: 10d", "- budget: 12d")
    check("started or budget moved together with the deadline trip the freeze, with the message for them",
          [[(f.rule, "never change" in f.message) for f in lint_texts(ANALYSIS, text, "a", "r")] for text in (on_started, on_budget)],
          [[("criteria-frozen", True)], [("criteria-frozen", True)]])
    check("a criterion trips the freeze with the message for criteria",
          [(f.rule, "roadmap.py except" in f.message) for f in lint_texts(ANALYSIS, noted, "a", "r")], [("criteria-frozen", True)])
    for label, text in (("started", on_started), ("budget", on_budget)):
        dated = text.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 moved\n", 1)
        check(f"except refuses a changed {label} even with a line dated today",
              raises(lambda: except_text(dated, "M1", date(2026, 12, 16))), True)
    legacy_noted = legacy.replace("### Exceptions\n", "### Exceptions\n- 2026-12-16 hash upgraded\n", 1)
    upgraded_text, upgraded_message = except_text(legacy_noted, "M1", date(2026, 12, 16))
    check("except writes the sixteen-hex form over an older hash",
          (upgraded_message, "- criteria-hash: 6ba3f674d512ad86" in upgraded_text, rules(ANALYSIS, upgraded_text)),
          ("recorded the criteria of M1", True, []))
    recorded_again, _ = except_text(noted, "M1", date(2026, 12, 16))
    check("except keeps the started and budget half when it records a criterion",
          [line for line in recorded_again.split("\n") if line.startswith("- criteria-hash:")][0].endswith("d512ad86"), True)
    ready_noted = noted.replace("- status: active", "- status: ready").replace("ready-since:", "ready-since: 2026-12-20")
    try:
        except_text(ready_noted, "M1", date(2026, 12, 16))
        check("except on a ready milestone", "recorded", "refused")
    except Refusal as exc:
        check("except on a ready milestone says to go through check", "/apogee:roadmap check" in str(exc), True)
    check("except refuses a line dated after today", raises(lambda: except_text(noted, "M1", date(2026, 12, 15))), True)

    before, after = ROADMAP.split("\n"), started.split("\n")
    changed = sorted(new for old, new in zip(before, after) if old != new)
    check("start rewrites only its lines", changed, sorted([
        "- status: active", "- started: 2026-12-14", "- deadline: 2026-12-24", "- criteria-hash: 6ba3f674d512ad86", "deadline: 2026-12-24",
    ]))
    check("start keeps the line count", len(before), len(after))
    check("start keeps CRLF", start_text(ROADMAP.replace("\n", "\r\n"), "M1", TODAY), started.replace("\n", "\r\n"))
    for label, text, target in (
        ("start refuses an unknown milestone", ROADMAP, "M9"),
        ("start refuses a later milestone", ROADMAP, "M2"),
        ("start refuses a started milestone", started, "M1"),
    ):
        try:
            start_text(text, target, TODAY)
            check(label, "started", "refused")
        except Refusal:
            pass

    info = status_info(started, "main", date(2026, 12, 17), lambda since: None)
    check("status current", (info["current"], info["name"], info["status"]), ("M1", "Core", "active"))
    check("status dates", (info["started"], info["deadline"], info["days_left"]), ("2026-12-14", "2026-12-24", 7))
    check("status counts", (info["scope"], info["criteria"], info["frozen"]),
          ({"must_open": 1, "must_done": 0, "nice_open": 1}, {"open": 2, "done": 0}, True))
    check("status human line", format_status(info), "M1 1.0.0 Core: active, 7 days left, 1 must-have and 2 criteria open")
    planned = status_info(ROADMAP, "main", TODAY, lambda since: None)
    check("status planned", (planned["days_left"], planned["frozen"], planned["started"]), (None, False, None))
    check("status planned human line", format_status(planned), "M1 1.0.0 Core: planned, not started, 1 must-have and 2 criteria open")
    done = started.replace("- [ ] F-01 One", "- [x] F-01 One").replace("- [ ] It works", "- [x] It works")
    check("status ticked", status_info(done, "main", TODAY, lambda since: None)["scope"]["must_done"], 1)
    check("status overdue", format_status(status_info(started, "main", date(2026, 12, 26), lambda since: None)).split(", ")[1], "2 days overdue")
    check("status tag", status_info(started, "main", TODAY, lambda since: "5.6.0")["tag_after_start"], "5.6.0")

    check("tag after started", newest_tag_after("5.6.0 2026-12-15\n5.5.0 2026-12-01\n", "2026-12-14"), "5.6.0")
    check("tag on the start day", newest_tag_after("5.6.0 2026-12-14\n", "2026-12-14"), None)
    check("no tags", newest_tag_after("", "2026-12-14"), None)
    check("a pre-release tag is not the release",
          (newest_tag_after("5.7.0-rc.1 2026-12-16\n5.6.0 2026-12-15\n", "2026-12-14"),
           newest_tag_after("v6.0.0-beta.2 2026-12-16\n6.0.0-alpha.1 2026-12-15\n", "2026-12-14"),
           newest_tag_after("5.7.0-rc.1 2026-12-16\n5.5.0 2026-12-01\n", "2026-12-14")),
          ("5.6.0", None, None))
    check("a name that only looks like a pre-release is a tag", newest_tag_after("release-candidate 2026-12-15\n", "2026-12-14"),
          "release-candidate")

    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (("analysis.md", ANALYSIS_TWO), ("roadmap.md", ROADMAP), ("roadmap-ios.md", ROADMAP_IOS)):
            with open(os.path.join(tmp, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        check("cli lint clean", run(["lint", tmp]), (0, ""))
        check("cli lint track", run(["lint", tmp, "--track", "ios"]), (0, ""))
        check("cli lint missing track", run(["lint", tmp, "--track", "web"])[0], 2)
        with open(os.path.join(tmp, "roadmap-ios.md"), "w", encoding="utf-8", newline="") as handle:
            handle.write(ROADMAP)
        code, out = run(["lint", tmp, "--track", "ios"])
        check("cli lint of a feature placed in two tracks", (code, out.count("feature-placement")), (1, 5))
        with open(os.path.join(tmp, "roadmap-ios.md"), "w", encoding="utf-8", newline="") as handle:
            handle.write(ROADMAP_IOS)
        check("cli lint missing dir", run(["lint", os.path.join(tmp, "nope")])[0], 2)
        check("cli bad date", run(["status", tmp, "--today", "soon"])[0], 2)
        check("cli start refuses", run(["start", tmp, "M2", "--today", "2026-12-14"])[0], 1)
        check("cli start", run(["start", tmp, "M1", "--today", "2026-12-14"]), (0, ""))
        code, out = run(["status", tmp, "--json", "--today", "2026-12-17"])
        check("cli status json", (code, json.loads(out)["days_left"]), (0, 7))
        check("cli status human", run(["status", tmp, "--today", "2026-12-17"]),
              (0, "M1 1.0.0 Core: active, 7 days left, 1 must-have and 2 criteria open\n"))
        with open(os.path.join(tmp, "roadmap.md"), encoding="utf-8", newline="") as handle:
            check("cli start wrote the file", handle.read(), started)
        check("cli start twice", run(["start", tmp, "M1"])[0], 1)

    shipped = started.replace("- status: active", "- status: shipped", 1).replace(
        "- released-as:\n", "- released-as: v1.2.0\n", 1)
    check("a shipped milestone holds no unticked must-have, a ticked one or a nice-to-have may stay",
          ("shipped-open" in rules(ANALYSIS, shipped),
           "shipped-open" in rules(ANALYSIS, shipped.replace("- [ ] F-01 One", "- [x] F-01 One"))),
          (True, False))
    check("a shipped milestone may have no must-have left, an active one may not",
          ("scope-size" in rules(ANALYSIS, shipped.replace("- [ ] F-01 One\n", "")),
           "scope-size" in rules(ANALYSIS, started.replace("- [ ] F-01 One\n", ""))), (False, True))
    check("the finding for it names the line", [f.line for f in lint_texts(ANALYSIS, shipped, "a", "r") if f.rule == "shipped-open"],
          [next(no for no, line in enumerate(shipped.split("\n"), 1) if line == "- [ ] F-01 One")])

    def moved_to_later(text: str) -> str:
        return (text.replace("### Scope\n- [ ] F-02 Two\n", "### Scope\n- [ ] F-03 Three\n")
                .replace("## Later\n- none", "## Later\n- F-02 Two"))

    check("a deferral is history once its milestone shipped, and still checked before",
          ("deferred-placement" in rules(ANALYSIS, moved_to_later(shipped)),
           "deferred-placement" in rules(ANALYSIS, moved_to_later(ROADMAP)),
           "deferred-placement" in rules(ANALYSIS, moved_to_later(started.replace("- status: active", "- status: dropped", 1)))),
          (False, True, False))

    dropped_m1 = (started.replace("- status: active", "- status: dropped", 1).replace("current: M1", "current: M2", 1)
                  .replace("\ndeadline: 2026-12-24\n", "\ndeadline:\n", 1))
    many = "- [ ] F-01 One\n- [ ] T-01 Check\n- [ ] T-02 a\n- [ ] T-03 b\n- [ ] T-04 c\n- [ ] T-05 d"
    check("a dropped milestone lints clean and its items count as placed",
          (rules(ANALYSIS, dropped_m1), rules(ANALYSIS, dropped_m1.replace("- [ ] F-01 One\n- [ ] ~T-01 Check", many))),
          ([], []))
    check("the same scope in an active milestone is over the cap",
          rules(ANALYSIS, started.replace("- [ ] F-01 One\n- [ ] ~T-01 Check", many)), ["scope-size"])
    check("a milestone dropped before it started lints clean",
          rules(ANALYSIS, ROADMAP.replace("- status: planned", "- status: dropped", 1).replace("current: M1", "current: M2", 1)), [])
    check("a dropped milestone has no released-as, and is not the current one",
          ("released-as" in rules(ANALYSIS, dropped_m1.replace("- released-as:", "- released-as: 1.0.0", 1)),
           status_info(dropped_m1, "main", TODAY, lambda since: None)["current"]),
          (True, "M2"))
    check("the next milestone starts after a dropped one", "- status: active" in start_text(dropped_m1, "M2", TODAY), True)
    check("a dropped milestone after one not finished is out of order", "status-order" in rules(
        ANALYSIS, ROADMAP.replace("- status: planned\n- target: 1.1.0", "- status: dropped\n- target: 1.1.0")), True)

    questions = ANALYSIS.replace("## Open questions\n- none",
                                 "## Open questions\n- Q-01 Does a refund need a second approval. answer by: M2\n"
                                 "- Q-02 Which provider? answer by: M1\n- Q-03 No milestone yet\n- Q-04 Late one. answer by: M3")
    check("open questions due at a milestone or before it",
          (due_questions(questions, 1), due_questions(questions, 2), due_questions(ANALYSIS, 5)),
          (["Q-02 Which provider? (answer by M1)"],
           ["Q-01 Does a refund need a second approval (answer by M2)", "Q-02 Which provider? (answer by M1)"], []))
    spellings = ANALYSIS.replace("## Open questions\n- none",
                                 "## Open questions\n- Q-05 Which provider. answer by: M1.\n- Q-04 Which host (answer by: M1)\n"
                                 "- Q-06 Which tax answer by: M1 is it\n- Q-07 [answer by: M2] Which plan")
    check("an open question is a line with `answer by: M<n>` anywhere in it",
          due_questions(spellings, 1), ["Q-05 Which provider (answer by M1)", "Q-04 Which host (answer by M1)",
                                        "Q-06 Which tax is it (answer by M1)"])
    check("a later question waits", due_questions(spellings, 2)[-1], "Q-07 Which plan (answer by M2)")
    with tempfile.TemporaryDirectory() as tmp_q:
        for name, text in (("analysis.md", questions), ("roadmap.md", ROADMAP)):
            with open(os.path.join(tmp_q, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        check("start prints a note for each open question that is due, and still starts",
              run(["start", tmp_q, "M1", "--today", "2026-12-14"]),
              (0, "note: open question Q-02 Which provider? (answer by M1): answer it before the work that needs it\n"))

    placed_apart = [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r", NO_BR, [ROADMAP_IOS])]
    check("two tracks over one analysis: each lints clean next to the other",
          (placed_apart, [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP_IOS, "a", "r", NO_BR, [ROADMAP])]), ([], []))
    check("a track alone misses the features of the other",
          [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r")], ["feature-placement", "feature-placement"])
    check("a feature placed in both tracks is a finding in each",
          ([f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r", NO_BR, [ROADMAP])].count("feature-placement"),
           [f.rule for f in lint_texts(ANALYSIS_TWO, ROADMAP, "a", "r", NO_BR, [ROADMAP_IOS, ROADMAP_IOS])].count("feature-placement")),
          (5, 0))
    check("target below a shipped release", "target-order" in rules(ANALYSIS, shipped), True)
    check("target above a shipped release", "target-order" in rules(ANALYSIS, shipped.replace("- target: 1.1.0", "- target: 1.3.0")), False)
    coded_line = "- [ ] F-01 One (W4)"
    check("lint refuses a plan number in an item line of a milestone not shipped",
          rules(ANALYSIS, ROADMAP.replace("- [ ] F-01 One", coded_line)), ["title-code"])
    check("lint leaves a shipped milestone alone",
          "title-code" in rules(ANALYSIS, shipped.replace("- [ ] F-01 One", coded_line)), False)
    check("lint refuses a br id as people shorten it when br is known",
          [f.rule for f in lint_texts(ANALYSIS, ROADMAP.replace("- [ ] F-01 One", "- [ ] F-01 One (core-zlg9)"),
                                      "analysis.md", "roadmap.md",
                                      BrKnown(["core-one-zlg9"], ["core"]))], ["title-code"])
    check("version of a tag", (parse_version("v1.2.0", TAG_VERSION), parse_version("ios-2.0.1", TAG_VERSION)), ((1, 2, 0), (2, 0, 1)))

    self_test_links(started, shipped, check)
    self_test_tracker(started, check)

    for failure in failures:
        print(failure)
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

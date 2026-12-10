#!/usr/bin/env python3
"""roadmap: check and advance the roadmap files of a project.

Usage: roadmap.py lint <dir> [--track NAME]
       roadmap.py status <dir> [--track NAME] [--json] [--today YYYY-MM-DD]
       roadmap.py start <dir> <milestone-id> [--track NAME] [--today YYYY-MM-DD]
       roadmap.py --test

<dir> holds analysis.md and roadmap.md (roadmap-<track>.md for a track other than main). The
grammar is in skills/roadmap/references/format.md; every rule marked [lint] there is a rule id here.
  lint    one finding per line, `<file>:<line>: <rule-id>: <message>`; exit 1 when there is any
  status  the current milestone: one human line, or the JSON object with --json
  start   refuses unless the milestone is planned, every earlier one is shipped and lint is clean;
          then writes status, started, deadline and criteria-hash into the milestone and
          current and deadline into the frontmatter, and nothing else
Exit 2 on bad usage or an unreadable file.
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
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, NamedTuple, NoReturn, Optional, Tuple

FIELD_ORDER = ("status", "released-as", "budget", "started", "deadline", "criteria-hash", "depends")
STATUSES = ("planned", "active", "ready", "shipped")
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
HASH_RE = re.compile(r"^[0-9a-f]{8}$")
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
BACKTICKED = re.compile(r"`[^`]*`")
KEYWORD = re.compile(r"\b(?:cmd|manual): ")
RISK_ITEM = re.compile(r"^- .+\. (?:mitigate|accept): \S")
EXCEPTION_ITEM = re.compile(r"^- (\d{4}-\d{2}-\d{2}) \S")
TAIL_ITEM = re.compile(rf"^- ({ITEM_ID}) \S")
NEVER_REASON = re.compile(r": \S")
CHECKBOX_PREFIX = re.compile(r"^-\s*(?:\[[ x]\]\s*)?")
CRITERION_BOX = re.compile(rf"^{CHECKBOX}")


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


def plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def criteria_hash(lines: List[str]) -> str:
    normalized = [CHECKBOX_PREFIX.sub("", line.strip()).strip() for line in lines]
    return hashlib.sha256("\n".join(normalized).encode("utf-8")).hexdigest()[:8]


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
            items.append(ScopeItem(line.no, match.group(1) == "x", bool(match.group(2)), match.group(3)))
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
    return next((m for m in milestones if m.value("status") != "shipped"), None)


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
            blocker = m if status != "shipped" else None
        elif status in ("active", "ready", "shipped"):
            add(m.line_of("status"), "status-order",
                f"{m.id} is {status} but {blocker.id} before it is not shipped")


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
    budget = parse_budget(m.value("budget"))
    if budget is None or not 1 <= budget <= BUDGET_MAX:
        add(m.line_of("budget"), "budget", f"budget is '<n>d' with n from 1 to {BUDGET_MAX}")
    check_dates(m, status, budget, add)
    check_depends(m, add)


def check_dates(m: Milestone, status: str, budget: Optional[int], add: Add) -> None:
    if status not in STATUSES:
        return
    planned = status == "planned"
    for key in ("started", "deadline"):
        value = m.value(key)
        if planned and value:
            add(m.line_of(key), "dates", f"{key} is empty while the milestone is planned")
        elif not planned and parse_date(value) is None:
            add(m.line_of(key), "dates", f"{key} must be a YYYY-MM-DD date while the milestone is {status}")
    stored = m.value("criteria-hash")
    if planned and stored:
        add(m.line_of("criteria-hash"), "criteria-hash", "criteria-hash is empty while the milestone is planned")
    elif not planned and not HASH_RE.match(stored):
        add(m.line_of("criteria-hash"), "criteria-hash", "criteria-hash is eight hex characters, written by 'roadmap.py start'")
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
    if "Scope" in m.sections and not 1 <= must <= MUST_MAX:
        add(m.sections["Scope"].head.no, "scope-size", f"a milestone has 1 to {MUST_MAX} must-haves, this one has {must}")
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
    reasons: List[Tuple[int, str, str]] = []
    if (HASH_RE.match(stored) and "Release criteria" in m.sections
            and stored != criteria_hash([line.text for line in m.entries("Release criteria")])):
        reasons.append((m.line_of("criteria-hash"), "criteria-frozen",
                        "the release criteria changed since start; record an Exceptions line dated on or after started"))
    span, budget = deadline_span(m), parse_budget(m.value("budget"))
    if span is not None and budget is not None and span > budget:
        reasons.append((m.line_of("deadline"), "deadline-extended",
                        "deadline is later than started + budget; record an Exceptions line dated on or after started"))
    if reasons and not any(dated_since(line.text, started) for line in m.entries("Exceptions")):
        for line_no, rule, message in reasons:
            add(line_no, rule, message)


def dated_since(text: str, started: date) -> bool:
    match = EXCEPTION_ITEM.match(text)
    when = parse_date(match.group(1)) if match else None
    return when is not None and when >= started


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


def check_placement(scopes: Dict[int, List[ScopeItem]], deferrals: Dict[int, List[Deferral]],
                    tails: Dict[str, List[Tuple[int, str]]], analysis: Dict[str, int],
                    add_analysis: Add, add_roadmap: Add) -> None:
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
    for feature, line_no in analysis.items():
        spots = places.get(feature, [])
        if not spots:
            add_analysis(line_no, "feature-placement", f"{feature} is in no Scope, Later or Never of the roadmap")
        for extra_line, where in spots[1:]:
            add_roadmap(extra_line, "feature-placement", f"{feature} is placed again in {where}; once is allowed")
    for items in deferrals.values():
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


def lint_texts(analysis_text: str, roadmap_text: str, analysis_name: str, roadmap_name: str) -> List[Finding]:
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
    scopes: Dict[int, List[ScopeItem]] = {}
    deferrals: Dict[int, List[Deferral]] = {}
    for index, m in enumerate(rm.milestones, 1):
        if not MILESTONE_HEADING.match(m.head.text):
            add_r(m.head.no, "milestone-heading", "a milestone heading is '## M<n> <name>: <goal>'")
        if m.num != index:
            add_r(m.head.no, "milestone-id", f"milestone ids run M1, M2, ... in file order; expected M{index}, found {m.id}")
        check_milestone_sections(m, add_r)
        check_fields(m, add_r)
        check_values(m, add_r)
        items = check_scope(m, add_r)
        scopes[m.num] = items
        deferrals[m.num] = check_deferred(m, rm.milestones, add_r)
        check_criteria(m, sum(1 for item in items if not item.nice), add_r)
        check_risks_exceptions(m, add_r)
        check_freeze(m, add_r)
    tails = check_tails(rm, add_r)
    check_placement(scopes, deferrals, tails, features, add_a, add_r)
    order = {analysis_name: 0, roadmap_name: 1}
    return sorted(findings, key=lambda f: (order[f.file], f.line))


def start_text(text: str, milestone_id: str, today: date) -> str:
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    if target.value("status") != "planned":
        raise Refusal(f"{milestone_id} is {target.value('status')}, only a planned milestone starts")
    unfinished = next((m for m in rm.milestones if m.num < target.num and m.value("status") != "shipped"), None)
    if unfinished is not None:
        raise Refusal(f"{unfinished.id} is not shipped yet")
    deadline = (today + timedelta(days=parse_budget(target.value("budget")) or 0)).isoformat()
    criteria = criteria_hash([line.text for line in target.entries("Release criteria")])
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
    raw = text.split("\n")
    for line_no, content in changes.items():
        raw[line_no - 1] = content + ("\r" if raw[line_no - 1].endswith("\r") else "")
    return "\n".join(raw)


def status_info(text: str, track: str, today: date, tag: Callable[[str], Optional[str]]) -> Dict[str, Any]:
    rm = parse_roadmap(text)
    current = first_open(rm.milestones)
    if current is None:
        raise Refusal("every milestone is shipped")
    items, _ = parse_scope(current.entries("Scope"))
    boxes = [CRITERION_BOX.match(line.text) for line in current.entries("Release criteria")]
    started, deadline = parse_date(current.value("started")), parse_date(current.value("deadline"))
    ready_since = rm.front.get("ready-since", (Line(0, ""), ""))[1] if rm.front else ""
    return {
        "track": track,
        "current": current.id,
        "name": current.name,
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
    return (f"{info['current']} {info['name']}: {info['status']}, {when}, "
            f"{must} {plural(must, 'must-have', 'must-haves')} and {crit} {plural(crit, 'criterion', 'criteria')} open")


def newest_tag_after(listing: str, started: str) -> Optional[str]:
    first = listing.strip().split("\n")[0]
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
    for name in ("lint", "status", "start"):
        sub = commands.add_parser(name)
        sub.add_argument("dir")
        if name == "start":
            sub.add_argument("milestone")
        sub.add_argument("--track", default="main")
        if name != "lint":
            sub.add_argument("--today", type=iso_date, default=None)
        if name == "status":
            sub.add_argument("--json", action="store_true")
    return parser


def run_lint(args: argparse.Namespace) -> int:
    analysis_path = os.path.join(args.dir, "analysis.md")
    roadmap_path = os.path.join(args.dir, roadmap_name(args.track))
    findings = lint_texts(read_file(analysis_path), read_file(roadmap_path), analysis_path, roadmap_path)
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
    findings = lint_texts(read_file(analysis_path), text, analysis_path, roadmap_path)
    if findings:
        for finding in findings:
            print(f"{finding.file}:{finding.line}: {finding.rule}: {finding.message}")
        raise Refusal("lint is not clean; nothing was written")
    updated = start_text(text, args.milestone, args.today or date.today())
    with open(roadmap_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    return 0


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return {"lint": run_lint, "status": run_status, "start": run_start}[args.command](args)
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
    ("status-value", "- status: planned\n- released-as:\n- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: M1",
     "- status: paused\n- released-as:\n- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: M1", "r", False),
    ("status-order", "- status: planned\n- released-as:\n- budget: 10d\n- started:\n- deadline:\n- criteria-hash:\n- depends: M1",
     "- status: shipped\n- released-as: 1.0.0\n- budget: 10d\n- started: 2026-12-01\n- deadline: 2026-12-11\n- criteria-hash: 00000000\n- depends: M1", "r", False),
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
    ("deadline-extended", "- deadline: 2026-12-24", "- deadline: 2026-12-26", "r", True),
    ("tail-missing", "\n## Never\n- F-03 Three: no one asked\n", "\n", "r", False),
    ("tail-form", "- F-03 Three: no one asked\n", "- F-03 Three\n", "r", False),
    ("feature-placement", "- [ ] F-01 One\n", "", "r", False),
    ("feature-placement", "## Later\n- none", "## Later\n- F-01 One", "r", False),
    ("feature-unknown", "## Later\n- none", "## Later\n- F-99 Ghost", "r", False),
]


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
    excused = extension.replace("### Exceptions\n", "### Exceptions\n- 2026-12-20 one extension: the vendor is late\n", 1)
    check("extension without a line", rules(ANALYSIS, extension), ["deadline-extended"])
    check("extension with a dated line", rules(ANALYSIS, excused), [])
    stale = excused.replace("- 2026-12-20", "- 2026-12-01")
    check("exception dated before started", rules(ANALYSIS, stale), ["deadline-extended"])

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

    before, after = ROADMAP.split("\n"), started.split("\n")
    changed = sorted(new for old, new in zip(before, after) if old != new)
    check("start rewrites only its lines", changed, sorted([
        "- status: active", "- started: 2026-12-14", "- deadline: 2026-12-24", "- criteria-hash: 6ba3f674", "deadline: 2026-12-24",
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
    check("status human line", format_status(info), "M1 Core: active, 7 days left, 1 must-have and 2 criteria open")
    planned = status_info(ROADMAP, "main", TODAY, lambda since: None)
    check("status planned", (planned["days_left"], planned["frozen"], planned["started"]), (None, False, None))
    check("status planned human line", format_status(planned), "M1 Core: planned, not started, 1 must-have and 2 criteria open")
    done = started.replace("- [ ] F-01 One", "- [x] F-01 One").replace("- [ ] It works", "- [x] It works")
    check("status ticked", status_info(done, "main", TODAY, lambda since: None)["scope"]["must_done"], 1)
    check("status overdue", format_status(status_info(started, "main", date(2026, 12, 26), lambda since: None)).split(", ")[1], "2 days overdue")
    check("status tag", status_info(started, "main", TODAY, lambda since: "5.6.0")["tag_after_start"], "5.6.0")

    check("tag after started", newest_tag_after("5.6.0 2026-12-15\n5.5.0 2026-12-01\n", "2026-12-14"), "5.6.0")
    check("tag on the start day", newest_tag_after("5.6.0 2026-12-14\n", "2026-12-14"), None)
    check("no tags", newest_tag_after("", "2026-12-14"), None)

    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (("analysis.md", ANALYSIS), ("roadmap.md", ROADMAP), ("roadmap-ios.md", ROADMAP)):
            with open(os.path.join(tmp, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        check("cli lint clean", run(["lint", tmp]), (0, ""))
        check("cli lint track", run(["lint", tmp, "--track", "ios"]), (0, ""))
        check("cli lint missing track", run(["lint", tmp, "--track", "web"])[0], 2)
        check("cli lint missing dir", run(["lint", os.path.join(tmp, "nope")])[0], 2)
        check("cli bad date", run(["status", tmp, "--today", "soon"])[0], 2)
        check("cli start refuses", run(["start", tmp, "M2", "--today", "2026-12-14"])[0], 1)
        check("cli start", run(["start", tmp, "M1", "--today", "2026-12-14"]), (0, ""))
        code, out = run(["status", tmp, "--json", "--today", "2026-12-17"])
        check("cli status json", (code, json.loads(out)["days_left"]), (0, 7))
        check("cli status human", run(["status", tmp, "--today", "2026-12-17"]),
              (0, "M1 Core: active, 7 days left, 1 must-have and 2 criteria open\n"))
        with open(os.path.join(tmp, "roadmap.md"), encoding="utf-8", newline="") as handle:
            check("cli start wrote the file", handle.read(), started)
        check("cli start twice", run(["start", tmp, "M1"])[0], 1)

    for failure in failures:
        print(failure)
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

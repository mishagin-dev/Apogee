"""Constants, exceptions, line and block records, and the parsing of the roadmap text; what every
other module builds on."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple


FIELD_ORDER = ("status", "target", "released-as", "budget", "started", "deadline", "criteria-hash", "depends")
THROUGH = "planned-through"  # frontmatter, optional: the last milestone the approved plan covers
BUILT = "built"  # one more field, last, written by `roadmap.py done`: the commit the milestone was built at
STATUSES = ("planned", "active", "ready", "done", "shipped", "dropped")
FINISHED = ("done", "shipped", "dropped")  # no work lands there any more; `done` still waits for a release
LINK_KINDS = ("milestones", "items", "steps")
AS_IS_VALUES = ("shipped", "working-unreleased", "half-built", "planned", "broken")
MODES = ("new", "adopt")
MILESTONE_SECTIONS = ("Scope", "Deferred", "Release criteria", "Risks", "Exceptions")
TAIL_SECTIONS = ("Later", "Never")
ESTIMATE = "Estimate"  # one more section, optional, last in a milestone
ESTIMATE_KEYS = ("agents", "owner", "waiting", "developer", "basis")
REVISABLE = ESTIMATE_KEYS[:4]
ACTUAL_STATUSES = ("active", "ready", "done", "shipped")
MUST_MAX = 5
CRITERIA_MIN, CRITERIA_MAX = 2, 7
BUDGET_MAX = 42
EXTENSION_NUM, EXTENSION_DEN = 5, 4

ITEM_ID = r"[FT]-\d{2,}"
CHECKBOX = r"- \[([ x])\] "
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HASH_RE = re.compile(r"^(?:[0-9a-f]{8}){1,2}$")
COMMIT_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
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
BASIS_RE = re.compile(r"^(?:measured|similar|calculated):\s*\S")
REVISION_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (.+?): (\S.*)$")
REVISION_SPLIT = re.compile(rf", (?=(?:{'|'.join(REVISABLE)}) )")  # a comma inside `waiting` stays in it
ACTUAL_SPAN = r"[^\s;][^;]*"
ACTUAL_WHY = r"\S.*"
ACTUAL_RE = re.compile(rf"^agents (?P<agents>[^\s,]+), (?P<span>{ACTUAL_SPAN}); "
                       rf"(?:developer (?P<developer>[^\s;]+); )?why: (?P<why>{ACTUAL_WHY})$")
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
    sections: Dict[str, Block]  # of two sections with one title, the last
    parts: List[Block]  # every `###` section, in file order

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

    def estimate_lines(self) -> List[Tuple[Line, str, str]]:
        """The `- key: value` lines of the Estimate section; lint reports the lines of another shape."""
        found: List[Tuple[Line, str, str]] = []
        for line in self.entries(ESTIMATE):
            match = FIELD_RE.match(line.text)
            if match:
                found.append((line, match.group(1), match.group(2).strip()))
        return found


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


def is_amount(value: str, unit: str) -> bool:
    """`<n>u`, `<n>-<m>u` with n < m, or `<1u`, in whole units."""
    if value == f"<1{unit}":
        return True
    match = re.fullmatch(rf"([1-9]\d*)(?:-([1-9]\d*))?{unit}", value)
    return match is not None and (match.group(2) is None or int(match.group(1)) < int(match.group(2)))


def estimate_problem(key: str, value: str) -> Optional[str]:
    """What is wrong with the value of one of the five estimate lines, None when nothing is."""
    if key in ("agents", "owner") and not is_amount(value, "h"):
        return (f"{key} is whole hours, '<n>h', '<n>-<m>h' (n < m) or '<1h', not {value!r}: no minutes and no "
                "decimals, that precision does not exist")
    if key == "developer" and not is_amount(value, "d"):
        return f"developer is whole person-days, '<n>d', '<n>-<m>d' (n < m) or '<1d', not {value!r}"
    if key == "waiting" and not value:
        return "waiting is 'none' or who or what is waited for, ending with ', <n>d' or ', <n>-<m>d' when the term is known"
    if key == "basis" and not BASIS_RE.match(value):
        return "basis starts with 'measured:', 'similar:' or 'calculated:', then what the estimate rests on"
    return None


class Revision(NamedTuple):
    date: str
    changes: List[Tuple[str, str]]
    reason: str


def parse_revision(value: str) -> Revision:
    """The value of a `revised` line; ValueError carries what is wrong with it."""
    shape = (f"a revised line is '<YYYY-MM-DD> <key> <value>[, <key> <value>...]: <reason>', the keys being "
             f"{', '.join(REVISABLE)}")
    match = REVISION_RE.match(value)
    if not match or parse_date(match.group(1)) is None:
        raise ValueError(shape)
    changes: Dict[str, str] = {}
    for part in REVISION_SPLIT.split(match.group(2)):
        key, _, amount = part.partition(" ")
        if key not in REVISABLE or key in changes:
            raise ValueError(shape)
        problem = estimate_problem(key, amount.strip())
        if problem:
            raise ValueError(problem)
        changes[key] = amount.strip()
    return Revision(match.group(1), list(changes.items()), match.group(3))


def actual_parts_problem(agents: str, span: str, developer: Optional[str], why: str) -> Optional[str]:
    """What is wrong with the parts of an `actual` line, None when nothing is."""
    return (estimate_problem("agents", agents)
            or (None if developer is None else estimate_problem("developer", developer))
            or (None if re.fullmatch(ACTUAL_SPAN, span) else "--span is a text '<start -> end>' with no ';'")
            or (None if re.fullmatch(ACTUAL_WHY, why) else
                "--why says why the fact differs from the estimate, or that it does not"))


def actual_problem(value: str) -> Optional[str]:
    """What is wrong with the value of an `actual` line, None when nothing is."""
    match = ACTUAL_RE.match(value)
    if not match:
        return ("an actual line is 'agents <hours>, <start -> end>; developer <days>; why: <text>', the developer part "
                "optional and no ';' in the span")
    return actual_parts_problem(**match.groupdict())


def plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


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
    return Milestone(block.head, number, name, fields, stray, sections, parts)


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


def tail_entries(rm: Roadmap) -> Iterator[Tuple[str, Line, Optional[str]]]:
    """Each entry line of the tail sections present, in `TAIL_SECTIONS` order: the section's name,
    the line, and its item id, None when the line is not '- <id> <text>' (`- none` included)."""
    for name in TAIL_SECTIONS:
        block = rm.tails.get(name)
        for line in block.entries() if block else []:
            match = TAIL_ITEM.match(line.text)
            yield name, line, match.group(1) if match else None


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


def replace_lines(text: str, changes: Dict[int, str]) -> str:
    """Rewrite whole lines by number, keeping each line's CR and every other byte."""
    raw = text.split("\n")
    for line_no, content in changes.items():
        raw[line_no - 1] = content + ("\r" if raw[line_no - 1].endswith("\r") else "")
    return "\n".join(raw)


def splice_lines(text: str, first: int, last: int, content: List[str]) -> str:
    """Replace the lines `first` to `last`, by number, with `content`, in the line ending of line `last`."""
    raw = text.split("\n")
    ending = "\r" if raw[last - 1].endswith("\r") else ""
    raw[first - 1:last] = [line + ending for line in content]
    return "\n".join(raw)


def milestone_label(info: Dict[str, Any]) -> str:
    target = f" {info['target']}" if info.get("target") else ""
    return f"{info['current']}{target} {info['name']}"


def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")


def roadmap_name(track: str) -> str:
    return "roadmap.md" if track == "main" else f"roadmap-{track}.md"

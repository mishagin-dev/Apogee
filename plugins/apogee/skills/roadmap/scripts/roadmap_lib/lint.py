"""The lint rules, the criteria freeze hash, the status reading and the rewrites of the roadmap text
(start, except, done, through, estimate, actual)."""

from __future__ import annotations

import hashlib
import math
from datetime import date, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .model import (
    ACTUAL_STATUSES, AS_IS, AS_IS_VALUES, BACKTICKED, BUDGET_MAX, BUILT, CHECKBOX_PREFIX, CMD_BODY, COMMIT_RE,
    CRITERIA_MAX, CRITERIA_MIN, CRITERION, CRITERION_BOX, ESTIMATE, ESTIMATE_KEYS, EXCEPTION_ITEM, EXTENSION_DEN,
    EXTENSION_NUM, FEATURE_LINE, FIELD_ORDER, FIELD_RE, FINISHED, HASH_RE, KEYWORD, MANUAL_BODY, MILESTONE_HEADING,
    MILESTONE_REF, MILESTONE_SECTIONS, MODES, MUST_MAX, NEVER_REASON, REVISABLE, RISK_ITEM, STATUSES,
    TAG_VERSION, TAIL_SECTIONS, THROUGH, Add, Deferral, Finding, Line, Milestone, Refusal,
    Revision, Roadmap, ScopeItem, actual_problem, estimate_problem, first_open, milestone_label, parse_budget, parse_date,
    parse_deferred, parse_revision, parse_roadmap, parse_scope, parse_version, plural, replace_lines,
    splice_lines, split_blocks, split_lines, tail_entries, waiting_term,
)
from .codes import NO_CONTEXT, Context, check_titles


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
    line, value = rm.front.get(THROUGH, (Line(1, ""), ""))
    if value and value not in {m.id for m in rm.milestones}:
        add(line.no, "frontmatter-planned-through", f"{THROUGH} names a milestone of this file, written by 'roadmap.py through'")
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
                f"{m.id} is {status} but {blocker.id} before it is not done, shipped or dropped")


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
    if keys not in (list(FIELD_ORDER), [*FIELD_ORDER, BUILT]):
        add(m.head.no, "fields", f"fields must be {', '.join(FIELD_ORDER)} in this order, found {', '.join(keys) or 'none'}")


def check_values(m: Milestone, add: Add) -> None:
    status = m.value("status")
    if status in STATUSES:
        released = m.value("released-as")
        if (status == "shipped") != bool(released):
            add(m.line_of("released-as"), "released-as", "released-as is set if and only if the milestone is shipped")
        built = m.value(BUILT)
        if (status == "done" and not built) or (built and (status not in FINISHED or not COMMIT_RE.match(built))):
            add(m.line_of(BUILT), "built", "built is the full commit hash 'roadmap.py done' writes when a milestone is "
                "done; a milestone still planned or in work has none")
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
    if status in ("done", "shipped"):
        for item in items:
            if not item.nice and not item.done:
                add(item.line, "shipped-open",
                    f"{item.id} is an unticked must-have of a {status} milestone: move it to a later milestone "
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


def check_estimate(m: Milestone, add: Add) -> None:
    """The optional Estimate section; it is in neither half of the criteria hash."""
    def report(line: int, message: str) -> None:
        add(line, "estimate", message)

    # A mistyped heading would hide the estimate in silence; other unknown sections stay ignored.
    for part in m.parts:
        title = part.title("### ")
        if title != ESTIMATE and title.lower().rstrip(":") in ("estimate", "estimates", "estimation"):
            report(part.head.no, f"the section is '### {ESTIMATE}'")
    for part in [part for part in m.parts if part.title("### ") == ESTIMATE][1:]:
        report(part.head.no, f"a milestone has one '### {ESTIMATE}' section")
    block = m.sections.get(ESTIMATE)
    if block is None:
        return
    head = block.head.no
    if any(other.head.no > head for other in m.sections.values()):
        report(head, "### Estimate is the last section of its milestone")
    if not block.entries():
        report(head, "the section is empty: write the estimate with roadmap.py estimate, or remove the heading")
        return
    for line in block.entries():
        if not FIELD_RE.match(line.text):
            report(line.no, "an estimate line is '- <key>: <value>'")
    lines = m.estimate_lines()
    keys = [key for _, key, _ in lines]
    later = keys[len(ESTIMATE_KEYS):]
    if later[-1:] == ["actual"]:
        later = later[:-1]
    if keys[:len(ESTIMATE_KEYS)] != list(ESTIMATE_KEYS) or any(key != "revised" for key in later):
        report(head, f"the lines are {', '.join(ESTIMATE_KEYS)}, once each and in this order, then any revised lines, "
                     f"then at most one actual line; found {', '.join(keys) or 'none'}")
    for line, key, value in lines:
        problem: Optional[str] = None
        if key in ESTIMATE_KEYS:
            problem = estimate_problem(key, value)
        elif key == "revised":
            try:
                parse_revision(value)
            except ValueError as error:
                problem = str(error)
        elif key == "actual":
            problem = actual_problem(value)
            status = m.value("status")
            # One dropped after its start keeps the line as history, like its dates.
            if status not in ACTUAL_STATUSES and not (status == "dropped" and m.value("started")):
                report(line.no, f"an actual line belongs to a milestone that is {', '.join(ACTUAL_STATUSES)}, "
                                f"or dropped after its start, not {status}")
        if problem:
            report(line.no, problem)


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
        if rm.tails.get(name) is None:
            add(1, "tail-missing", f"the roadmap ends with a '## {name}' section, '- none' when empty")
        else:
            placed[name] = []
    for name, line, item_id in tail_entries(rm):
        if line.text.strip() == "- none":
            continue
        if item_id is None or (name == "Never" and not NEVER_REASON.search(line.text)):
            add(line.no, "tail-form", "a Later line is '- <id> <text>', a Never line '- <id> <text>: <reason>'")
        if item_id is not None:
            placed[name].append((line.no, item_id))
    return placed


def placed_ids(rm: Roadmap) -> List[str]:
    """Every id a roadmap places: in a Scope, in Later or in Never. A Deferred line is a pointer."""
    ids: List[str] = []
    for m in rm.milestones:
        ids += [item.id for item in parse_scope(m.entries("Scope"))[0]]
    ids += [item_id for _, _, item_id in tail_entries(rm) if item_id is not None]
    return ids


def check_placement(scopes: Dict[int, List[ScopeItem]], deferrals: Dict[int, List[Deferral]],
                    tails: Dict[str, List[Tuple[int, str]]], analysis: Dict[str, int],
                    add_analysis: Add, add_roadmap: Add, elsewhere: Optional[List[str]] = None,
                    history: Iterable[int] = ()) -> None:
    """A feature is placed once across all the tracks of the directory: `elsewhere` lists what the
    other tracks place. A Deferred line of a milestone in `history` (done, shipped or dropped) is not checked."""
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
               ctx: Context = NO_CONTEXT, siblings: Iterable[str] = ()) -> List[Finding]:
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
        if m.value("status") in FINISHED:
            history.append(m.num)
        scopes[m.num] = items
        deferrals[m.num] = check_deferred(m, rm.milestones, add_r)
        check_criteria(m, sum(1 for item in items if not item.nice), add_r)
        check_risks_exceptions(m, add_r)
        check_estimate(m, add_r)
        check_freeze(m, add_r)
    check_titles(rm.milestones, add_r, ctx)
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
        raise Refusal(f"{unfinished.id} is not done, shipped or dropped yet")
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


def estimate_text(text: str, milestone_id: str, values: Dict[str, Optional[str]], revise: Optional[str],
                  today: date) -> Tuple[str, str]:
    """Writes the estimate of a planned milestone, or of a started one that has none. A started one keeps
    its first five lines, so the fact has something to be compared with, and takes a dated `revised` line."""
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    status = target.value("status")
    if status in FINISHED:
        raise Refusal(f"{milestone_id} is {status}: the estimate of a finished milestone does not change")
    given = {key: value.strip() for key, value in values.items() if value is not None}
    for key, value in {**given, "reason": revise or ""}.items():
        if "\n" in value or "\r" in value:
            raise Refusal(f"{key} is one line")
    for key, value in given.items():
        problem = estimate_problem(key, value)
        if problem:
            raise Refusal(problem)
    block = target.sections.get(ESTIMATE)
    entries = block.entries() if block else []
    newline = "\r\n" if "\r\n" in text else "\n"
    if revise is None:
        if status != "planned" and entries:
            raise Refusal(f"{milestone_id} is {status}: change its estimate with --revise \"<reason>\"")
        missing = [f"--{key}" for key in ESTIMATE_KEYS if key not in given]
        if missing:
            raise Refusal(f"an estimate needs all five values; missing {', '.join(missing)}")
        section = [f"### {ESTIMATE}", *(f"- {key}: {given[key]}" for key in ESTIMATE_KEYS)]
        message = f"estimated {milestone_id}"
        if block is not None:
            last = entries[-1].no if entries else block.head.no
            return splice_lines(text, block.head.no, last, section), message
        parts = target.sections.values()
        end = max([target.head, *(part.head for part in parts), *(line for part in parts for line in part.entries())])
        return splice_lines(text, end.no, end.no, [end.text, "", *section]), message
    if status == "planned":
        raise Refusal(f"{milestone_id} is planned: write its estimate without --revise")
    if not entries:
        raise Refusal(f"{milestone_id} has no estimate to revise")
    if "basis" in given:
        raise Refusal("a revision changes " + ", ".join(REVISABLE) + "; the basis stays as first written")
    changes = [(key, given[key]) for key in REVISABLE if key in given]
    reason = revise.strip()
    if not changes or not reason:
        raise Refusal("a revision needs a reason and at least one of " + ", ".join(f"--{key}" for key in REVISABLE))
    value = f"{today.isoformat()} {', '.join(f'{key} {amount}' for key, amount in changes)}: {reason}"
    try:
        read = parse_revision(value)
    except ValueError:
        read = None
    if read is None or read.changes != changes or read.reason != reason:
        raise Refusal("this revision would not read back as written: a revised waiting text holds no ': ' and no "
                      "', <key> '")
    revised = f"- revised: {value}"
    actual = next((line for line, key, _ in target.estimate_lines() if key == "actual"), None)
    if actual is not None:
        return replace_lines(text, {actual.no: f"{revised}{newline}{actual.text}"}), f"revised {milestone_id}"
    end = entries[-1]
    return replace_lines(text, {end.no: f"{end.text}{newline}{revised}"}), f"revised {milestone_id}"


def actual_text(text: str, milestone_id: str, agents: str, span: str, developer: Optional[str],
                why: str) -> Tuple[str, str]:
    """Writes or replaces the `actual` line, the last of the Estimate section."""
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    status = target.value("status")
    if status not in ACTUAL_STATUSES:
        raise Refusal(f"{milestone_id} is {status}: only a milestone that is {', '.join(ACTUAL_STATUSES)} has a fact")
    entries = target.entries(ESTIMATE)
    if not entries:
        raise Refusal(f"{milestone_id} has no estimate: nothing to compare with; record an estimate first")
    agents, span, why = agents.strip(), span.strip(), why.strip()
    developer = developer.strip() if developer is not None else None
    for key, part in (("agents", agents), ("span", span), ("developer", developer or ""), ("why", why)):
        if "\n" in part or "\r" in part:
            raise Refusal(f"{key} is one line")
    problem = estimate_problem("agents", agents) or (
        estimate_problem("developer", developer) if developer is not None else None)
    if problem:
        raise Refusal(problem)
    if not span or ";" in span:
        raise Refusal("--span is a text '<start -> end>' with no ';'")
    if not why:
        raise Refusal("--why says why the fact differs from the estimate, or that it does not")
    days = f"developer {developer}; " if developer is not None else ""
    content = f"- actual: agents {agents}, {span}; {days}why: {why}"
    message = f"recorded the actual of {milestone_id}"
    existing = next((line for line, key, _ in target.estimate_lines() if key == "actual"), None)
    if existing is not None:
        return replace_lines(text, {existing.no: content}), message
    newline = "\r\n" if "\r\n" in text else "\n"
    end = entries[-1]
    return replace_lines(text, {end.no: f"{end.text}{newline}{content}"}), message


def readable_revisions(values: List[str]) -> List[Revision]:
    """The `revised` values that parse, in file order; lint reports the others, status only reads."""
    found: List[Revision] = []
    for value in values:
        try:
            found.append(parse_revision(value))
        except ValueError:
            continue
    return found


def estimate_info(m: Milestone) -> Optional[Dict[str, Any]]:
    """The Estimate section for `status`; None without one, or with one that lacks any of its five lines."""
    lines = m.estimate_lines()
    first = {key: value for _, key, value in lines if key in ESTIMATE_KEYS}
    if len(first) < len(ESTIMATE_KEYS):
        return None
    revised = [value for _, key, value in lines if key == "revised"]
    in_force = {key: first[key] for key in REVISABLE}
    for revision in readable_revisions(revised):
        in_force.update(revision.changes)
    return {
        "agents": first["agents"],
        "owner": first["owner"],
        "waiting": first["waiting"],
        "waiting_days": waiting_term(first["waiting"]),
        "developer": first["developer"],
        "basis": first["basis"],
        "revised": revised,
        "actual": next((value for _, key, value in lines if key == "actual"), None),
        "in_force": {**in_force, "waiting_days": waiting_term(in_force["waiting"])},
    }


def estimate_missing_note(text: str, milestone_id: str) -> Optional[str]:
    """What `start` says about a milestone it started with no Estimate section."""
    target = next((m for m in parse_roadmap(text).milestones if m.id == milestone_id), None)
    if target is None or ESTIMATE in target.sections:
        return None
    return f"note: {milestone_id} has no estimate: its budget of {target.value('budget')} rests on nothing recorded"


def done_text(text: str, milestone_id: str, commit: str) -> Tuple[str, List[str]]:
    """Marks a milestone built without a release: the new text, and the `manual:` criteria nobody
    performed yet, which wait for the owner. A must-have or a `cmd:` criterion left open refuses."""
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    if target.value("status") not in ("active", "ready"):
        raise Refusal(f"{milestone_id} is {target.value('status')}; only a milestone in work is closed")
    if rm.front is None or any(key not in rm.front for key in ("current", "deadline", "ready-since")):
        raise Refusal("the frontmatter needs current, deadline and ready-since lines")
    still_open = [f"{item.id} {item.text}" for item in parse_scope(target.entries("Scope"))[0] if not item.nice and not item.done]
    unticked = open_criteria(target)
    still_open += [line for line, kind in unticked if kind == "cmd"]
    if still_open:
        raise Refusal("\n".join([f"{milestone_id} is not built yet; open:", *still_open]))
    following = next((m for m in rm.milestones if m is not target and m.value("status") not in FINISHED), None)
    last = target.fields[-1][0]
    newline = "\r\n" if "\r\n" in text else "\n"
    return replace_lines(text, {
        target.line_of("status"): "- status: done",
        last.no: f"{last.text}{newline}- {BUILT}: {commit}",
        rm.front["current"][0].no: f"current: {following.id}" if following else "current:",
        rm.front["deadline"][0].no: "deadline:",
        rm.front["ready-since"][0].no: "ready-since:",
    }), [line for line, _ in unticked]


def open_criteria(m: Milestone) -> List[Tuple[str, str]]:
    """The unticked criteria, each without its checkbox, and its kind: `cmd` or `manual`."""
    found: List[Tuple[str, str]] = []
    for line in m.entries("Release criteria"):
        match = CRITERION.match(line.text)
        if match and match.group(1) == " ":
            found.append((CHECKBOX_PREFIX.sub("", line.text), match.group(2)))
    return found


def built_milestones(milestones: List[Milestone], release_of: Callable[[str], Optional[str]]) -> List[Dict[str, Any]]:
    """The milestones done and not recorded as shipped, each with the release that already holds it, if any."""
    return [{"id": m.id, "name": m.name, "target": m.value("target") or None, "commit": m.value(BUILT),
             "unverified": [line for line, _ in open_criteria(m)], "released_in": release_of(m.value(BUILT)),
             "estimate": estimate_info(m)}
            for m in milestones if m.value("status") == "done"]


def through_text(text: str, milestone_id: str) -> str:
    """Records the last milestone the approved plan covers: a run closes and starts no other."""
    rm = parse_roadmap(text)
    target = next((m for m in rm.milestones if m.id == milestone_id), None)
    if target is None:
        raise Refusal(f"there is no milestone {milestone_id}")
    if target.value("status") in FINISHED:
        raise Refusal(f"{milestone_id} is {target.value('status')}: a plan covers milestones not finished")
    if rm.front is None or "ready-since" not in rm.front:
        raise Refusal("the frontmatter needs a ready-since line")
    content = f"{THROUGH}: {milestone_id}"
    if THROUGH in rm.front:
        return replace_lines(text, {rm.front[THROUGH][0].no: content})
    last = rm.front["ready-since"][0]
    newline = "\r\n" if "\r\n" in text else "\n"
    return replace_lines(text, {last.no: f"{last.text}{newline}{content}"})


def unclaimed_tag(tag: Optional[str], current: Optional[Milestone], milestones: List[Milestone],
                  release_of: Callable[[str], Optional[str]]) -> Optional[str]:
    """`tag`, unless it is the release of an earlier milestone, which may go out while the current
    one is in work. A `ready` milestone is offered it anyway: one release may hold both."""
    if current is not None and current.value("status") == "ready":
        return tag
    claimed = {m.value("released-as") for m in milestones} | {b["released_in"] for b in built_milestones(milestones, release_of)}
    return None if tag in claimed else tag


def status_info(text: str, track: str, today: date, tag: Callable[[str], Optional[str]],
                release_of: Callable[[str], Optional[str]] = lambda commit: None) -> Dict[str, Any]:
    rm = parse_roadmap(text)
    current = first_open(rm.milestones)
    built = built_milestones(rm.milestones, release_of)
    if current is None:
        if not built:
            raise Refusal("every milestone is shipped or dropped")
        return {"track": track, "current": None, "name": None, "target": None, "status": None, "estimate": None,
                "built": built}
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
        "estimate": estimate_info(current),
        "tag_after_start": unclaimed_tag(tag(started.isoformat()), current, rm.milestones, release_of) if started else None,
        "built": built,
    }


def format_estimate(estimate: Optional[Dict[str, Any]]) -> List[str]:
    """The first estimate, which the actual is compared with, then what the revisions changed and the
    actual; nothing for a milestone without an estimate."""
    if estimate is None:
        return []
    values = ", ".join(f"{key} {estimate[key]}" for key in REVISABLE)
    lines = [f"  estimate: {values} ({estimate['basis'].partition(':')[0]})"]
    revisions = readable_revisions(estimate["revised"])
    if revisions:
        changed = {key for revision in revisions for key, _ in revision.changes}
        now = ", ".join(f"{key} {estimate['in_force'][key]}" for key in REVISABLE if key in changed)
        lines.append(f"  revised: {now} ({revisions[-1].date}: {revisions[-1].reason})")
    if estimate["actual"]:
        lines.append(f"  actual: {estimate['actual']}")
    return lines


def format_built(entry: Dict[str, Any]) -> str:
    label = milestone_label({**entry, "current": entry["id"]})
    estimate = format_estimate(entry["estimate"])
    if entry["released_in"]:
        return "\n".join([f"{label}: done, released in {entry['released_in']}, not recorded yet", *estimate])
    count = len(entry["unverified"])
    left = f", {count} {plural(count, 'criterion', 'criteria')} to verify by hand:" if count else ""
    return "\n".join([f"{label}: done, not released{left}", *(f"  {line}" for line in entry["unverified"]), *estimate])


def format_status(info: Dict[str, Any]) -> str:
    current = [format_current(info), *format_estimate(info["estimate"])] if info["current"] else ["no milestone in work"]
    return "\n".join([*current, *map(format_built, info["built"])])


def format_current(info: Dict[str, Any]) -> str:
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

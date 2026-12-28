"""The fixtures and checks behind `roadmap.py --test`; run_self_test, which drives the CLI, stays in
roadmap.py."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

from .model import InputError, Refusal, parse_roadmap
from .codes import (
    NO_CONTEXT, BrKnown, advice, classify, load_terms, make_context, refused, title_problems, tokens,
    tracker_ids,
)
from .lint import (
    actual_text, criterion_ok, current_freeze, done_text, estimate_text, format_status, lint_texts, start_text,
    status_info,
)
from .links import (
    Br, Git, Item, Project, audit_info, branch_items, closed, epics_by_item, format_audit,
    format_ready, format_scope, item_of_branch, item_of_epic, item_of_label, link, ready_info,
    scope_info, tick, with_open_branches,
)
from .tracker import (
    beads_text, bind_apply, bind_plan, check_bodies, dependencies, format_pull, has_heading,
    inputs_fingerprint, item_state, pull_diff, record_results, script_of, set_linear, set_youtrack,
    stale_ops, sync_plan,
)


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


ESTIMATE_VALUES: Dict[str, Optional[str]] = {
    "agents": "2-4h", "owner": "1-2h", "waiting": "store review, 1-3d", "developer": "6-12d",
    "basis": "similar: the two earlier milestones of this project",
}
ESTIMATE_SECTION = "### Estimate\n" + "".join(f"- {key}: {value}\n" for key, value in ESTIMATE_VALUES.items())
ACTUAL_LINE = "- actual: agents 3h, 2026-12-20 10:00 -> 13:05; developer 8-10d; why: the review found one defect\n"


def self_test_estimate(run: Callable[[List[str]], Tuple[int, str]],
                       check: Callable[[str, object, object], None]) -> None:
    """The Estimate section: its lint rule, the two commands that write it, status and the start note."""
    def rules(roadmap: str) -> List[str]:
        return [f.rule for f in lint_texts(ANALYSIS, roadmap, "analysis.md", "roadmap.md")]

    def refusal(action: Callable[[], object]) -> str:
        try:
            action()
        except Refusal as exc:
            return str(exc)
        return ""

    def with_section(roadmap: str, section: str = ESTIMATE_SECTION) -> str:
        return roadmap.replace("### Exceptions\n\n## M2", f"### Exceptions\n\n{section}\n## M2", 1)

    started = start_text(ROADMAP, "M1", TODAY)
    planned, active = with_section(ROADMAP), with_section(started)
    check("a section of five lines lints clean, planned and started", (rules(planned), rules(active)), ([], []))
    check("the section is in neither half of the criteria hash", start_text(planned, "M1", TODAY), active)

    def changed(old: str, new: str, base: str = active) -> bool:
        assert old in base, old
        return "estimate" in rules(base.replace(old, new, 1))

    check("an empty section", rules(with_section(ROADMAP, "### Estimate\n")), ["estimate"])
    check("the section is last", rules(ROADMAP.replace("### Exceptions\n", ESTIMATE_SECTION + "\n### Exceptions\n", 1)),
          ["estimate"])
    check("five lines, each once, in order",
          [changed("- owner: 1-2h\n", ""), changed("- owner: 1-2h\n", "- owner: 1-2h\n- owner: 1-2h\n"),
           changed("- agents: 2-4h\n- owner: 1-2h\n", "- owner: 1-2h\n- agents: 2-4h\n"),
           changed("- owner: 1-2h\n", "- owner: 1-2h\n- note: x\n"), changed("- owner: 1-2h\n", "- owner: 1-2h\nabout an hour\n")],
          [True] * 5)
    hours = ("1.5h", "30m", "1h 30m", "2h-4h", "4-2h", "2-2h", "0h", "3d", "3", "")
    check("agents and owner are whole hours",
          [changed("agents: 2-4h", f"agents: {bad}") and changed("owner: 1-2h", f"owner: {bad}") for bad in hours],
          [True] * len(hours))
    check("hour values that pass", [changed("agents: 2-4h", f"agents: {good}") for good in ("<1h", "3h", "10-12h")], [False] * 3)
    check("the finding for a fraction says why", "precision does not exist" in next(
        f.message for f in lint_texts(ANALYSIS, active.replace("2-4h", "2.5h"), "a", "r")), True)
    check("developer is whole days",
          [changed("developer: 6-12d", f"developer: {value}") for value in ("8h", "1.5d", "12-6d", "<1d", "8d")],
          [True, True, True, False, False])
    check("waiting is none or a text",
          [changed("waiting: store review, 1-3d", f"waiting: {value}") for value in ("", "none", "the vendor: a contract")],
          [True, False, False])
    check("basis names what it rests on",
          [changed("similar: the two", f"{value} the two") for value in ("guess:", "similar", "measured:", "calculated:")]
          + [changed("similar: the two earlier milestones of this project", "similar:")],
          [True, True, False, False, True])

    def after_basis(line: str, base: str = active) -> bool:
        return changed("this project\n", f"this project\n{line}\n", base)

    check("a revised line", [after_basis(f"- revised: {value}") for value in (
        "2026-12-20 agents 3-6h: two items added", "2026-12-20 agents 3-6h, waiting the store, a second round, 2d, owner 2h: why: so",
        "2026-13-20 agents 3h: x", "2026-12-20 basis 3h: x", "2026-12-20 agents 3.5h: x", "2026-12-20 developer 3h: x",
        "2026-12-20 agents 3h, agents 4h: x", "2026-12-20 agents 3h", "2026-12-20 agents 3h: ")],
          [False, False, True, True, True, True, True, True, True])
    check("an actual line, with and without the developer",
          [after_basis(ACTUAL_LINE.strip()), after_basis("- actual: agents <1h, one evening; why: as estimated")], [False, False])
    check("a malformed actual line", [after_basis(f"- actual: {value}") for value in (
        "agents 3h; why: x", "agents 3h, a -> b", "agents 3h, a -> b; why: ", "agents 3.5h, a -> b; why: x",
        "agents 3h, a -> b; developer 8 days; why: x", "agents 3h, a -> b; developer 8h; why: x")], [True] * 6)
    check("actual is the last line, once", [
        after_basis(f"{ACTUAL_LINE}- revised: 2026-12-20 agents 3h: x"), after_basis(ACTUAL_LINE + ACTUAL_LINE.strip())],
        [True, True])
    check("a planned milestone has no actual", after_basis(ACTUAL_LINE.strip(), planned), True)

    written, message = estimate_text(ROADMAP, "M1", ESTIMATE_VALUES, None, TODAY)
    check("estimate writes the section after Exceptions", (written, message), (planned, "estimated M1"))
    check("estimate keeps CRLF",
          estimate_text(ROADMAP.replace("\n", "\r\n"), "M1", ESTIMATE_VALUES, None, TODAY)[0], planned.replace("\n", "\r\n"))
    check("estimate replaces the section of a planned milestone",
          estimate_text(with_section(ROADMAP, "### Estimate\n- agents: 9h\n"), "M1", ESTIMATE_VALUES, None, TODAY)[0], planned)
    second = estimate_text(ROADMAP, "M2", ESTIMATE_VALUES, None, TODAY)[0]
    check("estimate of the last milestone stays before Later",
          (f"### Exceptions\n\n{ESTIMATE_SECTION}\n## Later" in second, rules(second)), (True, []))
    check("estimate needs all five values",
          refusal(lambda: estimate_text(ROADMAP, "M1", {**ESTIMATE_VALUES, "owner": None, "basis": None}, None, TODAY)),
          "an estimate needs all five values; missing --owner, --basis")
    check("estimate refuses a value outside the grammar, two lines and an unknown milestone",
          [bool(refusal(lambda values=values, m=m: estimate_text(ROADMAP, m, values, None, TODAY))) for values, m in (
              ({**ESTIMATE_VALUES, "agents": "2.5h"}, "M1"), ({**ESTIMATE_VALUES, "waiting": "x\n## M9"}, "M1"),
              (ESTIMATE_VALUES, "M9"))], [True] * 3)

    def revise(text: str, values: Dict[str, Optional[str]], reason: str = "two items added") -> str:
        return estimate_text(text, "M1", values, reason, date(2026, 12, 20))[0]

    check("a started milestone is not re-estimated",
          refusal(lambda: estimate_text(active, "M1", ESTIMATE_VALUES, None, TODAY)),
          'M1 is active: change its estimate with --revise "<reason>"')
    check("nor is a ready one", "--revise" in refusal(lambda: estimate_text(
        active.replace("- status: active", "- status: ready"), "M1", ESTIMATE_VALUES, None, TODAY)), True)
    check("a started milestone without an estimate takes its first one, and nothing to revise before it",
          ("- agents: 2-4h\n" in estimate_text(started, "M1", ESTIMATE_VALUES, None, TODAY)[0],
           refusal(lambda: revise(started, {"agents": "3h"}))),
          (True, "M1 has no estimate to revise"))
    revised = revise(active, {"agents": "3-6h"})
    line = "- revised: 2026-12-20 agents 3-6h: two items added\n"
    check("revise appends one dated line and leaves the first estimate",
          revised, active.replace("this project\n", f"this project\n{line}", 1))
    m1 = parse_roadmap(revised).milestones[0]
    check("the criteria hash of a started milestone stays valid after a revision",
          (rules(revised), m1.value("criteria-hash") == current_freeze(m1)), ([], True))
    twice = revise(revised, {"waiting": "none", "developer": "8d", "owner": "2h"}, "the review is gone: skipped")
    check("a second revision follows the first, its keys in the order of the section",
          "- revised: 2026-12-20 owner 2h, waiting none, developer 8d: the review is gone: skipped\n" in twice
          and twice.index("agents 3-6h") < twice.index("owner 2h,") and rules(twice) == [], True)
    check("revise refuses a planned milestone, no value, no reason, the basis, a bad value and a waiting text "
          "that reads back differently",
          [bool(refusal(lambda text=text, values=values, why=why: revise(text, values, why))) for text, values, why in (
              (planned, {"agents": "3h"}, "x"), (active, {}, "x"), (active, {"agents": "3h"}, " "),
              (active, {"basis": "measured: x"}, "x"), (active, {"agents": "3m"}, "x"),
              (active, {"waiting": "legal: a contract"}, "x"), (active, {"waiting": "legal, owner 2h"}, "x"))], [True] * 7)

    fact = "2026-12-20 10:00 -> 13:05"
    done_fact, message = actual_text(revised, "M1", "3h", fact, "8-10d", "the review found one defect")
    check("actual appends the last line", (done_fact, message),
          (revised.replace(line, line + ACTUAL_LINE, 1), "recorded the actual of M1"))
    check("actual lints clean and leaves the criteria hash valid", rules(done_fact), [])
    replaced = actual_text(done_fact, "M1", "4h", fact, None, "a second pass")[0]
    check("actual replaces the line, the developer being optional",
          (replaced.count("- actual:"), f"- actual: agents 4h, {fact}; why: a second pass\n" in replaced, rules(replaced)),
          (1, True, []))
    later = revise(done_fact, {"agents": "5h"})
    check("a revision goes before the actual line",
          (later.index("agents 5h:") < later.index("- actual:"), rules(later)), (True, []))
    check("actual keeps CRLF",
          actual_text(revised.replace("\n", "\r\n"), "M1", "3h", fact, "8-10d", "the review found one defect")[0],
          done_fact.replace("\n", "\r\n"))
    check("actual refuses a milestone without an estimate",
          refusal(lambda: actual_text(started, "M1", "3h", fact, None, "x")),
          "M1 has no estimate: nothing to compare with; record an estimate first")
    check("actual refuses a planned milestone, a bad value, a ';' in the span, no why and an unknown milestone",
          [bool(refusal(lambda args=args: actual_text(*args))) for args in (
              (planned, "M1", "3h", fact, None, "x"), (active, "M1", "3.5h", fact, None, "x"),
              (active, "M1", "3h", fact, "8h", "x"), (active, "M1", "3h", "a; b", None, "x"),
              (active, "M1", "3h", " ", None, "x"), (active, "M1", "3h", fact, None, " "), (active, "M9", "3h", fact, None, "x"))],
          [True] * 7)

    closed_m1 = done_text(done_fact.replace("- [ ] F-01 One", "- [x] F-01 One").replace("- [ ] It works", "- [x] It works"),
                          "M1", "a" * 40)[0]
    check("a done milestone keeps its section, takes an actual and no estimate",
          (rules(closed_m1), rules(actual_text(closed_m1, "M1", "3h", fact, None, "x")[0]),
           refusal(lambda: revise(closed_m1, {"agents": "3h"}))),
          ([], [], "M1 is done: the estimate of a finished milestone does not change"))
    shipped = closed_m1.replace("- status: done", "- status: shipped").replace("- released-as:\n", "- released-as: 1.0.0\n", 1)
    dropped = planned.replace("- status: planned", "- status: dropped", 1)
    check("a shipped one too, a dropped one takes neither",
          (bool(actual_text(shipped, "M1", "3h", fact, None, "x")),
           bool(refusal(lambda: actual_text(dropped, "M1", "3h", fact, None, "x"))),
           bool(refusal(lambda: estimate_text(dropped, "M1", ESTIMATE_VALUES, None, TODAY))),
           bool(refusal(lambda: estimate_text(shipped, "M1", ESTIMATE_VALUES, None, TODAY)))), (True, True, True, True))

    given_up = done_fact.replace("- status: active", "- status: dropped", 1).replace(
        "current: M1", "current: M2", 1).replace("\ndeadline: 2026-12-24\n", "\ndeadline:\n", 1)
    check("a milestone dropped after its start keeps the actual line, and the command still refuses it",
          (rules(given_up), refusal(lambda: actual_text(given_up, "M1", "3h", fact, None, "x")).split(":")[0]),
          ([], "M1 is dropped"))
    check("one dropped before its start has no actual", changed(
        "this project\n", f"this project\n{ACTUAL_LINE}", dropped.replace("current: M1", "current: M2", 1)), True)

    def heading(title: str) -> List[str]:
        return [f.message for f in lint_texts(ANALYSIS, active.replace("### Estimate", title, 1), "a", "r")]

    mistyped = ("### estimate", "### Estimates", "### Estimate:", "### ESTIMATE", "### Estimation")
    check("a mistyped heading is reported", [heading(title) for title in mistyped],
          [["the section is '### Estimate'"]] * len(mistyped))
    check("another unknown section stays ignored", rules(ROADMAP.replace("### Exceptions\n", "### Notes\nx\n\n### Exceptions\n", 1)), [])
    check("a second Estimate section", [f.message for f in lint_texts(
        ANALYSIS, with_section(ROADMAP, f"{ESTIMATE_SECTION}\n{ESTIMATE_SECTION}"), "a", "r")],
        ["a milestone has one '### Estimate' section"])
    check("estimate writes nothing lint would accept beside a mistyped heading", rules(estimate_text(
        with_section(ROADMAP, "### estimate\n- agents: 9h\n"), "M1", ESTIMATE_VALUES, None, TODAY)[0]), ["estimate"])

    def status(text: str) -> Dict[str, Any]:
        return status_info(text, "main", TODAY, lambda since: None)

    check("status without a section", (status(started)["estimate"], "estimate" in format_status(status(started))), (None, False))
    check("status with a section", status(done_fact)["estimate"], {
        "agents": "2-4h", "owner": "1-2h", "waiting": "store review, 1-3d",
        "developer": "6-12d", "basis": "similar: the two earlier milestones of this project",
        "revised": ["2026-12-20 agents 3-6h: two items added"], "actual": ACTUAL_LINE[len("- actual: "):-1],
        "in_force": {"agents": "3-6h", "owner": "1-2h", "waiting": "store review, 1-3d", "developer": "6-12d"}})
    check("the latest revision of each value is in force", status(twice)["estimate"]["in_force"],
          {"agents": "3-6h", "owner": "2h", "waiting": "none", "developer": "8d"})
    estimate_line = "  estimate: agents 2-4h, owner 1-2h, waiting store review, 1-3d, developer 6-12d (similar)"
    check("status human lines", format_status(status(active)).split("\n")[1:], [estimate_line])
    check("status shows the values in force under the first estimate, with the latest reason",
          format_status(status(twice)).split("\n")[1:],
          [estimate_line, "  revised: agents 3-6h, owner 2h, waiting none, developer 8d "
                          "(2026-12-20: the review is gone: skipped)"])
    check("status human lines of a built milestone",
          [row for row in format_status(status(closed_m1)).split("\n")
           if row.startswith(("  estimate", "  revised", "  actual"))],
          [estimate_line, "  revised: agents 3-6h (2026-12-20: two items added)",
           "  actual: " + ACTUAL_LINE[len("- actual: "):-1]])
    check("status json of a built milestone", (status(closed_m1)["estimate"], status(closed_m1)["built"][0]["estimate"]["developer"]),
          (None, "6-12d"))

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "roadmap.md")

        def read() -> str:
            with open(path, encoding="utf-8", newline="") as handle:
                return handle.read()

        for name, content in (("analysis.md", ANALYSIS), ("roadmap.md", ROADMAP)):
            with open(os.path.join(tmp, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(content)
        flags = [part for key, value in ESTIMATE_VALUES.items() for part in (f"--{key}", str(value))]
        check("cli actual before an estimate", (run(["actual", tmp, "M1", "--agents", "3h", "--span", fact, "--why", "x"])[0],
                                                read()), (1, ROADMAP))
        check("cli estimate refuses in one line", run(["estimate", tmp, "M1", "--agents", "3h"]),
              (1, "roadmap.py: an estimate needs all five values; missing --owner, --waiting, --developer, --basis\n"))
        check("cli estimate", (run(["estimate", tmp, "M1", *flags]), read()), ((0, "estimated M1\n"), planned))
        check("cli start with an estimate prints no note", run(["start", tmp, "M1", "--today", "2026-12-14"]), (0, ""))
        check("cli estimate --revise", run(["estimate", tmp, "M1", "--revise", "two items added", "--agents", "3-6h",
                                            "--today", "2026-12-20"]), (0, "revised M1\n"))
        check("cli actual", (run(["actual", tmp, "M1", "--agents", "3h", "--span", fact, "--developer", "8-10d",
                                  "--why", "the review found one defect"]), read()),
              ((0, "recorded the actual of M1\n"), done_fact))
        check("cli actual needs why", run(["actual", tmp, "M1", "--agents", "3h", "--span", fact])[0], 2)
        broken = read().replace("- It breaks. accept: fine", "- It breaks.", 1)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(broken)
        code, out = run(["actual", tmp, "M1", "--agents", "5h", "--span", fact, "--why", "x"])
        check("cli actual writes nothing unless the result lints clean",
              (code, "risk-form" in out, read() == broken), (1, True, True))
        # M1 has shipped and the frontmatter still names it, which `start` tolerates.
        stale = (done_fact.replace("- status: active", "- status: shipped", 1)
                 .replace("- released-as:\n", "- released-as: 1.0.0\n", 1).replace("- [ ] F-01 One", "- [x] F-01 One")
                 .replace("\nready-since:\n", "\nready-since: 2026-12-20\n", 1))
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(stale)
        out = run(["lint", tmp])[1]
        check("the frontmatter is stale in all three lines", [rule in out for rule in (
            "frontmatter-current", "frontmatter-deadline", "frontmatter-ready-since")], [True] * 3)
        check("cli estimate and actual run over a stale frontmatter",
              (run(["estimate", tmp, "M2", *flags]), run(["actual", tmp, "M1", "--agents", "4h", "--span", fact, "--why", "x"])),
              ((0, "estimated M2\n"), (0, "recorded the actual of M1\n")))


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


def self_test_advance(started: str, finished: str, built: str, check: Callable[[str, object, object], None]) -> None:
    """What follows the ready epics, for a plan recorded through M2: M1 in work, M1 with all ticked, M1 done."""
    def after(text: str, epics: List[Dict[str, Any]]) -> Dict[str, Any]:
        return ready_info(Project("dir", {"main": text}, fake_br(epics), lambda since: None))

    def step(text: str, epics: List[Dict[str, Any]]) -> Tuple[Any, ...]:
        return tuple((a["action"], a["milestone"]) for a in after(text, epics)["advance"])

    first, second = epic("a", labels=["roadmap:F-01"]), epic("b", labels=["roadmap:F-02"])
    check("a plan with open epics builds", step(started, [first, second]), (("build", "M1"),))
    check("an open must-have without an epic stops, it is not closed around", step(started, [second]), (("stop", "M1"),))
    check("all ticked and no open epic closes", step(finished, [second]), (("close", "M1"),))
    technical = epic("t", labels=["roadmap:none"])
    for label, epics in (("item epic", [second]), ("technical epic only", [technical])):
        check(f"the next planned milestone starts, no halt ({label})",
              (step(built, epics), after(built, epics)["halt"]), ((("start", "M2"),), []))
    beyond = built.replace("planned-through: M2", "planned-through: M1")
    check("beyond the plan it stops, and an epic there halts the next run",
          (step(beyond, [second]), after(beyond, [second])["halt"]), ((("stop", "M2"),), ["M2 is not started; run /apogee:roadmap check"]))
    on_second = start_text(built, "M2", TODAY)
    for label, release, warnings in (("held by an earlier milestone", "1.0.0", 0), ("not held", None, 1)):
        pool = Project("dir", {"main": on_second}, fake_br([second]), lambda since: "1.0.0",
                       release_of=lambda commit, track, release=release: release)
        check(f"ready and scope on a tag {label}", (len(ready_info(pool)["warnings"]), scope_info(pool, "main")["tag_after_start"]),
              (warnings, None if release else "1.0.0"))
    config = {"linear": {"team": "T", "projects": {"main": "P"}, "beads_title": "Links",
                         "sections": {"result": "R", "done": "D", "check": "C"}}}
    nice_left = [note for note in sync_plan(Project("dir", {"main": built}, fake_br([]), lambda since: None), config, {})["notes"]
                 if "no br epic linked" in note]
    check("an item left open in a done milestone is not reported as unlinked", nice_left, [])
    check("without a recorded plan nothing follows", step(started.replace("planned-through: M2\n", ""), [first]), ())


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
    check("scope of a named milestone", (scope_info(main_only, "main", "M2")["current"],
                                         [i["item"] for i in scope_info(main_only, "main", "M2")["items"]]), ("M2", ["F-02"]))
    refused("scope of an unknown milestone", lambda: scope_info(main_only, "main", "M9"))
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
    open_epic = [epic("e1", labels=["roadmap:F-01"])]
    check("tick without --epic waits for an open labelled epic",
          tick(project({"main": started}, open_epic), "F-01", None), ("not yet: F-01 still has open epics e1", None))
    open_epic[0]["status"] = "closed"
    message, change = tick(project({"main": started}, open_epic), "F-01", None)
    check("tick without --epic goes once the epic is closed", (message, ticked(change)),
          ("ticked F-01 in M1", ["- [x] F-01 One"]))
    check("tick names open epics and open issues each by its kind",
          tick(project({"main": started}, [epic("e2", labels=["roadmap:F-01"]), with_bug("open")[1]]), "F-01", None),
          ("not yet: F-01 still has open epics e2 and issues b1", None))
    refused("tick refuses an item in Never before it looks for open epics",
            lambda: tick(project({"main": started}, [epic("e7", labels=["roadmap:F-03"])]), "F-03", None))

    def broken_br(args: List[str]) -> Any:
        raise InputError("br list: no such file")

    message, change = tick(Project("dir", {"main": started}, broken_br, lambda since: None), "F-01", None)
    check("tick without --epic goes on when br cannot be read, and says so", (message, ticked(change)),
          ("ticked F-01 in M1; warning: br could not be read (br list: no such file), so open epics of F-01 "
           "were not checked", ["- [x] F-01 One"]))
    message, change = tick(Project("dir", {"main": started}, None, lambda since: None), "F-01", None)
    check("tick in a project without br", (message, ticked(change)), ("ticked F-01 in M1", ["- [x] F-01 One"]))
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
    check("a first run names the tools of the new Linear set and the placeholders it needs resolved",
          ({k: op["tool"] for k, op in by_key.items()}, by_key["milestone:main:M1"]["args"]["project"],
           first["resolve"]),
          ({"milestone:main:M1": "linear.CreateProjectMilestone", "milestone:main:M2": "linear.CreateProjectMilestone",
            "item:F-01": "linear.CreateIssue", "item:T-01": "linear.CreateIssue", "item:F-02": "linear.CreateIssue",
            "step:e1.1": "linear.CreateIssue"}, {"id": "@project:P"}, {"team": "T", "projects": ["P"]}))
    check("sync item args", {k: by_key["item:F-01"]["args"][k] for k in ("team", "project", "title", "milestone", "state", "description")},
          {"team": {"id": "@team"}, "project": {"id": "@project:P"}, "title": "One",
           "milestone": {"id": "@milestone:main:M1"}, "state": {"type": "started"}, "description": "@file:item-F-01.md"})
    check("sync blocked by", by_key["item:F-02"]["args"]["relationships"], [{"isBlockedBy": "@item:F-01"}])
    across = Project("dir", {"main": started, "ios": ROADMAP_IOS}, None, lambda since: None, {},
                     ANALYSIS_TWO.replace("## Dependencies\n- none", "## Dependencies\n- F-04 needs F-01, F-03"))
    two_tracks = {"linear": {**config["linear"], "projects": {"main": "P", "ios": "Q"}}}
    across_ops = {op["key"]: op for op in sync_plan(across, two_tracks, {})["ops"]}
    check("a blocker placed in another track is named with that track, one placed in none is left out",
          (across_ops["item:ios:F-04"]["args"]["relationships"], across_ops["item:ios:F-04"]["record"]["blocked_by"]),
          ([{"isBlockedBy": "@item:F-01"}], ["F-01"]))
    check("sync step", tuple(by_key["step:e1.1"]["args"][k] for k in ("parent", "milestone", "state")),
          ({"id": "@item:F-01"}, {"id": "@milestone:main:M1"}, {"type": "completed"}))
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
          ({"issue": {"id": f"@issue:{results['item:F-01']['id']}"}}, "e1; e1.1\ne2; e2.1", ["item:F-01", "step:e2.1"]))
    check("an issue published without a UUID is named by its identifier, once, in resolve",
          sync_plan(later, config, epics_by_item(later))["resolve"],
          {"team": "T", "projects": ["P"], "issues": [results["item:F-01"]["id"]]})
    full_body = f"**Result:** {ru}{{}}\n**Done when:** {ru}\n**How to check:** {ru}"
    files = {"step-e1-1.md": f"# {ru}\n\n{ru}.", "item-F-01.md": full_body.format(" F-01."),
             "item-T-01.md": "", "item-F-02.md": "**Result:** done", "milestone-main-M1.md": f"{ru} e1.",
             "milestone-main-M2.md": f"{ru} {ru} iOS App Store TestFlight", "step-e2-1.md": f"# S2 {ru} S3\n{ru} e1x."}
    check("sync check", check_bodies(first["ops"] + [{"args": {"title": "@title:step-e2-1.md"}}], files.get,
                                     "CYRILLIC", make_context(BrKnown(["e1", "e1.1", "e2.1"], [])), sections),
          ["milestone-main-M1.md: names e1; ids go only into the beads block, which the script adds",
           "item-F-01.md: names F-01; ids go only into the beads block, which the script adds",
           "item-T-01.md: not written",
           "item-F-02.md: written in LATIN, the roadmap is in CYRILLIC",
           "step-e2-1.md: the title line names S2, S3; it is a title in Linear, read by a person: reword it in "
           "words, or, for a product or technology name, allow it: roadmap.py term add S2 S3"])
    sample = make_context(BrKnown(["core-zlg9", "core-zlg9.3", "core-abc"], ["core"]))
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
                     "inside backticks, or is allowed: roadmap.py term add {}")
    check("a plan number is refused in a body, a prefixed br hash in the message for ids",
          body_problems(body_item("short"), "Result: see R38 and core-zz9q"),
          [ids_message.format("core-zz9q"), shape_message.format("R38", "R38")])
    check("a plan number in a code span passes, and so does a file name",
          body_problems(body_item("short"), "Result: type `R38` or `A4`, edit deploy.py"), [])
    check("an id br knows is refused in a code span too, with the message for ids",
          body_problems(body_item("short"), "Result: run `core-zlg9` and `R38`, see F-01"),
          [ids_message.format("F-01, core-zlg9")])
    check("a fenced block is a code span, an unpaired backtick or a span over a line break is not",
          (body_problems(body_item("short"), "Result: a\n```\nR38\nE5\n```"),
           body_problems(body_item("short"), "Result: a ` R38"),
           body_problems(body_item("short"), "Result: a `x\nR38 y` E5")),
          ([], [shape_message.format("R38", "R38")], [shape_message.format("E5, R38", "E5 R38")]))
    check("a sub-issue's title keeps the file name rule, its text does not",
          (body_problems(body_step(), "# Edit deploy.py\ntext"), body_problems(body_step(), "# Edit\ntext in deploy.py")),
          (["b.md: the title line names deploy.py; it is a title in Linear, read by a person: reword it in words, "
            "or, for a product or technology name, allow it: roadmap.py term add deploy.py"], []))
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
          [classify(t, make_context(BrKnown(["core-abc", "core-mp3", "core-100"], ["core"])))
           for t in ("abc", "mp3", "100", "core-abc")],
          [None, ("soft", "letters and digits in one word"), None, ("hard", "a br id")])
    check("tokens lose the punctuation around them, and keep a dotted name, a call and a path",
          tokens("(R38), «Node.js»; .env stale_ops() run(). a/b... \"Wi-Fi\" ... 3,5 *bold*: - —"),
          ["R38", "Node.js", ".env", "stale_ops()", "run()", "a/b", "Wi-Fi", "3", "5", "bold", "-", "—"])
    table = make_context(
        BrKnown(["core-stand-caddyfile-zlg9", "core-stand-caddyfile-zlg9.3", "core-cxi5", "core-cxi5.17.1.12"], ["core"]),
        ["MIS-12"], ["Caddyfile", "src/app/main.rs", "docker-compose.yml", "crates/core/lib.rs"])
    words = {
        "hard": ("core-zlg9 Core-zlg9 CORE-ZLG9 ZLG9 zlg9 zlg9.3 stand-caddyfile-zlg9 core_zlg9 core-zlg9-3 core/zlg9 "
                 "core:zlg9 core-cxi5.17.1.12 cxi5.17 zlg9.3.1 @zlg9 zlg9+cxi5 core–zlg9 mis-116 Q-01 R-01 C-01 G-01 F-01 M2 MIS-116 P-MIS-3 main.rs src/app/main.rs "
                 "docker-compose.yml crates/core").split(),
        "soft": ("E5 R38 W4 S3 E5.2 \u04155 E-5 \u0415-5 std::fmt foo(bar) --flag $HOME id=5 crates\\core T-2 TG-7 stand-caddyfile Stand-Caddyfile Caddyfile styles.css "
                 "Node.js .env sync_plan syncPlan GitHub stale_ops() feature/stand-caddyfile 86065f7 ab12cd3 CI/CD "
                 "OAuth2").split(),
        "pass": ("\u0421\u0431\u043e\u0440\u043a\u0430 ops sign-in core-data 1.2.3 v1.2 4K 1080p 3/5 2026 real-time Dockerfile Makefile \u0432\u0445\u043e\u0434/\u0432\u044b\u0445\u043e\u0434 "
                 "10:30 e.g Wi-Fi").split(),
    }
    check("every token of the table is in its class",
          {kind: [t for t in found if (classify(t, table) or ("pass",))[0] == kind] for kind, found in words.items()}, words)
    allowed = make_context(BrKnown(["core-zlg9"], ["core"]), terms=["R38", "Node.js", "core-zlg9"])
    check("a term allows a soft token, never a hard one, and only the exact word",
          (refused("(R38) core-zlg9 Node.js", allowed), refused("r38 E5", allowed)),
          ([("core-zlg9", "hard")], [("E5", "soft"), ("r38", "soft")]))
    check("a title of words, numbers and versions passes whatever br knows",
          refused("Sign-in with e-mail, 2FA and TLS 1.3 for 100 users (3/5) — \u0432\u0445\u043e\u0434", table), [])
    check("a refusal names its tokens and says what to do, a hard one without the way to allow it",
          (advice([("R38", "soft"), ("stale_ops()", "soft")]), advice([("F-01", "hard")])),
          ("names R38, stale_ops(); it is a title in Linear, read by a person: reword it in words, or, for a product "
           "or technology name, allow it: roadmap.py term add R38 'stale_ops()'",
           "names F-01; it is a title in Linear, read by a person: reword it in words"))
    check("tracker ids are the linear and youtrack values of the records that look like a key and a number",
          tracker_ids({"items": {"F-01": {"linear": "MIS-12", "youtrack": "TG-7"}, "T-01": {"linear": "0f3a-uuid"}},
                       "milestones": {"main:M1": {"linear": "3b1c"}}, "steps": {"e1": {"linear": "MIS-14"}}}),
          ["MIS-12", "TG-7", "MIS-14"])
    check("a script or a submodule deep in the tree does not make its name a file, and a caseless script has no capitals",
          (refused("Account setup and deploy to web", make_context(files=["bin/setup", "scripts/deploy", "apps/web/x.ts"])),
           refused("\u05d1-2026 \u05e9\u05dc\u05d1-2", NO_CONTEXT)), ([], []))
    check("a name shaped like an id the tool does not issue is a term's to allow, a milestone id is not",
          [classify(t, NO_CONTEXT) and classify(t, NO_CONTEXT)[0] for t in ("K-12", "A-10", "M365", "M2", "F-16")],
          ["soft", "soft", "soft", "hard", "hard"])
    weak = make_context(BrKnown(["core-stand-caddyfile-zlgq", "core-stand-caddyfile-zlgq.2", "core-abc.3"], ["core"]))
    check("a br hash without a digit is an id with its slug or its step, and a word with a number is not",
          [bool(refused(t, weak)) for t in ("stand-caddyfile-zlgq", "zlgq.2", "abc.3", "top-3", "abc", "zlgq")],
          [True, True, True, False, False, False])
    check("a tracker key is read in its own case and in lower case, a product name in mixed case is not one",
          [classify(t, make_context(tracker=["IOS-3"]))[0] for t in ("IOS-17", "ios-17", "iOS-17")], ["hard", "hard", "soft"])
    check("a body keeps a milestone id in a code span and not outside one",
          (check_bodies(body_item("short"), {"b.md": "Result: built for `M2` chips"}.get, None, NO_CONTEXT, sections),
           len(check_bodies(body_item("short"), {"b.md": "Result: built for M2 chips"}.get, None, NO_CONTEXT, sections))), ([], 1))
    check("the advice passes a word that starts with a dash after --",
          advice([("--flag", "soft")]).endswith("roadmap.py term add -- --flag"), True)
    coded = started.replace("- [ ] F-01 One", "- [ ] F-01 One (R38)", 1).replace("## M1 Core:", "## M1 Core E5:", 1)
    check("the title problems name the line, the subject and the tokens, in a finished milestone too",
          ([(p.ref, p.subject, [t for t, _ in p.found]) for p in title_problems(parse_roadmap(coded).milestones, NO_CONTEXT)],
           title_problems(parse_roadmap(coded).milestones, make_context(terms=["R38", "E5"])),
           len(title_problems(parse_roadmap(coded.replace("- status: active", "- status: shipped", 1)).milestones, NO_CONTEXT))),
          ([("M1", "milestone name", ["E5"]), ("F-01", "F-01", ["R38"])], [], 2))
    check("no terms file is no terms", load_terms(os.path.join(os.path.dirname(os.path.abspath(__file__)), "none")), {})
    check("a term allows a plan number in a body, a code span excuses it, a hard token stays refused",
          (check_bodies(body_item("short"), {"b.md": "Result: see R38"}.get, None, make_context(terms=["R38"]), sections),
           check_bodies(body_item("short"), {"b.md": "Result: see `R38` and core-zlg9"}.get, None,
                        make_context(BrKnown(["core-zlg9"], ["core"]), terms=["core-zlg9"]), sections)),
          ([], [ids_message.format("core-zlg9")]))
    check("a sub-issue's title is judged like an item's title, with the way to allow a soft name",
          check_bodies(body_step(), {"b.md": "# Edit stand-caddyfile and core-zlg9\ntext"}.get, None,
                       make_context(BrKnown(["core-stand-caddyfile-zlg9"], ["core"])), sections),
          ["b.md: the title line names core-zlg9, stand-caddyfile; it is a title in Linear, read by a person: "
           "reword it in words, or, for a product or technology name, allow it: roadmap.py term add stand-caddyfile"])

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
          ({"type": "started"}, "p-t1\np-t2", ["step:e1.1"], []))
    check("labelled issues follow the epics in the beads block",
          beads_text([{"id": "e1", "steps": []}], [{"id": "a-1"}]), "e1\na-1")
    check("only an open task leaves the item unstarted",
          {op["key"]: op["args"]["state"]["type"] for op in sync_plan(on_task, config, epics_by_item(on_task))["ops"]
           if op["key"] == "item:T-01"}, {"item:T-01": "unstarted"})
    in_steps = {**epic("e1.1", "closed", ["roadmap:F-01"]), "issue_type": "task"}
    on_step = Project("dir", {"main": started}, fake_br([e1, in_steps]), lambda since: None, {}, analysis)
    stepped = {op["key"]: op for op in sync_plan(on_step, config, epics_by_item(on_step))["ops"]}
    check("a labelled issue that is a step of the item's epic is not listed twice",
          stepped["item:F-01"]["block"]["text"], "e1; e1.1")
    stale = project(started, {})
    fresh = {"ops": [], "inputs_hash": inputs_fingerprint(stale, config)}
    changed = {"linear": {**config["linear"], "beads_title": "Other"}}
    check("operations of the same inputs are current, of changed ones stale, of an older version stale too",
          (stale_ops(fresh, stale, config), stale_ops(fresh, project(started.replace("One", "Uno"), {}), config),
           stale_ops(fresh, stale, changed), stale_ops(fresh, project(started, {"items": {}}), config),
           stale_ops(fresh, Project("dir", {"main": started}, None, lambda since: None, {}, analysis + "\n"), config),
           stale_ops({"ops": []}, stale, config)), (False, True, True, True, True, True))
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
          [("item:F-01", {"issue": {"id": f"@issue:{results['item:F-01']['id']}"}, "state": {"type": "completed"}})])
    unblocked = {**links, "items": {**links["items"], "F-02": {**links["items"]["F-02"], "blocked_by": []}}}
    check("sync adds a blocker to a published item",
          [(op["key"], op["tool"], op["args"]) for op in sync_plan(project(started, unblocked), config,
                                                                   epics_by_item(project(started, unblocked)))["ops"]],
          [("item:F-02", "linear.UpdateIssue", {"issue": {"id": f"@issue:{results['item:F-02']['id']}"},
                                                "issueRelations": [{"isBlockedBy": f"@issue:{results['item:F-01']['id']}"}]})])
    renamed = started.replace("## M1 Core:", "## M1 Kernel:", 1)
    check("sync renames a published milestone",
          [(op["key"], op["tool"], op["args"]) for op in sync_plan(project(renamed, links), config,
                                                                   epics_by_item(project(renamed, links)))["ops"]],
          [("milestone:main:M1", "linear.UpdateProjectMilestone",
            {"projectMilestone": {"id": links["milestones"]["main:M1"]["linear"]}, "name": "1.0.0 \u2014 Kernel"})])
    partial, failed = record_results({}, first["ops"], {"item:F-01": {"id": "L-1"}, "item:T-01": {"error": "boom"}})
    check("record a partial run", (len(failed), "F-01" in partial["items"], "T-01" in partial["items"]), (5, True, False))
    foreign, failed = record_results({}, [{"key": "youtrack:TG-1", "record": {}}, first["ops"][2]],
                                     {"youtrack:TG-1": {"id": "TG-1"}, first["ops"][2]["key"]: {"id": "L-1"}})
    check("record skips an operation key it does not know and reports it",
          (failed, sorted(foreign["items"])), (["youtrack:TG-1: not a Linear operation of sync, not recorded"], ["F-01"]))
    returned = {op["key"]: {"id": f"L-{n}", "uuid": f"u-{n}"} for n, op in enumerate(first["ops"])
                if op["key"].startswith(("item:", "step:"))}
    returned.update({op["key"]: {"id": f"ms-{n}"} for n, op in enumerate(first["ops"]) if op["key"].startswith("milestone:")})
    resolved = {"team": "team-uuid", "projects": {"P": "proj-uuid"}, "issues": {}}
    stored, failed = record_results({}, first["ops"], {**returned, "resolved": resolved}, "T")
    check("record keeps an issue's UUID and the team and project UUIDs, a milestone gets no UUID field",
          (failed, stored["items"]["F-01"]["uuid"], stored["steps"]["e1.1"]["uuid"], stored["linear_ids"],
           sorted(stored["milestones"]["main:M1"])),
          ([], returned["item:F-01"]["uuid"], returned["step:e1.1"]["uuid"],
           {"team": {"T": "team-uuid"}, "projects": {"P": "proj-uuid"}}, ["linear", "name"]))
    check("a result without a UUID is accepted and leaves none",
          "uuid" in record_results({}, first["ops"][2:3], {first["ops"][2]["key"]: {"id": "L-1"}})[0]["items"]["F-01"], False)
    check("every link kind still reads the links with the linear_ids key, and rebuilding them keeps it",
          (sorted(tracker_ids(stored)), sorted(record_results(stored, [], {})[0]),
           sorted(set_linear(project(started, stored), "T-01", "MIS-5")[0])),
          (sorted(v["id"] for k, v in returned.items() if k.startswith(("item:", "step:"))),
           ["items", "linear_ids", "milestones", "steps"], ["items", "linear_ids", "milestones", "steps"]))
    done_later = Project("dir", {"main": started.replace("- [ ] F-01 One", "- [x] F-01 One")}, fake_br([e1, e2]),
                         lambda since: None, stored, analysis)
    stored_plan = sync_plan(done_later, config, epics_by_item(done_later))
    stored_ops = {op["key"]: op["args"] for op in stored_plan["ops"]}
    check("a later run with the UUIDs stored writes them, and has nothing to resolve",
          (stored_ops["item:F-01"], stored_ops["step:e2.1"]["team"], stored_ops["step:e2.1"]["project"],
           stored_ops["step:e2.1"]["parent"], stored_ops["step:e2.1"]["milestone"], stored_plan["resolve"]),
          ({"issue": {"id": returned["item:F-01"]["uuid"]}, "state": {"type": "completed"}}, {"id": "team-uuid"},
           {"id": "proj-uuid"}, {"id": returned["item:F-01"]["uuid"]}, {"id": "ms-0"}, {}))
    check("a run with nothing to send resolves nothing",
          (lambda plan: (plan["ops"], plan["resolve"]))(sync_plan(project(started, stored), config,
                                                                  epics_by_item(project(started, stored)))),
          ([], {}))
    no_uuid = {**links, "items": {**links["items"], "F-02": {**links["items"]["F-02"], "linear": "MIS-9"}}}
    m2_ask = project(m2_started, no_uuid)
    ask = sync_plan(m2_ask, config, epics_by_item(m2_ask))
    check("an issue published without a UUID is named @issue:<identifier> and listed in resolve",
          (ask["ops"][0]["args"]["issue"], ask["resolve"]), ({"id": "@issue:MIS-9"}, {"issues": ["MIS-9"]}))
    answered = {"item:F-02": {"id": "MIS-9"}, "item:T-01": {"error": "boom"},
                "resolved": {**resolved, "issues": {"MIS-9": "u-nine"}}}
    answered_links, failed = record_results(no_uuid, ask["ops"] + [{"key": "item:T-01", "record": {}}], answered, "T")
    check("record stores what was resolved when an operation failed, and does not report it as a failure",
          (failed, answered_links["items"]["F-02"]["uuid"], answered_links["linear_ids"]["team"]),
          (["item:T-01: boom"], "u-nine", {"T": "team-uuid"}))
    m2_done = project(m2_started.replace("- [ ] F-02 Two", "- [x] F-02 Two"), answered_links)
    next_ask = sync_plan(m2_done, config, epics_by_item(m2_done))
    check("the UUID resolved once is written the next time",
          ([op["args"]["issue"] for op in next_ask["ops"] if op["key"] == "item:F-02"], next_ask["resolve"]),
          ([{"id": "u-nine"}], {}))
    adopted_again, _ = set_linear(project(started, stored), "F-01", "MIS-77")
    check("an item bound to another issue loses the UUID of the old one",
          ("uuid" in adopted_again["items"]["F-01"], set_linear(project(started, stored), "F-01",
                                                                stored["items"]["F-01"]["linear"])[0]["items"]["F-01"]["uuid"]),
          (False, returned["item:F-01"]["uuid"]))
    dropped = started.replace("- status: active", "- status: dropped", 1).replace("- [ ] F-01 One", "- [x] F-01 One")
    gone = sync_plan(project(dropped, {}), config, epics_by_item(project(dropped, {})))
    check("sync cancels what a dropped milestone did not finish and leaves a ticked item",
          {op["key"]: op["args"]["state"]["type"] for op in gone["ops"] if op["key"].startswith("item:")},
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
          ({k: op["args"]["state"]["type"] for k, op in cut.items() if k.startswith("step:")},
           cut["item:F-01"]["args"]["state"]["type"]),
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
          [("item:T-01", ["issue", "milestone", "state", "title"])])
    no_br = Project("dir", {"main": started}, None, lambda since: None, tracked, analysis)
    check("tick names YouTrack", tick(no_br, "F-01", None)[0], "ticked F-01 in M1; youtrack TG-1")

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
              "projects": {"P": "proj-uuid"},
              "issues": [{"id": "MIS-1", "uuid": "u-1", "title": "one!", "milestone": "1.0.0 First release",
                          "status_type": "backlog"},
                         {"id": "MIS-2", "uuid": "u-2", "title": ru, "parent": "MIS-1", "status_type": "completed",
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
    check("bind apply keeps the UUIDs of the snapshot: issues that have one, and the projects",
          ([bound["items"][t].get("uuid") for t in ("F-01", "T-01")], bound["steps"]["e1.1"].get("uuid"),
           bound["linear_ids"]), (["u-1", None], "u-2", {"team": {}, "projects": {"P": "proj-uuid"}}))
    after = sync_plan(project(started, bound), config, epics_by_item(project(started, bound)))["ops"]
    check("sync after bind creates only the rest", sorted((op["key"], op["tool"].startswith("linear.Update")) for op in after), [
        ("item:F-01", True), ("item:F-02", False), ("item:T-01", True),
        ("milestone:main:M1", True), ("milestone:main:M2", True), ("step:e1.1", True)])
    check("sync after bind gives a sub-issue its milestone", [op["args"] for op in after if op["key"] == "step:e1.1"],
          [{"issue": {"id": "u-2"}, "milestone": {"id": "ms-a"}}])
    check("sync after bind names an issue bound without a UUID, and a new one needs the team only",
          (sync_plan(project(started, bound), config, epics_by_item(project(started, bound)))["resolve"]),
          {"team": "T", "issues": ["MIS-4"]})
    check("sync after bind keeps bodies", [b["file"] for b in sync_plan(
        project(started, bound), config, epics_by_item(project(started, bound)))["bodies"]], ["item-F-02.md"])
    check("bind on a bound project", bind_plan(project(started, bound), filled, {})["items"], {})
    try:
        bind_apply(fresh, filled, {"items": {"F-01": "MIS-404"}}, {})
        check("bind apply of an unknown issue", "applied", "refused")
    except Refusal:
        pass

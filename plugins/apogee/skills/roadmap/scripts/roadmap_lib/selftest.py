"""The fixtures and checks behind `roadmap.py --test`; run_self_test, which drives the CLI, stays in
roadmap.py."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

from .model import InputError, Refusal
from .codes import NO_BR, BrKnown, ids_in, title_codes
from .lint import criterion_ok
from .links import (
    Br, Git, Item, Project, audit_info, branch_items, closed, epics_by_item, format_audit,
    format_ready, format_scope, item_of_branch, item_of_epic, item_of_label, link, ready_info,
    scope_info, tick, with_open_branches,
)
from .tracker import (
    beads_text, bind_apply, bind_plan, body_notes, check_bodies, check_op_titles, dependencies,
    format_pull, has_heading, inputs_fingerprint, item_state, op_title_notes, pull_diff,
    record_results, script_of, set_linear, set_youtrack, stale_ops, sync_plan,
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
    lone = "Edit stand-caddyfile"
    note = ("{}: the title holds \"stand-caddyfile\", the slug of br issue core-stand-caddyfile-zlg9; if it names "
            "the issue and not the thing itself, reword the title")
    check("a slug alone in a title is a note and no refusal",
          (check_op_titles([{"key": "item:F-01", "args": {"title": lone}}], known),
           op_title_notes([{"key": "item:F-01", "args": {"title": lone}},
                           {"key": "milestone:main:M1", "args": {"name": f"1.0.0 — {lone}"}}], known)),
          ([], [note.format("item:F-01"), note.format("milestone:main:M1")]))
    check("a slug that opens a title with a capital is noted too",
          op_title_notes([{"key": "item:F-01", "args": {"title": "Stand-caddyfile for the stand"}}], known),
          [note.format("item:F-01")])
    check("a slug with another form of its id is refused and gives no extra note",
          (len(check_op_titles([{"key": "item:F-01", "args": {"title": "stand-caddyfile (core-zlg9)"}}], known)),
           op_title_notes([{"key": "item:F-01", "args": {"title": "stand-caddyfile (core-zlg9)"}}], known)),
          (1, []))
    check("a single word slug, a slug inside the full id and a title sent as a file give no note",
          op_title_notes([{"key": "item:F-01", "args": {"title": "Export"}},
                          {"key": "item:F-02", "args": {"title": "core-stand-caddyfile-zlg9"}},
                          {"key": "step:e1.1", "args": {"title": "@title:s.md"}}], known), [])
    check("a sub-issue file's title gets the note too",
          body_notes([{"key": "step:e1.1", "args": {"title": "@title:s.md", "description": "@rest:s.md"}}],
                     {"s.md": f"# {lone}\ntext"}.get, known), [note.format("s.md")])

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

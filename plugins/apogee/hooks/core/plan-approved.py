#!/usr/bin/env python3
"""
PostToolUse hook (matcher: ExitPlanMode): after an approved plan, the agent's next step is the
user's choice of how to carry it out, asked through AskUserQuestion; in a beads project the plan
is recorded in br first, and with a roadmap each epic is linked to its item through roadmap.py.

The directive must name the question as the next call and list the only cases that skip it; a
softer wording loses to any other instruction in context. It is also the one definition of what
each option gives and costs and of the recommendation rule (ADR 0010, amendment 2026-12-10): it
reaches every approved plan, with or without plan-feature. Context, not enforcement (ADR 0005).

Scope: GLOBAL hook, self-gates to Apogee projects (`docs/apogee/` or `.beads/` in cwd or above).
Fail-open: any error -> no output.
"""

import json
import os
import sys

QUESTION = (
    "A plan was just approved. Your NEXT tool call is AskUserQuestion: one question, how to carry "
    "the plan out, four options, the recommended one first. Each description has three parts: the "
    "tags that hold for this plan, what the option gives and what it costs (the facts below, "
    "shortened, not replaced by a cost remark), and one clause on this plan: its units and "
    "whether their file sets overlap. The label says who writes the code, not \"as usual\".\n"
    "- Solo (as usual): you write every step yourself, one after another. Gives: the whole "
    "conversation behind every edit, no briefs, nothing verified twice. Costs: the slowest; all "
    "code on the session model; a long plan fills the context.\n"
    "- Lead with subagents (/apogee:lead plan): Sonnet workers build the units, in parallel where "
    "their files are disjoint; you verify each diff, commit, and run the finish. Gives: the fastest for two or "
    "more disjoint units; code on a cheaper tier; your context kept for judgement. Costs: a "
    "worker sees only its brief; verification on top; no gain for a single small unit.\n"
    "- Lead as a team (--team): teammates message each other while they build. Gives: the only "
    "mode where parts are agreed during the build (a contract between layers, competing "
    "hypotheses on a bug). Costs: every teammate is a full session; experimental, needs "
    "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1; for cleanly split units it only costs more.\n"
    "- Lead through a workflow (--workflow): a script fans the units out. Gives: wide uniform "
    "work (about six or more units of one kind) done the same way each. Costs: the largest burst "
    "of agents and tokens; nothing for a few distinct units.\n"
    "Tags, each on the one option it is true of for this plan: fastest; cheapest (solo for a "
    "plan of one unit, else lead with subagents); fullest context (solo); "
    "most expensive.\n"
    "Recommend by the plan's shape, never by the session model or by token cost alone: one unit, "
    "however many files it touches, or units each smaller than the brief it would need: solo; "
    "two or more units worth a brief: lead with subagents; parts that cannot be specified up "
    "front: team; about six or more uniform units: workflow. The answer starts "
    "that mode on any model. Whether to ask is not your call: a one-step plan, a research "
    "plan or a plan with nothing to split yet is asked too. Only three cases skip the question: "
    "the user already chose (/apogee:plan-feature --lead, or said how in this conversation); the "
    "session is unattended (take as usual, note it in the report); the plan was /apogee:init's. "
)

BR_RECORD = (
    "This is a beads project: unless the plan was /apogee:init's, before the question RECORD the "
    "plan in br: an epic "
    "(`br create \"<feature>\" -t epic --slug <id> --json`) and one child step per task "
    "(`br create \"<step>\" -t task --parent <epicId> -l <repo> [--deps blocks:<id>] --json`). "
    "A plan of several epics (a milestone plan) records every epic in the plan's order, with "
    "`-p 1` for a must-have item, `-p 2` for a nice-to-have, and for an `item: none` epic the "
    "priority of the first epic that needs it; and every order the plan's table names (a "
    "dependency or shared files) as `br dep add <laterEpic> <earlierEpic>`, so br hands them out "
    "in that order. "
    "Then `br dep cycles` (must be empty). The answer decides what runs next: as usual in a "
    "git-flow repo is /apogee:run-plan, which opens the branch per epic and claims each step; "
    "without git-flow, claim the first step yourself "
    "(`br update <id> --claim --actor \"${BR_ACTOR:-assistant}\"`), and for several epics take "
    "the next from `br ready -t epic` once one is done; a lead mode runs "
    "/apogee:lead plan, whose /apogee:start links the epic (for several epics, wave by wave: "
    "every epic of a wave at once, each in its own worktree). Keep br current as you work. "
)

ROADMAP_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                          "skills", "roadmap", "scripts", "roadmap.py")

ROADMAP_LINK = (
    "The project has a roadmap: link each epic to the item its `item:` line names (after "
    "`/apogee:roadmap add` when it says `add`) right after creating it, "
    f"`python3 \"{ROADMAP_PY}\" link <item> --epic <epicId>` (`<item>` is the scope id, "
    "`<track>:<id>` for another track, or `none` for technical work and fixes), so run-plan "
    "builds it in its milestone. `add` may leave the idea in `Later`, which `link` refuses: "
    "then link the epic `none` and say in the report that the idea is in `Later`. "
    "A plan of whole milestones (not of single items) also records where it ends, "
    f"`python3 \"{ROADMAP_PY}\" through <roadmap directory> M<last>`: a run closes and starts "
    "milestones up to there and no further. "
)


def _has_roadmap(root: str) -> bool:
    directory = os.path.join(root, "docs", "apogee", "roadmap")
    try:
        return any(n.startswith("roadmap") and n.endswith(".md") for n in os.listdir(directory))
    except OSError:
        return False


def _find_up(start: str, name: str) -> "str | None":
    """Nearest ancestor of `start` (itself included) holding a directory `name`, or None."""
    d = os.path.abspath(start)
    while True:
        if os.path.isdir(os.path.join(d, name)):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _plan_approved(tool_response: object) -> bool:
    """True unless the ExitPlanMode response says the plan was not accepted.

    PostToolUse only fires for a completed call, but the harness still reports the outcome in
    `tool_response` (a dict carrying `plan`, `filePath` and status flags). A dict with a non-empty
    `plan` and no rejection wording is the approved shape. A bare string or an error-looking payload
    is treated as not approved. A missing field is treated as approved: older harness versions did
    not pass it, and the directive is context, not enforcement.
    """
    if tool_response is None:
        return True
    if not isinstance(tool_response, dict):
        return False
    # Free text is not scanned: a plan may say "reject invalid tokens", a file may be named
    # cancel-stale-jobs.md.
    status = {k: v for k, v in tool_response.items() if k not in ("plan", "filePath")}
    flat = json.dumps(status).lower()
    if "reject" in flat or "denied" in flat or "cancel" in flat:
        return False
    return bool(tool_response.get("plan")) or "error" not in tool_response


def directive(cwd: str) -> str:
    """The context to inject for an approved plan in `cwd`, or "" outside an Apogee project."""
    beads_root = _find_up(cwd, ".beads")
    if beads_root is None:
        return QUESTION if _find_up(cwd, os.path.join("docs", "apogee")) else ""
    return QUESTION + BR_RECORD + (ROADMAP_LINK if _has_roadmap(beads_root) else "")


def main() -> None:
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    cwd = data.get("cwd") or os.getcwd()
    if not os.path.isdir(cwd) or not _plan_approved(data.get("tool_response")):
        return
    text = directive(cwd)
    if not text:
        return
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": text.strip(),
        }
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)

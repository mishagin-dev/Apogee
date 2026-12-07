#!/usr/bin/env python3
"""
PostToolUse hook (matcher: ExitPlanMode): after an approved plan, the agent's next step is the
user's choice of how to carry it out, asked through AskUserQuestion; in a beads project the plan
is recorded in br first.

The directive names the question as the next call and lists the only cases that skip it: an
earlier wording that handed the plan to /apogee:run-plan "without asking" won over
/apogee:plan-feature's question, and agents skipped it. Context, not enforcement (ADR 0005).

Scope: GLOBAL hook, self-gates to Apogee projects (`docs/apogee/` or `.beads/` in cwd or above).
Fail-open: any error -> no output.
"""

import json
import os
import sys

QUESTION = (
    "A plan was just approved. Your NEXT tool call is AskUserQuestion: one question, how to carry "
    "the plan out, with four options: as usual; lead with subagents (/apogee:lead plan); lead as a "
    "team (--team); lead through a workflow (--workflow). Recommend lead with subagents on a Fable "
    "session, as usual on any other. Whether to ask is not your call: a one-step plan, a research "
    "plan or a plan with nothing to split yet is asked too. Only three cases skip the question: "
    "the user already chose (/apogee:plan-feature --lead, or said how in this conversation); the "
    "session is unattended (take as usual, note it in the report); the plan was /apogee:init's. "
)

BR_RECORD = (
    "This is a beads project: unless the plan was /apogee:init's, before the question RECORD the "
    "plan in br: an epic "
    "(`br create \"<feature>\" -t epic --slug <id> --json`) and one child step per task "
    "(`br create \"<step>\" -t task --parent <epicId> -l <repo> [--deps blocks:<id>] --json`), "
    "then `br dep cycles` (must be empty). The answer decides what runs next: as usual in a "
    "git-flow repo is /apogee:run-plan, which opens the branch per epic and claims each step; "
    "without git-flow, claim the first step yourself "
    "(`br update <id> --claim --actor \"${BR_ACTOR:-assistant}\"`); a lead mode runs "
    "/apogee:lead plan, whose /apogee:start links the epic. Keep br current as you work. "
)


def _find_up(start: str, name: str):
    """Nearest ancestor of `start` (itself included) holding a directory `name`, or None."""
    d = os.path.abspath(start)
    while True:
        if os.path.isdir(os.path.join(d, name)):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _plan_approved(tool_response) -> bool:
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
    beads = _find_up(cwd, ".beads") is not None
    if not beads and _find_up(cwd, os.path.join("docs", "apogee")) is None:
        return ""
    return QUESTION + (BR_RECORD if beads else "")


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

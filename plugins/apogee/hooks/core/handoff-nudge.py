#!/usr/bin/env python3
"""
UserPromptSubmit, Stop and PreCompact hook: move a long session to a fresh one before it compacts.

A hook cannot run a skill, so every mode only shapes what the agent does next. Gated on a
`docs/apogee/` directory at cwd or above, like the rules injection.

The thresholds hang off one number, the auto-compact window: `CLAUDE_CODE_AUTO_COMPACT_WINDOW`,
the variable Claude Code itself compacts at (`500k`, `1M`, `400000`), else 200k, which a 200k
model can reach (a 1M session compacts near 400k by default; set the variable to match). A window
set only through `/autocompact` is not visible to a hook; set the variable instead. The margin is 100k (a quarter of a smaller window), room for the longest
autonomous turn plus the handoff itself:

- **soft** = window - 2 margins. UserPromptSubmit (default mode) tells the agent, once per
  session, to offer `/apogee:handoff` and `/clear` at the next natural break.
- **hard** = window - 1 margin, checked at two points, once each per session:
  - PostToolUse (`--tool`), mid-turn: a long autonomous turn can cross the window before it ends
    (Claude Code also compacts some 25-30k before the window), so the agent is told to finish
    the current step, write the handoff and stop.
  - Stop (`--stop`), at the end of a turn: `decision: block`, so the agent writes the handoff
    itself, with the whole conversation in view, and asks for `/clear`. Skipped when a handoff
    was written after the mid-turn notice. A Stop hook fires only when the agent has finished
    responding, so no work is cut off.
- **PreCompact** (`--precompact`). Stdout becomes instructions for the compaction summary, so a
  compaction that happens anyway keeps what a handoff would. It never blocks: a blocked
  automatic compaction leaves the context to overflow.

The context size is the last main-chain assistant turn's input, cache-read and cache-write tokens
in the transcript; 0 after a compaction.

**Unattended sessions.** Nobody is there to run `/clear`, so a forced handoff would only stop the
work. The `apogee:unattended` skill marks the session: through PostToolUse when an agent calls it
with the Skill tool, through UserPromptSubmit when the user types `/apogee:unattended`. In a marked
session the soft, mid-turn and Stop prompts stay silent and auto-compaction runs as usual; only
the PreCompact shaping remains.

Fail-open: any error exits 0 with no output.
"""

import json
import os
import sys

# Without the variable the hook cannot tell a 1M session from a 200k one, which compacts near
# 170k; 200k keeps both thresholds reachable there. A 1M user sets the variable.
DEFAULT_WINDOW = 200_000
MARGIN = 100_000
# Rough size of a tool result still on its way into the context; errs towards more tokens.
CHARS_PER_TOKEN = 3
# Claude Code truncates large results and images cost little, so one result counts at most this.
MAX_PENDING_TOKENS = 30_000
# The transcript can be large; the last turns are at its end.
TAIL_BYTES = 512 * 1024
MARKER = "/tmp/apogee-handoff-{mode}-{sid}"

PRECOMPACT_INSTRUCTIONS = (
    "Shape the summary as a handoff to a session that has never seen this conversation: the goal "
    "in the user's terms; the branch, HEAD, uncommitted files and the last test result; what is "
    "done; each decision with its reason and what the user ruled out; what was tried and failed, "
    "and why; open questions and whose call they are; the exact next step; the files to read "
    "first."
)


def has_apogee_docs(start: str) -> bool:
    dir_ = os.path.abspath(start)
    while True:
        if os.path.isdir(os.path.join(dir_, "docs", "apogee")):
            return True
        parent = os.path.dirname(dir_)
        if parent == dir_:
            return False
        dir_ = parent


def compact_window() -> int:
    """The auto-compact window in tokens: CLAUDE_CODE_AUTO_COMPACT_WINDOW, else DEFAULT_WINDOW."""
    raw = os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW", "").strip().lower()
    scale = {"k": 1_000, "m": 1_000_000}.get(raw[-1:], 1)
    try:
        value = float(raw[:-1] if scale > 1 else raw)
    except ValueError:
        return DEFAULT_WINDOW
    tokens = int(value * scale)
    if scale == 1 and tokens <= 1000:  # a bare 500 means 500k, as in autoCompactWindow
        tokens *= 1000
    return tokens if tokens >= 100_000 else DEFAULT_WINDOW


def thresholds() -> tuple[int, int]:
    """(soft, hard) context sizes for the offer and the forced handoff."""
    window = compact_window()
    margin = min(MARGIN, window // 4)
    return window - 2 * margin, window - margin


UNATTENDED_SKILL = "apogee:unattended"


def mark_unattended(sid: str) -> None:
    try:
        open(MARKER.format(mode="unattended", sid=sid), "w").close()
    except OSError:
        pass


def unattended(sid: str) -> bool:
    return os.path.exists(MARKER.format(mode="unattended", sid=sid))


def calls_unattended(payload: dict) -> bool:
    """True when the payload invokes the unattended skill: a Skill tool call or a typed command."""
    if payload.get("tool_name") == "Skill":
        skill = str((payload.get("tool_input") or {}).get("skill", ""))
        return skill in (UNATTENDED_SKILL, "unattended")
    words = str(payload.get("prompt", "")).split()
    return bool(words) and words[0] in ("/" + UNATTENDED_SKILL, "/unattended")


def first_time(mode: str, sid: str) -> bool:
    """True the first time `mode` fires in session `sid`; marks it as fired."""
    marker = MARKER.format(mode=mode, sid=sid)
    if os.path.exists(marker):
        return False
    try:
        open(marker, "w").close()
    except OSError:
        return False
    return True


def context_tokens(transcript: str) -> int:
    """Context size of the last main-chain assistant turn in the transcript; 0 if unknown or
    compacted since."""
    try:
        with open(transcript, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL_BYTES))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return 0
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("subtype") == "compact_boundary" or entry.get("isCompactSummary"):
            return 0  # compacted since the last turn; its usage is not the context any more
        message = entry.get("message")
        if entry.get("type") != "assistant" or entry.get("isSidechain") or not isinstance(message, dict):
            continue
        usage = message.get("usage") or {}
        total = sum(int(usage.get(k) or 0) for k in
                    ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if total:
            return total
    return 0


def nudge(payload: dict) -> str:
    """The soft reminder for this prompt, or '' when it does not apply or already fired."""
    if not has_apogee_docs(payload.get("cwd") or os.getcwd()) or unattended(payload.get("session_id", "unknown")):
        return ""
    tokens = context_tokens(payload.get("transcript_path") or "")
    soft, _ = thresholds()
    if tokens < soft or not first_time("soft", payload.get("session_id", "unknown")):
        return ""
    return (
        f"The context is about {tokens // 1000}k tokens, of {compact_window() // 1000}k at which "
        "it compacts. At the next natural break (a step finished, tests green, not mid-edit), "
        "tell the user in one line and offer /apogee:handoff followed by /clear, so the task "
        "continues in a fresh session. Do it once; if they decline, carry on."
    )


def tool_notice(payload: dict) -> str:
    """Mid-turn: the notice to wrap up and hand over, or '' when it does not apply or fired."""
    sid = payload.get("session_id", "unknown")
    if (payload.get("agent_id") or os.path.exists(MARKER.format(mode="tool", sid=sid))
            or unattended(sid) or not has_apogee_docs(payload.get("cwd") or os.getcwd())):
        return ""  # a subagent's call, or nothing left to say: skip the transcript read
    # The transcript holds the request that called the tool; its result joins the next one.
    pending = min(len(json.dumps(payload.get("tool_response", ""))) // CHARS_PER_TOKEN,
                  MAX_PENDING_TOKENS)
    tokens = context_tokens(payload.get("transcript_path") or "") + pending
    _, hard = thresholds()
    if tokens < hard or not first_time("tool", payload.get("session_id", "unknown")):
        return ""
    return (
        f"The context is about {tokens // 1000}k tokens, close to the {compact_window() // 1000}k "
        "at which it compacts. Finish the step in hand (do not start a new one), then run the "
        "apogee:handoff skill and tell the user in one line to run /clear to continue in a fresh "
        "session."
    )


def handed_over_since_notice(cwd: str, sid: str) -> bool:
    """True when docs/apogee/handoff.md was written after this session's mid-turn notice."""
    docs = cwd
    while not os.path.isdir(os.path.join(docs, "docs", "apogee")):
        parent = os.path.dirname(docs)
        if parent == docs:
            return False
        docs = parent
    try:
        notice = os.path.getmtime(MARKER.format(mode="tool", sid=sid))
        return os.path.getmtime(os.path.join(docs, "docs", "apogee", "handoff.md")) >= notice
    except OSError:
        return False


def stop_block(payload: dict) -> str:
    """The reason to keep the agent going to write the handoff, or '' to let it stop."""
    cwd = os.path.abspath(payload.get("cwd") or os.getcwd())
    sid = payload.get("session_id", "unknown")
    if payload.get("stop_hook_active") or not has_apogee_docs(cwd) or unattended(sid):
        return ""
    tokens = context_tokens(payload.get("transcript_path") or "")
    _, hard = thresholds()
    if tokens < hard or handed_over_since_notice(cwd, sid) or not first_time("hard", sid):
        return ""
    return (
        f"The context is about {tokens // 1000}k tokens, close to the {compact_window() // 1000}k "
        "at which it compacts. Before stopping, run the apogee:handoff skill now, then tell the "
        "user in one line that the handoff is written and to run /clear to continue in a fresh "
        "session. Do nothing else."
    )


def main() -> None:
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    if "--precompact" in sys.argv:
        if has_apogee_docs(payload.get("cwd") or os.getcwd()):
            print(PRECOMPACT_INSTRUCTIONS)
        return
    if calls_unattended(payload) and not payload.get("agent_id"):
        mark_unattended(payload.get("session_id", "unknown"))
        return
    if "--tool" in sys.argv:
        text = tool_notice(payload)
        if text:
            print(json.dumps({
                "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}
            }))
        return
    if "--stop" in sys.argv:
        reason = stop_block(payload)
        if reason:
            print(json.dumps({"decision": "block", "reason": reason}))
        return
    text = nudge(payload)
    if text:
        print(json.dumps({
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}
        }))


def _run_self_test() -> None:
    """Run: python3 handoff-nudge.py --test"""
    import tempfile
    import uuid

    ok = True
    os.environ.pop("CLAUDE_CODE_AUTO_COMPACT_WINDOW", None)  # the user's setting must not skew it

    def check(label, got, want):
        nonlocal ok
        if got != want:
            ok = False
        print(f"  {'ok  ' if got == want else 'FAIL'} {label}: {got!r} (want {want!r})")

    def turn(tokens, sidechain=False, kind="assistant"):
        usage = {"input_tokens": 2, "cache_read_input_tokens": tokens - 2,
                 "cache_creation_input_tokens": 0, "output_tokens": 10}
        return json.dumps({"type": kind, "isSidechain": sidechain,
                           "message": {"role": kind, "usage": usage}})

    def window(value):
        os.environ["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = value
        return compact_window()

    check("window: suffixes, bare thousands, junk", [window(v) for v in ("500k", "1M", "450000", "500", "junk", "50k")],
          [500_000, 1_000_000, 450_000, 500_000, 200_000, 200_000])
    window("500k")
    check("thresholds at 500k", thresholds(), (300_000, 400_000))
    window("200k")
    check("thresholds at 200k: a quarter as margin", thresholds(), (100_000, 150_000))
    os.environ["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = "400k"  # the cases below are written for 400k

    markers = []

    def payload_for(transcript, cwd, **extra):
        sid = f"test-{uuid.uuid4()}"
        markers.extend(MARKER.format(mode=m, sid=sid) for m in ("soft", "hard", "tool", "unattended"))
        return {"cwd": cwd, "transcript_path": transcript, "session_id": sid, **extra}

    with tempfile.TemporaryDirectory() as tmp:
        transcript = os.path.join(tmp, "t.jsonl")
        with open(transcript, "w") as f:
            f.write("\n".join([turn(50_000), turn(250_000), turn(900_000, sidechain=True),
                               json.dumps({"type": "user", "message": "hi"}), "not json"]) + "\n")
        check("last main-chain turn, sidechains skipped", context_tokens(transcript), 250_000)
        check("missing transcript -> 0", context_tokens(os.path.join(tmp, "none")), 0)
        compacted = os.path.join(tmp, "c.jsonl")
        with open(compacted, "w") as f:
            f.write("\n".join([turn(180_000), json.dumps({"type": "system", "subtype": "compact_boundary"}),
                               json.dumps({"type": "user", "isCompactSummary": True})]) + "\n")
        check("compacted after the last turn -> 0", context_tokens(compacted), 0)
        big = os.path.join(tmp, "big.jsonl")
        with open(big, "w") as f:
            f.write(turn(320_000) + "\n")

        try:
            check("no docs/apogee -> silent", (nudge(payload_for(transcript, tmp)),
                                               stop_block(payload_for(big, tmp))), ("", ""))
            os.makedirs(os.path.join(tmp, "docs", "apogee"))
            p = payload_for(transcript, tmp)
            check("soft: over 200k -> offer, once", ("/apogee:handoff" in nudge(p), nudge(p)), (True, ""))
            check("hard: under 300k -> lets it stop", stop_block(payload_for(transcript, tmp)), "")
            p = payload_for(big, tmp)
            check("hard: over 300k -> blocks once", ("apogee:handoff" in stop_block(p), stop_block(p)),
                  (True, ""))
            check("hard: already continuing for a stop hook -> lets it stop",
                  stop_block(payload_for(big, tmp, stop_hook_active=True)), "")
            near = os.path.join(tmp, "near.jsonl")
            with open(near, "w") as f:
                f.write(turn(280_000) + "\n")
            check("tool: a pending result counts, up to a cap",
                  ["apogee:handoff" in tool_notice(payload_for(t, tmp, tool_response={"content": "x" * n}))
                   for t, n in ((near, 180_000), (transcript, 3_000_000))], [True, False])
            check("tool: a huge result early in the session does not fire",
                  tool_notice(payload_for(os.path.join(tmp, "none"), tmp, tool_response={"content": "x" * 3_000_000})), "")
            check("tool: a subagent's call is skipped",
                  tool_notice(payload_for(big, tmp, agent_id="a1")), "")
            p = payload_for(big, tmp)
            check("tool: over 300k mid-turn -> notice once", ("apogee:handoff" in tool_notice(p), tool_notice(p)),
                  (True, ""))
            import time
            time.sleep(0.05)
            with open(os.path.join(tmp, "docs", "apogee", "handoff.md"), "w") as f:
                f.write("# Handoff\n")
            check("stop: handoff written after the notice -> lets it stop", stop_block(p), "")
            q = payload_for(big, tmp)
            check("stop: an older handoff does not count", "apogee:handoff" in stop_block(q), True)
            check("unattended: skill call, typed command, anything else",
                  [calls_unattended(x) for x in (
                      {"tool_name": "Skill", "tool_input": {"skill": "apogee:unattended"}},
                      {"prompt": "  /apogee:unattended"},
                      {"tool_name": "Skill", "tool_input": {"skill": "apogee:handoff"}},
                      {"prompt": "what does /apogee:unattended do?"},
                      {"prompt": "/unattended"}, {"prompt": "/apogee:unattended-x"})],
                  [True, True, False, False, True, False])
            u = payload_for(big, tmp)
            mark_unattended(u["session_id"])
            check("unattended session: no offer, no notice, no block",
                  (nudge(u), tool_notice(u), stop_block(u)), ("", "", ""))
        finally:
            for m in markers:
                try:
                    os.remove(m)
                except OSError:
                    pass

        import subprocess
        hook = [sys.executable, os.path.abspath(__file__)]
        inside = subprocess.run(hook + ["--precompact"], input=json.dumps({"cwd": tmp, "trigger": "auto"}),
                                capture_output=True, text=True).stdout
        outside = subprocess.run(hook + ["--precompact"], input=json.dumps({"cwd": "/", "trigger": "auto"}),
                                 capture_output=True, text=True).stdout
        check("precompact: instructions inside docs/apogee, silent outside",
              (inside.strip() == PRECOMPACT_INSTRUCTIONS, outside), (True, ""))
        stop_payload = payload_for(big, tmp)
        out = subprocess.run(hook + ["--stop"], input=json.dumps(stop_payload), capture_output=True, text=True).stdout
        for m in markers:
            try:
                os.remove(m)
            except OSError:
                pass
        check("stop: block envelope", json.loads(out or "{}").get("decision"), "block")
        skill_call = payload_for(big, tmp, tool_name="Skill", tool_input={"skill": "apogee:unattended"})
        out = subprocess.run(hook + ["--tool"], input=json.dumps(skill_call), capture_output=True, text=True).stdout
        check("tool hook on the skill call: marks the session, says nothing",
              (out, unattended(skill_call["session_id"])), ("", True))
        for m in markers:
            try:
                os.remove(m)
            except OSError:
                pass

    print("\n" + ("All tests passed." if ok else "SOME TESTS FAILED."))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    if "--test" in sys.argv:
        _run_self_test()
    else:
        try:
            main()
        except Exception:
            pass
        sys.exit(0)

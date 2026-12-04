#!/usr/bin/env python3
"""
UserPromptSubmit and PreCompact hook: steer a long session towards a handoff.

A hook cannot run a skill, so both modes only shape what the agent does next. Gated on a
`docs/apogee/` directory at cwd or above, like the rules injection.

- **UserPromptSubmit** (default). Reads the context size from the transcript: the last main-chain
  assistant turn's input, cache-read and cache-write tokens. At `APOGEE_HANDOFF_TOKENS` (default
  150000) or more it tells the agent, once per session, to offer `/apogee:handoff` and `/clear` at
  the next natural break.
- **PreCompact** (`--precompact`). Stdout becomes instructions for the compaction summary, so a
  compaction that happens anyway keeps what a handoff would: goal, state, decisions, dead ends,
  next step. It never blocks: a blocked automatic compaction leaves the context to overflow.

Fail-open: any error exits 0 with no output.
"""

import json
import os
import sys

DEFAULT_THRESHOLD = 150_000
# The transcript can be large; the last turns are at its end.
TAIL_BYTES = 512 * 1024
MARKER = "/tmp/apogee-handoff-nudge-{sid}"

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


def threshold() -> int:
    try:
        return int(os.environ.get("APOGEE_HANDOFF_TOKENS", DEFAULT_THRESHOLD))
    except ValueError:
        return DEFAULT_THRESHOLD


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
    """The reminder for this prompt, or '' when it does not apply or already fired."""
    cwd = payload.get("cwd") or os.getcwd()
    if not has_apogee_docs(cwd):
        return ""
    tokens = context_tokens(payload.get("transcript_path") or "")
    if tokens < threshold():
        return ""
    marker = MARKER.format(sid=payload.get("session_id", "unknown"))
    if os.path.exists(marker):
        return ""
    try:
        open(marker, "w").close()
    except OSError:
        return ""
    return (
        f"The context is about {tokens // 1000}k tokens. Long contexts degrade and cost more on "
        "every turn. At the next natural break (a step finished, tests green, not mid-edit), tell "
        "the user in one line and offer /apogee:handoff followed by /clear, so the task continues "
        "in a fresh session. Do it once; if they decline, carry on."
    )


def main() -> None:
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    if "--precompact" in sys.argv:
        if has_apogee_docs(payload.get("cwd") or os.getcwd()):
            print(PRECOMPACT_INSTRUCTIONS)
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
    os.environ.pop("APOGEE_HANDOFF_TOKENS", None)  # the user's own setting must not skew the test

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

    with tempfile.TemporaryDirectory() as tmp:
        transcript = os.path.join(tmp, "t.jsonl")
        with open(transcript, "w") as f:
            f.write("\n".join([turn(50_000), turn(160_000), turn(900_000, sidechain=True),
                               json.dumps({"type": "user", "message": "hi"}), "not json"]) + "\n")
        check("last main-chain turn, sidechains skipped", context_tokens(transcript), 160_000)
        check("missing transcript -> 0", context_tokens(os.path.join(tmp, "none")), 0)
        compacted = os.path.join(tmp, "c.jsonl")
        with open(compacted, "w") as f:
            f.write("\n".join([turn(180_000), json.dumps({"type": "system", "subtype": "compact_boundary"}),
                               json.dumps({"type": "user", "isCompactSummary": True})]) + "\n")
        check("compacted after the last turn -> 0", context_tokens(compacted), 0)

        payload = {"cwd": tmp, "transcript_path": transcript, "session_id": f"test-{uuid.uuid4()}"}
        check("no docs/apogee -> silent", nudge(payload), "")
        os.makedirs(os.path.join(tmp, "docs", "apogee"))
        try:
            check("over threshold -> reminder", "/apogee:handoff" in nudge(payload), True)
            check("second prompt -> silent", nudge(payload), "")
        finally:
            try:
                os.remove(MARKER.format(sid=payload["session_id"]))
            except OSError:
                pass
        os.environ["APOGEE_HANDOFF_TOKENS"] = "200000"
        payload["session_id"] = f"test-{uuid.uuid4()}"
        check("under a raised threshold -> silent", nudge(payload), "")
        import subprocess
        precompact = [sys.executable, os.path.abspath(__file__), "--precompact"]
        inside = subprocess.run(precompact, input=json.dumps({"cwd": tmp, "trigger": "auto"}),
                                capture_output=True, text=True).stdout
        outside = subprocess.run(precompact, input=json.dumps({"cwd": "/", "trigger": "auto"}),
                                 capture_output=True, text=True).stdout
        check("precompact: instructions inside docs/apogee, silent outside",
              (inside.strip() == PRECOMPACT_INSTRUCTIONS, outside), (True, ""))
        os.environ["APOGEE_HANDOFF_TOKENS"] = "junk"
        check("bad threshold -> default", threshold(), DEFAULT_THRESHOLD)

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

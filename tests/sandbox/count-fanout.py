#!/usr/bin/env python3
"""Count how widely a lead run fanned out to subagents, from captured stream-json files.

Usage: count-fanout.py [--json] <run-dir>...
       count-fanout.py --dispatched <stream-file>
       count-fanout.py --test

A run directory holds wave1.jsonl, wave2-control.jsonl, compact.jsonl, wave2-compact.jsonl (any may
be missing) and optionally meta.json, as written by lead-fanout.sh. --dispatched exits 0 once a
stream shows a worker dispatched and the turn ended, 1 otherwise.
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

ALL_WAVES = ("wave1", "wave2-control", "compact", "wave2-compact")
WAVES = ("wave1", "wave2-control", "wave2-compact")
WORKER = "apogee:worker"
AGENT_TOOLS = ("Agent", "Task")
EDIT_TOOLS = ("Edit", "Write", "NotebookEdit")
FINAL_STATUSES = ("completed", "failed", "killed", "stopped", "cancelled")
# The session answers in the operator's language, so the statement may read "Режим: solo" or
# "в режиме lead", with Markdown emphasis around either part. No match prints "-": the session
# named no mode, which is not "solo".
MODE_RE = re.compile(r"(?:mode[*_`]*:|режим\w*:?)[*_`\s]*(lead|solo)", re.IGNORECASE)

Event = dict[str, Any]


def load_events(path: Path) -> tuple[list[Event], int]:
    events: list[Event] = []
    bad = 0
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if isinstance(event, dict):
                events.append(event)
            else:
                bad += 1
    return events, bad


def ends_turn(event: Event) -> bool:
    """True for an event that shows the previous turn is over.

    Print mode writes every result event when the whole call ends, so inside a running call
    the only sign of a finished turn is the init event that opens the next one.
    """
    if event.get("type") == "result":
        return True
    return event.get("type") == "system" and event.get("subtype") == "init"


def dispatched(path: Path) -> bool:
    """True when a worker was started at depth 1 and the turn that started it is over."""
    try:
        events, _ = load_events(path)
    except OSError:
        return False
    started = False
    for event in events:
        if (event.get("type") == "system" and event.get("subtype") == "task_started"
                and event.get("task_type") == "local_agent"
                and event.get("spawn_depth", 1) == 1
                and event.get("subagent_type") == WORKER):
            started = True
        elif started and ends_turn(event):
            return True
    return False


def is_main(event: Event) -> bool:
    return event.get("parent_tool_use_id") is None


def blocks(event: Event) -> list[Event]:
    content = event.get("message", {}).get("content")
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict)]


def parse_time(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def context_tokens(event: Event) -> int | None:
    """Tokens the model read for this response: what the session's context held at that point."""
    usage = event.get("message", {}).get("usage")
    if not isinstance(usage, dict):
        return None
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return sum(usage.get(key) or 0 for key in keys)


def batch_sizes(message_ids: list[str]) -> list[int]:
    counts: dict[str, int] = {}
    for message_id in message_ids:
        counts[message_id] = counts.get(message_id, 0) + 1
    return list(counts.values())


def in_flight_stats(events: list[Event]) -> tuple[int, int, int]:
    """Return (max in flight, max workers in flight, still in flight at the end)."""
    flying: dict[str, str] = {}
    most = most_workers = 0
    for event in events:
        if event.get("type") != "system":
            continue
        subtype = event.get("subtype")
        task_id = event.get("task_id")
        if subtype == "task_started":
            if event.get("task_type") != "local_agent" or event.get("spawn_depth", 1) != 1:
                continue
            flying[task_id] = event.get("subagent_type") or "general-purpose"
            most = max(most, len(flying))
            workers = sum(1 for t in flying.values() if t == WORKER)
            most_workers = max(most_workers, workers)
        elif subtype == "task_notification":
            flying.pop(task_id, None)
        elif subtype == "task_updated":
            patch = event.get("patch")
            if isinstance(patch, dict) and patch.get("status") in FINAL_STATUSES:
                flying.pop(task_id, None)
    return most, most_workers, len(flying)


def wave_metrics(events: list[Event], bad_lines: int = 0) -> dict[str, Any]:
    models: list[str] = []
    mode: str | None = None
    skills: list[str] = []
    calls: list[tuple[str, str, Any]] = []
    main_edits = 0
    denials = [0, 0]
    times: list[float] = []
    first_turn_workers = 0
    first_turn_over = False
    worker_message_ids: dict[str, set[str]] = {}
    ctx_start: int | None = None

    for event in events:
        for key in ("timestamp", "written_at"):
            stamp = parse_time(event.get(key))
            if stamp is not None:
                times.append(stamp)
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "permission_denied":
            denials[1 if event.get("agent_id") else 0] += 1
        if first_turn_workers and ends_turn(event):
            first_turn_over = True
        if kind == "assistant" and not is_main(event) and event.get("subagent_type") == WORKER:
            owner = str(event.get("agent_id") or event.get("parent_tool_use_id"))
            worker_message_ids.setdefault(owner, set()).add(str(event.get("message", {}).get("id")))
        if kind != "assistant" or not is_main(event):
            continue
        if ctx_start is None:
            ctx_start = context_tokens(event)
        model = event.get("message", {}).get("model")
        if model and model not in models:
            models.append(model)
        message_id = str(event.get("message", {}).get("id"))
        for block in blocks(event):
            if block.get("type") == "text" and mode is None:
                found = MODE_RE.search(str(block.get("text", "")))
                if found:
                    mode = found.group(1).lower()
            elif block.get("type") == "tool_use":
                name = block.get("name")
                tool_input = block.get("input")
                if not isinstance(tool_input, dict):
                    tool_input = {}
                if name == "Skill":
                    skills.append(str(tool_input.get("skill")))
                elif name in AGENT_TOOLS:
                    subagent_type = tool_input.get("subagent_type") or "general-purpose"
                    calls.append((message_id, subagent_type, tool_input.get("run_in_background")))
                    if subagent_type == WORKER and not first_turn_over:
                        first_turn_workers += 1
                elif name in EDIT_TOOLS:
                    main_edits += 1

    worker_batches = [n for n in batch_sizes([m for m, t, _ in calls if t == WORKER]) if n]
    types: dict[str, int] = {}
    for _, subagent_type, _ in calls:
        types[subagent_type] = types.get(subagent_type, 0) + 1
    most, most_workers, unfinished = in_flight_stats(events)
    results = [e for e in events if e.get("type") == "result"]
    stats = results[-1].get("subagent_stats") if results else None
    stats = stats if isinstance(stats, dict) else {}
    refused = stats.get("refused")
    turn_counts = [len(ids) for ids in worker_message_ids.values()]

    return {
        "models": models,
        "mode": mode,
        "skills": skills,
        "agents": len(calls),
        "batches": batch_sizes([m for m, _, _ in calls]),
        "worker_batches": worker_batches,
        "max_worker_batch": max(worker_batches, default=0),
        "first_turn_workers": first_turn_workers,
        "worker_turns_max": max(turn_counts) if turn_counts else None,
        "worker_turns_median": statistics.median(turn_counts) if turn_counts else None,
        "max_in_flight": most,
        "max_workers_in_flight": most_workers,
        "unfinished": unfinished,
        "foreground": sum(1 for _, _, bg in calls if bg is False),
        "types": types,
        "main_edits": main_edits,
        "denials": denials,
        "results": len(results),
        "errors": sum(1 for r in results if r.get("is_error") is True),
        "turns": sum(r.get("num_turns", 0) for r in results),
        "spawned": stats.get("spawned"),
        "refused": sum(refused.values()) if isinstance(refused, dict) else None,
        "ctx_start": ctx_start,
        "seconds": int(max(times) - min(times)) if times else 0,
        "bad_lines": bad_lines,
    }


def compact_metrics(events: list[Event], bad_lines: int = 0) -> dict[str, Any]:
    boundary = next((e for e in events if e.get("subtype") == "compact_boundary"), None)
    meta = boundary.get("compact_metadata", {}) if boundary else {}
    return {
        "compacted": boundary is not None,
        "pre_tokens": meta.get("pre_tokens"),
        "post_tokens": meta.get("post_tokens"),
        "bad_lines": bad_lines,
    }


def load_run(run_dir: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    meta_path = run_dir / "meta.json"
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            meta = loaded if isinstance(loaded, dict) else {}
        except (json.JSONDecodeError, OSError):
            meta = {}
    run: dict[str, Any] = {
        "name": run_dir.resolve().name,
        "model": meta.get("model"),
        "task": meta.get("task"),
        "auto": meta.get("auto"),
        "commit": meta.get("repo_commit"),
        "waves": {},
    }
    for wave in ALL_WAVES:
        path = run_dir / f"{wave}.jsonl"
        if not path.is_file():
            run["waves"][wave] = None
            continue
        try:
            events, bad = load_events(path)
        except OSError as err:
            print(f"cannot read {path}: {err}", file=sys.stderr)
            run["waves"][wave] = None
            continue
        run["waves"][wave] = (
            compact_metrics(events, bad) if wave == "compact" else wave_metrics(events, bad)
        )
    return run


def fmt(key: str, value: Any) -> str:
    if key == "denials":
        return f"{value[0]}/{value[1]}"
    if value is None:
        return "-"
    if isinstance(value, bool):
        if key == "compacted":
            return "yes" if value else "no"
        return str(value).lower()
    if isinstance(value, dict):
        return ",".join(f"{k}:{v}" for k, v in value.items()) or "-"
    if isinstance(value, list):
        return ",".join(str(v) for v in value) or "-"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def wave_line(wave: str, metrics: dict[str, Any] | None) -> str:
    if metrics is None:
        return f"{wave} missing"
    fields = [
        f"{k}={fmt(k, v)}" for k, v in metrics.items() if k != "bad_lines" or v
    ]
    return " ".join([wave, *fields])


def run_line(run: dict[str, Any]) -> str:
    return (
        f"run: {run['name']} model={fmt('model', run['model'])} task={fmt('task', run['task'])}"
        f" auto={fmt('auto', run['auto'])} commit={fmt('commit', run['commit'])}"
    )


def group_lines(runs: list[dict[str, Any]]) -> list[str]:
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for run in runs:
        for wave in WAVES:
            metrics = run["waves"][wave]
            if metrics is None:
                continue
            key = (fmt("model", run["model"]), fmt("task", run["task"]),
                   fmt("auto", run["auto"]), wave)
            groups.setdefault(key, []).append(metrics)
    lines = ["groups:"]
    for (model, task, auto, wave), members in groups.items():
        parts = [f"model={model} task={task} auto={auto} {wave} runs={len(members)}"]
        for field in ("first_turn_workers", "max_worker_batch"):
            values = [m[field] for m in members]
            parts.append(
                f"{field}={','.join(str(v) for v in values)}"
                f" median_{field}={statistics.median(values):g}"
            )
        parts.append(f"modes={fmt('modes', [m['mode'] or '-' for m in members])}")
        lines.append(" ".join(parts))
    return lines


def render_text(runs: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for run in runs:
        lines.append(run_line(run))
        for wave in ALL_WAVES:
            lines.append(wave_line(wave, run["waves"][wave]))
    if len(runs) > 1:
        lines.extend(group_lines(runs))
    return lines


def render_json(runs: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for run in runs:
        for wave in ALL_WAVES:
            metrics = run["waves"][wave]
            record: dict[str, Any] = {
                "run": run["name"], "model": run["model"], "task": run["task"],
                "auto": run["auto"], "commit": run["commit"], "wave": wave,
            }
            if metrics is None:
                record["missing"] = True
            else:
                record.update(metrics)
            lines.append(json.dumps(record))
    return lines


def _event(kind: str, subtype: str | None = None, **fields: Any) -> Event:
    event: Event = {"type": kind, **fields}
    if subtype:
        event["subtype"] = subtype
    return event


def _assistant(message_id: str, block: Event, parent: str | None = None, **fields: Any) -> Event:
    usage = {"input_tokens": 3, "cache_read_input_tokens": 40, "cache_creation_input_tokens": 7}
    return _event(
        "assistant", parent_tool_use_id=parent, timestamp="2026-12-09T07:00:00.000Z",
        message={"id": message_id, "model": "claude-test-1", "content": [block], "usage": usage},
        **fields,
    )


def _call(call_id: str, name: str, **tool_input: Any) -> Event:
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}


def _started(task_id: str, subagent_type: str, depth: int = 1) -> Event:
    return _event("system", "task_started", task_id=task_id, task_type="local_agent",
                  subagent_type=subagent_type, spawn_depth=depth)


def _done(task_id: str) -> Event:
    return _event("system", "task_notification", task_id=task_id, status="completed")


def _write(path: Path, events: list[Event], extra: str = "") -> None:
    path.write_text("".join(json.dumps(e) + "\n" for e in events) + extra, encoding="utf-8")


def _fixture_wave1() -> list[Event]:
    worker = {"subagent_type": WORKER, "run_in_background": True}
    return [
        _event("system", "init", session_id="s1"),
        _assistant("m1", {"type": "text", "text": "Plan.\nMode: Lead, as asked."}),
        _assistant("m1", _call("t0", "Skill", skill="apogee:lead")),
        _assistant("m1", _call("t1", "Agent", **worker)),
        _assistant("m1", _call("t2", "Agent", **worker)),
        _assistant("m1", _call("t3", "Agent", **worker)),
        _assistant("m1", _call("t9", "Write", file_path="a.py")),
        _started("a1", WORKER), _started("a2", WORKER), _started("a3", WORKER),
        _started("deep", WORKER, depth=2),
        _assistant("sa1", _call("x1", "Agent", **worker), parent="t1", agent_id="a1",
                   subagent_type=WORKER),
        _assistant("sa2", _call("x2", "Edit", file_path="b.py"), parent="t1", agent_id="a1",
                   subagent_type=WORKER),
        _assistant("sa3", {"type": "text", "text": "done"}, parent="t1", agent_id="a1",
                   subagent_type=WORKER),
        _assistant("sb1", {"type": "text", "text": "done"}, parent="t2", agent_id="a2",
                   subagent_type=WORKER),
        _assistant("sc1", {"type": "text", "text": "done"}, parent="t5", agent_id="a5",
                   subagent_type="apogee:scout"),
        _done("a1"),
        _event("system", "permission_denied", tool_name="Bash"),
        _event("system", "permission_denied", tool_name="Bash", agent_id="a2"),
        _event("result", "success", num_turns=3, is_error=False, written_at="2026-12-09T07:00:10Z",
               subagent_stats={"spawned": 3, "refused": {"budget": 0}}),
        _assistant("m2", _call("t4", "Agent", subagent_type=WORKER, run_in_background=False)),
        _assistant("m2", _call("t5", "Task")),
        _started("a4", WORKER),
        _event("system", "task_updated", task_id="a2", patch={"status": "completed"}),
        _done("a3"), _done("a3"), _done("a4"),
        _event("result", "success", num_turns=2, is_error=True, written_at="2026-12-09T07:00:30Z",
               subagent_stats={"spawned": 5, "refused": {"depth_limit": 1, "budget": 1}}),
    ]


def _fixture_wave1_small() -> list[Event]:
    return [
        _assistant("m1", {"type": "text", "text": "mode: solo"}),
        _assistant("m1", _call("t1", "Agent", subagent_type=WORKER)),
        _started("a1", WORKER),
    ]


def _check_dispatched(root: Path) -> None:
    worker_up = _started("a1", WORKER)
    turn_end = _event("result", "success")
    next_turn = _event("system", "init", session_id="s1")
    cases = {
        "yes": ([worker_up, turn_end], "", 0),
        "next-turn": ([next_turn, worker_up, next_turn], "", 0),
        "init-first": ([next_turn, worker_up], "", 1),
        "no-result": ([worker_up], "", 1),
        "result-first": ([turn_end, worker_up], "", 1),
        "scout": ([_started("a1", "apogee:scout"), turn_end], "", 1),
        "depth2": ([_started("a1", WORKER, depth=2), turn_end], "", 1),
        "cut-after": ([worker_up, turn_end], '{"type": "assistant", "mess', 0),
        "cut-result": ([worker_up], '{"type": "resu', 1),
        "empty": ([], "", 1),
    }
    for name, (events, tail, want) in cases.items():
        path = root / f"dispatched-{name}.jsonl"
        _write(path, events, extra=tail)
        got = main(["--dispatched", str(path)])
        assert got == want, f"--dispatched {name}: got {got}, want {want}"
    assert main(["--dispatched", str(root / "absent.jsonl")]) == 1, "--dispatched missing file"


def _run_self_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        first, second = root / "opus-A-1", root / "opus-A-2"
        first.mkdir()
        second.mkdir()
        _write(first / "wave1.jsonl", _fixture_wave1(), extra="not json\n")
        _write(first / "compact.jsonl", [
            _event("system", "compact_boundary",
                   compact_metadata={"pre_tokens": 100, "post_tokens": 40}),
        ])
        _write(second / "wave1.jsonl", _fixture_wave1_small())
        _write(first / "wave2-control.jsonl", _fixture_wave1_small())
        for run_dir, label in ((first, "1"), (second, "2")):
            meta = {"model": "opus", "task": "A", "auto": False, "repo_commit": "abc1234",
                    "label": label}
            (run_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

        runs = [load_run(first), load_run(second)]
        wave1 = runs[0]["waves"]["wave1"]
        expected = {
            "models": ["claude-test-1"],
            "mode": "lead",
            "skills": ["apogee:lead"],
            "agents": 5,
            "batches": [3, 2],
            "worker_batches": [3, 1],
            "max_worker_batch": 3,
            "first_turn_workers": 3,
            "worker_turns_max": 3,
            "worker_turns_median": 2,
            "max_in_flight": 3,
            "max_workers_in_flight": 3,
            "unfinished": 0,
            "foreground": 1,
            "types": {WORKER: 4, "general-purpose": 1},
            "main_edits": 1,
            "denials": [1, 1],
            "results": 2,
            "errors": 1,
            "turns": 5,
            "spawned": 5,
            "refused": 2,
            "ctx_start": 50,
            "seconds": 30,
            "bad_lines": 1,
        }
        for key, want in expected.items():
            assert wave1[key] == want, f"wave1 {key}: got {wave1[key]!r}, want {want!r}"
        assert runs[0]["waves"]["wave2-compact"] is None
        assert runs[0]["waves"]["compact"] == {
            "compacted": True, "pre_tokens": 100, "post_tokens": 40, "bad_lines": 0,
        }
        small = runs[1]["waves"]["wave1"]
        assert (small["mode"], small["unfinished"], small["max_workers_in_flight"]) == ("solo", 1, 1)
        assert (small["first_turn_workers"], small["worker_turns_max"]) == (1, None)
        two_turns = wave_metrics([
            _assistant("m1", _call("t1", "Agent", subagent_type=WORKER)),
            _event("system", "init", session_id="s1"),
            _assistant("m2", _call("t2", "Agent", subagent_type=WORKER)),
        ])
        assert two_turns["first_turn_workers"] == 1, "the next turn's init ends the first turn"

        text = "\n".join(render_text(runs))
        for needle in (
            "run: opus-A-1 model=opus task=A auto=false commit=abc1234",
            "wave1 models=claude-test-1 mode=lead skills=apogee:lead agents=5 batches=3,2",
            "worker_batches=3,1 max_worker_batch=3", "denials=1/1", "bad_lines=1",
            "worker_turns_max=3 worker_turns_median=2", "first_turn_workers=3 ",
            "compact compacted=yes pre_tokens=100 post_tokens=40", "wave2-compact missing",
            "wave2-control models=claude-test-1 mode=solo",
            "model=opus task=A auto=false wave1 runs=2 first_turn_workers=3,1"
            " median_first_turn_workers=2 max_worker_batch=3,1 median_max_worker_batch=2"
            " modes=lead,solo",
            "wave2-control runs=1 first_turn_workers=1 median_first_turn_workers=1",
        ):
            assert needle in text, f"text output lacks {needle!r}"
        records = [json.loads(line) for line in render_json(runs)]
        assert records[0]["run"] == "opus-A-1" and records[0]["wave"] == "wave1"
        assert records[0]["max_worker_batch"] == 3 and records[3]["missing"] is True
        assert [r["wave"] for r in records[:4]] == list(ALL_WAVES)
        _check_dispatched(root)
    assert fmt("compacted", False) == "no" and fmt("compacted", True) == "yes"
    for text, mode in (("**Mode:** lead", "lead"), ("mode:**solo**", "solo"),
                       ("mode: `lead`", "lead"), ("lead mode is nice", None)):
        found = MODE_RE.search(text)
        assert (found.group(1).lower() if found else None) == mode, f"mode of {text!r}"


def main(argv: list[str]) -> int:
    if argv == ["--test"]:
        try:
            _run_self_test()
        except AssertionError as err:
            print(f"count-fanout self-test FAILED: {err}", file=sys.stderr)
            return 1
        return 0
    if len(argv) == 2 and argv[0] == "--dispatched":
        return 0 if dispatched(Path(argv[1])) else 1
    as_json = "--json" in argv
    dirs = [a for a in argv if a != "--json"]
    if not dirs or any(d.startswith("--") for d in dirs):
        print("usage: count-fanout.py [--json] <run-dir>... | --dispatched <file> | --test", file=sys.stderr)
        return 2
    missing = [d for d in dirs if not Path(d).is_dir()]
    if missing:
        print(f"not a directory: {missing[0]}", file=sys.stderr)
        return 1
    runs = [load_run(Path(d)) for d in dirs]
    print("\n".join(render_json(runs) if as_json else render_text(runs)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

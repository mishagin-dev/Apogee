#!/usr/bin/env python3
"""replay: re-run a finding's recorded steps and report whether the bug still shows.

Usage: replay.py <steps.jsonl> [--session S] [--sandbox DIR] [--device D] [--timeout SECONDS]
       replay.py --test

The file format is in skills/qa/references/findings.md ("The steps format"): one JSON step per
line, the last line an `expect` oracle checked against the last step. Prints one line and exits:
  CONFIRMED                    exit 0   the oracle holds: the bug still shows
  UNCONFIRMED: <what differed> exit 1
  ERROR: <why>                 exit 2   nothing ran, or a step could not run to its end
The whole file is validated before the first step runs. Steps run without a shell. A step its
wrapper refused, and for every driver but `sandbox` a step before the last that exits non-zero,
is an ERROR: the oracle is only checked when the steps before it ran.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from typing import Callable, Dict, List, NamedTuple, NoReturn, Optional, Tuple

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
PLACEHOLDER = re.compile(r"\{(session|sandbox|device)\}")
ORACLE_KEYS = ("exit", "stdout", "stderr")
DEFAULT_TIMEOUT = 60.0

Values = Dict[str, Optional[str]]


class Driver(NamedTuple):
    needs: Optional[str]
    prefix: Callable[[Values], List[str]]
    # Stderr openings that mean the wrapper itself refused or failed: the step did not run.
    own_errors: Tuple[str, ...] = ()
    # False when a non-zero exit before the last step is part of the scenario (the program under
    # test may fail on the way); True when it means the step could not act.
    strict: bool = True


DRIVERS: Dict[str, Driver] = {
    "pw": Driver(
        "session",
        lambda v: ["bash", f"{SCRIPTS}/pw.sh", "run", v["session"]],
        own_errors=("pw.sh:", "usage: pw.sh", "REFUSED "),
    ),
    "sandbox": Driver(
        "sandbox",
        lambda v: ["bash", f"{SCRIPTS}/cli-sandbox.sh", v["sandbox"], "--"],
        own_errors=("cli-sandbox:", "usage: cli-sandbox.sh"),
        strict=False,
    ),
    "adb": Driver("device", lambda v: ["adb", "-s", v["device"]]),
    "idb": Driver(None, lambda v: ["idb"]),
    "simctl": Driver(None, lambda v: ["xcrun", "simctl"]),
    "peekaboo": Driver(None, lambda v: ["peekaboo"]),
}


class ReplayError(Exception):
    pass


class Step(NamedTuple):
    driver: str
    args: List[str]


def parse_steps(text: str, drivers: Dict[str, Driver]) -> Tuple[List[Step], dict]:
    lines = [(n, line) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    objects = []
    for n, line in lines:
        try:
            objects.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ReplayError(f"invalid JSON on line {n}: {exc.msg}")
    if not objects:
        raise ReplayError("no steps")
    last_n = lines[-1][0]
    last = objects[-1]
    if not isinstance(last, dict) or "expect" not in last:
        raise ReplayError(f"line {last_n}: the last line must be an expect object")
    if len(objects) == 1:
        raise ReplayError("no steps")
    steps = [parse_step(n, obj, drivers) for (n, _), obj in zip(lines[:-1], objects[:-1])]
    return steps, parse_expect(last_n, last)


def parse_step(n: int, obj: object, drivers: Dict[str, Driver]) -> Step:
    if not isinstance(obj, dict):
        raise ReplayError(f"line {n}: a step must be an object")
    driver, args = obj.get("driver"), obj.get("args")
    if not isinstance(driver, str) or driver not in drivers:
        raise ReplayError(f"line {n}: unknown driver {driver!r}")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ReplayError(f"line {n}: args must be a list of strings")
    return Step(driver, args)


def parse_expect(n: int, obj: dict) -> dict:
    expect = obj["expect"]
    if len(obj) != 1 or not isinstance(expect, dict) or not expect:
        raise ReplayError(f"line {n}: expect must be the only key, holding at least one of {', '.join(ORACLE_KEYS)}")
    for key, value in expect.items():
        if key not in ORACLE_KEYS:
            raise ReplayError(f"line {n}: unknown expect key {key!r}")
        if key == "exit":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ReplayError(f"line {n}: expect.exit must be an integer")
        elif not isinstance(value, str):
            raise ReplayError(f"line {n}: expect.{key} must be a regex string")
        else:
            try:
                re.compile(value)
            except re.error as exc:
                raise ReplayError(f"invalid regex in expect.{key}: {exc}")
    return expect


def build_argv(step: Step, values: Values, drivers: Dict[str, Driver]) -> List[str]:
    driver = drivers[step.driver]
    if driver.needs is not None and values.get(driver.needs) is None:
        raise ReplayError(f"driver {step.driver!r} needs --{driver.needs}")

    def substitute(arg: str) -> str:
        def value_of(match: re.Match) -> str:
            value = values.get(match.group(1))
            if value is None:
                raise ReplayError(f"placeholder {match.group(0)} used but --{match.group(1)} was not given")
            return value

        return PLACEHOLDER.sub(value_of, arg)

    return driver.prefix(values) + [substitute(a) for a in step.args]


def run_step(n: int, argv: List[str], timeout: float) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv, shell=False, capture_output=True, text=True, errors="replace", timeout=timeout
        )
    except subprocess.TimeoutExpired:
        raise ReplayError(f"step {n} timed out after {timeout:g}s")
    except OSError as exc:
        raise ReplayError(f"step {n} could not start: {exc.strerror or exc}: {argv[0]}")


def check_step_ran(n: int, driver: Driver, result: subprocess.CompletedProcess, last: bool) -> None:
    """Raise when the step did not do what was recorded, so the oracle is never read off it."""
    first_line = result.stderr.strip().split("\n")[0]
    if driver.own_errors and result.stderr.startswith(driver.own_errors):
        raise ReplayError(f"step {n} did not run: {first_line}")
    if driver.strict and not last and result.returncode != 0:
        raise ReplayError(f"step {n} failed with exit {result.returncode}: {first_line}")


def check_oracle(expect: dict, result: subprocess.CompletedProcess) -> List[str]:
    differences = []
    if "exit" in expect and result.returncode != expect["exit"]:
        differences.append(f"exit {result.returncode}, expected {expect['exit']}")
    for key, text in (("stdout", result.stdout), ("stderr", result.stderr)):
        if key in expect and not re.search(expect[key], text):
            differences.append(f"{key} does not match")
    return differences


def replay_text(
    text: str, values: Values, timeout: float, drivers: Dict[str, Driver] = DRIVERS
) -> Tuple[int, str]:
    try:
        steps, expect = parse_steps(text, drivers)
        argvs = [build_argv(step, values, drivers) for step in steps]
        result = None
        for n, (step, argv) in enumerate(zip(steps, argvs), 1):
            result = run_step(n, argv, timeout)
            check_step_ran(n, drivers[step.driver], result, last=n == len(steps))
    except ReplayError as exc:
        return 2, f"ERROR: {' '.join(str(exc).split())}"
    differences = check_oracle(expect, result)
    if differences:
        return 1, f"UNCONFIRMED: {'; '.join(differences)}"
    return 0, "CONFIRMED"


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        print(f"ERROR: {message}")
        sys.exit(2)


def main(argv: List[str]) -> int:
    parser = Parser(prog="replay.py", description=__doc__.split("\n")[0])
    parser.add_argument("steps")
    parser.add_argument("--session")
    parser.add_argument("--sandbox")
    parser.add_argument("--device")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        print("ERROR: --timeout must be positive")
        return 2
    try:
        with open(args.steps, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"ERROR: cannot read {args.steps}: {getattr(exc, 'strerror', None) or exc}")
        return 2
    values: Values = {"session": args.session, "sandbox": args.sandbox, "device": args.device}
    status, line = replay_text(text, values, args.timeout)
    print(line)
    return status


def run_self_test() -> int:
    import contextlib
    import io
    import tempfile

    failed = 0

    def check(label: str, got: object, want: object) -> None:
        nonlocal failed
        good = got == want
        failed += not good
        print(f"{'ok  ' if good else 'FAIL'} {label}" + ("" if good else f": got {got!r}, want {want!r}"))

    def lines(*objects: object) -> str:
        return "\n".join(json.dumps(o) for o in objects) + "\n"

    code = {
        "echo": "import sys, json; print(json.dumps(sys.argv[1:])); print('boom', file=sys.stderr)",
        "code": "import sys; sys.exit(int(sys.argv[1]))",
        "sleep": "import time; time.sleep(5)",
        "touch": "import sys; open(sys.argv[1], 'w').close()",
    }
    fakes = {name: Driver(None, lambda v, c=src: [sys.executable, "-c", c]) for name, src in code.items()}
    fakes["needs_device"] = Driver("device", lambda v: [sys.executable, "-c", code["echo"], v["device"]])
    fakes["loose"] = Driver(None, lambda v: [sys.executable, "-c", code["code"]], strict=False)
    refuse = "import sys; print('wrap: refused', file=sys.stderr); sys.exit(2)"
    fakes["wrapper"] = Driver(None, lambda v: [sys.executable, "-c", refuse], own_errors=("wrap:",), strict=False)
    fakes["missing"] = Driver(None, lambda v: ["/nonexistent/apogee-qa-binary"])
    none: Values = {"session": None, "sandbox": None, "device": None}

    def run(text: str, values: Values = none, timeout: float = 10.0) -> Tuple[int, str]:
        return replay_text(text, values, timeout, fakes)

    def step(driver: str, *args: str) -> dict:
        return {"driver": driver, "args": list(args)}

    full: Values = {"session": "S1", "sandbox": "/sb dir", "device": "emu-1"}
    check("pw argv", build_argv(Step("pw", ["open", "{session}"]), full, DRIVERS),
          ["bash", f"{SCRIPTS}/pw.sh", "run", "S1", "open", "S1"])
    check("sandbox argv", build_argv(Step("sandbox", ["tool", "{sandbox}/x"]), full, DRIVERS),
          ["bash", f"{SCRIPTS}/cli-sandbox.sh", "/sb dir", "--", "tool", "/sb dir/x"])
    check("adb argv", build_argv(Step("adb", ["shell", "{device}{device}"]), full, DRIVERS),
          ["adb", "-s", "emu-1", "shell", "emu-1emu-1"])
    check("idb argv", build_argv(Step("idb", ["--udid", "{device}"]), full, DRIVERS), ["idb", "--udid", "emu-1"])
    check("simctl argv", build_argv(Step("simctl", ["boot", "{device}"]), full, DRIVERS),
          ["xcrun", "simctl", "boot", "emu-1"])
    check("peekaboo argv", build_argv(Step("peekaboo", ["see"]), none, DRIVERS), ["peekaboo", "see"])
    check("placeholder value is not substituted twice",
          build_argv(Step("idb", ["{device}"]), {**full, "device": "{session}"}, DRIVERS), ["idb", "{session}"])

    steps, expect = parse_steps("\n" + lines(step("idb", "a"), step("idb", "b")) + "\n"
                                + lines({"expect": {"exit": 2}}) + "\n\n", DRIVERS)
    check("parse: blank lines ignored", (steps, expect), ([Step("idb", ["a"]), Step("idb", ["b"])], {"exit": 2}))

    for label, text, fragment in [
        ("invalid JSON names the line", lines(step("echo")) + "{oops\n" + lines({"expect": {"exit": 0}}), "line 2"),
        ("missing expect", lines(step("echo"), step("echo")), "expect"),
        ("only expect", lines({"expect": {"exit": 0}}), "no steps"),
        ("empty file", "\n\n", "no steps"),
        ("empty expect", lines(step("echo"), {"expect": {}}), "expect"),
        ("unknown expect key", lines(step("echo"), {"expect": {"status": 1}}), "unknown expect key"),
        ("expect.exit not an integer", lines(step("echo"), {"expect": {"exit": "2"}}), "expect.exit"),
        ("invalid regex", lines(step("echo"), {"expect": {"stdout": "("}}), "invalid regex"),
        ("args not strings", lines({"driver": "echo", "args": [1]}, {"expect": {"exit": 0}}), "args"),
        ("expect line in the middle", lines({"expect": {"exit": 0}}, step("echo"), {"expect": {"exit": 0}}), "line 1"),
    ]:
        status, line = run(text)
        check(f"error: {label}", (status, line.startswith("ERROR: "), fragment in line), (2, True, True))

    check("confirmed: exit", run(lines(step("code", "2"), {"expect": {"exit": 2}})), (0, "CONFIRMED"))
    check("confirmed: stdout", run(lines(step("echo", "x"), {"expect": {"stdout": r'^\["x"\]$'}})), (0, "CONFIRMED"))
    check("confirmed: stderr", run(lines(step("echo"), {"expect": {"stderr": "^boo"}})), (0, "CONFIRMED"))
    check("confirmed: all keys", run(lines(step("echo"), {"expect": {"exit": 0, "stdout": r"\[\]", "stderr": "boom"}})),
          (0, "CONFIRMED"))
    check("oracle checks the last step only",
          run(lines(step("loose", "3"), step("code", "0"), {"expect": {"exit": 0}})), (0, "CONFIRMED"))
    check("a strict driver's failing step stops the replay",
          run(lines(step("code", "3"), step("code", "0"), {"expect": {"exit": 0}})),
          (2, "ERROR: step 1 failed with exit 3:"))
    check("a strict driver's last step may exit non-zero",
          run(lines(step("code", "0"), step("code", "3"), {"expect": {"exit": 3}})), (0, "CONFIRMED"))
    check("a wrapper's own error is never read as the oracle",
          run(lines(step("wrapper"), {"expect": {"exit": 2}})), (2, "ERROR: step 1 did not run: wrap: refused"))
    check("unconfirmed: exit", run(lines(step("code", "0"), {"expect": {"exit": 2}})),
          (1, "UNCONFIRMED: exit 0, expected 2"))
    check("unconfirmed: stdout", run(lines(step("echo"), {"expect": {"stdout": "nope"}})),
          (1, "UNCONFIRMED: stdout does not match"))
    check("unconfirmed: one key failing among several",
          run(lines(step("echo"), {"expect": {"exit": 0, "stderr": "nope"}})),
          (1, "UNCONFIRMED: stderr does not match"))

    with tempfile.TemporaryDirectory() as tmp:
        marker = os.path.join(tmp, "ran")
        status, line = run(lines(step("touch", marker), step("rm-rf", "/"), {"expect": {"exit": 0}}))
        check("unknown driver: refused, nothing ran", (status, "unknown driver" in line, os.path.exists(marker)),
              (2, True, False))
        status, line = run(lines(step("touch", marker), step("needs_device"), {"expect": {"exit": 0}}))
        check("missing flag: refused, nothing ran", (status, "--device" in line, os.path.exists(marker)),
              (2, True, False))
        status, line = run(lines(step("touch", marker), step("echo", "{device}"), {"expect": {"exit": 0}}))
        check("missing placeholder value: refused, nothing ran",
              (status, "{device}" in line, os.path.exists(marker)), (2, True, False))
        check("step running", run(lines(step("touch", marker), {"expect": {"exit": 0}})), (0, "CONFIRMED"))
        check("step ran", os.path.exists(marker), True)

    check("placeholder with its value", run(lines(step("echo", "{device}"), {"expect": {"stdout": "emu-1"}}), full),
          (0, "CONFIRMED"))
    check("driver flag given", run(lines(step("needs_device"), {"expect": {"stdout": "emu-1"}}), full),
          (0, "CONFIRMED"))

    awkward = ["a b", "it's", 'say "hi"', "x;y", "$(touch pwned)", "a|b", "`id`", "$HOME", "> out", "", "é\\n"]
    check("awkward arguments arrive byte for byte",
          run(lines(step("echo", *awkward), {"expect": {"stdout": "^" + re.escape(json.dumps(awkward)) + "$"}})),
          (0, "CONFIRMED"))

    check("step that cannot start", run(lines(step("missing"), {"expect": {"exit": 0}}))[0], 2)
    check("step that times out", run(lines(step("sleep"), {"expect": {"exit": 0}}), none, 0.5),
          (2, "ERROR: step 1 timed out after 0.5s"))

    with contextlib.redirect_stdout(io.StringIO()) as captured:
        status = main(["/nonexistent/steps.jsonl"])
    check("unreadable file", (status, captured.getvalue().startswith("ERROR: cannot read")), (2, True))
    print("all passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

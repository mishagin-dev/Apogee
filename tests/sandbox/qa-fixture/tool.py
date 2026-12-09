#!/usr/bin/env python3
"""A tiny command-line program with planted bugs, for testing the apogee:qa sandbox and replay.

Usage: tool.py --help
       tool.py sum <n>...
       tool.py check <file>
       tool.py parse <file>

What is planted and what is the clean control is listed in expected.json next to this file, not
here: the paid smoke copies this file into the project a tester explores.
"""

import os
import sys
from typing import List

USAGE = "usage: tool.py sum <n>... | check <file> | parse <file> | --help"


def command_sum(args: List[str]) -> int:
    try:
        numbers = [int(arg) for arg in args]
    except ValueError:
        print(f"error: not an integer: {' '.join(args)}", file=sys.stderr)
        return 2
    print(sum(numbers))
    return 0


def command_check(path: str) -> int:
    if not os.path.exists(path):
        print(f"error: file not found: {path}", file=sys.stderr)
        return 0
    print(f"ok: {path}")
    return 0


def command_parse(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except FileNotFoundError:
        print(f"error: file not found: {path}", file=sys.stderr)
        return 1
    print(lines[0])
    return 0


def main(argv: List[str]) -> int:
    if argv == ["--help"]:
        print(USAGE)
        return 0
    if len(argv) >= 2 and argv[0] == "sum":
        return command_sum(argv[1:])
    if len(argv) == 2 and argv[0] == "check":
        return command_check(argv[1])
    if len(argv) == 2 and argv[0] == "parse":
        return command_parse(argv[1])
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

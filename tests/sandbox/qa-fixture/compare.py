#!/usr/bin/env python3
"""Compares an apogee-qa sweep result with expected.json.

Usage: compare.py <sweep.json> <expected.json>

Prints one `ok` or `FAIL` line per expectation: the sweep ran, every planted finding is reported,
no clean page has a finding. Exits 1 on any failure, 2 on bad usage or unreadable input.
"""

import json
import sys
from typing import Dict, List
from urllib.parse import urlparse

Finding = Dict[str, str]


def url_path(url: str) -> str:
    return urlparse(url).path


def touches(finding: Finding, path: str) -> bool:
    return path in (url_path(finding.get("target", "")), url_path(finding.get("page", "")))


def compare(sweep: dict, expected: dict) -> List[str]:
    findings: List[Finding] = sweep.get("findings", [])
    web = expected["web"]
    lines = []
    status = sweep.get("status")
    lines.append(f"{'ok  ' if status == 'ok' else 'FAIL'} sweep status is ok (got {status!r})")
    for item in web["planted"]:
        found = any(f.get("check") == item["check"] and touches(f, item["path"]) for f in findings)
        lines.append(f"{'ok  ' if found else 'FAIL'} planted {item['check']} {item['path']}")
    for path in web["clean"]:
        offending = [f.get("check", "?") for f in findings if touches(f, path)]
        lines.append(f"{'FAIL' if offending else 'ok  '} clean {path}" + (f": {', '.join(offending)}" if offending else ""))
    return lines


def main(argv: List[str]) -> int:
    if len(argv) != 2:
        print("usage: compare.py <sweep.json> <expected.json>", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as handle:
            sweep = json.load(handle)
        with open(argv[1], encoding="utf-8") as handle:
            expected = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"compare.py: {exc}", file=sys.stderr)
        return 2
    lines = compare(sweep, expected)
    print("\n".join(lines))
    return 1 if any(line.startswith("FAIL") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

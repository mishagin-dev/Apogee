#!/usr/bin/env python3
"""hostguard: refuse URLs that do not point at the local machine.

Usage: hostguard.py [--allow-host H]... <url>...
       hostguard.py --test

Exit 0 when every URL is local; otherwise `REFUSED <url>: <reason>` on stderr for each refused
URL and exit 1. Exit 2 on bad usage.

Local: scheme http or https (or the literal about:blank) and a host that is localhost, ends in
.localhost or .test, is in 127.0.0.0/8, is ::1, or matches an --allow-host value (an exact host
or `*.suffix`, case-insensitive).
"""

from __future__ import annotations

import ipaddress
import sys
from urllib.parse import urlsplit

USAGE = "Usage: hostguard.py [--allow-host H]... <url>..."
LOCAL_SUFFIXES = (".localhost", ".test")
LOOPBACK_V4 = ipaddress.ip_network("127.0.0.0/8")


def host_allowed(host: str, allowed: list[str]) -> bool:
    for pattern in (p.lower() for p in allowed):
        if pattern.startswith("*."):
            if host.endswith(pattern[1:]) and len(host) > len(pattern) - 1:
                return True
        elif host == pattern:
            return True
    return False


def is_local_host(host: str) -> bool:
    if host == "localhost" or host.endswith(LOCAL_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.version == 4:
        return address in LOOPBACK_V4
    return address == ipaddress.IPv6Address("::1")


def refusal(url: str, allowed: list[str]) -> str | None:
    """Return the reason the URL is refused, or None when it is local."""
    if url == "about:blank":
        return None
    # Browsers read a backslash as a slash and drop whitespace and control characters, so a URL
    # holding one can name a different host to them than to urlsplit.
    if any(ch == "\\" or ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return "contains a backslash, whitespace or a control character"
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # raises ValueError for a malformed port
    except ValueError as exc:
        return f"unparsable ({exc})"
    if parts.scheme not in ("http", "https"):
        return f"scheme {parts.scheme or 'none'!r} is not http or https"
    if not host:
        return "no host"
    host = host.lower().rstrip(".")
    if is_local_host(host) or host_allowed(host, allowed):
        return None
    return f"host {host} is not local"


def parse_args(argv: list[str]) -> tuple[list[str], list[str]] | None:
    allowed: list[str] = []
    urls: list[str] = []
    i = 0
    while i < len(argv):
        if argv[i] == "--allow-host":
            if i + 1 >= len(argv):
                return None
            allowed.append(argv[i + 1])
            i += 2
        else:
            urls.append(argv[i])
            i += 1
    if not urls:
        return None
    return allowed, urls


def main(argv: list[str]) -> int:
    parsed = parse_args(argv)
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return 2
    allowed, urls = parsed
    status = 0
    for url in urls:
        reason = refusal(url, allowed)
        if reason is not None:
            print(f"REFUSED {url}: {reason}", file=sys.stderr)
            status = 1
    return status


def run_self_test() -> int:
    accepted: list[tuple[str, list[str]]] = [
        ("http://localhost", []),
        ("https://localhost:3000/path?q=1", []),
        ("http://LOCALHOST:8080", []),
        ("http://app.localhost:3000", []),
        ("http://shop.test/", []),
        ("http://127.0.0.1:5173", []),
        ("http://127.1.2.3/", []),
        ("http://[::1]:3000/", []),
        ("about:blank", []),
        ("http://staging.example.com/", ["staging.example.com"]),
        ("http://STAGING.example.com/", ["staging.EXAMPLE.com"]),
        ("http://a.dev.example.com/", ["*.dev.example.com"]),
    ]
    refused: list[tuple[str, list[str]]] = [
        ("https://example.com", []),
        ("http://192.168.1.10", []),
        ("http://10.0.0.1:3000", []),
        ("http://172.16.0.1", []),
        ("http://0.0.0.0:3000", []),
        ("http://128.0.0.1", []),
        ("http://[::2]/", []),
        ("http://localhost@evil.com/", []),
        ("http://evil.com#@localhost", []),
        ("http://localhost.evil.com/", []),
        ("http://evil.com\\@localhost/", []),
        ("http://evil.com\\.localhost/x", []),
        ("http://localhost\\@evil.com/", []),
        ("http://local host/", []),
        ("http://localhost/\tx", []),
        ("http://evil.com\n@localhost/", []),
        ("http://evil.test.com/", []),
        ("ftp://localhost/", []),
        ("file:///etc/passwd", []),
        ("javascript:alert(1)", []),
        ("localhost:3000", []),
        ("", []),
        ("http://", []),
        ("http://[::1/", []),
        ("http://localhost:notaport/", []),
        ("http://other.example.com/", ["staging.example.com"]),
        ("http://example.com/", ["*.example.com"]),
        ("http://evilexample.com/", ["*.example.com"]),
    ]
    failed = 0
    for url, allowed in accepted:
        reason = refusal(url, allowed)
        good = reason is None
        failed += not good
        print(f"{'ok  ' if good else 'FAIL'} accept {url!r} allow={allowed}" + ("" if good else f": {reason}"))
    for url, allowed in refused:
        reason = refusal(url, allowed)
        good = reason is not None
        failed += not good
        print(f"{'ok  ' if good else 'FAIL'} refuse {url!r} allow={allowed}")
    for label, argv, want in [
        ("no arguments", [], 2),
        ("--allow-host without value", ["--allow-host"], 2),
        ("only flags", ["--allow-host", "x.test"], 2),
        ("all local", ["http://localhost", "http://127.0.0.1"], 0),
        ("one refused", ["http://localhost", "https://example.com"], 1),
    ]:
        stderr, sys.stderr = sys.stderr, open("/dev/null", "w")
        try:
            got = main(argv)
        finally:
            sys.stderr.close()
            sys.stderr = stderr
        good = got == want
        failed += not good
        print(f"{'ok  ' if good else 'FAIL'} exit {label}: {got}, want {want}")
    print("all passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

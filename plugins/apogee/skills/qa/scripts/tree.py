#!/usr/bin/env python3
"""
Compact a UI tree dump into short rows, for the tester agent's observe step.

    tree.py android|idb [--all]     reads the dump on stdin, writes rows to stdout
    tree.py --test                  runs the embedded self-test

Input: `android` is the XML of `adb shell uiautomator dump` (anything before the first `<` is
skipped, such as the "UI hierchary dumped to:" status line); `idb` is the JSON of
`idb ui describe-all`.

Output: a first line `# <count> nodes, <shown> shown`, then one row per meaningful node:
`n|role|label|id|bounds|flags`, with `n` running from 1, `bounds` as `x,y,w,h` in the dump's own
units and `flags` a comma-separated subset of FLAG_ORDER. A node is meaningful when it has a
label, an id, or one of ACTION_FLAGS; nodes with zero width or height are dropped; `--all` prints
every node, empty containers and zero-size nodes included.

Exit status: 0 rows written, 1 the dump is unusable (`ERROR: <reason>` on stderr; the caller
retries the dump), 2 bad usage.
"""

import json
import sys
import xml.etree.ElementTree as ET
from typing import Any, Iterator, Optional

MAX_LABEL = 80
MASK = "•••"
FLAG_ORDER = (
    "clickable", "long-clickable", "scrollable", "focusable", "focused",
    "selected", "checked", "disabled", "password",
)
ACTION_FLAGS = frozenset({"clickable", "long-clickable", "scrollable", "focused", "selected", "checked"})
IDLE_ERROR = "could not get idle state"
USAGE = "usage: tree.py android|idb [--all] | tree.py --test"

Node = dict[str, Any]


class DumpError(Exception):
    """The input is not a usable dump; the message is the reason."""


def clean(text: str) -> str:
    """One line, no row separator."""
    return " ".join(text.split()).replace("|", "/")


def truncate(text: str) -> str:
    return text if len(text) <= MAX_LABEL else text[: MAX_LABEL - 1] + "…"


def short_name(name: str, sep: str) -> str:
    """`android.widget.Button` -> `Button`, `com.app:id/login` -> `login`."""
    return name.rsplit(sep, 1)[-1]


def fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def parse_android_bounds(raw: str) -> Optional[tuple[int, int, int, int]]:
    """`[x1,y1][x2,y2]` -> (x, y, w, h)."""
    try:
        first, second = raw.strip("[]").split("][")
        x1, y1 = (int(v) for v in first.split(","))
        x2, y2 = (int(v) for v in second.split(","))
    except ValueError:
        return None
    return x1, y1, x2 - x1, y2 - y1


def android_nodes(text: str) -> Iterator[Node]:
    start = text.find("<")
    if start < 0:
        raise DumpError("input is not XML")
    try:
        root = ET.fromstring(text[start:])
    except ET.ParseError as exc:
        raise DumpError(f"input is not valid XML ({exc})") from exc
    for el in root.iter("node"):
        a = el.attrib
        flags = {f for f in FLAG_ORDER[:7] if a.get(f) == "true"}
        if a.get("enabled") == "false":
            flags.add("disabled")
        if a.get("password") == "true":
            flags.add("password")
            label = MASK
        else:
            label = a.get("text") or a.get("content-desc") or ""
        yield {
            "role": short_name(a.get("class", ""), "."),
            "label": label,
            "id": short_name(a.get("resource-id", ""), "/"),
            "bounds": parse_android_bounds(a.get("bounds", "")),
            "flags": flags,
        }


def idb_walk(items: Any) -> Iterator[Node]:
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        frame = item.get("frame")
        bounds = None
        if isinstance(frame, dict):
            try:
                bounds = tuple(float(frame[k]) for k in ("x", "y", "width", "height"))
            except (KeyError, TypeError, ValueError):
                bounds = None
        value = item.get("AXValue")
        label = item.get("AXLabel") or (str(value) if value not in (None, "") else "")
        yield {
            "role": short_name(str(item.get("type") or item.get("role") or ""), "."),
            "label": str(label),
            "id": str(item.get("AXUniqueId") or ""),
            "bounds": bounds,
            "flags": {"disabled"} if item.get("enabled") is False else set(),
        }
        yield from idb_walk(item.get("children"))


def idb_nodes(text: str) -> Iterator[Node]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DumpError(f"input is not valid JSON ({exc})") from exc
    return idb_walk(data)


def render(nodes: list[Node], show_all: bool) -> list[str]:
    rows: list[str] = []
    for node in nodes:
        b = node["bounds"]
        if not show_all:
            if b is not None and (b[2] <= 0 or b[3] <= 0):
                continue
            if not (node["label"] or node["id"] or node["flags"] & ACTION_FLAGS):
                continue
        label = truncate(clean(node["label"]))
        flags = ",".join(f for f in FLAG_ORDER if f in node["flags"])
        bounds = ",".join(fmt_num(v) for v in b) if b else ""
        rows.append("|".join((str(len(rows) + 1), clean(node["role"]), label, clean(node["id"]), bounds, flags)))
    return rows


def compact(mode: str, text: str, show_all: bool = False) -> str:
    """The whole output for one dump; raises DumpError when the dump is unusable."""
    text = text.strip()
    if not text:
        raise DumpError("empty input")
    if text.startswith("ERROR") and IDLE_ERROR in text:
        raise DumpError(IDLE_ERROR)
    nodes = list(android_nodes(text) if mode == "android" else idb_nodes(text))
    rows = render(nodes, show_all)
    return "\n".join([f"# {len(nodes)} nodes, {len(rows)} shown", *rows])


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--all"]
    if len(args) != 1 or args[0] not in ("android", "idb"):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        print(compact(args[0], sys.stdin.read(), "--all" in argv))
    except DumpError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


ANDROID_SAMPLE = """UI hierchary dumped to: /sdcard/qa-dump.xml
<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node index="0" text="" resource-id="" class="android.widget.FrameLayout" package="com.app" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[0,0][1080,2400]">
    <node index="0" text="Sign in" resource-id="com.app:id/login" class="android.widget.Button" package="com.app" content-desc="" checked="false" clickable="true" enabled="true" focusable="true" focused="true" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[100,200][500,300]" />
    <node index="1" text="" resource-id="" class="android.view.View" package="com.app" content-desc="Close dialog" checked="false" clickable="true" enabled="false" focusable="true" focused="false" scrollable="false" long-clickable="true" password="false" selected="true" bounds="[0,10][50,60]" />
    <node index="2" text="hunter2" resource-id="com.app:id/pw" class="android.widget.EditText" package="com.app" content-desc="" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="false" password="true" selected="false" bounds="[100,320][500,400]" />
    <node index="3" text="" resource-id="" class="android.view.ViewGroup" package="com.app" content-desc="" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[0,400][1080,800]" />
    <node index="4" text="Hidden" resource-id="com.app:id/ghost" class="android.widget.TextView" package="com.app" content-desc="" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[10,10][10,50]" />
    <node index="5" text="Line one&#10;line two | pipe" resource-id="" class="android.widget.TextView" package="com.app" content-desc="" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[0,900][1080,1000]" />
    <node index="6" text="LONG" resource-id="" class="android.widget.TextView" package="com.app" content-desc="" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[0,1000][1080,1100]" />
  </node>
</hierarchy>"""

IDB_SAMPLE = """[
  {"AXLabel": "Welcome", "type": "StaticText", "AXUniqueId": "title", "frame": {"x": 20, "y": 60.5, "width": 200, "height": 30}, "enabled": true},
  {"AXLabel": null, "AXValue": "42", "role": "AXTextField", "frame": {"x": 0, "y": 100, "width": 100, "height": 40}, "enabled": false},
  {"type": "Other", "frame": {"x": 0, "y": 0, "width": 390, "height": 844},
   "children": [
     {"AXLabel": "Nested", "type": "Button", "AXUniqueId": "nested.btn", "frame": {"x": 5, "y": 5, "width": 50, "height": 20}},
     {"type": "Other", "frame": {"x": 0, "y": 0, "width": 0, "height": 10}}
   ]},
  {"AXLabel": "Bare"}
]"""


def _run_self_test() -> None:
    """Run: python3 tree.py --test"""
    ok = True

    def check(label: str, got: Any, want: Any) -> None:
        nonlocal ok
        mark = "✓" if got == want else "✗ FAIL"
        if got != want:
            ok = False
        print(f"  {mark}  {label}: {got!r} (want {want!r})")

    def error_of(mode: str, text: str) -> str:
        try:
            compact(mode, text)
        except DumpError as exc:
            return str(exc)
        return ""

    long_label = "x" * 100
    sample = ANDROID_SAMPLE.replace('text="LONG"', f'text="{long_label}"')
    out = compact("android", sample).split("\n")
    check("android header, status line skipped", out[0], "# 8 nodes, 5 shown")
    check("android row format and flags", out[1], "1|Button|Sign in|login|100,200,400,100|clickable,focusable,focused")
    check("android content-desc label, disabled, selected", out[2],
          "2|View|Close dialog||0,10,50,50|clickable,long-clickable,focusable,selected,disabled")
    check("android password masked", out[3], "3|EditText|•••|pw|100,320,400,80|clickable,focusable,password")
    check("android newline and separator", out[4], "4|TextView|Line one line two / pipe||0,900,1080,100|")
    check("android truncation to 80", out[5].split("|")[2], "x" * 79 + "…")
    check("android row count", len(out), 6)
    check("android 'hunter2' never printed", "hunter2" in "\n".join(out), False)
    check("android empty container and zero width dropped", [r for r in out if "ViewGroup" in r or "Hidden" in r], [])

    everything = compact("android", sample, show_all=True).split("\n")
    check("android --all keeps every node", len(everything), 9)
    check("android --all header", everything[0], "# 8 nodes, 8 shown")

    rows = compact("idb", IDB_SAMPLE).split("\n")
    check("idb header", rows[0], "# 6 nodes, 4 shown")
    check("idb row format", rows[1], "1|StaticText|Welcome|title|20,60.5,200,30|")
    check("idb value as label, disabled", rows[2], "2|AXTextField|42||0,100,100,40|disabled")
    check("idb container without label dropped, child kept", rows[3], "3|Button|Nested|nested.btn|5,5,50,20|")
    check("idb node without frame kept", rows[4], "4||Bare|||")
    check("idb zero-size child dropped", len(rows), 5)
    check("usage error", main(["bogus"]), 2)
    check("idb --all", compact("idb", IDB_SAMPLE, show_all=True).split("\n")[0], "# 6 nodes, 6 shown")

    check("empty input", error_of("android", "  \n"), "empty input")
    check("idle state error", error_of("android", "ERROR: could not get idle state.\n"), IDLE_ERROR)
    check("not XML", error_of("android", "cat: /sdcard/qa-dump.xml: No such file or directory"), "input is not XML")
    check("broken XML", error_of("android", "<hierarchy><node").startswith("input is not valid XML"), True)
    check("not JSON", error_of("idb", "no active integrated display").startswith("input is not valid JSON"), True)
    check("empty idb input", error_of("idb", ""), "empty input")

    print("\n" + ("All tests passed." if ok else "SOME TESTS FAILED."))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        _run_self_test()
    else:
        sys.exit(main(sys.argv[1:]))

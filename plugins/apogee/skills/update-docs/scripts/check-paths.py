#!/usr/bin/env python3
"""check-paths: paths named in agent-context files that are no longer on disk.

Usage: check-paths.py [--root DIR] [FILE...]
       check-paths.py --root WORKTREE --docs MAIN_CHECKOUT
       check-paths.py --test

--docs is for a linked worktree, which holds the code but not the local-only files: they are
read from the other checkout and checked against the root.

Without FILE: every CLAUDE.md under DIR (default: the current directory) and
DIR/docs/apogee/ai-context/*.md. A path is an inline code span with a slash, outside fenced
blocks. It is looked up from the file's directory and from each ancestor up to DIR. A missing one
is reported when its first segment is a directory under one of them, or when it ends in a file
name with an extension, so that branch names and "and/or" are not listed. A finding whose path
ends another path of the tree names that one: it may be written relative to another directory.

It reports and never gates: exit 0 with or without findings, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from typing import Iterator, List, Optional, Sequence, Set, Tuple

# File (relative to the root), line, span as written, hint (empty when the path is nowhere).
Finding = Tuple[str, int, str, str]

SKIP_DIRS = frozenset({".git", "worktrees", ".scratch", "node_modules", "target", "build", "dist",
                       "temp", "tmp", ".venv", "venv"})
# Globs, placeholders, abbreviations (U+2026), variables and command syntax: such a span does not
# name one file.
FORBIDDEN = frozenset("*?<>{}$|=(),;\"'\u2026")
# Absolute, home, option, parent-relative and scoped-package spans are not project paths.
FOREIGN_STARTS = ("/", "~", "-", "..", "@")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
BACKTICKS = re.compile(r"`+")
LINE_REF = re.compile(r":\d+(?:-\d+)?$")
# A letter in the extension keeps version-named branches (`release/5.10.0`) out.
FILE_NAME = re.compile(r".+\.(?=[0-9]*[A-Za-z])[A-Za-z0-9]{1,8}")
HINTS_SHOWN = 3


def warn(message: str) -> None:
    print(f"check-paths.py: {message}", file=sys.stderr)


def warn_unlisted(error: OSError) -> None:
    warn(f"skipped {error.filename}: {error.strerror}")


def tree_paths(root: str) -> List[str]:
    """Files and directories under the root, relative to it. Symlinked directories are not entered."""
    found: List[str] = []
    for directory, subdirs, names in os.walk(root, onerror=warn_unlisted):
        subdirs[:] = [name for name in subdirs if name not in SKIP_DIRS]
        found.extend(os.path.relpath(os.path.join(directory, name), root) for name in subdirs + names)
    return sorted(found)


def context_files(root: str, tree: Sequence[str]) -> List[str]:
    found: Set[str] = {os.path.join(root, path) for path in tree if os.path.basename(path) == "CLAUDE.md"}
    context = os.path.join(root, "docs", "apogee", "ai-context")
    if os.path.isdir(context):
        found.update(os.path.join(context, name) for name in os.listdir(context) if name.endswith(".md"))
    return sorted(path for path in found if os.path.isfile(path))


def prose_lines(text: str) -> Iterator[Tuple[int, str]]:
    """The lines outside fenced code blocks, numbered from 1."""
    fence = ""
    for number, line in enumerate(text.split("\n"), 1):
        match = FENCE.match(line)
        marker, rest = match.groups() if match else ("", "")
        if fence:
            # Only a bare run of the same character, at least as long, closes a block.
            if marker.startswith(fence) and not rest.strip():
                fence = ""
        elif marker and not (marker.startswith("`") and "`" in rest):
            fence = marker
        else:
            yield number, line


def code_spans(line: str) -> Iterator[str]:
    """Contents of the single-backtick spans. A run closes on the next run of the same length."""
    runs = list(BACKTICKS.finditer(line))
    index = 0
    while index < len(runs):
        opening = runs[index]
        width = len(opening.group())
        close = next((later for later in range(index + 1, len(runs))
                      if len(runs[later].group()) == width), None)
        if close is None:
            index += 1
            continue
        if width == 1:
            yield line[opening.end():runs[close].start()]
        index = close + 1


def candidate(span: str) -> Optional[str]:
    """The path a span names, without line reference and trailing punctuation; None if not a path."""
    if ("/" not in span or "://" in span or span.startswith(FOREIGN_STARTS) or ".." in span.split("/")
            or any(char.isspace() or char in FORBIDDEN for char in span)):
        return None
    path = span
    while True:
        trimmed = LINE_REF.sub("", path).rstrip("/.,:")
        if trimmed == path:
            return path
        path = trimmed


def lookup_bases(path: str, root: str) -> List[str]:
    directory = os.path.dirname(path)
    if os.path.commonpath([directory, root]) != root:
        return [directory, root]
    bases = [directory]
    while directory != root:
        directory = os.path.dirname(directory)
        bases.append(directory)
    return bases


def is_missing(path: str, bases: Sequence[str]) -> bool:
    if any(os.path.exists(os.path.join(base, path)) for base in bases):
        return False
    segments = path.split("/")
    # An extension marks a file path even when its whole top directory is gone.
    if len(segments) > 1 and FILE_NAME.fullmatch(segments[-1]):
        return True
    return any(os.path.isdir(os.path.join(base, segments[0])) for base in bases)


def elsewhere(path: str, tree: Sequence[str]) -> str:
    """The hint for a missing path that ends other paths of the tree."""
    suffix = "/" + os.path.normpath(path)
    matches = [other for other in tree if other.endswith(suffix)]
    if not matches:
        return ""
    more = f", +{len(matches) - HINTS_SHOWN} more" if len(matches) > HINTS_SHOWN else ""
    return f" (exists as {', '.join(matches[:HINTS_SHOWN])}{more})"


def scan(path: str, name: str, root: str, tree: Sequence[str]) -> List[Finding]:
    """Findings of one file. `name` is where the file stands in the project, relative to the root."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except UnicodeDecodeError:
        warn(f"skipped {name}: not UTF-8")
        return []
    except OSError as error:
        warn(f"skipped {name}: {error.strerror}")
        return []
    bases = lookup_bases(os.path.normpath(os.path.join(root, name)), root)
    findings: List[Finding] = []
    for number, line in prose_lines(text):
        for span in code_spans(line):
            target = candidate(span)
            if target is not None and is_missing(target, bases):
                findings.append((name, number, span, elsewhere(target, tree)))
    return findings


def resolve_file(path: str) -> str:
    # The directory is resolved like the root, the file name is kept: a symlinked file is looked up
    # from where it is named.
    directory, name = os.path.split(os.path.abspath(path))
    return os.path.join(os.path.realpath(directory), name)


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="check-paths.py",
                                     description="Paths named in agent-context files that are gone.")
    parser.add_argument("--root", default=".")
    parser.add_argument("--docs", metavar="DIR",
                        help="read the context files of this checkout, each as if it stood at the "
                             "same place under the root (a worktree without the local-only files)")
    parser.add_argument("files", nargs="*", metavar="file")
    args = parser.parse_args(argv)
    for directory in (args.root, args.docs):
        if directory is not None and not os.path.isdir(directory):
            parser.error(f"not a directory: {directory}")
    if args.docs and args.files:
        parser.error("--docs takes no file arguments")
    for named in args.files:
        if not os.path.isfile(named):
            parser.error(f"no such file: {named}")

    root = os.path.realpath(args.root)
    docs = os.path.realpath(args.docs) if args.docs else root
    tree = tree_paths(root)
    if args.files:
        paths = sorted({resolve_file(named) for named in args.files})
        named_paths = [(path, os.path.relpath(path, root)) for path in paths]
    else:
        docs_tree = tree if docs == root else tree_paths(docs)
        named_paths = [(path, os.path.relpath(path, docs)) for path in context_files(docs, docs_tree)]
    if not named_paths:
        # Not "OK": nothing was checked, which is what a run against the wrong directory looks like.
        print(f"no context files under {docs}: nothing checked")
        return 0
    findings = sorted({finding for path, name in named_paths for finding in scan(path, name, root, tree)})
    for name, number, span, hint in findings:
        print(f"{name}:{number}: {span}{hint}")
    if not findings:
        print(f"OK: no missing paths in {len(named_paths)} file(s)")
        return 0
    found = sum(1 for finding in findings if finding[3])
    note = f", {found} of them found elsewhere" if found else ""
    print(f"{len(findings)} missing path(s) in {len({finding[0] for finding in findings})} "
          f"of {len(named_paths)} file(s){note}")
    return 0


# self-test

def write(root: str, name: str, *lines: str) -> None:
    path = os.path.join(root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("".join(f"{line}\n" for line in lines))


def cli(cwd: str, *args: str) -> Tuple[int, List[str], str]:
    result = subprocess.run([sys.executable, os.path.abspath(__file__), *args], cwd=cwd,
                            capture_output=True, text=True, timeout=60)
    return result.returncode, result.stdout.splitlines(), result.stderr.strip()


def run_self_test() -> int:
    import tempfile

    failures: List[str] = []

    def check(label: str, got: object, want: object) -> None:
        if got == want:
            print(f"ok   {label}")
        else:
            failures.append(label)
            print(f"FAIL {label}: got {got!r}, want {want!r}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        root = os.path.join(tmp, "project")
        write(root, "tools/real.py")
        write(root, "src/app/main.py")
        write(root, "pkg/lib/here.txt")
        write(root, "CLAUDE.md",
              "See `src/app/main.py`, `src/app/` and `tools/real.py`.",
              "Removed: `tools/shim/run.sh`.",
              "Branch `feature/foo`, `and/or`, ``tools/double``.",
              "```",
              "`tools/fenced`",
              "```",
              "~~~",
              "`tools/tilde`",
              "~~~",
              "````md",
              "```",
              "`tools/inner`",
              "````",
              "Lines: `tools/real.py:12`, `tools/real.py:12-15`.",
              "Lines: `tools/gone.py:12`, `tools/other.py:12-15`.",
              "`tools/a b` `tools/*.sh` `tools/<name>` `https://tools/x` `/tools/abs`",
              "`~/tools/x` `../tools/x` `tools/../x` `@tools/x` `-tools/x`",
              "Abbreviated: `tools/\u2026` `tools/\u2026/run.sh`.",
              "Deleted top directory: `gone/shim/run.sh`, `feature/foo`, `origin/develop`, `gone/shim`.",
              "Deeper: `scripts/helper.sh:7`. Many: `one/conf.yml`.")
        write(root, "plugins/x/scripts/helper.sh")
        for parent in ("a", "b", "c", "d", "e", "node_modules"):
            write(root, f"{parent}/one/conf.yml")
        write(root, "shared/context.md", "Through the link: `gone/linked.sh`.")
        os.makedirs(os.path.join(root, "linked"))
        os.symlink("../shared/context.md", os.path.join(root, "linked", "CLAUDE.md"))
        os.symlink("pkg", os.path.join(root, "pkg-link"))
        write(root, "pkg/CLAUDE.md",
              "Own directory: `lib/here.txt`. Root: `src/app/main.py`.",
              "Removed: `lib/gone.txt`.")
        write(root, "docs/apogee/ai-context/notes.md", "Removed: `tools/from-context/`.")
        for skipped in sorted(SKIP_DIRS):
            write(root, f"{skipped}/x/CLAUDE.md", "`tools/skipped`")

        code, out, err = cli(tmp, "--root", root)
        findings = out[:-1]
        spans = [line.split(" ")[1] for line in findings]
        check("exit code is 0 with findings", (code, err), (0, ""))
        check("an existing path is silent",
              [span for span in spans if span in ("src/app/main.py", "src/app/", "tools/real.py")], [])
        check("a missing path under an existing directory is reported with its line",
              "CLAUDE.md:2: tools/shim/run.sh" in findings, True)
        check("a first segment that does not exist is ignored",
              [span for span in spans if span.startswith(("feature/", "and/"))], [])
        check("a path relative to the nested file's directory is silent", "lib/here.txt" in spans, False)
        check("a path relative to the root is silent in a nested file", "src/app/main.py" in spans, False)
        check("fenced blocks are ignored",
              [span for span in spans if span in ("tools/fenced", "tools/tilde", "tools/inner")], [])
        check("line suffixes are stripped",
              [line for line in findings if line.startswith(("CLAUDE.md:14:", "CLAUDE.md:15:"))],
              ["CLAUDE.md:15: tools/gone.py:12", "CLAUDE.md:15: tools/other.py:12-15"])
        check("skipped directories are not read", "tools/skipped" in spans, False)
        check("spaces, globs, URLs and absolute paths are ignored",
              [line for line in findings if line.startswith(("CLAUDE.md:16:", "CLAUDE.md:17:"))], [])
        check("an abbreviated span is ignored", [span for span in spans if "\u2026" in span], [])
        check("a deleted top directory is reported for a path with an extension",
              "CLAUDE.md:19: gone/shim/run.sh" in findings, True)
        check("without an extension it stays ignored, like a branch name",
              [span for span in spans if span in ("feature/foo", "origin/develop", "gone/shim")], [])
        check("a version-named branch is not a file name",
              [is_missing("release/5.10.0", []), is_missing("gone/lib.h2", [])], [False, True])
        check("a path that exists deeper in the tree gets a hint",
              "CLAUDE.md:20: scripts/helper.sh:7 (exists as plugins/x/scripts/helper.sh)" in findings, True)
        check("more than three matches are counted, skipped directories left out",
              "CLAUDE.md:20: one/conf.yml (exists as a/one/conf.yml, b/one/conf.yml, c/one/conf.yml, +2 more)"
              in findings, True)
        check("a symlinked CLAUDE.md is read under the link's path",
              "linked/CLAUDE.md:1: gone/linked.sh" in findings, True)
        check("a symlinked directory is not walked",
              [line for line in findings if line.startswith("pkg-link/")], [])
        check("the whole report", out, [
            "CLAUDE.md:2: tools/shim/run.sh",
            "CLAUDE.md:15: tools/gone.py:12",
            "CLAUDE.md:15: tools/other.py:12-15",
            "CLAUDE.md:19: gone/shim/run.sh",
            "CLAUDE.md:20: one/conf.yml (exists as a/one/conf.yml, b/one/conf.yml, c/one/conf.yml, +2 more)",
            "CLAUDE.md:20: scripts/helper.sh:7 (exists as plugins/x/scripts/helper.sh)",
            "docs/apogee/ai-context/notes.md:1: tools/from-context/",
            "linked/CLAUDE.md:1: gone/linked.sh",
            "pkg/CLAUDE.md:2: lib/gone.txt",
            "9 missing path(s) in 4 of 4 file(s), 2 of them found elsewhere",
        ])
        check("the root defaults to the current directory", cli(root), (code, out, err))
        check("a named file is read alone, no count of found ones when there are none",
              cli(root, "pkg/CLAUDE.md"),
              (0, ["pkg/CLAUDE.md:2: lib/gone.txt", "1 missing path(s) in 1 of 1 file(s)"], ""))

        clean = os.path.join(tmp, "clean")
        write(clean, "src/a.py")
        write(clean, "CLAUDE.md", "`src/a.py`")
        with open(os.path.join(clean, "src", "CLAUDE.md"), "wb") as handle:
            handle.write(b"\xff\xfe")
        check("nothing missing, a file that is not UTF-8 is skipped", cli(tmp, "--root", clean),
              (0, ["OK: no missing paths in 2 file(s)"], "check-paths.py: skipped src/CLAUDE.md: not UTF-8"))

        # A zone worktree: the code is in one checkout, the local-only docs in another.
        code_tree, docs_tree = os.path.join(tmp, "zone"), os.path.join(tmp, "main")
        write(code_tree, "pkg/new/mod.py")
        write(docs_tree, "pkg/old/mod.py")
        write(docs_tree, "CLAUDE.md", "`pkg/new/mod.py` `pkg/old/mod.py`")
        write(docs_tree, "pkg/CLAUDE.md", "`new/mod.py` `old/mod.py`")
        check("--docs reads another checkout's files against the root",
              cli(tmp, "--root", code_tree, "--docs", docs_tree),
              (0, ["CLAUDE.md:1: pkg/old/mod.py", "pkg/CLAUDE.md:1: old/mod.py",
                   "2 missing path(s) in 2 of 2 file(s)"], ""))
        check("no context file is said, not reported as clean",
              cli(tmp, "--root", code_tree)[:2], (0, [f"no context files under {os.path.realpath(code_tree)}: nothing checked"]))

        code, out, err = cli(tmp, "--root", os.path.join(tmp, "absent"))
        check("a root that is not a directory is a usage error",
              (code, out, "not a directory" in err), (2, [], True))
        code, out, err = cli(root, "absent.md")
        check("a missing named file is a usage error", (code, out, "no such file" in err), (2, [], True))

    print(f"check-paths.py --test: {'FAILED: ' + str(len(failures)) if failures else 'all passed'}")
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(run_self_test())
    sys.exit(main(sys.argv[1:]))

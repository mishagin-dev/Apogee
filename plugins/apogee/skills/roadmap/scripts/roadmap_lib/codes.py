"""What a title or body must not carry: a token of technical shape. A hard class (ids of the tool,
of br and of the tracker, tracked files) is never allowed; a soft class (plan numbers, identifiers,
file-like names) is allowed word by word in the project's terms file."""

from __future__ import annotations

import json
import os
import re
import shlex
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Pattern, Tuple

from .model import (
    BACKTICKED, LINK_KINDS, Add, InputError, Milestone, parse_scope, read_file,
)


class BrKnown(NamedTuple):
    """What the project's br databases know: every issue id and each database's id prefix."""
    ids: List[str]
    prefixes: List[str]


NO_BR = BrKnown([], [])
TERMS_FILE = "terms.json"
# A br hash written without its prefix: four to eight characters with letters and digits both, so
# it cannot be a word (`abc`) or a number (`100`).
BR_HASH = r"(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{4,8}"
SEPARATORS = re.compile(r"[\W_]+")
TRACKER_ID = re.compile(r"[A-Z][A-Z0-9]*-\d+")
# The ids the tool itself issues: an item or an analysis line, and a milestone. A milestone id is
# also a chip and a motorway, so a body may keep it in a code span.
OWN_ID = re.compile(r"(?<![A-Za-z0-9])[CFGQRT]-\d{2,}(?![A-Za-z0-9])")
MILESTONE_ID = re.compile(r"(?<![A-Za-z0-9])M\d{1,2}(?![A-Za-z0-9])")
DOTTED_PIECE = re.compile(r"[^0-9a-z.]+")
VERSION = re.compile(r"v?\d+(?:\.\d+)*")
LETTER_RUN = re.compile(r"(?<![^\W_])[^\W\d_][^\W_]*")
DOTTED_LETTERS = re.compile(r"(?:[^\W\d_]\.)+[^\W\d_]")
LETTER_DOT = re.compile(r"[^\W\d_]\.[^\W_]|[^\W_]\.[^\W\d_]")
HIDDEN_NAME = re.compile(r"\.[^\W\d_]")
COLON_BETWEEN = re.compile(r"[^\W_]::?[^\W_]")
NUMBERS = re.compile(r"\d+(?::\d+)+")
LATIN_SLASH = re.compile(r"[A-Za-z][/\\][A-Za-z]")
CAMEL = re.compile(r"[a-z][A-Z]")
CALL = re.compile(r"[A-Za-z_][\w.]*\(")
SHELL_WORD = re.compile(r"--[A-Za-z]|\$[A-Za-z_]|[^\W_]=[^\W_]")
HYPHEN_CODE = re.compile(r"[^\W\d_][^\W_]*-\d+")
COMMIT_HASH = re.compile(r"[0-9a-f]{7,}")
# What a body keeps refusing outside a code span, by shape: a step id written by its hash
# (`cxi5.17.1.12`, two levels or more, so a version like `v1.2` passes), a plan's own number
# (`E5`, `S7`, `W4`, `R38`: any capital letter and up to three digits).
DOTTED_STEP = re.compile(rf"(?<![\w.-]){BR_HASH}(?:\.\d+){{2,}}(?![\w-])")
PLAN_NUMBER = re.compile(r"(?<![\w.-])[A-Z]\d{1,3}(?![\w-]|\.\d)")

EDGE = "()[]{}«»\"'“”,.;:!?#*`"
SPLIT = re.compile(r"[\s,;]+")


class Context(NamedTuple):
    """What a token is judged against; `make_context` derives it from the project's files."""
    forms: frozenset
    hashes: frozenset
    dotted: frozenset
    slugs: frozenset
    prefix_hash: Optional[Pattern[str]]
    tracker: Optional[Pattern[str]]
    paths: frozenset
    dirs: frozenset
    named: frozenset
    bare: frozenset
    terms: frozenset


def normal(text: str) -> str:
    """`text` in lower case with every run of punctuation as one hyphen, so `Core_zlg9`, `core/zlg9`
    and `core–zlg9` all read `core-zlg9`."""
    return "-".join(part for part in SEPARATORS.split(text.lower()) if part)


def br_parts(issue_id: str, prefixes: List[str]) -> Optional[Tuple[str, str, str, str]]:
    """A br id `<prefix>-[<slug>-]<hash>[.<n>...]` as (prefix, slug, hash, steps), or None when it
    starts with no known prefix."""
    prefix = max((p for p in prefixes if issue_id.startswith(p + "-")), key=len, default=None)
    if prefix is None:
        return None
    base, dot, tail = issue_id[len(prefix) + 1:].partition(".")
    slug, _, hash_part = base.rpartition("-")
    return prefix, slug, hash_part, dot + tail


def tracker_ids(links: Dict[str, Any]) -> List[str]:
    """The `<KEY>-<n>` ids that links.json holds, Linear's and YouTrack's."""
    found: List[str] = []
    for kind in LINK_KINDS:
        records = links.get(kind)
        for record in records.values() if isinstance(records, dict) else []:
            if isinstance(record, dict):
                found += [v for v in (record.get("linear"), record.get("youtrack"))
                          if isinstance(v, str) and TRACKER_ID.fullmatch(v)]
    return found


def make_context(known: BrKnown = NO_BR, tracker: Iterable[str] = (), files: Iterable[str] = (),
                 terms: Iterable[str] = ()) -> Context:
    forms: set = set()
    hashes: set = set()
    dotted: set = set()
    slugs: set = set()
    for issue_id in known.ids:
        forms.add(normal(issue_id))
        parts = br_parts(issue_id, known.prefixes)
        if parts is None:
            continue
        prefix, slug, hash_part, steps = parts
        forms.add(normal(f"{prefix}-{hash_part}"))
        if slug:
            forms.add(normal(f"{slug}-{hash_part}"))
        if steps:
            dotted.add(f"{hash_part}{steps}".lower())
        if "-" in slug:
            slugs.add(slug.lower())
        if re.fullmatch(BR_HASH, hash_part.lower()):
            hashes.add(hash_part.lower())
    prefixes = "|".join(re.escape(normal(p)) for p in known.prefixes)
    keys = sorted({i.split("-", 1)[0] for i in tracker})
    tracked = set(files)
    dirs: set = set()
    for path in tracked:
        while "/" in path:
            path = path.rsplit("/", 1)[0]
            dirs.add(path)
    names = {p.rsplit("/", 1)[-1] for p in tracked if "." in p.rsplit("/", 1)[-1]}
    # A file with no directory and no extension (`Caddyfile`) may be a word: it is only a soft name.
    paths = {p for p in tracked if "/" in p or "." in p}
    return Context(
        frozenset(forms), frozenset(hashes), frozenset(dotted), frozenset(slugs),
        re.compile(rf"(?:{prefixes})-([a-z0-9]{{3,8}})(?:-\d+)*") if prefixes else None,
        re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(map(re.escape, keys + [k.lower() for k in keys]))})-\d+(?!\d)") if keys else None,
        frozenset(paths), frozenset(dirs), frozenset(names),
        frozenset(p for p in tracked if "/" not in p and "." not in p), frozenset(terms))


NO_CONTEXT = make_context()


def load_terms(directory: str) -> Dict[str, str]:
    """The words the owner allowed: `{"terms": {word: date added}}` in the roadmap directory."""
    path = os.path.join(directory, TERMS_FILE)
    if not os.path.isfile(path):
        return {}
    try:
        data = json.loads(read_file(path))
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    terms = data.get("terms") if isinstance(data, dict) else None
    if not isinstance(terms, dict):
        raise InputError(f"{path} must be {{\"terms\": {{\"<word>\": \"<date>\"}}}}")
    return {str(word): str(added) for word, added in terms.items()}


def tokens(text: str) -> List[str]:
    """The runs of non-whitespace of `text`, without the punctuation around them; a `()` stays on
    an identifier, a single leading dot stays on a name (`.env`)."""
    found = []
    for raw in SPLIT.split(text):
        lead = raw.lstrip(EDGE.replace(".", ""))
        dots = len(lead) - len(lead.lstrip("."))
        if dots and not (dots == 1 and lead[1:2].isalpha()):
            lead = lead[dots:]
        core = lead.rstrip(EDGE)
        if core and lead[len(core):].startswith("()"):
            core += "()"
        if core:
            found.append(core)
    return found


def hard_reason(token: str, ctx: Context, title: bool = True) -> Optional[str]:
    """Why `token` is an id or a file of the project, or None. A body (`title=False`) may name a
    file, and its milestone ids are judged with the plan numbers, outside code spans."""
    if OWN_ID.search(token) or (title and MILESTONE_ID.search(token)):
        return "an id of the roadmap"
    parts = normal(token).split("-")
    runs = {"-".join(parts[start:end]) for start in range(len(parts)) for end in range(start + 1, len(parts) + 1)}
    if (ctx.forms & runs or ctx.hashes.intersection(parts)
            or ctx.dotted.intersection(piece.strip(".") for piece in DOTTED_PIECE.split(token.lower()))):
        return "a br id"
    match = ctx.prefix_hash.fullmatch("-".join(parts)) if ctx.prefix_hash else None
    if match and any(c.isdigit() for c in match.group(1)):
        return "a br id"
    if ctx.tracker and ctx.tracker.search(token):
        return "a tracker id"
    if title and (token in ctx.paths or token in ctx.named or ("/" in token and token.rstrip("/") in ctx.dirs)):
        return "a file of the project"
    return None


def soft_reason(token: str, ctx: Context) -> Optional[str]:
    """Why `token` has the shape of a name from code or a plan, or None."""
    if VERSION.fullmatch(token):
        return None
    mixed = any(re.search(r"\d", run) for run in LETTER_RUN.findall(token))
    checks = (
        (mixed, "letters and digits in one word"),
        (COMMIT_HASH.fullmatch(token) is not None and any(c.isdigit() for c in token)
         and any(c.isalpha() for c in token), "a commit hash"),
        ("_" in token, "an underscore"),
        (LATIN_SLASH.search(token) is not None, "a path"),
        (HIDDEN_NAME.match(token) is not None
         or (LETTER_DOT.search(token) is not None and not DOTTED_LETTERS.fullmatch(token)), "a file or a domain name"),
        (COLON_BETWEEN.search(token) is not None and not NUMBERS.fullmatch(token), "a colon between words"),
        (CAMEL.search(token) is not None, "a capital inside a word"),
        (CALL.match(token) is not None, "a call"),
        (SHELL_WORD.search(token) is not None, "a flag, a variable or an assignment"),
        (token.lower() in ctx.slugs, "the slug of a br issue"),
        (HYPHEN_CODE.fullmatch(token) is not None and token == token.upper() and token != token.lower(),
         "capitals and a number with a hyphen"),
        (token in ctx.bare, "a file of the project"),
    )
    return next((reason for hit, reason in checks if hit), None)


def classify(token: str, ctx: Context) -> Optional[Tuple[str, str]]:
    """("hard" | "soft", reason) for a token of technical shape, None for a word. A term does not
    change this: the terms only excuse a soft token (`refused`)."""
    reason = hard_reason(token, ctx)
    if reason:
        return "hard", reason
    reason = soft_reason(token, ctx)
    return ("soft", reason) if reason else None


def refused(text: str, ctx: Context) -> List[Tuple[str, str]]:
    """The tokens of `text` that may not stand in a title, as (token, class), sorted: every hard one
    and each soft one the terms do not allow."""
    found: Dict[str, str] = {}
    for token in tokens(text):
        verdict = classify(token, ctx)
        if verdict and not (verdict[0] == "soft" and token in ctx.terms):
            found[token] = verdict[0]
    return sorted(found.items())


def advice(found: List[Tuple[str, str]]) -> str:
    """The message for refused tokens: what they are and what to do."""
    text = f"names {', '.join(t for t, _ in found)}; it is a title in Linear, read by a person: reword it in words"
    soft = [t for t, kind in found if kind == "soft"]
    if soft:
        dashes = "-- " if any(t.startswith("-") for t in soft) else ""
        text += f", or, for a product or technology name, allow it: roadmap.py term add {dashes}{' '.join(map(shlex.quote, soft))}"
    return text


def body_codes(text: str, ctx: Context) -> Tuple[List[str], List[str]]:
    """The ids a body names, anywhere in it, and the plan numbers and step numbers outside a code
    span that no term allows. A body may name a file."""
    ids = sorted({t for t in tokens(text) if hard_reason(t, ctx, title=False)})
    plain = BACKTICKED.sub(" ", text)
    shapes = {m.group(0) for pattern in (DOTTED_STEP, PLAN_NUMBER) for m in pattern.finditer(plain)}
    return ids, sorted(shapes - set(ids) - ctx.terms)


class TitleProblem(NamedTuple):
    line: int
    ref: str
    subject: str
    found: List[Tuple[str, str]]

    @property
    def message(self) -> str:
        return advice(self.found)


def title_problems(milestones: Iterable[Milestone], ctx: Context) -> List[TitleProblem]:
    """The titles that go to Linear and may not: each milestone's name and each scope item's text,
    finished milestones included, since `sync` publishes those too. `lint`, `sync` and `sync --check` all read the roadmap through this."""
    problems: List[TitleProblem] = []
    for m in milestones:
        titles = [(m.head.no, "milestone name", m.id, m.name)]
        titles += [(i.line, i.id, i.id, i.text) for i in parse_scope(m.entries("Scope"))[0]]
        for line, subject, ref, text in titles:
            found = refused(text, ctx)
            if found:
                problems.append(TitleProblem(line, ref, subject, found))
    return problems


def check_titles(milestones: Iterable[Milestone], add: Add, ctx: Context) -> None:
    """An item's line is its Linear issue's title and the milestone's name its Linear name."""
    for problem in title_problems(milestones, ctx):
        add(problem.line, "title-code", f"{problem.subject} {problem.message}")

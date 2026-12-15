"""What a title or body must not carry: br ids, step ids, plan numbers and file names."""

from __future__ import annotations

import re
from typing import Dict, List, NamedTuple, Optional, Tuple

from .model import ITEM_ID, Add, Milestone, ScopeItem


class BrKnown(NamedTuple):
    """What the project's br databases know: every issue id and each database's id prefix."""
    ids: List[str]
    prefixes: List[str]


NO_BR = BrKnown([], [])


ITEM_IN_TEXT = re.compile(rf"(?<![\w-]){ITEM_ID}(?![\w-])")
# A br hash written without its prefix: four to eight characters with letters and digits both, so
# it cannot be a word (`abc`) or a number (`100`).
BR_HASH = r"(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{4,8}"


def br_parts(issue_id: str, prefixes: List[str]) -> Optional[Tuple[str, str, str, str]]:
    """A br id `<prefix>-[<slug>-]<hash>[.<n>...]` as (prefix, slug, hash, steps), or None when it
    starts with no known prefix."""
    prefix = max((p for p in prefixes if issue_id.startswith(p + "-")), key=len, default=None)
    if prefix is None:
        return None
    base, dot, tail = issue_id[len(prefix) + 1:].partition(".")
    slug, _, hash_part = base.rpartition("-")
    return prefix, slug, hash_part, dot + tail


def br_mentions(issue_id: str, prefixes: List[str]) -> Tuple[List[str], str]:
    """The ways people write a br id: its full id, `<prefix>-<hash>` when it has a slug, its hash
    with the step numbers when there are steps, and a hash alone when it cannot be a word or a
    number (`BR_HASH`); and its slug when that is several words, which names the id only together
    with one of the other forms (`real-time` is an ordinary phrase). An id of no known prefix is
    written in full only."""
    parts = br_parts(issue_id, prefixes)
    if parts is None:
        return [issue_id], ""
    prefix, slug, hash_part, steps = parts
    forms = [issue_id]
    if slug:
        forms.append(f"{prefix}-{hash_part}{steps}")
    if (steps and not hash_part.isdigit()) or re.fullmatch(BR_HASH, hash_part):
        forms.append(hash_part + steps)
    return forms, slug if "-" in slug else ""


def named(token: str, text: str) -> bool:
    """`token` stands in `text` as a whole word: not inside a longer id, and an epic's id inside
    its step's (`zlg9` in `zlg9.3`) is not a mention of the epic."""
    return re.search(rf"(?<![\w.-]){re.escape(token)}(?![\w-]|\.\d)", text) is not None


def ids_in(text: str, known: BrKnown) -> List[str]:
    """Item ids and br ids in `text`, each br id by any form of `br_mentions`."""
    found = set(ITEM_IN_TEXT.findall(text))
    for i in known.ids:
        forms, slug = br_mentions(i, known.prefixes)
        by_form = {form for form in forms if named(form, text)}
        found |= by_form
        if by_form and slug and named(slug, text):
            found.add(slug)
    return sorted(found)


def lone_slugs(text: str, known: BrKnown) -> List[Tuple[str, str]]:
    """The multi-word slugs of known br ids that stand in `text` while no other form of their id
    does, as (slug, issue id). Such a slug may be ordinary words (`app-store`), so `ids_in` does not
    count it; it is only worth a note. An epic and its steps share a slug: the epic is the one named,
    and a form of any of them names the slug. The slug is matched without regard to case, since a
    title starts with a capital (`Sign-in flow`); the id forms are not."""
    found: Dict[str, str] = {}
    spoken: set = set()
    lowered = text.lower()
    for i in known.ids:
        forms, slug = br_mentions(i, known.prefixes)
        if not (slug and named(slug, lowered)):
            continue
        if any(named(form, text) for form in forms):
            spoken.add(slug)
        elif slug not in found or len(i) < len(found[slug]):
            found[slug] = i
    return sorted((slug, i) for slug, i in found.items() if slug not in spoken)


# What a title the owner reads must not carry even when no br database knows it: a step id written
# by its hash (`cxi5.17.1.12`, two levels or more, so a version like `v1.2` passes), a plan's own
# number (`E5`, `S7`, `W4`, `R38`: any capital letter and up to three digits), a source file name.
# A br id with its prefix is told from a hyphenated word (`full-1080p`) only by the prefix, so that
# check needs the prefixes `br` knows.
DOTTED_STEP = re.compile(rf"(?<![\w.-]){BR_HASH}(?:\.\d+){{2,}}(?![\w-])")
PLAN_NUMBER = re.compile(r"(?<![\w.-])[A-Z]\d{1,3}(?![\w-]|\.\d)")
FILE_NAME = re.compile(r"(?<![\w.-])([\w-]+)\.(py|rs|ts|tsx|js|jsx|swift|kt|go|sh|rb|php|java|md|json|toml|ya?ml)(?![\w-])")


def title_codes(text: str, known: BrKnown, files: bool = True) -> List[str]:
    """The codes in a title: the ids `ids_in` finds, any `<known prefix>-<hash>`, and what is a
    code by shape alone. `Node.js` and its kind are product names, not files. A body passes
    `files=False`: it may name a file."""
    found = set(ids_in(text, known)) | {m.group(0) for m in DOTTED_STEP.finditer(text)}
    found |= {m.group(0) for m in PLAN_NUMBER.finditer(text)}
    if files:
        found |= {m.group(0) for m in FILE_NAME.finditer(text) if not (m.group(2) == "js" and m.group(1)[0].isupper())}
    if known.prefixes:
        hashes = {(p, h) for p, _, h, _ in filter(None, (br_parts(i, known.prefixes) for i in known.ids))}
        alternatives = "|".join(re.escape(p) for p in known.prefixes)
        for m in re.finditer(rf"(?<![\w.-])({alternatives})-([a-z0-9]{{3,8}})(?:\.\d+)*(?![\w-])", text):
            if any(c.isdigit() for c in m.group(2)) or (m.group(1), m.group(2)) in hashes:
                found.add(m.group(0))
    return sorted(found)


def check_titles(m: Milestone, items: List[ScopeItem], add: Add, known: BrKnown) -> None:
    """An item's line is its Linear issue's title and the milestone's name its Linear name."""
    for line_no, text, what in [(m.head.no, m.name, "milestone name")] + [(i.line, i.text, i.id) for i in items]:
        codes = title_codes(text, known)
        if codes:
            add(line_no, "title-code", f"{what} names {', '.join(codes)}; it is a title in Linear, read by a "
                "person: say what it is in words, the ids go to the beads block")

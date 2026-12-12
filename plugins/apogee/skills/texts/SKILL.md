---
name: texts
description: "User-facing text in an app or site: write or edit UI strings (buttons, errors, empty states, dialogs, permission prompts, notifications, accessible labels), translate them into the project's locales with its glossary, generate or refresh that glossary from the catalogs, write store listings, check catalogs for missing keys, broken placeholders and forbidden terms. Load it without being asked before any change to a string catalog or to text a user sees, in any language, including strings a feature or a fix adds on the way; `setup` creates the project's text guide and glossary. Marketing pages go to copywriting when it is installed."
argument-hint: "[setup | glossary | write | edit | translate <locales> | store | pages | check] [what]"
---

# Texts

Texts a user reads should sound like one person who knows the product wrote them, in every
language the app ships, with the same word for the same thing everywhere. The rules for that live
in two places: the project's own guide and glossary (voice, terms, locales), and this skill's
references (how to write interface text, the catalog formats, how to translate).

**Context from user:** $ARGUMENTS

## The project's files

- `docs/apogee/texts/guide.md`: the product in two lines, the voice (or a link to the brand book that
  holds it), the source language of each front end, the locales with their register, where each
  catalog lives and its format, length limits, the checks the project runs.
- `docs/apogee/texts/glossary.md`: terms with their approved form in every locale, forbidden variants,
  names that are never translated, internal names that never reach a user.

They are the project's working memory, local to this machine like the rest of `docs/apogee/`:
the repository holds the product, not the tools that make it (RULES.md "Files"). A designer or a
translator gets them as files, not through git. Read
both before every mode except `setup` and `glossary` (whose output is the glossary). No guide:
run `setup` first; for a one-line change, go on with this skill's rules and say in the report
that the project has no guide.

## Pick the mode

| The task | Mode | Reference |
|---|---|---|
| No guide yet, or the guide is out of date | `setup` | [guide-template.md](references/guide-template.md), [glossary-template.md](references/glossary-template.md) |
| Build the glossary from the catalogs, or refresh it after they grew | `glossary` | [glossary-template.md](references/glossary-template.md), [formats.md](references/formats.md) |
| New or changed interface text, accessible labels | `write` | [microcopy.md](references/microcopy.md), [formats.md](references/formats.md) |
| Review existing strings | `edit` | same as `write` |
| Strings into other locales | `translate <locales>` | [translation.md](references/translation.md), [formats.md](references/formats.md) |
| App Store and Google Play listings | `store` | [store-listings.md](references/store-listings.md) |
| Landing, pricing, feature pages | `pages` | below |
| Missing keys, placeholders, forbidden terms | `check` | [formats.md](references/formats.md) |

Without a mode, infer it from the task. Read a reference when its mode starts, not before.

## setup

1. **Find what exists.** A brand book or voice section; naming rules in the project's
   `CLAUDE.md` files; every string catalog (formats, locales, the source language of each front
   end, how plurals are wired); store copy; scripts and tests that already check texts (`tests/`,
   `scripts/`, build files, lint configs). The guide lives at the root of the repository that
   holds the front ends (the superproject in a superproject); sources in other repositories are
   named by path. Several products under one brand: one guide per product, the brand book
   linked from each. A guide or glossary still tracked under `docs/texts/` (an earlier Apogee
   kept them there) moves to `docs/apogee/texts/` once the owner agrees through
   `AskUserQuestion`: move the files, then remove them from git (`git rm --cached`) in a unit of
   work (`/apogee:start`), committed through `apogee:git-commit`. Unattended: leave them where
   they are, read them from there, and name the move in the report.
2. **Write the guide** from [guide-template.md](references/guide-template.md). Link the brand
   book's voice section instead of copying it; a second copy drifts. What the sources leave open
   goes to the owner through `AskUserQuestion` before the file is written: the register and form
   of address of each locale read from the catalogs (the inferred one first), where the voice is
   described when no brand book was found, which texts are fixed (legal, approved). Unattended:
   mark them `[OWNER: ...]` instead.
3. **Write the glossary**: the `glossary` mode below.
4. **List missing checks** in the guide's Checks section (placeholder and plural parity,
   forbidden terms, pseudolocales, accessibility audits). Adding a tool or a dev dependency is the
   owner's decision; name it, don't install it.
5. The two files are local-only: no branch, no commit (RULES.md "Git-ignored deliverables are
   ceremony-free"). Add their line to the `docs/apogee/README.md` index the first time, so the
   next session sees them. A unit of work is needed only for what is tracked: a catalog or a
   check script changed on the way, or the removal of an old `docs/texts/` from git.

## glossary

Builds `docs/apogee/texts/glossary.md` from what the catalogs say today, or refreshes it. Needs the
guide's catalog table; without a guide, find the catalogs as `setup` step 1 does.

1. **Pick the terms** from the source catalogs: product and third-party names, the domain nouns
   and verbs that recur across keys (what the product works with and what the user does to it),
   the names of screens and settings. Start with the 10-30 most repeated; a word that appears in
   one string is not a term yet.
2. **Read each term's form in every locale** through the keys: for each term, the keys whose
   source string holds it, then the same keys in each locale's catalog
   ([formats.md](references/formats.md) for how each format stores them). Note every distinct
   form a locale uses, with one key as an example.
3. **Ask the owner** what the catalogs cannot settle, through `AskUserQuestion` (up to four
   questions per call, several calls if needed, the most used terms first):
   - a term a locale writes in several ways: the variants as options (at most four, the tool's
     limit; the rest go to Open questions), each with its count and one key; the most used one
     first;
   - a word that is both an internal part name and visible to users: which one it is.

   Ask only what changes the file; the rest stays in Open questions. Unattended, or past a dozen
   questions: everything left goes to Open questions with its variants and keys.
4. **Write or merge** from [glossary-template.md](references/glossary-template.md). One form in a
   locale: that is its form. A variant the owner picked fills the cell, and the ones they ruled
   out go to Forbidden; never mark a variant Forbidden on your own. An unanswered disagreement
   stays in Open questions with the cell empty. Internal names found in the code or the catalogs
   (code names, protocols, component names) go under "Never shown to users". A refresh keeps every row and
   decision already in the file and only adds terms, locales and new disagreements.
5. For many locales, in lead mode, step 2 splits into one `apogee:worker` per locale group: the
   brief is in "In lead mode" below; you merge the results
   and ask step 3 yourself, since workers cannot ask. The glossary is local-only: no branch, no
   commit.

## write and edit

1. Read [microcopy.md](references/microcopy.md) and the [formats.md](references/formats.md)
   section of each catalog you touch.
2. **Read the view code with the string**: what the control is, what state the user is in, how
   much room there is, what fills its placeholders. A string judged without its screen is
   guessed. For a whole catalog, find the call sites of all keys in one search, not key by key.
3. **`write`**: write in the front end's source language (the guide says which). Copy a design
   frame draws is the source text: keep it, and take a difference from the glossary to the
   owner instead of rewriting it. Give each new key
   a translator comment where the format has one. An icon-only control gets an accessible name;
   one found without a name in code the task does not cover goes into the report.
4. **`edit`**, and the self-check at the end of `write`: the procedure in
   [microcopy.md](references/microcopy.md) section 7.
5. **A changed source string is retranslated** in every locale in the same unit (`translate`).
   If that is out of scope, list the keys in the report as stale; never leave an old translation
   of a new meaning without saying so.

## translate

Follow [translation.md](references/translation.md). It works per locale, and its worker brief
lets an `apogee:worker` translate one locale or a group: in lead mode, one worker per group; solo,
do it locale by locale yourself. Run `check` on the result.

## store

Follow [store-listings.md](references/store-listings.md): the field limits, the store's current
policy for the app's category, keywords chosen per locale rather than translated.

## pages

Landing, pricing, feature and about pages go to the `copywriting` skill, then `copy-editing`,
when they are in the session's skill list: give them the guide and the glossary as the product
context. Their output is then placed in the catalog like any other string (`write` step 5,
`translate`). Not installed: write with [microcopy.md](references/microcopy.md) and the guide, and
say so in the report.

## check

1. Run the checks the guide lists (linters, tests, scripts). They are the authority; this step
   adds nothing a tool already does.
2. Search the catalogs and store copy for the glossary's forbidden variants and for the internal
   names, from the glossary or wherever the project keeps them.
3. Where no tool covers it and the diff is small, compare keys, placeholders and plural forms
   between the source and each locale by reading ([formats.md](references/formats.md)). For a
   large catalog, report that a test is missing instead of reading thousands of lines.

## In lead mode

Workers have no Skill tool, so a brief names the files to read instead:

- **A UI unit** (code that adds or changes text a user sees): `docs/apogee/texts/guide.md`,
  `docs/apogee/texts/glossary.md`, `${CLAUDE_PLUGIN_ROOT}/skills/texts/references/microcopy.md` and
  `${CLAUDE_PLUGIN_ROOT}/skills/texts/references/formats.md`, before writing any string. When
  verifying the unit, read its string diff together with the view diff.
- **A translation unit**: the brief template in [translation.md](references/translation.md)
  section 6.
- **A glossary unit** (`glossary` step 2 for a group of locales): the term list from step 1, the
  catalog paths of those locales, `${CLAUDE_PLUGIN_ROOT}/skills/texts/references/formats.md`, and
  the task: for each term, the keys whose source string holds it and every distinct form each
  locale uses there, with a count and one key per form. The worker reports; it writes no file.
- `pages` and `store` stay with the lead: they may need `copywriting`, which a worker cannot call.

## Report

- Strings changed: key, before and after (for `edit`), or the new text.
- Keys left stale or untranslated, and why.
- Strings flagged for a native speaker or the owner, and why.
- Checks run and their result; checks the project lacks.

# Translation

How to translate an app's strings into a locale so the result reads as written by a native
speaker, with the project's terms. Catalog syntax (placeholders, plural wiring, comments) is in
[formats.md](formats.md); writing rules for the source text are in [microcopy.md](microcopy.md).
Neither is repeated here.

A model translating UI strings fails in known ways. Every rule below answers one of them:

| Failure | Cause | Answer |
|---|---|---|
| Wrong part of speech for a short key ("Open", "Free", "Log", "Split") | The key arrives without its screen | Find the use before translating (step 3) |
| A confident calque of the source phrase | Word-for-word rendering | Write the sentence a native writer would put on that screen |
| Source Title Case in buttons and headings | Copying the source form | Use the target language's own capitalization |
| Register drift (formal and informal address mixed) | No fixed register | Take the register from the guide, per locale |
| Repeated possessives ("your ... your ...") | Copying English habit | Drop what the target language leaves implicit |
| Broken placeholders or plural forms | Treating them as text | Follow [formats.md](formats.md); compare after writing |
| A changed source leaves a stale translation that still looks complete | Only new keys get translated | Retranslate changed keys in every locale |

## 1. Inputs and order of work

1. Read `docs/apogee/texts/guide.md`: the source language of this front end, the target locale and its
   register, the catalog path and format, the length limits, the checks to run.
2. Read `docs/apogee/texts/glossary.md`: the approved form of each term in the target locale, forbidden
   variants, do-not-translate names, internal names that must never reach a user. A row anchors a
   term in every source language, so look up the term by the front end's own source wording.
3. Take the strings from the front end's own source catalog, in the source language the guide
   names for it. Never translate from another front end's translation or from a pivot language:
   front ends of one product can be written in different source languages.
4. For each key that is short (one or two words) or ambiguous, grep the key in the view code. Note
   what the control is (button, tab, title, menu item, toast), what state the user is in, and how
   much room there is. Read the translator comment on the key where the format has one.
5. Translate key by key, then run the project's checks from the guide.

A key whose use you cannot find is translated for the most likely meaning and flagged (section 4).

## 2. Rules

**Glossary first.** A glossary term is used exactly as approved, in the approved case and form,
everywhere it occurs, including inside longer sentences. A forbidden variant is never used, even
when it is the more natural word. Do-not-translate names stay as written. An internal name never
appears in a translation.

**Register.** Use the address form the guide sets for the locale (formal or informal, plural or
singular where it matters) in every string, including errors and empty states. If the guide sets
none, choose by the source voice, flag it, and stay consistent. Languages with speech levels
(Japanese, Korean) take one level for the whole app, normally the polite one for interface text.

**Write for the screen, not for the words.** Read the source, work out what the user should
understand or do, then write the sentence a native writer would write there. Reorder, split or
merge clauses when the language wants it. Drop what is implicit: possessives ("your account" is
often just "the account"), articles, subject pronouns. Prefer the verb a native app uses for the
action over the dictionary equivalent. If a rendering sounds translated, rewrite it.

**Parts of speech.** A button is a verb in the imperative or a verb noun, as the language's apps
do it; a tab, a section title or a label is a noun. "Open" on a button is the action, "Open" in a
status filter is the state. Decide from the use found in step 3.

**Placeholders.** Keep every placeholder, with its name or index, exactly. Reorder positionally
where the format allows it ([formats.md](formats.md)); never rename one, never split a sentence
around one, never leave one out because the target language drops the word. Text inside markup
or format specifiers is translated, the specifier is not.

**Plurals.** Write every plural category the target locale uses, not the source's; look the set
up per locale as [formats.md](formats.md) "Plural forms by locale" shows (Arabic has six, Russian
four, Japanese one). Do not copy the source's `one` and `other` into a language that needs more,
and do not leave an unused category in a language that does not have it. Where a count can be
zero, check that the sentence reads in every category.

**Never concatenate.** A sentence is one string. Do not build one from fragments in a catalog or
assume a fragment's gender, case or number; if the source composes sentences from parts, flag the
key: it cannot be translated correctly.

**Length.** Respect the guide's limits. Short strings grow most: English up to 10 characters can
grow 200-300 % in European languages, 11-20 characters 180-200 %, 21-30 160-180 %, 31-50
140-160 %, over 70 about 130 %. Do not assume a button fits. Prefer a shorter native word over an
abbreviation; if nothing fits, give the best translation, flag the key for layout review, and
never cut meaning to fit. CJK scripts take fewer characters but often more width and line height.

**Typography.** Use the language's own conventions, not the source's. The table is a starting
point, not a style guide: the catalog's existing usage and the guide win over it.

| Locale | Convention |
|---|---|
| fr | Guillemets with spaces inside; a no-break space before `:`, `;`, `?`, `!` |
| de | Low-high quotation marks; capitalized nouns; compounds written as one word |
| es | Inverted `?` and `!` open questions and exclamations |
| ru | Guillemet quotation marks; dash with spaces; no Title Case |
| ja | Full-width punctuation; no spaces between words |
| ko | Spaces between words; ordinary punctuation |
| ar | Arabic comma and question mark; digits per the formatter, not typed |
| hi | Devanagari script; the danda as full stop where the product's style uses it |
| tr | Locale-aware case change: `i` capitalizes to a dotted capital |

For the others, follow how well-edited apps in that language write. Capitalization: sentence
case or the language's own rule; where the language has no capital letters, none. Title Case
from the source never carries over. Where a convention cannot be checked, use plain punctuation
rather than a wrong special form.

**Numbers, dates, money.** These come from the platform formatter in the user's locale, never
typed into a string or converted by hand. A key that contains a literal number, date or currency
is flagged.

**Right-to-left (ar).** Mirroring the layout is code, not the translator's job. In the text: do
not hard-code direction (no direction marks or arrows typed to fake it), and isolate
left-to-right tokens (product names, email addresses, URLs, numbers with units, code) as
[microcopy.md](microcopy.md) describes. Check that a placeholder in an Arabic sentence is
isolated when its value can be left-to-right.

## 3. A changed source string

When the source string of a key changes in meaning, retranslate that key in every locale in the
same unit. Never leave the old translation in place because it still looks complete. If a
locale is out of scope for the unit, list the key in the report as stale.

## 4. Flag for native review

List these in the report with the key, the locale and the reason. They are not blockers: deliver
the translation and flag it.

- Payments, pricing, subscriptions, refunds, trials.
- Permissions and privacy.
- Legal text, terms, consent.
- Errors that lose or expose user data, and destructive confirmations.
- Any term the glossary does not cover where you had to pick a word.
- Keys with unclear use, hard-coded numbers, composed sentences, no-fit lengths.
- Marketing slogans and jokes: a native writer, not a translator, should own them.

## 5. Glossary upkeep

A term you had to decide is not written into the glossary. Put it in the report as a proposed
row: the term in the source language, the form chosen per locale, the reason, the keys where it
occurs. The owner approves it; then it goes into the glossary.

## 6. Worker brief template

Workers have no Skill tool, so the brief names the files to read. The lead fills the fields and
sends it per locale or per group of locales.

```
Goal: translate the strings of <front end> from <source language> into <locales>.
Keys: <all | the changed or new keys listed here>.

Files (the only files you may change):
- <target catalog path, one per locale>

Read before writing, in this order:
1. docs/apogee/texts/guide.md
2. docs/apogee/texts/glossary.md
3. ${CLAUDE_PLUGIN_ROOT}/skills/texts/references/translation.md
4. ${CLAUDE_PLUGIN_ROOT}/skills/texts/references/formats.md
5. <source catalog path>: the source strings
6. <view code paths>: where the short or ambiguous keys are used

Constraints:
- Follow translation.md; the glossary wins over your own word choice.
- Change only the target catalogs listed. Do not edit the source catalog, the glossary or the guide.
- Do not commit, stage or run git state commands.
- Do not translate from another locale; translate from the source catalog.

Acceptance:
- Every key in scope exists in every target catalog.
- Placeholders match the source per formats.md; plural forms are exactly the locale's categories.
- No forbidden variant, no internal name; do-not-translate names unchanged.
- The project's checks from the guide pass: <commands from the guide>.

Report:
- Keys translated, per locale (count and any exceptions).
- Keys flagged for native review, with key, locale and reason (translation.md section 4).
- Proposed glossary rows for terms you had to decide (translation.md section 5).
- Keys left stale or untranslated, and why.
- Checks run and their result.
```

## Sources

- Unicode CLDR, language plural rules chart (cardinal categories per locale):
  https://www.unicode.org/cldr/charts/latest/supplemental/language_plural_rules.html
- W3C, "Text size in translation" (expansion figures, from IBM guidelines):
  https://www.w3.org/International/articles/article-text-size

# String catalog formats

Read the section of each catalog you touch before editing, translating or checking it. A
translation keeps the source's placeholders (same names or numbers, same types), markup tags and
escaping; only the words around them change. Where a tool validates the format, run it after every
edit: it is the authority over this file.

## Apple strings and stringsdict

**Layout.** One `<lang>.lproj/` per locale; `.strings` holds plain strings, `.stringsdict` the
plural ones. Entry syntax: an optional `/* comment */`, then `"key" = "value";`.

**Placeholders.** `%@` object, `%d` / `%lld` integer, `%f` float, `%%` a literal percent.
Positional `%1$@`, `%2$lld` lets a translation reorder arguments. Do not mix numbered and
unnumbered specifiers in one string. The type at each position must match the source: `%@` to
`%lld` for the same argument is an error.

**Plurals (`.stringsdict`).** A plist: the key maps to a dict with `NSStringLocalizedFormatKey`
(the format, `%#@var@` where the plural goes) and one sub-dict per variable.

```xml
<key>profiles.count</key>
<dict>
    <key>NSStringLocalizedFormatKey</key>
    <string>%#@count@</string>
    <key>count</key>
    <dict>
        <key>NSStringFormatSpecTypeKey</key>
        <string>NSStringPluralRuleType</string>
        <key>NSStringFormatValueTypeKey</key>
        <string>lld</string>
        <key>one</key>
        <string>%lld profile</string>
        <key>other</key>
        <string>%lld profiles</string>
    </dict>
</dict>
```

- Category keys: `zero`, `one`, `two`, `few`, `many`, `other`; `other` is required, the rest
  optional. A category the language does not use is ignored; a missing one it needs may read as
  grammatically wrong.
- Several plural variables in one string: one sub-dict each.
- No literal digit such as `1` in a plural form: the digit may be wrong in another region.
- `NSStringFormatSpecTypeKey`, `NSStringFormatValueTypeKey` and their values are code: never
  translate or change them.

**Escaping that breaks.** `.strings`: `\"`, `\\`, `\n`; every entry ends with `;`. One unescaped
`"` in a value or a missing `;` breaks the whole file. `.stringsdict` is XML: `&amp;`, `&lt;`.

**Comments.** `.strings`: the `/* ... */` line above the entry. `.stringsdict`: no comment field.

**Not to translate.** No marker in these two formats; the glossary decides.

**Validate.** `plutil -lint <file>` for both (exit 1 on a syntax error; the message is terse: the
error is at or before the line named). It does not check key or placeholder parity.

## Apple String Catalog

**Layout.** `Localizable.xcstrings` holds every locale; from Xcode 15 it replaces the
`.strings` + `.stringsdict` pair and is the recommended format for plurals. It is JSON,
normally edited in Xcode. Edit it as text for a targeted change only, keeping Xcode's formatting
so the diff stays small.

Shape: top-level `sourceLanguage`, `version`, `strings`; each key
has an optional `comment`, an optional `shouldTranslate`, and
`localizations.<lang>.stringUnit` with `state` and `value`.

- **State.** `new` needs a translation; set `translated` only for a translation you wrote; leave
  any other value as found.
- **Not to translate.** `"shouldTranslate" : false` on the key (Xcode: "Don't Translate"); leave
  it without localizations.
- **Placeholders** as in `.strings`; Xcode reports a type change at the same position.
- **Plurals.** "Vary by Plural" stores one variant per category inside the localization (a
  `variations` object instead of one `stringUnit`). Xcode adds a language's categories when the
  language is added (English one, other; Russian one, few, many, other). Copy the shape of an
  existing variation entry; never invent the nesting.
- **Comments.** The key's `comment`. **Escaping.** JSON: `\"`, `\\`, `\n`.

**Validate.** JSON, not a plist: `plutil -lint` rejects it. Use
`python3 -m json.tool <file> > /dev/null` or `jq empty <file>`. Xcode's catalog editor flags
mismatched specifiers.

## Android

**Layout.** `res/values/strings.xml` is the source and must define every string the app uses;
`res/values-<lang>/strings.xml` holds a locale (`values-in` is Indonesian). A locale file may hold
a subset; missing keys fall back to the default.

```xml
<resources xmlns:xliff="urn:oasis:names:tc:xliff:document:1.2">
    <!-- Greeting on the home screen. Fits about 40 characters. -->
    <string name="welcome">Hello, %1$s! You have %2$d new messages.</string>
    <plurals name="songs_found">
        <item quantity="one">%d song found.</item>
        <item quantity="other">%d songs found.</item>
    </plurals>
</resources>
```

**Placeholders.** Java format: `%s`, `%d`, `%f`; with more than one argument use `%1$s`, `%2$d` so
a translation can reorder them.

**Plurals.** `<item quantity="zero|one|two|few|many|other">`. The source has `one` and `other`,
with `%d` in `one` too (in some languages `one` is not 1). A locale lists the categories its
language needs, and only those (see "Plural forms by locale"). Plurals are for counts only, not
for "Inbox" versus "Inbox (12)".

**Escaping that breaks.**

| Write | As |
|---|---|
| apostrophe `'` | `\'`, or wrap the whole string in double quotes |
| double quote `"` | `\"` (single-quote wrapping does not work) |
| `@` or `?` at the start | `\@`, `\?` |
| newline, tab, Unicode | `\n`, `\t`, `\uXXXX` |
| `<`, `&` | `&lt;`, `&amp;` (XML rules) |

An unescaped apostrophe is the most common break in translations. Runs of whitespace collapse to
one space unless wrapped in double quotes.

**Markup.** Simple HTML (`<b>`, `<i>`, `<u>` and others) is allowed: keep each tag around the
equivalent words, never drop or rename it. A styled format string stores its tags as `&lt;b>`.

**Comments.** An XML comment directly above the `<string>`: what it is, where it shows, the limit.

**Not to translate.** `translatable="false"` on `<string>` (or a `donottranslate.xml` file) for a
whole string; `<xliff:g id="..." example="...">%1$s</xliff:g>` around a span that must stay as is
(placeholder, code, URL, name). A translation keeps the element and its content unchanged.

**Validate.** `xmllint --noout res/values-*/strings.xml`, then `./gradlew lint` (`lintDebug` for
one variant; reports in `build/reports/`). Checks, all errors by default:

| Check | Catches |
|---|---|
| `MissingTranslation` | key in the default file absent from a locale (unless `translatable="false"`) |
| `MissingQuantity` | a `<plurals>` without a category the language needs |
| `StringFormatMatches` | translations giving different types to the same numbered argument |

## vue-i18n

**Layout.** Message files per locale (JSON, JS or TS), nested objects addressed with dots:
`message.hello`.

| Placeholder | Syntax | Notes |
|---|---|---|
| Named | `{name}` | letter or `_`, then letters, digits, `_`, `-`, `$`; reorders freely |
| List | `{0}`, `{1}` | filled from an array; keep the same indexes |
| Literal | `{'@'}` | a quoted string; the way to print a special character |
| Linked | `@:key`, `@.lower:key` | copies another message; modifiers `upper`, `lower`, `capitalize` |

Plural messages also get `{n}` and `{count}` implicitly.

**Escaping that breaks.** Special characters: `{ } @ $ |`. Plain use in text is a compile error.
Write `{'@'}` (any version), e.g. `{user}{'@'}{domain}`. From v11.3 a backslash works too: `\{`,
`\}`, `\@`, `\|`, `\\`; any other backslash stays literal. A `|` always splits plural forms.
Never translate the key in `@:key` or the name in `{...}`.

**Plurals.** Forms separated by `|` in one string, picked by position:
`no apples | one apple | {count} apples`. `pluralRules` (Composition API) /
`pluralizationRules` (Options API) maps a locale to a function receiving the count, the number of
forms and the default rule, and returning the form's index. Without one, vue-i18n's default
picks among two or three forms, which is wrong for languages with more categories. Read the
project's rule before writing forms. A common one is built from `Intl.PluralRules`: the index is
the position among the locale's categories in the order zero, one, two, few, many, other, so a
message lists one form per category of its locale, in that order, with no gaps; adding or dropping
a form shifts every later one.

**Comments.** None in the format; use the project's convention (a `//` comment in JS/TS).
**Not to translate.** No marker; the glossary decides. Placeholders, link keys and tags stay.

**Validate.** A message that does not compile throws a compile error when used or, where a build
plugin precompiles messages, at build time. Run the project's tests or build; none: report it.

## ICU MessageFormat

```text
{n, plural, =0 {No files} one {# file} other {# files}}
{gender, select, female {She} male {He} other {They}}
```

- `plural`: exact matches `=0`, `=1`, or category keywords; `other` is required; `#` is the count.
  A translation uses its own language's categories, so its keyword set differs from the source's.
- `select`: keep the source's keywords (code passes them) and include `other`.
- Argument names and `select` keywords are code; only text inside the branches is translated.
- **Apostrophe.** Syntax characters in text are quoted with apostrophes (`'{'`); `''` is one
  literal apostrophe. A single apostrophe starts quoting only before a character that needs it,
  so `isn't` is safe and `'{x}` is not. Prefer the typographic apostrophe (U+2019) in translations.
- Braces must balance in every branch.

**Validate.** The project's parser (a message that does not parse fails at use) and its tests.

## Typed TypeScript and Rust

**Tauri + Svelte.** `src/locales/<lang>.ts` exports an object typed by the source catalog: a
missing or extra key is a type error. Values are TypeScript string literals.

- **Escaping.** The literal's quote character must be escaped inside it; in a template literal
  `${` starts an expression and a backtick ends the string. Keep the file's quote style.
- **Placeholders and plurals.** Follow what the file already does (`{name}`, `{0}`, a function
  value); a function-valued key is code: change the text in it, not the signature. Plurals use the
  locale's own categories.
- **Comments.** A `//` above the key.
- **Validate.** `npx tsc --noEmit` or the project's check script (for example `svelte-check`).
  It proves keys and signatures, not placeholder parity inside values.

**Rust tray strings.** Per-locale Rust source files. Treat each as a Rust string literal: escape
`"` and `\`, keep `{}` / `{name}` markers as written, follow the file's shape. Validate with
`cargo check`: syntax only, not parity.

## Flat JSON

One JSON object per locale, key to string, no nesting. Copy the source's placeholder form
(`{name}`, `%s`, `{{name}}`). Escaping: `\"`, `\\`, `\n`; no trailing comma; JSON has no comments,
so context lives in the guide. No not-to-translate marker; the glossary decides.
**Validate.** `jq empty <file>` or `python3 -m json.tool <file> > /dev/null`; key parity:
`diff <(jq -S 'keys' en.json) <(jq -S 'keys' de.json)`.

## Plural forms by locale

Plural rules come from CLDR. A language has some of six categories: `zero`, `one`, `two`, `few`,
`many`, `other`. `other` is mandatory in every language and message. A name labels a group of
numbers, not a number: `zero` is not the number 0 (English has no `zero`; 0 takes `other`),
`one` is not only 1 (Russian: 21, 31 too; French: 0 and 1), `two` is not only 2.

**Do not use a hard-coded table.** Look the set up per locale:

```js
new Intl.PluralRules("ar").resolvedOptions().pluralCategories
// ['zero', 'one', 'two', 'few', 'many', 'other']
```

Run it with `node -e` for each target locale, or read the CLDR language plural rules chart.
Runtime `Intl` data can be newer than a tool's data (French, Spanish, Portuguese gained `many` in
recent CLDR versions); when they disagree, the project's check wins and the difference goes in the
report.

**A plural message needs as many forms as the target locale has, not as the source has.** English
has two, so Japanese, Korean or Indonesian get only `other`, and Arabic gets six. Copying the
source's two forms is the most common plural bug: wrong grammar, or with index-based forms
(vue-i18n) the wrong text. Each form keeps the count placeholder.

| Format | Where the forms go |
|---|---|
| `.stringsdict`, String Catalog | one entry per category key |
| Android `<plurals>` | one `<item quantity="...">` per category |
| vue-i18n | one `\|`-separated segment per form, in the order the project's plural rule reads them |
| ICU | one branch per category keyword (plus optional `=N`) |

## Parity checks by hand

For when no tool covers the catalog and the diff is small; for a large catalog, report that a
check is missing. Compare the source and one locale:

1. **Keys.** Same set; none missing, extra or renamed. Not-to-translate keys may be absent.
2. **Placeholders and types.** Per key, the same names (`{name}`), indexes (`{0}`), numbers
   (`%1$s`) and types (`%@` vs `%lld`, `%s` vs `%d`). Count them.
3. **Plural forms.** Exactly the target locale's categories, `other` included, each keeping the
   count placeholder. Never compare against the source's number of forms.
4. **Markup.** Same tags (`<b>`, `<xliff:g>`, `@:key`), opened and closed, around the equivalent
   words.
5. **Escaping.** Quotes, apostrophes, backslashes and newlines as the format needs; a leading `@`
   or `?` in Android.
6. **Untouched.** Not-to-translate keys, brand names and glossary do-not-translate terms are
   verbatim; the glossary's forbidden terms do not appear.

## Sources

- vue-i18n: https://vue-i18n.intlify.dev/guide/essentials/syntax (interpolation, special
  characters, escape sequences, linked messages), /guide/essentials/pluralization
- Android: https://developer.android.com/guide/topics/resources/string-resource (escaping, formats,
  plurals), /guide/topics/resources/localization (comments, `xliff:g`), /studio/write/lint
- Android lint checks: https://googlesamples.github.io/android-custom-lint-rules/checks/
  (`MissingTranslation`, `MissingQuantity`, `StringFormatMatches`)
- Apple: https://developer.apple.com/documentation/xcode/localizing-strings-that-contain-plurals;
  https://developer.apple.com/documentation/xcode/localizing-and-varying-text-with-a-string-catalog;
  Xcode 16 release notes (specifier type diagnostics, "Don't Translate"); `NSLocalizedString`
  (`.strings` entry and comment form)
- ICU: https://unicode-org.github.io/icu/userguide/format_parse/messages/
- CLDR: https://unicode.org/reports/tr35/tr35-numbers.html#Language_Plural_Rules

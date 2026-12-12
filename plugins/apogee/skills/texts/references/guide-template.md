# Template: docs/apogee/texts/guide.md

`setup` writes the project's guide from this template. Fill each section from what the project
already has; leave a section out rather than inventing it, and mark open questions with
`[OWNER: ...]`. Keep the file short: people read it too.

````markdown
# Text guide

How this product talks to its users, in every language it ships. Terms are in
[glossary.md](glossary.md).

## Product

<Two lines: what it is and who uses it. Link the full product description if one exists.>

## Voice

<Link the brand book's voice section if it exists, and stop there; a copy drifts.
Otherwise 3-5 principles, each with one line that follows it and one that breaks it:>

| Principle | Write | Not |
|---|---|---|
| <Clear, not complex> | <...> | <...> |

Tone by situation, where it differs: errors, warnings, success, payments, onboarding.

## Front ends and sources

One row per catalog: a front end built from base, module and brand layers has a row for each.
Translators translate from the row's source language.

| Front end | Catalog | Format | Source language | Plural rule wiring |
|---|---|---|---|---|
| <iOS app> | <path/to/<lang>.lproj/Localizable.strings> | <.strings + .stringsdict> | <en> | <stringsdict> |

## Locales

<Register read from the existing catalogs: a few imperative sentences and an address form per
locale. Inferred values carry [OWNER: confirm].>

| Locale | Address and register | Notes |
|---|---|---|
| <de> | <Sie, neutral> | <compound nouns run long on buttons> |

Right-to-left locales: <list>.

## Fixed texts

Texts approved by the owner or legal that are copied verbatim and only flagged, never rewritten:
<paths>.

## Length limits

<Known limits: tab labels, buttons in fixed-width containers, notification titles, store fields.>

## Checks

| Check | How it runs | Status |
|---|---|---|
| <Missing translations> | <./gradlew lint (MissingTranslation)> | <in place / partial: which catalogs / missing> |
| <Placeholders and plural forms match the source> | <...> | <...> |
| <Glossary forbidden names absent> | <...> | <...> |
| <Pseudolocale and RTL pass> | <...> | <...> |
| <Accessibility audit> | <@axe-core/playwright, XCUITest performAccessibilityAudit, Compose accessibility checks> | <...> |
````

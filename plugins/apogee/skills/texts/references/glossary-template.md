# Template: docs/texts/glossary.md

The `glossary` mode (also run by `setup`) writes the project's glossary from this template. Start with the 10-30 terms the catalogs
repeat most and the names that must never be translated or shown; grow it when a translation
goes wrong. Each change to a term is a change to every catalog that uses it.

````markdown
# Glossary

Terms of this product in every locale it ships. [guide.md](guide.md) holds the voice and the
register of each locale.

## Never shown to users

<Only with the owner's consent: this file is tracked, and a public repository publishes it. Without
it, leave this section out; the names stay where the project already keeps them.>

Internal names: code names, protocol and component names, repository names. They never appear in
interface text, notifications, store listings or support replies.

- <Codename>: <what it is; what users see instead, if anything>

## Never translated

Product, brand and third-party names, kept as written in every locale.

- <ProductName>, <ThirdPartyName>, <PROTOCOL>

## Terms

One row per concept. A source column for each language the front ends are written in; one column
per target locale. A cell left empty means "not decided": the translator proposes a form and
lists it in the report. Forbidden holds only what the owner ruled out or a variant the catalogs
show must go; it starts empty. A word that is both an internal part name and visible to users
goes to Open questions until the owner decides which it is.

| Concept | en | <second source> | de | ... | Forbidden | Note |
|---|---|---|---|---|---|---|
| <server location> | <location> | <...> | <Standort> | ... | | <user-facing noun, not the data-centre term> |

## Open questions

- <Term where locales disagree today, with the variants found>  [OWNER]
````

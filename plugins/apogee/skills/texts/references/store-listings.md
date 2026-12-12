# Store listings

How to write the App Store and Google Play listings of an app, per locale. The voice and terms come
from `docs/apogee/texts/guide.md` and `docs/apogee/texts/glossary.md`; the translation rules are in
[translation.md](translation.md). Store limits change: where this file gives a number it was read
from the store's own documentation (see Sources), and a limit not listed is checked in App Store
Connect or Play Console before writing.

## 1. Field limits

**App Store (App Store Connect)**

| Field | Limit | Notes |
|---|---|---|
| App name | 2 to 30 characters | Localized; shown on the product page and at install |
| Subtitle | 30 characters | Under the name; no references to other apps, no unverifiable claims |
| Promotional text | 170 characters | Editable without a new version; does not affect search ranking |
| Description | 4,000 characters | Plain text with line breaks; no HTML |
| Keywords | 100 (see section 2) | Each keyword longer than two characters |
| What's New | 4,000 characters | Required for every version after the first |

**Google Play (Play Console)**

| Field | Limit | Notes |
|---|---|---|
| Title | 30 characters | One localized title per language |
| Short description | 80 characters | Shown before the user expands the listing |
| Full description | 4,000 characters | |

Play counts full-width and half-width characters the same. Apple's help pages state the keyword
limit as 100 bytes in App Store Connect help and as 100 characters on the App Store search page:
for non-Latin scripts, count bytes and confirm in the field, which reports the remaining room.
Limits per field and per locale are enforced by the console; treat a rejected save as the
authority and shorten the text. Fields not listed here (release notes in Play, screenshots
captions, in-app event text, custom product pages): check the current limit in App Store Connect
or Play Console.

## 2. Keywords: chosen per locale, not translated

A keyword list is a search decision. For each locale decide what people in that market type to
find this kind of app, using the local words for the need, the competitors' categories and the
local spelling, then check the result in the store's search for that country. A translation of
the English list is wrong where people search in English loanwords, in another word, or in a
transliteration.

Apple's rules for the App Store keywords field:

- Separate terms with commas and no spaces; spaces are for words inside one phrase
  (`Property,House,Real Estate`).
- Do not repeat words already in the app name, subtitle or category: they are indexed already.
- Avoid plurals of words already included, generic words such as "app" or "game", filler words
  and special characters (such as # or @) unless part of a brand.
- Never include trademarked terms you have no right to, celebrity names, competing app names,
  irrelevant terms or offensive terms: improper keywords are a common rejection reason, and
  Apple may change keywords it finds inappropriate.
- Promotional text does not rank; do not put keywords there.

Play has no keyword field: search terms come from the title, short and full description.
Repetitive or irrelevant keyword use in them can lead to suspension, so write natural sentences
that contain the terms once or twice where they belong.

## 3. Claims must be supportable

Every claim in a listing is something the app does today and the owner can show. No superlatives
without proof, no store-ranking or award claims, no price or discount text where the store
forbids it, no unattributed testimonials. Metadata that misdescribes the app is a rejection reason
on both stores.

Rules the stores state:

- Apple: metadata must reflect the core experience (guideline 2.3); names, keywords and subtitles
  must describe the app without trademarked terms, popular app names or unverifiable claims
  (2.3.7).
- Google Play: the title may not contain emoji or repeated special characters; avoid ALL CAPS
  unless it is the brand; text and images may not indicate store ranking or performance
  ("#1", "Popular"), show prices or promotions ("10% off"), suggest ties to Google Play
  programs ("Editor's choice"), or use unattributed testimonials; descriptions must match the
  app's actual functionality.

**Sensitive categories.** Before writing claims for a category the stores regulate, read the
store's current policy for it and name the guideline in the report. For a VPN app:

- Apple App Review Guidelines, section "VPN Apps": the app uses the NEVPNManager API, is offered
  by a developer enrolled as an organization, shows what user data is collected and how it is
  used on an app screen before the user buys or uses the service, and does not sell, use or
  disclose data to third parties; where a territory requires a VPN license, the license goes in
  the App Review Notes.
- Google Play, "Understanding Google Play's VpnService policy": the use of VpnService is
  documented in the listing, data from the device to the tunnel endpoint is encrypted, and any
  collection of personal or sensitive data needs a prominent in-app disclosure with consent; the
  declaration form in Play Console is completed.

So a VPN listing states what the service does, which data it collects and does not, and where it
is legal to use; it does not promise anonymity, "no logs" or "unblockable" unless the owner
holds evidence for the exact wording. Other categories (health, finance, kids, gambling,
medical): find the current guideline or policy page for the category before writing, and name it
in the report. This file does not list their numbers.

## 4. Procedure

1. Read the guide and the glossary: voice, terms, locales, register, and what the product must not
   be called.
2. Write the source listing in the source language, in the guide's voice: name, subtitle or short
   description first (they carry the most weight and the least room), then the description, then
   What's New and promotional text. A marketing page or long description may be drafted with the
   `copywriting` skill when it is installed; the result is edited to the guide's voice and to the
   limits.
3. For each locale, translate per [translation.md](translation.md): glossary terms, register,
   typography, never a word-for-word copy. Choose that locale's keywords independently
   (section 2).
4. Check the limits of every field in every locale. Count characters in the final text; where
   the locale's text is too long, shorten it by cutting words, not by truncating. Check that the
   name and subtitle do not repeat each other and that no keyword repeats them.
5. Check the claims against section 3, the glossary's forbidden and internal names, and the
   category's policy.
6. Report: the fields written per locale with their lengths against the limit, keywords chosen
   per locale and their basis, the policy or guideline consulted for the category, claims the
   owner must confirm, and fields flagged for a native reviewer (name, subtitle and anything about
   price, privacy or legal).

## Sources

- Apple, App Store Connect help, platform version information (promotional text, description,
  keywords, What's New):
  https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information
- Apple, App Store Connect help, app information (name 2 to 30 characters, subtitle 30
  characters): https://developer.apple.com/help/app-store-connect/reference/app-information/app-information
- Apple, App Store search (keyword field rules):
  https://developer.apple.com/app-store/search/
- Apple, App Review Guidelines (2.3 accurate metadata, 2.3.7 names, keywords and subtitles, VPN
  Apps): https://developer.apple.com/app-store/review/guidelines/
- Google Play Console help, create and set up your app (title, short and full description
  limits): https://support.google.com/googleplay/android-developer/answer/9859152
- Google Play Console help, metadata policy:
  https://support.google.com/googleplay/android-developer/answer/9898842
- Google Play Console help, VpnService policy:
  https://support.google.com/googleplay/android-developer/answer/12564964

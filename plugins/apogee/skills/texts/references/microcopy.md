# Microcopy: writing interface text

Read before writing or editing any string a user sees: labels, buttons, errors, dialogs,
notifications, accessible names. It covers short interface text, not prose, marketing pages or
store listings.

**The project's `docs/apogee/texts/guide.md` and `docs/apogee/texts/glossary.md` win wherever they differ from
this file.** This file holds the general craft; the guide holds the voice, the terms and the
capitalization the project has already settled.

The rules below are tests for a string, not bans on grammar. A passive verb is right when it keeps
blame off the user ("Connection lost"). A heading that starts with "Why" is right when it answers
the question ("Why we need location access"). A rule applies when breaking it makes the string
worse for the reader.

## 1. Principles

| Principle | Test | Before | After |
|---|---|---|---|
| Say what happens and what the user can do | After reading, does the user know the state and the next step? | Network error | Couldn't connect. Check your network and try again. |
| The user's words, not the system's | Would the user say this word aloud? | WireGuard tunnel initialization completed successfully | VPN is on. Your traffic is encrypted. |
| One term per thing | Is it the glossary's word in every string and locale? | Server, Node and Location on three screens | One of them, as the glossary says |
| Fewest words that carry the meaning | Remove a word. Did the meaning change? | Please be advised that your session will expire shortly | Your session ends in 2 minutes. |
| No blame | Is the user the subject of a failure? | You entered an invalid password | That password isn't right. |
| State over drama | A fact, or a performed emotion? | WARNING Your data is at risk | This network isn't protected. Turn on VPN with one tap. |
| Precise over vague | Is there a number, a name, a place? | Your address is somewhere in Europe | IP 203.0.113.42 - Frankfurt, DE |
| Peer-level | Would a colleague say it so? | You configured the connection incorrectly. | Couldn't connect. Try another server. |

- **A string must be true of the code.** A label that describes what the product does ("People
  look for", "We don't keep your traffic", "Fastest") is checked against the code that fills or
  backs it; a privacy, security or speed promise the code cannot show is flagged for the owner.
- Put the important word first; users scan the start of a string.
- Name the object: "Delete 3 photos", not "Delete items".
- Apple's writing guidance avoids "we" in errors (it is unclear who "we" is: "Unable to load
  content", not "We're having trouble loading this content") and uses possessives sparingly
  ("Favorites" says what "Your Favorites" says). A project voice may choose otherwise; the guide
  decides.

## 2. Patterns by element

### Buttons and calls to action

Structure: verb + object, or a bare verb when the screen supplies the object. The label names the
outcome. A destructive action is named for what it destroys. A short label that already works in
its screen ("Clear" beside a search field, "Retry" under an error) stays: the object is visible.

| Before | After |
|---|---|
| OK | Save changes |
| Submit | Send message |
| Yes / No | Delete / Keep |
| Click here | Read the privacy policy |
| Let's go | Continue |

- One to three words where the language allows; never wrapped at default text size.
- Same action, same label everywhere: not Continue, Next and Proceed in one flow.
- Choose one forward label and one closing label (Done) per flow and keep them (Apple).
- OK confirms nothing; reserve it for purely informational alerts. A cancelling button is Cancel.
- "Click" is wrong on touch; use "tap", or "choose" where the input is unknown (Apple).

### Form labels, placeholders, help text

| Element | Job | Before | After |
|---|---|---|---|
| Label | Names the field, always visible | Enter your e-mail address here | Email |
| Placeholder | An example of the format, never the label | Email | name@example.com |
| Help text | What is allowed, or why it is asked, shown before the mistake | Invalid | At least 12 characters. Spaces are allowed. |
| Optional marker | Marks the exception | "Required" on nine of ten fields | "Optional" on the one that is |

A label that exists only as a placeholder is a defect: it disappears on input. Explain a sensitive
field in one line ("Used only to send the receipt").

### Errors

Structure: what happened, then what the user can do. Add the cause only when it changes the action.
A code may follow as a secondary detail for support, never alone.

| Before | After |
|---|---|
| Error | Couldn't save the file. Check that the disk isn't full and try again. |
| Error 0x80070057 | Couldn't open the file. Choose a different file. (Code 0x80070057) |
| Oops, something went wrong | Couldn't load your orders. Try again in a moment. |
| Invalid input | Enter a date like 24.12.2026. |

- Put the message at the field, not only in a banner far away.
- No "Oops", no jokes. An apology is allowed once, for something the product broke, with a fix
  beside it.
- Blame-free passives are right: "Connection lost", not "You lost the connection".
- Offer the recovery as a control when there is one (Try again).

### Empty states

Structure: what belongs here, then the action that fills it. Apple asks for clear next steps on
blank screens, with a button or link.

| Before | After |
|---|---|
| No data | No servers yet. Add one to get started. [Add server] |
| Nothing to see here | Downloads you start appear here. |
| (blank) | No results for "frankfurt". Check the spelling or clear the filter. [Clear filter] |

An empty state that is a success ("Inbox is empty") says so plainly and stops.

### Confirmation dialogs

Structure: a title naming the action and the object, one line of consequence when it is not
obvious, buttons named by the action.

| Before | After |
|---|---|
| Are you sure? [Yes] [No] | Delete "Trip to Rome"? [Delete] [Cancel] |
| Warning. This cannot be undone. [OK] [Cancel] | Delete 12 photos? They'll be removed from all devices. [Delete 12 photos] [Cancel] |

- State irreversibility as a fact ("This can't be undone"), not with capitals or an icon alone.
- Material: a dialog has at most two actions, one confirming and one dismissing; its title avoids
  apology, alarm and ambiguity ("Are you sure?"). Apple: an alert has up to three buttons, verbs
  that relate to the alert text ("View All", "Reply"), "OK" only in informational alerts.
- Do not explain what the buttons do when title and labels are clear (Apple).

### Permission prompts and purpose strings

Structure: one complete sentence, active voice, saying why the app needs it and what the user
gets. Specific, ends with a period.

| Before | After |
|---|---|
| Microphone access is needed for a better experience. | The app records during the night to detect snoring sounds. |
| Turn on microphone access. | Voice notes use the microphone. |
| We need your location. | Shows the servers closest to you. |

- Apple's HIG for purpose strings (iOS usage descriptions): brief, complete sentence, sentence
  case, active voice, final period; shown after the app name and before the buttons. The
  active-voice rule is specific to purpose strings, not a general ban on the passive.
- Request only data the feature needs, and not before the user shows interest in it (Apple).
  Ask when the feature starts, not at launch.
- A pre-prompt heading such as "Why we need location access" is fine; it must not imply the
  system prompt can be skipped.
- The denied state says what stays unavailable and offers a button to the system settings.

### Notifications

Structure: title = what happened, body = detail or next step. One event, one notification.

| Before | After |
|---|---|
| Alert | VPN disconnected |
| Your VPN connection has been interrupted due to a network issue. Please reconnect. | Connection to Frankfurt lost. Tap to reconnect. |

It must be useful with no app open: object and state. No marketing in a transactional channel; do
not repeat the app name in the body.

### Success messages and toasts

Structure: the past-tense fact or the present state, readable in two seconds, no celebration.

| Before | After |
|---|---|
| Success | Message sent |
| You're all set | Settings saved |
| Awesome, your file has been successfully uploaded | File uploaded |

- Do not confirm what the screen already shows (a new row in the list is the confirmation).
- A reversible action gets Undo on the toast instead of a prior question.
- A toast with an action or an error must stay long enough to use, and be announced (section 4).

### Loading and progress

Structure: say what is being done, with a number when known. Apple's example: "Checkout" becomes
"Checking out..." while the indicator shows.

| Before | After |
|---|---|
| Please wait... | Loading servers... |
| Processing | Encrypting file: 40% |
| Almost there | 2 of 5 photos uploaded |

Use a determinate indicator when the total is known. A long wait gets an honest estimate or a way
to continue in the background. No rotating "fun" phrases.

### Settings and toggles

A toggle label names the setting, not the action; the control shows the state.

| Before | After |
|---|---|
| Turn on notifications [on] | Notifications |
| Enable auto-connect | Connect automatically |
| Disable tracking [off] | Share usage data |

- Positive phrasing avoids the double negative of "disabled" plus "off".
- Help text under a toggle says what changes when it is on, in the present tense.
- Apple notes surrounding context usually tells people what a toggle affects, so the label can be
  short.
- **State versus action on a connect button.** The button shows the action it performs
  ("Connect", "Disconnect"); a status line shows the state ("Connected to Frankfurt"). Do not
  let one label do both ("Connected" on a button that disconnects when tapped). If the design
  forces one control, the label is the action and the state goes into the accessible value.

### Onboarding

- One idea per screen, in the user's order of goals, not the product's feature list.
- Headline: the benefit or the next step; body: one sentence. Skip a screen that explains an
  obvious control.
- A flow starts with one phrase (Apple: "Get Started"), moves with one forward label, ends with
  "Done".
- Skip is always available and named plainly. No permission, account or subscription request
  before the user has seen value.

### Tooltips

A tooltip is a short phrase naming the control's action ("Copy link"); Apple's HIG describes
macOS and visionOS tooltips as a brief phrase explaining what a button does. It does not repeat a
visible label and carries nothing needed to use the product: touch and keyboard users may never
see it.

## 3. Platform conventions

The examples in section 2 are written in sentence case to show wording, not capitalization; the
capitalization comes from this table and the project's catalog.

| Platform | Capitalization | Notes |
|---|---|---|
| Apple (SwiftUI, AppKit) | Button titles: title-style, no ending punctuation (Apple: "As with all button titles, use title-style capitalization and no ending punctuation"). Alert title that is a sentence fragment: title-style, no end punctuation; a complete-sentence title and informative text: sentence-style with punctuation. Purpose strings: sentence case with a period. | Apple: title case reads formal, sentence case casual; choose a style per element type and keep it. Start button labels with a verb ("Add to Cart"). |
| Material (Compose) | Sentence case for all text: titles, headings, labels, menu items, app bars, buttons. Brand and proper nouns stay capitalized. | Button labels: very brief, ideally one to three words, one line, not truncated. |
| Web (Vue, Svelte, Tauri webview) | No platform rule; follow the project's catalog. | Native menus in a Tauri app follow the host OS; content inside the window follows the project. |

- **The project's existing catalog wins.** Once it has settled a style, do not "correct" it to a
  platform guideline. A new string follows its neighbors of the same element type; mixed styles
  read as unfinished.
- If no style is settled yet, propose one in the report for the owner; do not pick silently.
- Title-style capitalization is an English habit. Other languages mostly capitalize the first word
  and proper nouns (German also capitalizes every noun). The locale's convention wins over the
  source language's style.

## 4. Accessible text

Accessible text is interface text: same rules, same catalog, translated like the rest, with a
translator comment saying what the control does.

| Need | SwiftUI | Compose | Web, Tauri webview |
|---|---|---|---|
| Name for an icon-only control | `.accessibilityLabel("Play")` | `contentDescription = stringResource(...)` on `Icon` | `aria-label="Play"` or visually hidden text |
| Decorative image | `.accessibilityHidden(true)` | `contentDescription = null` | `alt=""` on `img` |
| Informative image | `.accessibilityLabel("...")` | `contentDescription` with the meaning | `alt="..."` by purpose |
| Update the user cannot see | the platform's announcement API (look up current docs) | `liveRegion = LiveRegionMode.Polite` in `semantics {}` | `aria-live="polite"` or `role="status"` |
| Urgent update | same | `LiveRegionMode.Assertive` | `role="alert"` |
| Error tied to its field | state it in the field's label or value | `error("...")` in `semantics {}` | `aria-invalid="true"` plus `aria-errormessage` pointing at the message element's id |

- **Do not repeat the role.** SwiftUI's own documentation: label a play button "Play", not "Play
  button", because the button trait already says so. Same for "image of", "link to", "icon".
- **Start with the visible text.** If the control shows text, its accessible name begins with the
  same words, so voice control matches what the user sees.
- **Alt text by purpose.** Ask what the image does here. A chart: the finding, not "bar chart". A
  logo that links home: "Home". A purely decorative image: empty alt, or hidden from the
  accessibility tree. Describe only what the image conveys, not the caption beside it (Apple).
- **Announce what the user cannot see**: a toast, a new validation error, a changed count, a
  connection state change. Apple's VoiceOver guidance asks apps to report visible content and
  layout changes. Announce once, politely, with the short form; never on every re-render.
- **Errors stay with their field**; a summary banner may link to the fields but does not replace
  them.
- **Language of foreign text**: text in a language other than the page's carries its language
  (`lang="de"` on the inline element) so a screen reader pronounces it correctly; set the
  document's own language too.

## 5. Text that must survive layout and locales

- **Room for expansion.** Translations are often longer than the source, and short labels grow
  most. Let controls wrap or grow; never clip. Test with the longest locale and a pseudolocale.
- **Large type.** Apple asks for at least 200 percent text enlargement (140 percent in watchOS);
  Material asks button labels to fit within two lines at 200 percent. A label that only fits at
  the default size is too long.
- **No concatenated sentences.** Never build text from fragments ("You have " + n + " new " +
  noun). Word order, case and plural forms differ per language: one key per message, with named
  placeholders inside it where the format allows.
- **Plurals through the platform's plural mechanism**, not `n == 1 ? ... : ...`; many languages
  have more than two forms (`Intl.PluralRules` on the web).
- **Numbers, dates, sizes, durations and relative times through formatters**, never hand-built:
  `Intl.NumberFormat`, `Intl.DateTimeFormat`, `Intl.RelativeTimeFormat`, `Intl.DurationFormat`
  on the web; the platform formatters in Swift and Kotlin. Do not compare formatter output to
  hard-coded strings: MDN notes it may contain non-breaking spaces or bidirectional control
  characters.
- **Variables you do not control** (user, server and file names) go into placeholders with
  neutral grammar around them; other languages inflect the surrounding words.
- **Bidirectional text.** Inside right-to-left text (Arabic, Hebrew), isolate left-to-right
  tokens such as IP addresses, ports, versions, file names and codes; otherwise neighboring
  punctuation and numbers land on the wrong side.
  - HTML: wrap the token in `<bdi>` (it behaves as `dir="auto"`), or set `dir` on its element; an
    element with `dir` is isolated from the surrounding text (W3C).
  - Plain text without markup (attribute values, `title`, notification text, native strings):
    Unicode isolates U+2066 LRI, U+2067 RLI, U+2068 FSI (first-strong) and U+2069 PDI, which
    closes any of them. Wrap the token as FSI, token, PDI. W3C recommends isolates over the older
    embeddings, which can spill into surrounding text.
  - W3C: prefer markup where it exists; control characters are for inline phrases, not whole
    paragraphs.
- A string the user copies (IP address, code, command) stays exactly as shown.

## 6. Microcopy tells to remove

These mark text as machine-written or as marketing. Remove them unless the guide asks for them.

| Tell | Instead |
|---|---|
| Exclamation marks | A period, or none on a fragment |
| "Oops", "Uh-oh", "Whoops" | The fact: "Couldn't save the file." |
| "Awesome", "Great", "Congrats" for ordinary actions | Nothing, or the state ("File uploaded") |
| "You're all set", "All done", "Good to go" | The state: "Settings saved" |
| "Seamlessly", "Effortlessly", "Easily", "Powerful", "Robust" | What the feature does, concretely |
| "Unlock", "Supercharge", "Elevate", "Level up" | The plain verb: "Get", "Add", "Use" |
| "Simply", "Just" in instructions | Delete; it implies the user is slow if the step fails |
| "Successfully" | Delete; the state already says success |
| Over-apology ("We're so sorry...") | At most one, only with a fix |
| Emoji as decoration or status | Text, or an icon with an accessible name |
| Punchy fragment taglines ("Your data, organized."; "Faster. Safer. Yours.") | One plain sentence saying what it does |
| Title Case leaking into languages that do not use it | The locale's own capitalization |
| The same possessive repeated ("your account, your devices, your settings") | Drop it where context is clear |
| "Are you sure?" | Name the action and the object |
| "Please" on every line | Keep it where the request is a real imposition |
| Stacked intensifiers and triplets of benefits | The precise word; the one benefit that is true |

**In languages other than English, the language's own typography and register win**: its
quotation marks, dash and spacing rules ([translation.md](translation.md) "Typography"), and the
address form the guide sets for the locale, never mixed within an app. Do not impose English rules
such as "no em dashes" or straight quotes on these languages; follow the catalog's existing usage.
When unsure, flag the string for a native speaker instead of normalizing it.

## 7. The edit procedure

For `edit` mode, and the self-check at the end of `write`.

1. Read the guide and glossary, then the string with its view: what the control is, what state
   the user is in, how much room there is.
2. Check each string in this order: the guide (voice, forbidden terms, capitalization), the
   glossary (approved term), section 1, the element's pattern in section 2, the tells in section
   6, then accessibility and layout (sections 4 and 5).
3. **Change only what fails.** A string that passes stays, even if you would phrase it
   differently; preference is not a failure.
4. **Return untouched strings untouched**: same key, same characters, same whitespace.
5. **One line of reason per change**, naming the rule: "glossary: Node to Server", "no blame:
   subject was the user", "OK on a confirming button", "placeholder used as label".
6. Strings the guide marks as fixed (legal text, signed-off copy) are flagged, never rewritten.
7. Report: key, before, after, reason. Strings you are unsure about go in a separate list for the
   owner, each with its question.

## Sources

- Apple Human Interface Guidelines: Writing, Buttons, Alerts, Privacy, VoiceOver, Toggles
  (`developer.apple.com/design/human-interface-guidelines/`).
- Material Design 3: Style guide (use sentence case), Buttons (label text, accessibility),
  Dialogs (anatomy) (`m3.material.io`).
- Apple SwiftUI documentation: `accessibilityLabel(_:)`, `accessibilityHidden(_:)`
  (`developer.apple.com/documentation/swiftui`).
- Android Developers, Compose accessibility: semantics (`liveRegion`, `error`), API defaults
  (`contentDescription`, `null` for decorative) (`developer.android.com/develop/ui/compose/accessibility`).
- MDN Web Docs: `aria-live`, live-region roles, `aria-errormessage`, empty `alt`, `lang`, `dir`,
  `bdi`, `Intl.DurationFormat`, `Intl.RelativeTimeFormat`, `Intl.PluralRules`.
- W3C Internationalization: "Inline markup and bidirectional text in HTML" and "Unicode controls
  vs. markup for bidi support" (`w3.org/International/`).

The VoiceOver announcement call in SwiftUI and UIKit and Android's non-Compose announcement APIs
are not named here: look them up in the platform documentation before using one.

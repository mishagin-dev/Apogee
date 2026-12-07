# What agents add on their own

The marks a generated interface leaves. In `build` this is the list of things not to add beyond
the frame; in `audit` it is what to remove from a screen. A tell is a default nobody chose: when
the design or the project's brand chose it, it stays.

Adapted from the rules of [felipebasurto/unslop-ui](https://github.com/felipebasurto/unslop-ui)
(MIT), rewritten for native platforms and a design-first workflow.

## Universal

| Tell | What to do |
|---|---|
| A small label above a heading ("OVERVIEW", "FEATURES") that says nothing the heading does not | Remove |
| Decorative numbering ("01", "02 //") on items that are not a sequence | Remove |
| A subtitle under every heading restating it, or reassurance nobody asked for ("No credit card required" where no card is involved) | Remove |
| Text that explains the screen ("This chart shows revenue over time") | Remove |
| A badge without a real state behind it ("New", "Pro", "Beta" on everything) | Remove, or bind it to the state the code has |
| A pulsing or coloured status dot where nothing is live | Remove; a dot that shows a real connection or sync state stays |
| An emoji or icon in front of every label | Remove the decoration; keep an icon the design draws |
| A coloured stripe on one edge of every card | Remove |
| Every element in its own card or box | Remove the wrapper when it has no structural purpose; ask first when it carries layout |
| Equal stat cards for numbers of unequal weight | Report; the hierarchy is the owner's call |
| Gradient text, colour-to-colour gradients, glows, glass panels not in the design | Remove; use the token the design uses |
| Spacing, radius or type size off the project's scale | Move to the nearest token |
| Extra-heavy weights (800-900) for ordinary headings | Move to the weight the design uses |
| Motion nobody asked for: entrance fades, hover scale, count-up numbers | Remove; keep motion the design or the platform defines |
| Charts that name their own type, legends where a direct label fits, gridlines on every axis | Remove the scaffolding |
| A greeting or hype line ("Welcome back! 👋", "Supercharge your...") | List in the report for `apogee:texts`: copy is its job |

## Web

| Tell | What to do |
|---|---|
| Tailwind colour defaults (`indigo-500`, `violet-600`, `slate-*`) where the project has tokens | Replace with the token |
| Arbitrary values (`mt-[13px]`, `text-[15px]`) off the scale | Replace with the scale step; keep one the frame holds as a literal |
| `transition-all`, `hover:scale-*`, `animate-pulse` on static content | Remove |
| An arrow glyph appended to every link | Remove |
| Generic link text ("Click here", "Learn more" with no object) | List in the report for `apogee:texts` |
| A component library's default look (default card, default radius) where the design differs | Restyle to the frame |

## Native: SwiftUI and Compose

| Tell | What to do |
|---|---|
| System colours used as accents (`.blue`, `.purple`, `Color.Magenta`) where the project has tokens | Replace with the token |
| `MaterialTheme` or SwiftUI semantic defaults (`.secondary`, `colorScheme.tertiary`) the map does not name | Replace with the mapped token |
| `.shadow` or `Modifier.shadow` on every card | Remove those the design does not draw |
| `.padding()` with no value, `16.dp` everywhere, when the design uses the scale | Use the spacing token |
| `withAnimation` or `animate*AsState` on content that does not change state | Remove |
| SF Symbols or Material icons added beside labels the design leaves bare | Remove |

## Not tells

Leave these alone; generic de-slop lists flag them wrongly:

- System fonts (SF Pro, Roboto) and platform type styles: native defaults, not a lack of choice.
- Uppercase section headers of grouped lists on iOS (`List` with `.insetGrouped` sections) and
  Material's overline style when the design uses it.
- Status dots and badges that show real state: a connection, a sync, a subscription.
- Platform motion: navigation transitions, sheet presentation, ripple, haptics.
- Anything the frame draws. The design is the authority; disagreeing with it is a note to the
  owner, never an edit.

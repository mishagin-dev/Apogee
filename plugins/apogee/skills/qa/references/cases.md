# Test cases

Cases are written for an area (a flow, a screen group, a command), into
`docs/apogee/qa/cases/<area>.md`. They steer `explore` (which pairs to run, what to check on
the way) and are the list `codify` draws key cases from. They are not a script a tester replays
line by line.

## Map the area first

From the code, and from the running app when it is up:

- **Entry points**: routes, screens, deep links, commands and subcommands.
- **Inputs**: each form field or flag with its type, limits and validation, and where the rule
  lives in the code.
- **States**: the states an entity or a screen moves through, and what moves it (empty, loading,
  filled, error, offline; draft, submitted, paid, cancelled).
- **Roles**: who may do what; what a role must not see.
- **Data and side effects**: what is stored, sent or charged, and what must never happen twice.

Write the map at the top of the file in ten to twenty lines. A case that cannot be tied to
something in the map is a guess.

## Derive cases with these techniques

Terms as in the ISTQB foundation syllabus.

| Technique | Use it for | What it yields |
|---|---|---|
| Equivalence partitioning | every input with a rule | one case per class of valid and invalid values, not per value |
| Boundary value analysis | every limit (length, range, count, date, size) | the limit, one below, one above; empty and maximum |
| State transition | every entity or screen with states | each allowed move once, and each forbidden move attempted |
| Decision table | rules that combine conditions (role × plan × state) | one case per column that changes the outcome |
| Error guessing | where this kind of code usually breaks | doubled submit, Back after submit, refresh mid-flow, expired session, two tabs, slow or failed request, pasted input with spaces, emoji and right-to-left text, time zones and month ends |

Stop when a new case would only repeat a class already covered. Ten good cases for an area
beat fifty permutations.

## Format

```markdown
# Cases: <area>

<the map>

| ID | P | Case | Preconditions | Steps | Expected | Code |
|---|---|---|---|---|---|---|
| CART-01 | 1 | Quantity at the stock limit | signed in, item with stock 3 | add 3, then press + | the button is disabled, total unchanged | `src/cart/quantity.ts` |
| CART-02 | 2 | Doubled "Pay" | cart with one item | press Pay twice quickly | one order, one charge | `api/orders.ts:create` |
```

- **ID**: area prefix and a number; stable, findings and tests refer to it.
- **P**: 1 = money, data or sign-in is at stake; 2 = a main scenario; 3 = the rest. `explore
  quick` picks its pairs from priority 1.
- **Key cases**: mark with `K` after the priority (`1K`) the ones worth an automated test even
  when they pass today; `codify` takes those.
- **Steps** in the user's terms, three or four at most; **Expected** as something observable.
- **Code**: the file or symbol the rule lives in, so a failing case points somewhere.

Keep the file current: when a case finds a bug, add the finding's number to the row; when the
feature changes, change or delete the case.

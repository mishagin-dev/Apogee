# Tours: the tester's mission

A tour gives exploration a direction for one budget of actions: where to go and what to keep
doing on the way. Without one, a tester wanders through the first three screens. The idea of
touring software the way a visitor tours a city, and most of the names below, come from James
A. Whittaker, *Exploratory Software Testing* (Addison-Wesley, 2009); the descriptions are this
skill's own, cut down to what a tester agent can do within twenty actions.

| Tour | The mission | Fits best with |
|---|---|---|
| `money` | Walk the features people come for or pay for, end to end, as a customer would: find, choose, pay or submit, see the result. | `narrow-screen`, `novice`, `first-run` |
| `landmark` | Pick the five or six key screens or commands and visit them in an unusual order, checking each still works after the others. | `expert`, `keyboard-only`, `dpad-only` |
| `fedex` | Follow one piece of data through its life: create it, find it in every place it is shown, edit it, export or share it, delete it. Check it is the same everywhere. | `impatient`, `unprivileged` |
| `intellectual` | Give the app its hardest legitimate work: the largest input, the most items, the deepest nesting, every option at once. | `expert`, `large-text` |
| `bad-data` | Feed every input you pass values it should reject, and check it rejects them cleanly: a message, no crash, nothing saved. | `hostile-input` |
| `saboteur` | Take away what the app depends on in the middle of a flow: the network, a permission, the session, a file; then give it back and see whether it recovers. | `offline`, `first-run` |
| `back-alley` | Go where few users go: settings, export, the empty and error states, the last page of a list, the least-used subcommand. | `novice`, `dark`, `high-contrast` |
| `obsessive` | Repeat one action many times and in loops: add and remove, open and close, submit and go back, the same command on its own output. | `impatient` |
| `couch-potato` | Do as little as possible: accept every default, leave every optional field empty, press the primary button at once. | `novice`, `first-run` |
| `rained-out` | Start the long operations and cancel them: uploads, imports, payments, multi-step forms; leave by Back, by closing, by a signal. Check nothing is left half done. | `impatient`, `offline` |
| `configuration` | Change the settings the app offers (language, units, theme, notification and privacy options, config file values) and check the features still work under each. | `dark`, `large-text`, `expert` |
| `guidebook` | Do exactly what the project's own README, help text or onboarding says, step by step, and report where reality differs. | `novice`, `first-run` |

## Using a tour

- The brief copies the tour's row and names the area it applies to ("money: checkout", "fedex:
  an invoice"). A tour without an area is too wide for one budget.
- The tour sets the route; the profile sets how the tester acts on it; the cases in scope say
  what to check when passing by.
- A tester that reaches the end of the route early spends the rest on the nearest neighbour of
  what it just used, not on a new area.
- On a command-line program the same tours apply with commands for screens: `money` is the main
  subcommand on a real input, `fedex` follows a file through create, list, show, edit, remove,
  `guidebook` runs the README's examples.
- On TV every tour is walked with the remote; `landmark` and `back-alley` are the ones that find
  focus problems.

# Slicing: how milestones are cut

The grammar is [format.md](format.md). This file is the judgement behind it: what goes into a
milestone, how much, and how its end is written down before the work starts.

## The first milestone

The walking skeleton from [analysis.md](analysis.md) is `M1`. Each later milestone adds value in
the order the user would feel it, and each one ships on its own: a milestone that is useful only
together with the next is cut wrong. The goal in a heading says what a user can do afterwards
that they could not before.

## The caps, and why each exists

| Cap | Why |
|---|---|
| 1 to 5 must-haves per milestone | Five items fit in a head; a sixth is a second milestone |
| Nice-to-haves marked `~`, no cap | They may be dropped without a decision; the cap on must-haves is what forces the cut |
| One item is one unit of work (one `/apogee:start` branch) | An item nobody can finish and close in one branch hides its own size |
| 2 to 7 criteria, at least a third of the must-haves | One criterion per must-have is too many to check; none is a milestone nobody can finish |
| Budget 1 to 42 calendar days | Past six weeks the plan is guesswork and the date stops meaning anything |
| Every deferred item names a later target | "Later, maybe" is how items vanish and come back as complaints |
| Every feature lands in exactly one place | Nothing is silently dropped and nothing is counted twice |

When lint fails a cap, move scope to a later milestone. Do not merge two items into one, shorten
a text or call a must-have `~` to pass: that keeps the work and hides it.

## The cut pass

Put these to every must-have of `M1`, and then to those of each milestone you are about to start:

1. Could we ship without this?
2. What happens if we don't do this?
3. How does the user manage today?
4. Which users see it: the core path or an edge case?

Compare down, to the user's current workaround, not up to an ideal product. "Support asks a
developer to run SQL" is the baseline for an admin panel: a feature must beat that, not beat the
best admin panel. An item stays in `M1` only if the end-to-end path breaks without it. An item
that makes the path nicer, safer for edge cases or faster moves out.

The `apogee:reviewer` pass argues the same four questions against the draft. Its arguments are
input; the owner decides.

## Budgets

The budget is calendar time, and it is derived, never picked. The milestone's estimate comes
first: agent work and the owner's time in hours, what is waited for
([estimate.md](../../plan-feature/references/estimate.md)). With the hours a day the owner gives
the project, "From the figures to a budget" there turns them into days, a third of the budget
left for what turns up. Agent work is counted in hours; what fills the calendar is the owner's
review and decisions, and waiting. There is no default number: a budget with no estimate behind
it is a guess, and `roadmap.py start` says so. Never more than 42. A milestone that cannot fit
gets a smaller scope, not a longer budget.

## Release criteria

A criterion is an observable result the owner can check without trusting anyone's opinion: it
ends in `cmd:` (a command and its pass/fail) or `manual:` (a step, `→`, and what is seen).

| Bad | Better |
|---|---|
| The panel is stable | An operator signs in, finds a user and blocks them, and the user's API call returns 403. `cmd: npm run e2e -- block-user` |
| Search is fast | A list of 10 000 users answers in under 2 seconds. `cmd: npm run perf -- list-users` |
| Errors are handled well | A wrong password is refused. `manual: sign in with a wrong password → the form shows an error` |
| Refunds work | A refund reaches the provider's sandbox. `manual: refund a test payment → it shows as refunded in the sandbox` |

Prefer `cmd:`: it can be rerun by anyone. Use `manual:` for what a command cannot see, and write
the step so that another person gets the same result. When the command does not exist yet, add a
`T-nn` scope item for that test: the criterion is then honest and the work is counted.

## The Deferred reason

Each line is `<id> <text> → <target>: <reason>`. The reason says what the user does instead until
the target milestone: "one admin is enough to operate", "refunds are done by hand through the
provider until then". A reason that cannot be written means the item is not understood, or it is a
must-have.

## What 1.0 means

A milestone called `1.0` is the one after which the public contract (URLs, API, file formats,
roles) stops changing without a major version, as SemVer reads it. It does not mean everything is
done. Features that do not touch the contract stay in `Later`.

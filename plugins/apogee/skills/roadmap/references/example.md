# Example: an admin panel for a subscription service

A worked `new`, shortened: the decisions and the resulting milestones as a table. The files
themselves are written as [format.md](format.md) shows.

## The task as given

"Build an admin panel for our subscription service so support can handle user requests."

Intake leaves one question open and the owner answers it: today support asks a developer to run
SQL, there is one operator, and the first release should be two weeks away.

## The backbone

Sign in → find a user → see their subscription → act on it → see what happened.

The walking skeleton is one path through all five: sign in as one seeded admin, find a user by
email or id, see the subscription, block or unblock, and see that the block took effect. That is
`F-01`, `F-02`, `F-03`, `F-04` and an end-to-end test of the path (`T-01`).

## The cut pass, two items

- **`F-07` Remember the last search: stays, as a nice-to-have `~`.** Could we ship without it?
  Yes. How does the user manage today? They retype an email. It does not break the path, so it
  cannot be a must-have; it costs one small branch, so it stays as `~` and is dropped first if
  the date is near.
- **`F-05` Roles: admin and support: moves to `M2`.** Could we ship without it? Yes, with one
  operator. What happens if we don't do it? Nothing, until a second person joins. Which users
  see it? An edge of the core path. The reason is written as what the user does instead: "one
  admin is enough to operate". The `apogee:reviewer` pass argued the same and found no
  counter-case.

## The milestones

| Milestone | Target | Goal | Scope | Deferred, with target | Release criteria | Budget |
|---|---|---|---|---|---|---|
| `M1 MVP` | 0.1.0 | One operator handles a support request without SQL | `F-01`, `F-02`, `F-03`, `F-04`, `T-01`, `~F-07` | Roles, audit log, refunds to `M2`; dashboard to `Later`; custom themes to `Never` | Sign in, find, block, API returns 403 (`cmd`); unblock restores access (`cmd`); a wrong password is refused (`manual`) | 14d |
| `M2 Team` | 0.2.0 | Two more people can use it safely | `F-05`, `F-06`, `F-08` | none | A support role cannot refund (`cmd`); every write is in the log (`cmd`); a refund reaches the sandbox (`manual`) | 14d |
| `M3 Routine` | 0.3.0 | Daily work without scrolling | Filters and pagination, CSV export, bulk block (`F-11`, `F-12`, `F-13`) | none | 10 000 users list in under 2 seconds (`cmd`); an export matches the filter (`cmd`) | 7d |
| `M4 Stable` | 1.0.0 | URLs and roles stop changing | Hardening of the public contract (`T-nn` items) | `F-09` dashboard stays in `Later` | The contract is covered by a test (`cmd`); a role cannot reach another's route (`cmd`) | 7d |

`F-11` to `F-13` and `M4`'s items would be added to the analysis in the same way as the first ten.
The targets are the owner's: a new product counts up from 0.1.0 and calls the stable contract
1.0.0. They are what each milestone is meant to ship as; the number of a release is still the one
`/apogee:release` derives, and a milestone named after a version (`M4 1.0`) is the mistake the
name column avoids.

Each budget follows from the milestone's estimate, not from a habit. `M1`: agents 8-12h, owner
4-6h (the manual criterion, the review, the release), waiting none, developer 15-25d, basis
`calculated: nothing is built yet, counted from five branches`. At the two hours a day the owner
gives the project that is nine days of work, and half again for what turns up makes 14d. When the
first branch is merged, its measured time replaces the calculation and the rest is stated again.

Lint is clean; the owner confirms the MVP line; `roadmap.py start` sets `M1` to `started:
2026-12-14`, `deadline: 2026-12-28`.

## `check` on `M1`, on 2026-12-24

`roadmap.py status` shows four days left, the must-haves ticked, three criteria open. No tag is
newer than `started`. Each criterion:

- Sign in, find, block, API returns 403: `cmd` run, exit 0. `PASS`.
- Unblocking restores access: `cmd` run, the e2e test fails with `expected 200, got 403` after
  unblock. `FAIL`.
- A wrong password is refused: performed in a local run, the form shows an error. `PASS`.

Late finding while checking: the search by email is case-sensitive, so `User@Example.com` finds
nothing. The user retypes it in lower case. It is not a written criterion, there is no data loss
and a workaround exists: a nice-to-have, recorded for `M2`.

Verdict:

```
NOT YET: unblock-user criterion fails (expected 200, got 403 after unblock)
```

Not on the line: the case-sensitive search, listed after it as a leftover. The fix for unblock
goes into `M1`, which has four days and is inside the deadline. After it passes, `SHIP` is stated,
`status: ready` and `ready-since: 2026-12-26` are written, and the known issues for the release
notes read: "Searching by email is case-sensitive; type it in lower case. Planned for `M2`."
The next step named is `/apogee:release`.

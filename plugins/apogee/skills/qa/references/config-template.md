# Template: `docs/apogee/qa/config.md`

Copy the block below, fill it from the project's files and the owner's answers, and delete the
sections of platforms the project does not have. Everything here is read by the session that runs
`apogee:qa`, never parsed by a script: the session passes values to the scripts as flags. No
password, token or key is ever written in this file; it names where they live.

````markdown
# QA config

<!-- Written by /apogee:qa setup on <YYYY-MM-DD>. Update it when the way the app runs changes. -->

## Platforms

| Platform | Driver | State |
|---|---|---|
| web | Playwright CLI (`npx playwright cli` of the project / global `playwright-cli`) | ready / NOT COVERED: <install command> |
| cli | sandbox | ready |
| android | adb, emulator `<serial or AVD name>` | ready / NOT COVERED: <reason> |
| android-tv | adb, emulator `<serial or AVD name>` | |
| ios | simctl + idb, simulator `<name, UDID>` | |
| tvos | simctl + idb, simulator `<name, UDID>` | |
| macos | Peekaboo | |

## Start

- Build (run by the session before a run, never by a tester): `<command>` or none.
- Start command: `<command>`, from `<directory>`.
- Ready when: `<URL that answers 200>` / `<screen or output that shows it is up>`.
- Start URLs for the sweep: `<url>`, `<url>`.
- Allowed hosts beyond loopback, `*.localhost` and `*.test`: none / `<host>` (local only; never
  production or shared staging).
- Program under test (cli): `<path to the built binary or the run command>`.
- App identifiers (native): bundle id `<id>`, package `<name>`, launch activity `<name>`.

## Accounts and sign-in

- Credentials live in: `<.env.test or other file kept out of git>`, keys `<NAMES_ONLY>`.
- Roles: `<role>`: what it may do. A throwaway account for destructive tours: `<role>` / none.
- Sign-in, one of:
  - the project's Playwright auth setup: `<command>`, writes `<state file>`;
  - `auth_command`: `<command that signs in and writes a storage state to the path it is given>`;
  - headed sign-in by the owner: `apogee-qa pw open seed <login URL> --out <dir> --headed`, the
    owner signs in, then `apogee-qa pw run seed state-save <seed state file>` and
    `apogee-qa pw close seed`; redone when the session expires.
- Seed state: `docs/apogee/qa/.state/seed/<role>.json` (mode 0600).
- Limits of saved state in this app: <for example: auth kept in sessionStorage is not saved;
  refresh tokens rotate, so one state file per session and no parallel sessions on one account>.

## Data

- `reset_command`: `<command that returns test data to a known state>` / none.
- Forbidden for testers: sign out, change credentials, delete the account, real payments,
  `<project-specific actions>`.

## Parallel

- Web testers: one at a time / in parallel with roles `<a>`, `<b>` (separate accounts).
- Devices: one tester per device; devices available: `<list>`.

## Sweep

- Ignore (regex on the request target): `<pattern>`: why.
- Not-found markers: `<text in the title or the first heading>`.
- Page cap: 50.

## Tests

- Where codified tests go, per layer: unit `<path>`, integration `<path>`, UI or end-to-end
  `<path>`; the command that runs one of them: `<command>`.
- Frameworks present: `<names>`. Missing and proposed to the owner: `<name>: why`.
````

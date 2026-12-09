# QA config

<!-- Written by hand for the qa-smoke fixture. -->

## Platforms

| Platform | Driver | State |
|---|---|---|
| web | Playwright CLI (`npx playwright cli` of the project / global `playwright-cli`) | ready |
| cli | sandbox | ready |

## Start

- Build (run by the session before a run, never by a tester): none.
- Start command: `python3 server.py 8765`, from `qa-fixture/`.
- Ready when: `http://127.0.0.1:8765/` answers 200.
- Start URLs for the sweep: `http://127.0.0.1:8765/`.
- Allowed hosts beyond loopback, `*.localhost` and `*.test`: none.
- Program under test (cli): `./tool.py`, run from `qa-fixture/` (`tool.py --help` lists its commands).

## Accounts and sign-in

- No accounts: the app has no sign-in.
- Forbidden for testers: visiting `/logout`.

## Data

- `reset_command`: none.

## Parallel

- Web testers: one at a time.

## Sweep

- Ignore (regex on the request target): none.
- Not-found markers: the defaults.
- Page cap: 50.

## Tests

- Where codified tests go: none; this is a fixture.

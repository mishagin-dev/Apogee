# Driver: command-line programs

## Requirements

The built binary, or the run command from `docs/apogee/qa/config.md`. Nothing to install. The
tester never builds the program: the lead builds it once before the run and gives the path.

## Start and reach the program

Every run goes through the sandbox, never the bare binary:
`apogee-qa sandbox <sandbox-dir> -- <program> <args>`. The program runs with `HOME`, the `XDG_*`
directories and `TMPDIR` inside `<sandbox-dir>`, in `<sandbox-dir>/work`, with empty stdin. A
program given by a relative path is resolved against the caller's directory, so `./target/debug/tool`
works from the project root. Create the files it should read inside `work` with a
sandboxed command (the tester has no Write tool):
`apogee-qa sandbox <dir> -- sh -c 'printf "a,b\n" > in.csv'`. Input on stdin comes from a file
named in `APOGEE_QA_STDIN`.

## Observe

Exit status, stdout, stderr, files created (`apogee-qa sandbox <dir> -- ls -laR .`), and timing
only when a case sets a limit. Read long output with `tail` and `wc -l` first.

## Act

| Probe | Tours and profiles |
|---|---|
| `--help`, `--version`, each documented subcommand | `landmark`, `guidebook`; `first-run` |
| Every flag in the help against what it does | `landmark`, `guidebook` |
| Missing, repeated and conflicting flags | `bad-data`; `hostile-input` |
| Empty, very long, non-UTF-8 and unicode input | `bad-data`; `hostile-input` |
| Paths with spaces or leading dashes; a missing file; a directory where a file is expected | `bad-data`; `hostile-input`, `first-run` |
| A read-only target (`chmod a-w` inside the sandbox) | `saboteur` |
| No TTY (the sandbox gives none); `NO_COLOR=1`; piped output still parseable; `--json`-style output valid JSON | `landmark`; `expert` |
| An interrupted run leaving partial files | `rained-out`; `impatient` |
| A second run on top of the first one's state | `obsessive`; `impatient` |

The contract a CLI is held to (a break is `contract`):

- Exit 0 only on success, non-zero on failure; `--help` exits 0.
- Errors on stderr, results on stdout.
- A documented flag does what the help says.
- No stack trace or panic for bad input: that is `crash`.

## Evidence

The command, the exit status, the first five lines of the relevant stream. Steps for replay use
the `sandbox` driver, one run per step, and an `exit`, `stdout` or `stderr` oracle:

```jsonl
{"driver": "sandbox", "args": ["sh", "-c", "printf '' > empty.csv"]}
{"driver": "sandbox", "args": ["./target/debug/tool", "import", "empty.csv"]}
{"expect": {"exit": 101, "stderr": "panicked at"}}
```

## Profiles on this platform

`hostile-input`: the input and flag probes. `first-run`: an empty sandbox home, no config.
`impatient`: repeated, overlapping and interrupted runs. `novice`: the bare command, then what its
error or help says to do. `expert`: pipes, long flag combinations, output fed back as input. The
screen, appearance and role profiles do not apply.

## Clean state

A new sandbox directory per tester and per replay. Never reuse one across findings.

## Parallel runs

Safe: each tester has its own sandbox. Not safe when the program talks to a shared local service
named in the config.

## Known limits

- A program that needs a real TTY or interactive prompts is `NOT COVERED` by this driver. An
  `expect`-style tool is the project's own choice; the skill does not install one.
- A program that reaches the network or the real home on purpose needs the paths or variables
  listed in the config, passed in explicitly.
- The sandbox redirects the environment; it is not a security boundary. A program using absolute
  paths or `getpwuid` can still write outside it, so destructive commands stay out of the tours.

## Codify target

The project's own test framework, at the lowest layer that reproduces the bug: a unit test of the
parser before a process-level test. Look for what the project already has:

- Rust: `assert_cmd`, `trycmd` or `snapbox`, `insta` snapshots; `proptest` where the input space
  is the bug. Shell: `bats`. Python: `pytest` with `subprocess`. Go: `testscript`.
- Propose a missing one in the report; never add it.

---
name: second-opinion
description: "Independent second opinion from another model family through the local `agy` CLI; it can open any file of the project, so it is used only when the user asks for one (\"second opinion\", \"ask agy\", \"cross-check this\", \"вторая точка зрения\"), or when a skill calls it (research, plan-feature, readme, init)."
---

# Second Opinion via agy

An independent opinion from a different model family, through the locally installed `agy` CLI
(antigravity-cli). A different architecture and training catches blind spots and challenges a
conclusion before the user acts on it.

Run it when the user asks for one or a skill calls it, not on your own initiative. A call takes
about two minutes, sometimes five or more, and has capacity limits.

## What agy can do here

The call runs headless in plan mode, which changes what `agy` is able to do:

- **It opens files by path**, anywhere inside the project root, local-only files
  (`docs/apogee/`, the project's `.claude/plans/`) and secret files included. A path outside the
  root (`~/.claude/plans/`, `$TMPDIR`, a sibling repository) is refused: paste such a file.
- **It cannot search.** It has no grep or listing tool of its own, and a shell command is refused.
  One refused tool call discards the whole answer (see "When the call fails"). Asked to find
  something, it opens files one by one until the time runs out.
- **It does not see this conversation.** It does load the project's `GEMINI.md` by itself, as
  rules that outrank the prompt: a reading list in that file is followed on every call.
- **Plan mode pulls it towards planning**: writing the answer into a file under
  `~/.gemini/antigravity-cli/brain/`, asking questions before it starts, proposing changes. The
  prompt's first lines say otherwise (below); ask for analysis, not actions.

So the search is yours: find the files first, then name them.

## The prompt

Write it in English, in this order:

1. **The guard, first.** With files to open:
   `Call no tool other than your file-reading tool, and only on the paths listed under "Files to
   open": no shell, no subagent, no web search, no MCP tool, no file writes, no path outside the
   project root (your own skill files included); one refused tool call discards your whole
   answer. Do not ask questions: state your assumptions and answer now. Write the whole answer
   to stdout, not into a plan or any other file.`
   With everything pasted into the prompt (the no-tool guard), the part before the semicolon
   becomes `Call no tool at all, everything you need is in this message`; the rest stays.
2. **Files to open**: the paths, one per line; `CLAUDE.md` among them when the question turns
   on the project's settled decisions or operator model. Paths that only appear inside a pasted
   plan or excerpt are not on this list; say so when the text is full of them.
3. **The question**: what exactly `agy` should weigh in on.
4. **Your current position**, so it can be challenged.
5. **Excerpts**, when the relevant code is scattered or you want its attention on specific lines.
   A plan or a draft that exists only in this conversation goes here as text.

**Secrets never go into the prompt.** The `security-scan` hook sees only the `agy` command line,
prompt included, and refuses the call when it carries a live credential; replace it with a
placeholder and run it again (a call the hook refused never reached `agy` and is not a retry).
The hook does not see the files `agy` opens, so never list `.env*` (except `.env.example`),
`*.pem`, `*.key`, or credential and config files holding live values; put a redacted excerpt in
the prompt instead. In an infrastructure repo whose ordinary files carry real hostnames, node
lists or subscription URLs, do the same for those files.

Before the first call in a session, read the project's `GEMINI.md` if there is one: what it
tells `agy` to open, `agy` opens, whatever the prompt lists. If that includes a file holding live
values, do not call: report the opinion as unavailable and name the line. An older
copy carries a "Prime Yourself" reading list and a Context7 section, which cost time on every
call and draw refusals: say once that `/apogee:init --migrate` replaces it with
[the current one](references/GEMINI.md).

## The call

```bash
agy --model "${APOGEE_SECOND_OPINION_MODEL:-Gemini 4 Carbon (High)}" --mode plan --print-timeout 540s -p '<the prompt; write each single quote as '\''>'
```

Bash tool timeout: 600000 ms, so that `agy` ends a slow call itself and says so.

- **The command starts with `agy`**, and outside the quoted prompt it has no `$()`, no redirect
  and no pipe: that is what the project's `Bash(agy:*)` permission rule and the `security-scan`
  hook match, and a filter after it hides the exit status and can drop lines of the answer.
  Inside the quotes an excerpt keeps its own `$()`, `>` and `|` unchanged.
- **`-p` does not read stdin.** Context goes inside the quoted prompt, or `agy` reads it from the
  files you name.
- **`--mode plan`, always.** Never `--dangerously-skip-permissions`: a second opinion reads, it
  does not act, and auto-approving every tool is what Claude Code's auto-mode classifier blocks.
- **The model** comes from `APOGEE_SECOND_OPINION_MODEL` (set it under `env` in
  `~/.claude/settings.json`; `agy models` lists the names, which are quoted because they hold
  spaces and parentheses). It stays a non-Claude model, or the opinion is not independent.
- **One call at a time, in the foreground.** If the harness moves a running call to the
  background, wait for its notification and read that output; do not start it again.

The answer is printed to stdout. A long one may come as a short summary plus a `file://` link to
`~/.gemini/antigravity-cli/brain/<id>/<name>.md`; that file holds the full response, so read it.

Claude Code also cuts a long result itself: past its output limit (`BASH_MAX_OUTPUT_LENGTH` or
`bashOutputMaxChars`, 30,000 characters by default, often set otherwise) the result shows only the start and
ends `Output truncated (<n> bytes total): full output saved to <path>`. The rest of the answer,
often most of its findings, is in that file: read it whole with Read (in parts if it is large)
before weighing anything. Never take the preview for the answer, and never call `agy` again to
get the rest.

## When the call fails

Check what came back before treating it as an answer; two of these exit with status 0.

| What you see | What it is | What to do |
|---|---|---|
| `jetski: no output produced — a tool required the "<name>" permission …`, exit 0 | `agy` called a tool that needs approval and the whole answer was dropped; the message names the permission, not what was tried | Retry **once**. Permission `command`, and the question plainly needed a search: keep the paths and paste what it would have searched for. Otherwise (`read_file` is a path outside the project, often one you never named): the no-tool guard with excerpts. Ignore the message's own advice about `--dangerously-skip-permissions` |
| Exit 0 with a line or two and no answer | A pointer to a file it wrote, a question back, or time that ran out while a subagent worked | A `file://` link into `~/.gemini/antigravity-cli/brain/`: read that file, it is the answer. Otherwise retry once: a narrower question, the no-tool guard, excerpts |
| `print timeout …`, `DEADLINE_EXCEEDED`, exit 3 | The time ran out, usually while it opened file after file | Retry once: a narrower question, the no-tool guard, excerpts |
| `error: invalid model selection`, exit 1 | The pinned model does not exist in this `agy` | Unavailable: say which name failed and that `agy models` lists the valid ones |
| `agy: command not found`, an auth or capacity error | Not installed, not signed in, or over capacity | Unavailable |

A retry that fails as well is **unavailable**. Unavailable means: tell the user the opinion was
not obtained and why, and go on with your own analysis. Never fall back to a smaller or weaker
model: a weak second opinion is false confidence. When a retry replaced a file with your
excerpt, say so with the result: the opinion then rests on your selection, not on the source.

## More than one round

For a debate (architecture, a design review, a trade-off), continue the same conversation instead
of starting a new one, and run the rounds without asking the user in between, until you agree or
the disagreement is clear; two to four rounds is typical. A clear and complete first answer needs
no second round.

```bash
agy -c --model "${APOGEE_SECOND_OPINION_MODEL:-Gemini 4 Carbon (High)}" --mode plan --print-timeout 540s -p '<the follow-up>'
```

`-c` continues the most recent conversation of this machine, so send the follow-up right after
the answer it replies to. In a session that runs several `agy` conversations (subagents, another
terminal), add `--output-format json` to every call instead: the output is one JSON object with
`response` and `conversation_id`, and the follow-up takes `--conversation <id>` in place of `-c`.
Everything in "The call" applies to each round, and so does the guard: the no-tool one, unless
the round lists new files to open.

## Present the result

- **One round**: `agy`'s points, then your synthesis: where you agree, where you disagree and on
  what evidence, what the user should take from both.
- **Several rounds**: the agreements, the remaining disagreements and the joint recommendation,
  not the transcript.
- Where `agy` contradicts a fact, check a source before siding with either model.

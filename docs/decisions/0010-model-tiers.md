# ADR 0010 — Model tiers: plugin agents, the mode set by the session model

**Status:** Accepted · **Date:** 2026-12-04

## Context

Every session ran on one model, Opus, for everything from a grep to an architecture call. The
most capable model, Fable, went unused, and the cheap tiers did nothing. The operator wanted two
working modes to compare in real work, not a single cost knob:

- **lead**: the main session plans, delegates to cheaper models, verifies, and writes little
  code;
- **solo**: the main session works itself.

The existing `opusplan` alias (Opus in plan mode, Sonnet after) stopped behaving under auto mode
and is no longer used.

Outside options were weighed and rejected:

- an Agent Teams plugin (every teammate is a full session, the opposite of the goal);
- a swarm runner over external CLIs in worktrees (a platform, not a toolkit feature);
- an agent catalog (every agent description costs context on every turn);
- an LLM gateway (it routes requests without knowing the task).

Claude Code already has what is needed: a plugin can ship agents with a fixed `model` and
`effort`, and a skill can run as a forked subagent on another model.

## Decision

1. **Three plugin agents with fixed tiers.**
   - `apogee:scout`: Haiku, search; no Edit/Write, its shell only searches (`grep`, `find`) and reads git.
   - `apogee:worker`: Sonnet, implements a self-contained brief, never touches git state.
   - `apogee:reviewer`: Opus, review; no Edit/Write, changes nothing.

   Each pins its `effort`, because a subagent on another model does not inherit the session's.
   Validate stage 7b enforces the pairing. Tools are restricted with `disallowedTools` rather
   than an allowlist, so read-only MCP servers such as Context7 stay available. The list names
   only what a subagent would otherwise have. Claude Code withholds `AskUserQuestion` and
   `EnterPlanMode` from every subagent, so they are not listed. `ExitPlanMode` is listed: a
   subagent started from a main session in plan mode runs in plan mode and keeps it, and its
   call would fire the `br` plan-capture hook. `Agent` (nested subagents) and `Skill` are listed
   too. Bash stays with all three (scout searches with `grep`/`find` and reads `git diff`/`log`:
   Claude Code has no Glob or Grep tool), so "changes nothing" and "never touches git state" are
   instructions, not a sandbox; the PreToolUse hooks (the wall, the secret scan) still run
   inside every subagent.

2. **The session model sets the mode** (`RULES.md` "Delegation").
   - On Fable, a task touching more than two files, or code plus tests, goes through the lead
     protocol (`skills/lead`). (Superseded by the amendment of 2026-12-28.)
   - On any other model the session works solo and delegates only search, to `scout`; it never
     calls `worker`. This keeps the comparison clean.
   - `/apogee:lead` forces the protocol on any model, so a Fable lead and an Opus lead can be
     compared on the same task.
   - The agent states `mode: lead|solo` at the start of a task, so a wrong mode is visible.

   The rule lives in `RULES.md`, not in a SessionStart branch on the hook's `model` field: the
   field is not always sent, and a `/model` switch mid-session would leave a hook-chosen mode
   stale, while the model always knows its own name.

3. **`model` is never passed** on an `Agent` call to an `apogee:*` agent. The per-invocation
   parameter outranks the definition and would silently undo the tier.

4. **Subagents get the rules.** A subagent does not see what SessionStart injected into the main
   conversation. A `SubagentStart` hook (`apogee-session-start.py --subagent`) injects
   `RULES.md` under the same `docs/apogee/` gate into the three agents and into
   `general-purpose`, the type every `context: fork` skill such as `update-docs` runs as.
   Without it a worker writes to `/tmp`, uses `sed -i`, and fails the rules audit, which would
   be charged to the lead mode. The rules' Delegation section tells a subagent to skip it.

5. **Only `update-docs` is forked.**
   - `update-docs` runs as `context: fork` on Sonnet. It works from the diff and the docs, and
     the caller passes the decisions and blockers in a short note. It no longer chains into
     `public-docs update`, which commits; the finish runs that itself.
   - `git-commit` stays inline: staging only the change's files, and the message's why, come
     from the conversation a fork cannot see.
   - `cleanup` stays inline: its choice step asks the user.

6. **Built-in `Explore` is replaced by `scout`** in the finish. Under a Fable parent on a
   subscription, Explore runs on Opus.

## Consequences

- Solo on Opus behaves as before, apart from scout searches and the forked `update-docs`.
- Lead on Fable spends Fable on planning and verification, and Sonnet on the code. Verification
  stays in the main session: a worker's `DONE` is a claim, and commits are the lead's alone.
- To compare the modes, count usage across the parent transcript and its `subagents/*.jsonl`,
  together with the lead's closing tally (which unit, which agent, first try or redone).
- Parallel workers share one working tree, so they run in parallel only on disjoint file sets,
  the same rule as Decompose.

## Amendment (2026-12-05) — a fourth agent, `rules-auditor`

`apogee:rules-auditor` (Sonnet, effort high, read-only) carries the rules-audit brief that
`review-work` step 2b used to paste, together with all of RULES.md, into an `Explore` agent on
every run. It is not a delegation tier: only `review-work` calls it, with the range and the test
output. The SubagentStart matcher includes it, so it gets RULES.md like the other three; in a
project without `docs/apogee/` the hook is silent and `review-work` pastes RULES.md instead. Agent
bodies are written in XML sections (`role`, `context`, `rules`, `workflow`, `output_format`).

## Amendment (2026-12-05) — skill-called agents

Three more agents follow the `rules-auditor` pattern: a brief or a noisy job a skill used to
carry inline moves into a fixed definition. `test-runner` (Haiku) runs the tests of a change and
returns only the failures (`review-work`, `lead`); `fact-checker` (Sonnet) checks a human-facing
document against the code (`readme`, `public-docs validate`); `researcher` (Sonnet) gathers
sourced, dated evidence on one external question without concluding (`research`,
`plan-feature`). None is a delegation tier, all are read-only, and all are in the SubagentStart
matcher.

## Amendment (2026-12-05) — subagents, not teams, by default; `--team` on request

Claude Code offers three other ways to run several agents: agent teams (separate instances that
message each other, experimental), subagent worktree isolation, and workflows (`ultracode`, a
script that holds the plan). The lead protocol stays on subagents: its units are split up front
into disjoint file sets, so the workers have nothing to negotiate, and a team costs a full
instance per teammate. Two traps follow from the platform defaults and are written into RULES.md
and `lead`: with teams enabled, an `Agent` call that passes `name` starts a teammate instead of a
subagent, and `isolation: worktree` branches off the default branch rather than the work branch.

The original rejection of an Agent Teams plugin stands for the default: every teammate is a full
session. `/apogee:lead
--team <task>` is a per-task opt-in on the platform's own teams, for the cases a team can win: parts that must agree
while they are built, and a bug with competing hypotheses. Teammates are spawned with an Apogee
agent type (`worker` to build, `reviewer` to test a hypothesis) for its model and tool limits;
whether the SubagentStart rules reach a teammate is not established, so the brief restates the
hard rules. Verification and commits stay with the lead. Workflows remain the user's own tool for
large one-off work such as broad research; Apogee does not drive them.

## Amendment (2026-12-05) — `--workflow`: the lead writes the orchestration as a script

`/apogee:lead --workflow <task>` lets the lead run a phase as a dynamic workflow instead of
dispatching subagents turn by turn: for wide, uniform work and for units that each deserve an
independent check. Verified in this repository on 2026-12-05 with a two-agent probe: an
`agent()` call with `agentType: 'apogee:scout'` ran on Haiku (the definition's model, no `model`
passed) and received the SubagentStart rules, while the default workflow agent ran on the session
model (Opus) and received no Apogee rules. So every call names an Apogee type, which keeps both
the tiers and the rules. Verification and commits stay with the lead, and the shared-tree rule of
the ordinary protocol applies; worktree isolation stays off. This narrows the previous
amendment's "Apogee does not drive them": Apogee drives a workflow only under `--workflow`;
workflows for other work remain the user's own tool.

## Amendment (2026-12-06) — review once, at the finish; fast checks per unit

The owner's decision after a host project spent a share of its plan limit reviewing every unit with
`apogee:reviewer` and running its Docker suites per round, then skipped `review-work` at the finish
because those reviews had run. A unit, in any mode, ends on fast checks (unit tests, lint,
typecheck, static analysis); slow suites (integration against services or Docker, image builds,
browser and acceptance runs) are written with the change and run once per branch, in
`review-work`'s tests of the change. The branch is reviewed once, in `/apogee:finish`; a reviewer
per unit runs only for an area the owner named (the project's `CLAUDE.md` or the approved plan),
and never replaces the finish's review. This narrows the previous amendment: `--workflow` is for
wide, uniform work only, with no reviewer per unit.

## Amendment (2026-12-09) — a forced lead lasts until the work is closed

Measured on the lead fan-out stand (`tests/sandbox/lead-fanout.sh`: one task through
`/apogee:lead`, then a second task on a plain fork of the session and on a compacted fork).
Neither model fans out narrowly: Opus and Fable sent every independent unit in one message in
every first wave and every uncompacted second wave (13 runs). What differed was compaction. With
the text of 5.4.1 an Opus lead went solo on the second task after `/compact` in 2 of 6 runs of
the first series and in 7 of 8 of the second, each time saying the session was on Opus and
`/apogee:lead` had not been invoked this time; Fable stayed the lead in 7 of 7. Compaction drops
the skill body, which held the only sentence giving the mode a duration, while the Delegation
rule is injected again and tells a non-Fable session to work solo.

The rule now carries the duration itself: `/apogee:lead` holds "not for one prompt", for later
tasks on that work, also after a compaction, until the work is closed through `/apogee:finish`
or the session is cleared; `lead/SKILL.md` says the same. Run interleaved with the old text, the
new one kept the Opus lead after compaction in 8 of 8 runs. On the new text Opus on the
shared-file task (3 runs) and Fable (6 runs) led as before, and an Opus session that never ran
`/apogee:lead` stayed solo in all three waves.

Decision 2 stands: the automatic lead is Fable-only and no hook chooses the mode. A hook note
after compaction was considered and left out: the sentence alone met the criterion set before
the runs, and the note would depend on the transcript format. The stand's tasks are small Python
modules; it says nothing about what serialises a lead in a tree with a shared build.

## Amendment (2026-12-10) — the question after a plan recommends by the plan's shape

The question asked after an approved plan recommended a mode by the session model: lead with
subagents on Fable, as usual on any other. On an Opus session the answer was therefore fixed
whatever the plan held, and the options carried no description of their own, so the agent wrote
one from memory, usually a remark on token cost.

The `plan-approved` directive now defines, for each of the four options, what it gives and what
it costs, the tags to put on them for the plan at hand (fastest, cheapest, fullest context, most
expensive), and the recommendation rule: one unit or up to two files, solo; more than that, lead
with subagents; parts that cannot be specified up front, a team; about six or more uniform
units, a workflow. The threshold is the one decision 2 already uses. The directive is the one
definition; `plan-feature` points at it.

Decision 2 stands for a task with no question: the automatic lead is Fable-only. The answer to
the question is the user's opt-in, as `/apogee:lead` is, and starts the chosen mode on any model.

The "cheapest" tag for lead with subagents above the threshold is an inference, not a
measurement: most tokens of a large plan are code, and a worker writes it on Sonnet. The lead's
closing tally counts units, not tokens.

## Amendment (2026-12-10) — `apogee:tracker`, a skill-called agent for tracker MCP calls

`/apogee:roadmap` publishes the roadmap to Linear, reads the owner's changes back and takes
issues from YouTrack (ADR 0012, amendment of the same date). The calls are mechanical once the
operations are written, and their replies are large JSON that would otherwise stay in the main
session's context. A ninth agent, `apogee:tracker`, runs them on Haiku: it executes an
operations file and writes the results, reads a snapshot, or lists a search. It writes no text a
person reads and asks nothing; the texts and the questions stay with the main session.

It is skill-called, like `test-runner`, so it is not in the delegation set of decision 1. It gets
the rules at `SubagentStart` without the main-session sections, as the other skill-called agents
do: the Secrets rule (placeholders toward external services) is the one it most needs. Its cost
is one more description in every session, the price this ADR weighs for each agent; the size of
the MCP replies it keeps out of the main context is the reason it is paid.

## Amendment (2026-12-12) — a plan's branches run in waves, side by side

A lead given a plan of several branches ran them one after another for hours, although some
depended on nothing else; it started the independent ones only when the owner asked. The skills
steered it there: a plan was a list without dependencies, the `plan` route opened one branch,
nothing asked what could start after a unit closed, and the milestone plan said its waves would
run one after another until worktrees existed for ordinary repositories (ADR 0012, amendment
point 8, which this supersedes for the lead).

- **The plan states what the lead needs.** Each step names its branch (or `no branch` for
  research, a fact-check, the owner's input), its files and what it depends on; a plan of
  several branches ends with its waves. The owner's order is a priority, not a dependency.
- **The lead opens and dispatches a whole wave at once.** Every branch of wave 1 opens in one
  `zone-worktree.sh` call, and its units and `no branch` steps go out in one message. Units wait
  only for the same files or the same worktree.
- **After every unit and finish, the lead asks what can start now**, and starts it in that turn.
  Git jobs on the main checkout stay one at a time; agents and worktree edits do not wait.
- **A zone works without submodules**: in an ordinary repository it is the branch in a linked
  worktree, opened and closed by the same script, so the waves run there too.
- **The report says what ran in parallel**, and why each serial unit waited.

`run-plan` is unchanged: unattended, it builds one branch at a time.

## Amendment (2026-12-28) — the lead starts when the work splits, not by a file count

Decision 2 sent a Fable session into the lead protocol for "a task touching more than two files,
or code plus tests". The count fired whether or not the work could be divided: a rename across
five files, or one fix with its test, is one unit, and a lead that briefs a worker for it pays
for a brief and a verification that buy nothing. An audit of a host project's instructions
flagged the line as a standing delegation mandate.

- **The trigger is the shape of the work**: two or more units, each larger than the brief it
  would take. Work that does not split is done inline, however many files it touches.
- **The question after a plan uses the same rule** (the 2026-12-10 amendment): one unit, solo;
  two or more, lead with subagents. The file count is gone from both.
- `/apogee:lead` still forces the protocol, and a unit smaller than its own brief is still the
  lead's to do itself.

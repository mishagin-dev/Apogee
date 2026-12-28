---
name: cleanup
description: "Reclaim disk space that agent work leaves behind: linked git worktrees (of the repository and of every submodule), the stale records of worktrees deleted by hand, orphaned worktree directories, and the build directories (Rust target/, DerivedData) that make each copy 5–35 GB. Inventories first with a read-only script, deletes only what the user picks. Use when the disk fills up, when worktrees pile up after parallel agents, or when the user asks to clean up, tidy up or free space, in any language. Offered by the session-start reminder and by /apogee:finish."
argument-hint: "[<path inside the repo>] [--no-size]"
---

# Cleanup

Agents that work in parallel each take a git worktree, and a worktree of a compiled project grows
its own build directory: a Rust workspace is 5–35 GB per copy. Nobody removes them when the work
is merged, and a directory deleted by hand leaves its record in git (`prunable` in
`git worktree list`). In a superproject every submodule has a gitdir of its own with its own list,
so the leftovers multiply. This skill finds all of it, says what is safe to delete and why, and
deletes only what the user picks.

Nothing is removed before the user has seen the inventory and chosen. Work that exists nowhere
else (uncommitted changes, commits on no base branch or remote) is never removed by default.

## 1. Inventory

```bash
bash "${CLAUDE_PLUGIN_ROOT}/skills/cleanup/scripts/inventory.sh" [--no-size] [<path>]
```

Read-only. Started anywhere inside the repository (a linked worktree or a submodule included), it
finds the superproject's main checkout and walks it and every initialised submodule. Sizes come
from `du` and take a minute or two on a large tree; `--no-size` skips them. Output is one
tab-separated line per entry: `VERDICT SIZE PATH REF NOTE`. Note `df -h <volume>` now, for the
report.

| Verdict | Meaning | Default action |
|---|---|---|
| `PRUNE` | git records a worktree whose directory is gone | prune the record |
| `REMOVE` | clean, every commit on `develop`/`main`/`master` or a remote, not used recently | remove |
| `KEEP` | uncommitted changes, unpushed commits (its own, a submodule's inside it, or a nested worktree's), locked, used recently, or owned by another session still active | leave; the note says why |
| `NESTED` | a submodule worktree inside another listed worktree | goes with its parent, which already accounts for it |
| `ORPHAN` | a directory in the repo whose `.git` file points at a gitdir that no longer exists | remove on request |
| `STRAY` | a directory in `<root>/worktrees/` that is not a worktree (an exported tree, scratch files): git cannot remove it | remove on request, by `rm` |
| `BUILD` | a Rust `target/` (next to a `Cargo.toml`) or `DerivedData/` of the main checkout | report only |

The note also names the owner, when the worktree's gitdir records one (`apogee-owner`, written
by `/apogee:start` for a zone and by an agent that makes a worktree by hand): `this session`, or
`owner <id>` for another. A worktree of this session is judged without its own recent activity, so
it is `REMOVE` right after its merge (only the last 10 minutes of activity count, since a
subagent shares the session id); one of another session is `KEEP` while that session's
transcript was written in the last two hours. Without an owner, recent activity is the only sign.

**Your own leftovers need no question.** `REMOVE` entries noted `this session` are this session's
merged, clean worktrees: remove them (step 3) without asking, except one a subagent of this
session is still working in, and report them. So do the `PRUNE` records that pass the two checks of `/apogee:finish` step 10 (under the
project's `worktrees/`, commit held by a branch or a remote). The rest of this
skill, the question included, is for everything else.

Show the user a summary, not the raw output: `PRUNE` as one count, then every other entry with
its size, ref and note, largest first, and the total that the default actions would free. The
untracked files that make a worktree `KEEP` are often screenshots or build output; list them
(`git -C <path> status --short | head -20`) so the user can judge.

## 2. Choose

One `AskUserQuestion`, multi-select, built from what the inventory found (omit empty groups):

- Prune the N stale records (recommended; touches no files).
- Remove the `REMOVE` worktrees, with their sizes (recommended).
- Remove the `ORPHAN` directories.
- Specific `KEEP` worktrees, each named with what would be lost (its note). Offer one only after
  the user has seen its untracked files or unpushed commits; never recommend one.
- The `STRAY` directories. They carry no owner; name the ones this session made (from its own
  commands) and leave the others to the user.
- `BUILD` directories: deleting one costs a full rebuild, and a concurrent agent may be building
  into it. Offer only when the user asked for space beyond the worktrees.

## 3. Execute

One state-changing command per step, each path named in full.

- **Prune**, for each gitdir named in the `PRUNE` notes:
  `git --git-dir=<gitdir> worktree prune -v`.
- **Remove a worktree**: `git -C <main checkout of its repo> worktree remove <path>`. Without
  `--force` git refuses a dirty tree, which is the safety net if something changed since the
  inventory. A worktree that contains submodules is refused with "working trees containing
  submodules cannot be moved or removed": re-run the inventory for it, confirm it is still
  `REMOVE`, then delete the directory by its path and prune the superproject's gitdir and every
  submodule gitdir that listed a worktree inside it.
- **Orphans and build directories**: delete the directory by its path.
- `git worktree remove` and `git worktree prune` delete through git and are yours to run; a plain
  `rm -rf` (a worktree with submodules, an orphan, a build directory) may be refused. A refused
  deletion stays refused: do everything git can do first, then give the user every refused path
  in one command (`rm -rf <path> <path> …`, followed by the prunes it needs).
- Leave `/tmp` and `$TMPDIR` alone and out of the report: the system empties them, and a few MB
  there are not worth the user's time.

## 4. Report

Re-run the inventory with `--no-size` to confirm the result, then report in a few lines: what was
pruned and removed, what was kept and why, and the space freed (`df -h <volume>` before and
after). Suggest nothing else unless asked.

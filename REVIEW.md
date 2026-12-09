# Review guidance

This repository is a Claude Code plugin: hooks, skills, agent definitions and the scripts that
test them. What matters in a review of its code:

- A hook fails open and gates itself: without `.beads/` or git-flow it does nothing. The one
  exception is the unattended run-plan rule, which fails closed (ADR 0005).
- Only two hooks may block: `core/security-scan.sh` and `git/enforce-git-flow-skill.py`. A new
  refusal anywhere else is a defect unless an ADR allows it.
- Hook commands in `hooks.json` resolve through `${CLAUDE_PLUGIN_ROOT}`; a Python hook finds
  its helpers from its own file's directory, never from the working directory.
- The harness keeps 10,000 characters of one hook command's output and cuts the rest; the
  injected rules are split into parts for that reason.
- The plugin and marketplace manifests carry the same version.
- Everything on disk is English, comments and test names included.
- `scripts/validate.sh` and the `tests/` scripts are the proof; a change to a hook without a
  case in `tests/hook-units.sh` is worth a finding.

Report at most three nits. A defect in code the branch did not touch is reported once, marked
as pre-existing, and not fixed in the branch.

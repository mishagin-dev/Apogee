#!/bin/bash
# cleanup-session.sh — Remove per-session temp files on SessionEnd
# Belt-and-suspenders: /tmp is also cleared on reboot for orphaned files.

set -euo pipefail

HOOK_INPUT=$(cat)
SESSION_ID=$(echo "$HOOK_INPUT" | jq -r '.session_id // "unknown"' 2>/dev/null || echo "unknown")

[[ "$SESSION_ID" == "unknown" ]] && exit 0

# Per-session files: the unfinished-branch nudge counter that stops the reminder after N firings,
# the markers that keep each handoff prompt (soft offer, mid-turn notice, forced handoff) to one
# firing, and the unattended-session mark.
rm -f "/tmp/gitflow-nudge-${SESSION_ID}.count" "/tmp/apogee-handoff-soft-${SESSION_ID}" \
    "/tmp/apogee-handoff-tool-${SESSION_ID}" "/tmp/apogee-handoff-hard-${SESSION_ID}" \
    "/tmp/apogee-handoff-unattended-${SESSION_ID}"
exit 0

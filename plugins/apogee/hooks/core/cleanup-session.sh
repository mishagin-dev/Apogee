#!/bin/bash
# cleanup-session.sh — Remove per-session temp files on SessionEnd
# Belt-and-suspenders: /tmp is also cleared on reboot for orphaned files.

set -euo pipefail

HOOK_INPUT=$(cat)
SESSION_ID=$(echo "$HOOK_INPUT" | jq -r '.session_id // "unknown"' 2>/dev/null || echo "unknown")

[[ "$SESSION_ID" == "unknown" ]] && exit 0

# Per-session files: the unfinished-branch nudge counter that stops the reminder after N firings,
# and the marker that keeps the handoff reminder to one firing.
rm -f "/tmp/gitflow-nudge-${SESSION_ID}.count" "/tmp/apogee-handoff-nudge-${SESSION_ID}"
exit 0

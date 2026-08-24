#!/usr/bin/env bash
# Install the bridge as a launchd user agent so it starts at login and
# respawns on crash. Re-run it after moving the project directory.
#
#   ./ops/install-agent.sh
#
# Uninstall:
#   launchctl bootout gui/$(id -u)/com.igdc.bridge
#   rm ~/Library/LaunchAgents/com.igdc.bridge.plist
set -euo pipefail

LABEL="com.igdc.bridge"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$PROJECT_DIR/ops/$LABEL.plist.template"
TARGET="$HOME/Library/LaunchAgents/$LABEL.plist"

UV_PATH="$(command -v uv || true)"
if [ -z "$UV_PATH" ]; then
  echo "error: uv is not on PATH. Install it first: https://docs.astral.sh/uv/" >&2
  exit 1
fi

if [ ! -f "$PROJECT_DIR/.env" ]; then
  echo "error: no .env in $PROJECT_DIR. Copy .env.example to .env and fill it in first." >&2
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$PROJECT_DIR/logs"

# launchd resolves nothing for you: every path in the plist must be absolute.
sed -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
    -e "s|__UV_PATH__|$UV_PATH|g" \
    "$TEMPLATE" > "$TARGET"

# Replacing a loaded agent needs an explicit bootout first; bootstrap alone fails.
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl enable "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$TARGET"

echo "installed $LABEL"
echo "  plist:   $TARGET"
echo "  workdir: $PROJECT_DIR"
echo "  logs:    $PROJECT_DIR/logs/launchd.err.log"
echo
echo "check it:  launchctl print gui/\$(id -u)/$LABEL | grep -E 'state = |pid = '"

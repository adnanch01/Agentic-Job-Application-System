#!/bin/sh
# Install (or reinstall) the twice-daily discovery schedule. Undo with: ./launchd/install.sh --uninstall
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=com.jobagent.discover
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
if [ "$1" = "--uninstall" ]; then
  rm -f "$DEST"
  echo "Removed $LABEL."
  exit 0
fi

UV="$(command -v uv)" || { echo "uv not found on PATH"; exit 1; }
mkdir -p "$ROOT/data/logs" "$HOME/Library/LaunchAgents"
sed -e "s#__UV__#$UV#g" -e "s#__ROOT__#$ROOT#g" "$ROOT/launchd/$LABEL.plist" > "$DEST"
launchctl bootstrap "gui/$(id -u)" "$DEST"
echo "Installed $LABEL: runs at 8:00 and 17:00. Run now with: launchctl kickstart gui/$(id -u)/$LABEL"

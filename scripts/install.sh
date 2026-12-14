#!/usr/bin/env bash
# Install the Codex Usage plugin into the local xbar plugins folder (macOS).
# Refresh interval is encoded in the filename: codex-usage.5m.py → every 5 minutes.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLUGINS_DIR="${XBAR_PLUGINS_DIR:-$HOME/Library/Application Support/xbar/plugins}"
TARGET="$PLUGINS_DIR/codex-usage"
PLUGIN_NAME="codex-usage.5m.py"

mkdir -p "$PLUGINS_DIR"

# Remove prior installs / other refresh intervals so only the 5m plugin remains.
rm -rf "$TARGET"
# Matches codex-usage.py, codex-usage.1m.py, codex-usage.10m.py, etc.
find "$PLUGINS_DIR" -maxdepth 1 \( -type f -o -type l \) -name 'codex-usage*.py' -delete 2>/dev/null || true

mkdir -p "$TARGET"
cp -R "$ROOT/codex_usage" "$TARGET/codex_usage"
cp "$ROOT/plugins/$PLUGIN_NAME" "$TARGET/$PLUGIN_NAME"
chmod +x "$TARGET/$PLUGIN_NAME"

# xbar discovers plugins as executables directly under the plugins folder.
# The ".5m." segment schedules an automatic refresh every 5 minutes.
ln -sfn "$TARGET/$PLUGIN_NAME" "$PLUGINS_DIR/$PLUGIN_NAME"

echo "Installed Codex Usage xbar plugin (auto-refresh every 5 minutes):"
echo "  $PLUGINS_DIR/$PLUGIN_NAME"
echo "  package → $TARGET/codex_usage"
echo
echo "Open xbar → Preferences → Refresh all (then it will refresh every 5 minutes)."
echo "Requires Codex signed in on this Mac. Preview with:"
echo "  python3 \"$PLUGINS_DIR/$PLUGIN_NAME\" --demo"

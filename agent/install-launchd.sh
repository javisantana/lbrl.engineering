#!/usr/bin/env bash
# Install (or reinstall) the daily 09:00 macOS LaunchAgent for lbrl.engineering stats.
set -euo pipefail

AGENT_DIR=$(cd "$(dirname "$0")" && pwd)
REPO_ROOT=$(cd "$AGENT_DIR/.." && pwd)
LABEL="engineering.lbrl.stats-agent"
PLIST="$HOME/Library/LaunchAgents/${LABEL}.plist"
HOUR="${1:-9}"
MINUTE="${2:-0}"

mkdir -p "$HOME/Library/LaunchAgents" "$AGENT_DIR/reports"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${AGENT_DIR}/run.sh</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${REPO_ROOT}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/Users/javi/.local/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>${HOUR}</integer>
    <key>Minute</key>
    <integer>${MINUTE}</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>${AGENT_DIR}/reports/launchd.log</string>
  <key>StandardErrorPath</key>
  <string>${AGENT_DIR}/reports/launchd.err</string>
</dict>
</plist>
EOF

UID_NUM=$(id -u)
launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/${UID_NUM}" "$PLIST"
echo "Installed and loaded ${LABEL} (daily at $(printf '%02d:%02d' "$HOUR" "$MINUTE")) -> ${PLIST}"

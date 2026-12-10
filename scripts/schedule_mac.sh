#!/bin/bash
# Run Job Scout every day at 8:00 AM on this Mac (launchd). Your data never leaves the machine.
#   ./scripts/schedule_mac.sh          install
#   ./scripts/schedule_mac.sh remove   uninstall
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.jobscout.daily.plist"
PY="${PYTHON:-$REPO/.venv/bin/python}"

if [[ "${1:-}" == "remove" ]]; then
  launchctl unload "$PLIST" 2>/dev/null || true; rm -f "$PLIST"; echo "Removed daily run."; exit 0
fi

mkdir -p "$REPO/data" "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobscout.daily</string>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>ProgramArguments</key><array>
    <string>/bin/bash</string><string>-c</string>
    <string>set -a; [ -f .env ] &amp;&amp; source .env; set +a; "$PY" -m pipeline.run_daily</string>
  </array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$REPO/data/daily.log</string>
  <key>StandardErrorPath</key><string>$REPO/data/daily.log</string>
</dict></plist>
PLIST
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Scheduled: every day at 8:00 AM. Log: $REPO/data/daily.log"

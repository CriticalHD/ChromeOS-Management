#!/usr/bin/env bash
# Convenience script to open Chrome Remote Desktop setup in the Chromebook's
# default browser. CRD is installed as a browser-based service (not a Linux
# package), so there's nothing to apt-install.
#
# Run this from inside Crostini; it calls `xdg-open` which, on ChromeOS, hands
# the URL to Chrome on the ChromeOS host side.

set -euo pipefail

URL="https://remotedesktop.google.com/access"

if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL"
else
  echo "Open this URL in Chrome on the Chromebook:"
  echo "  $URL"
fi

cat <<'EOF'

Steps in the browser:
  1. Sign into your Google account.
  2. "Set up remote access" → install the CRD host.
  3. Choose a 6+ digit PIN (remember it — you'll enter it from your home PC).
  4. Done. Visit https://remotedesktop.google.com/access from any device to
     see and control this Chromebook.

NOTE: CRD only works when the Chromebook is signed in and awake. For an
"always on" setup, disable sleep: Settings → Device → Power → "When idle:
Keep display on" (only do this if you trust your physical environment).
EOF

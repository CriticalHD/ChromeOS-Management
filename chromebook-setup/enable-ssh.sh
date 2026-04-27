#!/usr/bin/env bash
# Installs and starts openssh-server INSIDE the Crostini container so you can
# SSH into it from your home computer.
#
# This does NOT give you SSH access to ChromeOS itself — that requires putting
# the Chromebook in Developer Mode, which we do not recommend.

set -euo pipefail

log() { printf '\033[1;34m[ssh]\033[0m %s\n' "$*"; }

if ! command -v apt-get >/dev/null 2>&1; then
  echo "Only Debian-based Crostini is supported by this script." >&2
  exit 1
fi

log "Installing openssh-server…"
sudo apt-get update -qq
sudo apt-get install -y -qq openssh-server

log "Ensuring the service is enabled…"
sudo systemctl enable --now ssh

# Crostini forwards the container's port 22 to a ChromeOS-side port that is
# reachable from the LAN/Tailnet via penguin.linux.test.
LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"

cat <<EOF

openssh-server is running inside Crostini. From your home computer:

  # Over Tailscale (recommended):
  ssh $USER@<tailscale-hostname-of-chromebook>

  # Over LAN (same Wi-Fi):
  ssh $USER@${LAN_IP:-<chromebook-lan-ip>}

If you've never added an SSH key for this user, add one now:
  mkdir -p ~/.ssh && chmod 700 ~/.ssh
  curl -fsSL https://github.com/YOUR_GH_USERNAME.keys >> ~/.ssh/authorized_keys
  chmod 600 ~/.ssh/authorized_keys
EOF

#!/usr/bin/env bash
# Run this script INSIDE the Crostini (Linux) container on a personal Chromebook.
# It installs the agent, enables it on boot (systemd --user), and prints a
# pairing token you'll paste into the dashboard on your home PC.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

log() { printf '\033[1;34m[setup]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

# --- 1. Sanity check we are in Crostini --------------------------------------
if ! [ -f /etc/debian_version ] && ! [ -f /etc/os-release ]; then
  warn "This does not look like the Crostini container. Continuing anyway."
fi

if grep -qi 'microsoft' /proc/version 2>/dev/null; then
  die "You appear to be running inside WSL, not Crostini. Run this on the Chromebook's Linux terminal."
fi

# --- 2. System deps ----------------------------------------------------------
log "Installing system packages (python3, venv, pipx)…"
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq python3 python3-venv python3-pip pipx curl
elif command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y python3 python3-pip pipx curl
else
  warn "Unsupported distro. Ensure python3 >= 3.10 and pip are installed."
fi

# --- 3. Install agent --------------------------------------------------------
log "Installing chromebook-agent with pipx…"
python3 -m pipx ensurepath >/dev/null 2>&1 || true
export PATH="$HOME/.local/bin:$PATH"

pipx install --force "$REPO_ROOT/agent"

# --- 4. systemd user service -------------------------------------------------
log "Registering systemd --user service so the agent runs on login…"
mkdir -p "$HOME/.config/systemd/user"
cp "$REPO_ROOT/agent/systemd/chromebook-agent.service" "$HOME/.config/systemd/user/chromebook-agent.service"

# Make sure systemd --user is available in Crostini (it is on recent ChromeOS).
if ! systemctl --user daemon-reload 2>/dev/null; then
  warn "systemd --user isn't running. You can start the agent manually with: chromebook-agent"
else
  systemctl --user daemon-reload
  systemctl --user enable --now chromebook-agent.service
fi

# Also enable lingering so the service keeps running without an interactive login.
if command -v loginctl >/dev/null 2>&1; then
  sudo loginctl enable-linger "$USER" 2>/dev/null || true
fi

# --- 5. Print the pairing info ----------------------------------------------
TOKEN="$(chromebook-agent --print-token 2>/dev/null || true)"
if [ -z "$TOKEN" ]; then
  die "Could not read the pairing token. Is chromebook-agent on your PATH?"
fi

# Best-effort Tailscale hostname / LAN IP detection.
IP=""
if command -v tailscale >/dev/null 2>&1; then
  IP="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
fi
if [ -z "$IP" ]; then
  IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
fi
: "${IP:=<your-chromebook-ip>}"

cat <<EOF

=========================================================================
  chromebook-agent installed and running.

  Agent URL:  http://${IP}:8766
  Token:      ${TOKEN}

  Next steps:
    1. On your home computer, run:
         chromebook-dashboard --host 127.0.0.1 --port 8765
       and open http://127.0.0.1:8765 — paste the URL + token above.

    2. Install the Chrome extension at:  ${REPO_ROOT}/extension
       chrome://extensions → Developer mode → Load unpacked → pick
       that folder. Then open the extension options and paste the same
       URL + token.

    3. Install Chrome Remote Desktop for screen view / control:
         https://remotedesktop.google.com/access

    4. Recommended: install Tailscale for private remote access:
         ${SCRIPT_DIR}/install-tailscale.sh
=========================================================================
EOF

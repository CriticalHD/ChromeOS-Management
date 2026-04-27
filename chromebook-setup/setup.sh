#!/usr/bin/env bash
# Run this script INSIDE the Crostini (Linux) container on a personal Chromebook.
# It installs the agent and enables it on boot (systemd --user).
#
# NOTE: This script uses the LEGACY setup path for Crostini. The preferred
# installer is now `install.sh chromebook-crostini` from the repo root, which
# uses tokenless mDNS pairing and does not require pasting tokens.
#
# This script is kept for backwards compatibility with existing docs/guides.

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

# --- 5. Print pairing info ---------------------------------------------------
# The new pairing model uses mDNS discovery — no tokens to paste.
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

  Pairing is now automatic via mDNS. On your dashboard (home PC or
  master Chromebook), discovered peers appear within seconds. Click
  "Trust" to pair — no token needed.

  If the trust window has expired (5 minutes after first start), run:
    chromebook-agent --reopen-trust

  Recommended extras:
    ${SCRIPT_DIR}/install-crd.sh        (Chrome Remote Desktop)
    ${SCRIPT_DIR}/enable-ssh.sh         (SSH inside Crostini)
    ${SCRIPT_DIR}/install-tailscale.sh  (private mesh VPN)
=========================================================================
EOF

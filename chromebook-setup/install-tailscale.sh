#!/usr/bin/env bash
# Installs Tailscale inside the Crostini container. Tailscale is the easiest
# way to expose the agent + SSH to your home computer without opening any
# ports on your router.

set -euo pipefail

if ! command -v curl >/dev/null 2>&1; then
  sudo apt-get update -qq && sudo apt-get install -y -qq curl
fi

if ! command -v tailscale >/dev/null 2>&1; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi

sudo tailscale up --ssh --accept-routes

echo
echo "Tailscale status:"
tailscale status || true

cat <<'EOF'

Next:
  * Install Tailscale on your HOME computer too and sign in to the same Tailnet.
  * The Chromebook will appear in your tailnet with a hostname like
    `<your-chromebook>.tailXXXX.ts.net`.
  * In the dashboard, paste: http://<that-hostname>:8766
EOF

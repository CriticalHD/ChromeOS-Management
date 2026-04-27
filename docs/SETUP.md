# Setup guide

End-to-end walkthrough for someone who has never touched Crostini before.

> **Note:** This project now uses **tokenless mDNS pairing**. You no longer
> need to copy/paste agent URLs or tokens. See [HOW-TO-USE.md](../HOW-TO-USE.md)
> for the full reference.

## 0. Requirements

- A personal Chromebook (not enrolled with a school or work Workspace account).
- A home computer (Linux, macOS, or Windows) running Python 3.10+.
- (Recommended) A free [Tailscale](https://tailscale.com/) account — this gives both machines a private network that works from anywhere, with no router configuration.

## 1. Enable Linux on the Chromebook

1. Settings → **Advanced** → **Developers** → **Linux development environment (Beta)**.
2. Click **Turn on**, pick a username, and wait ~5 minutes for it to download and create the container.
3. A Terminal app appears in your launcher. Open it — you now have a Debian shell.

> If "Linux development environment" is missing, your Chromebook is managed (by a school, employer, or family admin). You won't be able to run the agent. See `LIMITATIONS.md`.

## 2. Install the agent (Crostini path)

In the Linux terminal:

```bash
curl -fsSL https://criticalhd.github.io/ChromeOS-Management/install.sh \
  | bash -s -- chromebook-crostini
```

Or clone and run manually:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/CriticalHD/ChromeOS-Management.git
cd ChromeOS-Management
./install.sh chromebook-crostini
```

The agent starts automatically and broadcasts itself via mDNS on the LAN.

## 3. Tailscale (optional but recommended)

```bash
./chromebook-setup/install-tailscale.sh
```

Sign in with your Google account (or whichever provider you configured Tailscale with). Install Tailscale on your home computer too and sign in to the same tailnet.

## 4. Enable SSH inside the Crostini container (optional)

```bash
./chromebook-setup/enable-ssh.sh
```

Paste your home computer's public SSH key into `~/.ssh/authorized_keys` when prompted.

## 5. Install Chrome Remote Desktop

```bash
./chromebook-setup/install-crd.sh
```

Follow the prompts in the browser tab that opens. Remember the PIN.

## 6. Install the Chrome extension

1. In Chrome on the Chromebook go to `chrome://extensions`.
2. Toggle **Developer mode** (top right).
3. Click **Load unpacked** and choose the `extension/` folder from this repo.
4. Click the new extension's icon → **Options**. Enter the **Agent URL** (e.g. `http://<chromebook-ip>:8766`) and the session **Token** (found in `~/.local/share/chromebook-agent/config.json` under `pairing_token`).
5. Click **Save & test connection**.

## 7. Run the dashboard on your home PC

```bash
curl -fsSL https://criticalhd.github.io/ChromeOS-Management/install.sh \
  | bash -s -- home-pc
```

Or manually:

```bash
git clone https://github.com/CriticalHD/ChromeOS-Management.git
cd ChromeOS-Management
./install.sh home-pc
```

Open <http://127.0.0.1:8765>, sign in with the password printed at startup.

Discovered Chromebook agents appear automatically in the **"Discovered on your network"** section. Click **Trust** to pair — no token needed.

You should now see:
- Device status (ChromeOS version, uptime, RAM, disk).
- An **Open Chrome Remote Desktop** button.
- A **Remote shell** page with an xterm.js terminal into the Crostini container.
- An **Activity log** page showing every site visit, policy block, and extension install.
- A **Policy** editor for URL / extension / app allow- and blocklists.

## Troubleshooting

- **"Cannot reach agent"** — make sure `chromebook-agent` is running on the Chromebook (`systemctl --user status chromebook-agent`) and the URL uses the Chromebook's Tailscale hostname or LAN IP, not `127.0.0.1`.
- **"No peers discovered"** — some routers block multicast between Wi-Fi clients ("AP isolation"). Check your router settings, or use Tailscale instead.
- **"Trust window closed"** — the trust window expires 5 minutes after agent start. Run `chromebook-agent --reopen-trust` on the managed Chromebook to re-open it.
- **Extension can't reach agent** — Chrome extensions running on ChromeOS can talk to the Crostini container via its LAN IP (from `hostname -I` in the terminal), not `127.0.0.1`.

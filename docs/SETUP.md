# Setup guide

End-to-end walkthrough for someone who has never touched Crostini before.

## 0. Requirements

- A personal Chromebook (not enrolled with a school or work Workspace account).
- A home computer (Linux, macOS, or Windows) running Python 3.10+.
- (Recommended) A free [Tailscale](https://tailscale.com/) account — this gives both machines a private network that works from anywhere, with no router configuration.

## 1. Enable Linux on the Chromebook

1. Settings → **Advanced** → **Developers** → **Linux development environment (Beta)**.
2. Click **Turn on**, pick a username, and wait ~5 minutes for it to download and create the container.
3. A Terminal app appears in your launcher. Open it — you now have a Debian shell.

> If "Linux development environment" is missing, your Chromebook is managed (by a school, employer, or family admin). You won't be able to run the agent. See `LIMITATIONS.md`.

## 2. Clone and install

In the Linux terminal:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/<your-fork>/chromeos-home-management.git
cd chromeos-home-management
./chromebook-setup/setup.sh
```

At the end you'll see something like:

```
Agent URL:  http://100.64.1.2:8766
Token:      7Aq…(long random string)…F2w
```

Keep that tab open; you'll paste those into two places.

## 3. Tailscale (optional but recommended)

```bash
./chromebook-setup/install-tailscale.sh
```

Sign in with your Google account (or whichever provider you configured Tailscale with). Install Tailscale on your home computer too, sign in to the same tailnet, and note the Chromebook's tailnet hostname (something like `pixelbook.tailabc.ts.net`). Replace the `agent_url` from step 2 with `http://pixelbook.tailabc.ts.net:8766` — that way it works from any network.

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
4. Click the new extension's icon → **Options**. Paste the **Agent URL** and **Token** from step 2.
5. Click **Save & test connection**. You should see "Connected. Policy will be applied within 30s."

## 7. Run the dashboard on your home PC

```bash
git clone https://github.com/<your-fork>/chromeos-home-management.git
cd chromeos-home-management/dashboard
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
chromebook-dashboard --host 127.0.0.1 --port 8765 --password <pick-a-password>
```

Open <http://127.0.0.1:8765>, sign in with the password you just chose, then click **+ Add Chromebook**. Paste the same Agent URL + Token.

You should now see:
- Device status (ChromeOS version, uptime, RAM, disk).
- An **Open Chrome Remote Desktop** button (takes you to Google's relay where you see and control the Chromebook's screen).
- A **Remote shell** page with an xterm.js terminal into the Crostini container.
- An **Activity log** page showing every site visit, policy block, and extension install.
- A **Policy** editor for URL / extension / app allow- and blocklists.

## Troubleshooting

- **"Cannot reach agent"** — make sure `chromebook-agent` is running on the Chromebook (`systemctl --user status chromebook-agent`) and the URL uses the Chromebook's Tailscale hostname or LAN IP, not `127.0.0.1`.
- **"HTTP 403"** — token mismatch. Copy the token again with `chromebook-agent --print-token`.
- **Extension can't reach agent** — Chrome extensions running on ChromeOS can talk to the Crostini container via its LAN IP (from `hostname -I` in the terminal), not `127.0.0.1`. Paste the LAN or Tailscale URL into the extension options too.

# ChromeOS Management

A self-hosted, Admin-Console-style dashboard for the Chromebooks **you own**.
Pair devices over mDNS with one click, control them from a master Chromebook
or any home computer, and (in dev-mode + WP-off) lock the firmware down for
real.

> Landing site & docs: <https://criticalhd.github.io/ChromeOS-Management/>

## Highlights

- **Tokenless pairing** — master scans the LAN over mDNS, you click *Trust*.
  No codes, no manual `agent_url` typing.
- **Master-Chromebook mode** — the same dashboard runs on a Chromebook in
  dev-mode root shell. Open `http://<master-ip>:8765` from any device on
  Wi-Fi. No install on the controller.
- **Modern dark UI** — sidebar nav, cards, stat tiles, live discovery list.
- **Firmware lockdown** — VPD `block_devmode`, GBB hardening, Cr50 CCD lock,
  neutered `clobber-state`, custom GBB recovery + root keys (one-way).
- **Remote shell + CRD** — xterm.js terminal over WebSocket; one-click into
  Chrome Remote Desktop.
- **Activity & policy** — URL / extension / app allow- and blocklists,
  enforced client-side by the bundled MV3 extension. Visit + block timeline.
- **No SaaS, no telemetry, no licenses.** Everything runs on your hardware.

## Quick start

On a Chromebook in dev-mode root shell (`Ctrl+Alt+T` → `shell` → `sudo su`):

```bash
curl -fsSL https://criticalhd.github.io/ChromeOS-Management/install.sh \
  | sudo bash -s -- chromebook-host --role master
```

Then on every other Chromebook, same shell:

```bash
curl -fsSL https://criticalhd.github.io/ChromeOS-Management/install.sh \
  | sudo bash -s -- chromebook-host --role managed
```

Open `http://<master-chromebook-ip>:8765` from any browser. Discovered
peers appear in real time; click **Trust** to pair.

Full guide: [HOW-TO-USE.md](./HOW-TO-USE.md).

## Repo layout

```
agent/              FastAPI agent that runs on each Chromebook
dashboard/          FastAPI + Jinja2 dashboard (master)
extension/          MV3 Chrome extension (policy enforcement, activity)
firmware-lockdown/  Numbered shell scripts (00-detect ... 99-unlock)
chromebook-setup/   Helper scripts (CRD, sshd, Tailscale)
docs/               Landing-site assets and architecture notes
tests/              pytest suite (15 tests, agent + dashboard)
install.sh          One-line installer (auto-detects mode)
index.html          GitHub Pages landing site
```

## Pairing model

```
managed Chromebook                 master Chromebook (dashboard)
-------------------                 -----------------------------
[chromebook-agent]                  [chromebook-dashboard]
mDNS broadcast                  →   mDNS browser
trust window OPEN (5 min) ──────────  user clicks "Trust"
                              ←     POST /api/pair {master_id}
session token issued ───────────→   stored, used for all future calls
trust window auto-closes
```

After pairing, all requests are authed with the session token. Tokens
never appear in the UI.

## Limitations

Without an external SPI programmer, a Google-signed recovery USB can still
reinstall stock OS — **but** the device stays in `block_devmode=1`, so the
attacker gets a clean normal-mode Chromebook with no path back into dev
mode. Running `firmware-lockdown/60-custom-keys.sh` (one-way) plus
re-enabling hardware WP closes that gap. See
[LIMITATIONS.md](./LIMITATIONS.md) for the long version.

## Tests

```bash
pip install -e ./agent -e ./dashboard pytest
CHROMEBOOK_AGENT_DISABLE_MDNS=1 CHROMEBOOK_DASHBOARD_DISABLE_MDNS=1 \
  pytest tests/
```

15 tests; lints with `ruff check .`.

## License

[MIT](./LICENSE).

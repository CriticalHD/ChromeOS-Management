# How to use this

Three deployments are supported, **in this order of preference**:

| Where | Command | What you get |
|---|---|---|
| **Master Chromebook** (recommended) | `sudo bash install.sh chromebook-host --role master` | Agent + dashboard on one Chromebook in dev-mode root shell. mDNS scans the LAN. Open the UI at `http://<chromebook-ip>:8765` from any device on Wi-Fi. |
| **Managed Chromebook** | `sudo bash install.sh chromebook-host --role managed` | Just the agent. Auto-broadcasts on mDNS. The first 5 minutes the trust window is open — click **Trust** on the master to pair. |
| **Home PC fallback** | `bash install.sh home-pc` | Dashboard runs on your computer instead of on a Chromebook. Same UI, same pairing flow. |
| **Crostini fallback** (slow) | `bash install.sh chromebook-crostini` | Agent inside Linux container — no firmware lockdown. Only use this if you don't want dev-mode root. |

There are **no pairing tokens to type**. Pairing is fully automatic over the
LAN via mDNS + a 5-minute trust window.

---

## 1. Set up the master Chromebook

The master runs the dashboard. It's the only thing you ever open in a browser.

1. Put the Chromebook in **Developer Mode** (boot, Esc+Refresh+Power, enable
   debugging features). Reboot, accept the dev-mode warning.
2. Open a root shell: **Ctrl+Alt+T** → `shell` → `sudo su`.
3. Run the one-line installer:

   ```
   curl -fsSL https://criticalhd.github.io/ChromeOS-Management/install.sh \
     | sudo bash -s -- chromebook-host --role master
   ```

4. The script:
   - Removes rootfs verification (one reboot may be needed; it'll tell you).
   - Installs the agent into `/usr/local/chromebook-agent/`.
   - Installs the dashboard into `/usr/local/chromebook-dashboard/`.
   - Drops upstart jobs so both auto-start on boot.
5. Find this Chromebook's IP: `hostname -I`. Open
   **`http://<that-ip>:8765`** from your phone, laptop, or the Chromebook
   itself.

---

## 2. Add managed Chromebooks

On every other Chromebook you want to control:

1. Same dev-mode + root-shell prerequisites.
2. Run:

   ```
   curl -fsSL https://criticalhd.github.io/ChromeOS-Management/install.sh \
     | sudo bash -s -- chromebook-host --role managed
   ```

3. The agent starts and broadcasts itself. The trust window is **open for 5
   minutes** after first start.
4. On the master's dashboard, the device appears under **Discovered on your
   network**. Click **Trust**. Done — you now have status, policy, activity,
   remote shell, and firmware lockdown on that device.

If the trust window has already closed (you didn't pair within 5 minutes),
re-open it on the managed Chromebook:

```
chromebook-agent --reopen-trust
```

This opens the window for another 5 minutes, then exits.

---

## 3. Using the dashboard

- **Devices** (sidebar) — paired devices + a live list of mDNS peers.
  Auto-refreshes every 4 s. Trust button next to each unpaired peer.
- **Device page** — status, quick links to remote shell, activity, lockdown.
- **Policy** — URL/extension/app allow- and blocklists. Enforced by the
  bundled MV3 extension on the Chromebook.
- **Remote shell** — live xterm.js terminal over WebSocket.
- **Activity** — timeline of visits, policy blocks, extension installs,
  shell commands.
- **Firmware lockdown** (host-mode agents only) — see section 4.

---

## 4. Firmware lockdown

Open device page → **Firmware lockdown**. Requirements:

- Device is in Developer Mode.
- Hardware write-protect is **off** (per-board procedure printed by the
  `final-checklist` step; see also `firmware-lockdown/README.md`).
- Agent is the host-mode one (you used `--role master` or `--role managed`,
  not Crostini).

Steps, in recommended order:

1. **detect** — read-only baseline + backups for `unlock`.
2. **vpd-lock** — `block_devmode=1` + `check_enrollment=1` in RW-VPD.
3. **gbb-harden** — clears permissive GBB flags.
4. **powerwash-block** — neuters `/sbin/clobber-state`. Requires a reboot
   between its first and second runs (it'll say so).
5. **ccd-lock** — locks Cr50 CCD.
6. **custom-keys** — *one-way.* Replaces GBB `recovery_key` + `rootkey`,
   re-signs RW firmware. Run from an SSH shell with
   `--i-accept-irreversibility`; the dashboard intentionally won't let you
   click this one.
7. **final-checklist** — prints the physical-WP re-enable procedure for
   this board.
8. **unlock** — reverses every step except `custom-keys`. Only works while
   WP is still off.

### Running `custom-keys`

```
cd /usr/local/share/chromebook-lockdown
./60-custom-keys.sh --i-accept-irreversibility
# optional: write a custom-signed recovery USB
./60-custom-keys.sh --i-accept-irreversibility \
    --recovery-image=~/chromeos-recovery-xyz.bin \
    --build-recovery-usb=/dev/sdX
```

Then **copy `firmware-lockdown/keys/<hwid>-<timestamp>/` to a USB stick and
remove it from the Chromebook before re-enabling WP.** If those keys stay
on the device when WP goes back on, anyone with physical access can read
them and the whole exercise is pointless.

---

## 5. Re-enabling hardware write protect

Per-board guidance lives in `firmware-lockdown/README.md` and is also
printed by `final-checklist`:

- Remove or reinsert a WP screw, **or**
- Disconnect and reconnect the battery cable, **or**
- Close CCD on Cr50/Ti50 (`gsctool -a ccd lock`), **or**
- Flip a WP jumper.

After WP is back on, `crossystem wpsw_cur` should print `1`. At that point
almost nothing is reversible without an external SPI programmer.

---

## 6. Fallback: home-PC dashboard

If you don't want the dashboard on a Chromebook, run it on a regular Linux
or macOS computer:

```
git clone https://github.com/CriticalHD/ChromeOS-Management
cd ChromeOS-Management
bash install.sh home-pc
```

You still pair Chromebooks via mDNS — the dashboard discovers them
automatically. Your home PC must be on the **same Wi-Fi** as the
Chromebooks for mDNS to work.

## 7. Fallback: Crostini

The Crostini path still works but is undocumented as a primary option:

```
bash install.sh chromebook-crostini
```

It's slower to install, doesn't expose firmware-lockdown endpoints, and
requires Linux (Beta) to be enabled. Use the host-mode install instead.

---

## 8. Troubleshooting

- **No peers appear in "Discovered"** → the master and managed devices must
  be on the same Wi-Fi. Some routers block multicast between clients ("AP
  isolation"); turn that off.
- **Trust window closed** → run `chromebook-agent --reopen-trust` on the
  managed device. (5-minute window after that.)
- **`Cannot reach agent`** → the Chromebook's LAN IP changed. The
  dashboard auto-refreshes the list; remove + re-trust if it doesn't
  reappear.
- **Lockdown tab says `on_chromeos_host: false`** → you installed via
  Crostini, not host. Re-run `install.sh chromebook-host --role managed`
  from dev-mode root shell.
- **`install.sh` complains about `python3-venv`** → already handled. The
  installer auto-installs it via apt/dnf/pacman.
- **PEP 668 / "externally-managed-environment"** → the installer puts
  everything in a private venv; this can't happen.

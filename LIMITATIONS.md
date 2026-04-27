# Hard limitations on a non-enterprise Chromebook

This project is deliberately honest about what is and isn't possible on a **personal, non-enrolled Chromebook**. Several features that exist in the real Google Admin Console **cannot be replicated by any script, agent, or extension** on a consumer device. This file lists them and explains why.

## Things this project CANNOT do

### 1. Powerwash lockdown
**Requested feature:** "prevent the Chromebook from being factory-reset."

**Why it's impossible without Chrome Enterprise:**
Powerwash is triggered from **Recovery Mode**, which is entered by holding `Esc + Refresh + Power` on boot. Recovery Mode is part of Google's firmware (coreboot + depthcharge) and bypasses ChromeOS entirely. No user-space code — script, extension, or kernel module — can block it.

Only **enrolled managed devices** with a Chrome Enterprise Upgrade license can enforce **forced re-enrollment** after powerwash, which makes the device unusable to anyone who isn't an admin in your Google Workspace. That policy is applied by Google's servers; the device checks in with Google on every boot.

**Workaround:** None that is purely software. The only way to prevent a physical attacker from powerwashing is:
- Keep the device physically secure, or
- Pay for Chrome Enterprise ($ per device/year) and enroll it.

### 2. Firmware / developer-mode lockdown
**Requested feature:** "prevent the Chromebook from being put into developer mode / firmware tampering."

**Why it's impossible without Chrome Enterprise:**
Entering Developer Mode is also a Recovery Mode operation, gated by **firmware write-protect (WP)**. WP is enforced by a physical screw, sticker, or battery cutoff on the motherboard (varies by model). On most Chromebooks there is **no software-only way** to toggle or enforce it.

- With a Chrome Enterprise license, admins can **block dev mode** via the `DeviceBlockDevmode` policy. That policy is honored by firmware only on managed devices.
- Without enterprise enrollment, anyone with 30 seconds of physical access can enter dev mode.

**Workaround:** Physical security + Chrome Enterprise if you truly need this.

### 3. Forced-install of apps/extensions
**Requested feature:** "force install an extension/app the user can't uninstall."

**Why it's impossible without Chrome Enterprise:**
The `ExtensionInstallForcelist` policy, which is how Admin Console forces extensions, is only honored by Chrome when the profile is **managed** (signed into a Google Workspace account with a Chrome Enterprise license). On a consumer profile, Chrome ignores these policies.

**Workaround used by this project:** The provided extension is **user-installed** (you load it once, unpacked). You can lock it by using Chrome's built-in "Developer mode" warning dialog plus the user's self-discipline. This is NOT real enforcement — a determined user can remove it from `chrome://extensions`. This is the best any non-enterprise solution can do.

### 4. Blocking sign-out / account switching
Same reason as #3 — requires `DeviceGuestModeEnabled`, `DeviceUserWhitelist` etc., which only apply to enrolled devices.

### 5. Reading the ChromeOS host system from a script
Crostini (the Linux container) is **sandboxed**. You cannot read ChromeOS system files, the main user's Chrome profile data, or ChromeOS logs from inside Crostini. The agent therefore runs entirely inside the Linux container and only sees what the browser extension reports back over HTTP.

## Things this project CAN do (and does)

See `README.md`. In short: remote view, remote control, remote shell into Crostini, per-URL and per-extension policy via a user-installed extension, activity logging of Chrome history, and a nice dashboard UI.

## Addendum: the `firmware-lockdown/` escape hatch

Everything above assumes a **stock, untouched** Chromebook. If **you personally own the device, have already put it in Developer Mode, and are willing to disable Hardware Write-Protect**, the `firmware-lockdown/` directory in this repo gets you most of the way to Chrome Enterprise's enforcement without a license. Specifically it pins RW-VPD `block_devmode=1`, zeros the GBB flags, neuters `/sbin/clobber-state` (so Settings → Reset and login-screen Ctrl+Alt+Shift+R silently do nothing), and locks Cr50 CCD. You then physically re-enable WP.

The only remaining gap is recovery-USB reinstall of the stock OS, which wipes stateful (removes our daemon) but preserves RW-VPD (so `block_devmode=1` persists, meaning the attacker gets a clean normal-mode Chromebook but cannot re-enter dev mode or flash firmware). Closing that gap would require a custom coreboot build plus an external SPI programmer; see `firmware-lockdown/README.md`.

This is **not** what most users of this repo should do — it's destructive, model-specific, and will be foreign to anyone who hasn't already done dev-mode Chromebook hacking. It's documented for people like Luca who asked specifically.

## TL;DR

If you need **hardware-level lockdown on someone else's hands** and you don't own the hardware, you need **Chrome Enterprise Upgrade** ($ per device/year) + a Google Workspace tenant. There is no script, jailbreak, or open-source substitute.

If you DO own the hardware and are willing to open the case, disable WP, run the scripts, and put WP back, you can approximate the enterprise lockdown yourself — see `firmware-lockdown/`. The management/remote-access half (everything in `agent/`, `dashboard/`, `extension/`) works regardless.

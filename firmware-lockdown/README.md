# Firmware-level lockdown (no SPI programmer required)

> **READ THIS ENTIRE FILE BEFORE YOU RUN ANYTHING.**
>
> These scripts modify VPD, GBB, rootfs, and Cr50 state on your Chromebook.
> Misuse can brick the device. There is no "oops" button.

## What this achieves

When you finish, your Chromebook:

1. **Cannot be put into Developer Mode** — RW-VPD `block_devmode=1` + `check_enrollment=1` + `crossystem block_devmode=1`. The firmware refuses the dev-mode transition and tells the user the device must be enrolled. Because it isn't enrolled with any Google Workspace, this is a permanent wall.
2. **Cannot be powerwashed from Settings or the login screen** — we replace `/sbin/clobber-state` with a neutered script that logs the attempt and exits cleanly. The UI buttons appear to succeed but no wipe happens.
3. **Cannot have its GBB flags used to bypass verification** — `set_gbb_flags.sh 0x0` clears the permissive flags (short dev-screen delay, USB boot, rollback bypass).
4. **Cannot have AP firmware reflashed via CCD** — `gsctool -a ccd lock` closes Case-Closed Debugging. Opening it again requires the Cr50 physical presence sequence (power button + refresh), which itself requires dev mode, which is now blocked.
5. **WP is physically re-enabled** — after all software steps you put the WP screw back (or disconnect the battery tab, depending on your model). From then on, flashrom refuses to write the RO region.

## The ONE gap this cannot close

Someone with physical access can still insert a **Google-signed Chrome recovery USB** and reinstall the stock OS. That reinstall:

- WIPES stateful (so our powerwash-blocking daemon goes away).
- PRESERVES RW-VPD.

**Net effect:** after a recovery-USB reinstall the device comes back as normal-mode stock ChromeOS, still locked out of dev mode (because `block_devmode=1` persists). An attacker gets a fresh browser. They do **not** get dev mode, SSH, or the ability to modify firmware.

Only an external SPI programmer ($10 CH341A + SOIC-8 clip, 15 minutes of disassembly) can undo any of this. If that's in your threat model, you need physical security.

## Pre-flight checklist

Before running anything:

- [ ] Chromebook is in **Developer Mode** and you can open a root shell (`sudo bash`).
- [ ] Hardware Write-Protect is **disabled** (screw removed / battery tab disconnected / `crossystem wpsw_cur` returns `0`).
- [ ] You have run `futility gbb --get --flags` and it prints a value (not an error).
- [ ] You have **backed up your current VPD and GBB** somewhere off-device (step 0 does this for you).
- [ ] You have read the residual-gap paragraph above and accept it.

## Running

Scripts are numbered. **Run them in order.** Each prints what it is about to do and asks `y/N` before making changes. None require the network.

```bash
cd firmware-lockdown
sudo ./00-detect.sh             # prints board, hwid, WP status, CCD status; backs up VPD + GBB
sudo ./10-vpd-lock.sh           # block_devmode=1 + check_enrollment=1 in RW-VPD
sudo ./20-gbb-harden.sh         # clear permissive GBB flags
sudo ./30-powerwash-block.sh    # disable rootfs verification, neuter /sbin/clobber-state, re-seal
sudo ./40-ccd-lock.sh           # gsctool ccd lock (reads capabilities first)
sudo ./50-final-checklist.sh    # prints per-board physical WP re-enable instructions
```

Reboot after each numbered step if the script asks.

## Per-board physical WP re-enable

Exact method depends on your board. Paste your hwid/board to me and I'll point you at the right one, or follow the general rule of thumb:

| Board family (examples) | WP disable method | Re-enable method |
|---|---|---|
| `hatch`, `volteer`, `brya`, `zork`, `nami` | Disconnect battery cable inside chassis (one ribbon cable on motherboard) | Reconnect battery cable |
| `octopus` (many inexpensive edu chromebooks) | Remove single screw (usually labeled WP on the PCB silkscreen) | Replace screw |
| `kukui`, `trogdor` (ARM) | Disconnect battery OR remove CR2032 | Reconnect |
| `dedede`, `keeby` | Disconnect battery cable | Reconnect |
| `grunt`, `kahlee` | Remove WP screw | Replace screw |

Verify after reboot with `crossystem wpsw_cur` — it must return `1`. If it still returns `0`, the physical WP isn't actually re-engaged and none of this is persistent against SPI reflash.

## Reversing everything

As long as WP is still OFF and you still have a dev-mode shell, `99-unlock.sh` undoes every script in this directory. After you've re-enabled WP physically, software-side reversal is no longer possible — you'd need an external SPI programmer.

## How each script is implemented

- `00-detect.sh` — `crossystem`, `futility gbb --get`, `gsctool -a -I`, `vpd -l`. Saves backup to `./backups/<timestamp>/`.
- `10-vpd-lock.sh` — `vpd -i RW_VPD -s block_devmode=1` + `check_enrollment=1` + `crossystem block_devmode=1`.
- `20-gbb-harden.sh` — `/usr/share/vboot/bin/set_gbb_flags.sh 0x0`.
- `30-powerwash-block.sh` — `make_dev_ssd.sh --remove_rootfs_verification`, `mount -o remount,rw /`, install neutered `/sbin/clobber-state`, install init job to remount root RO before UI, `sync` + reboot prompt.
- `40-ccd-lock.sh` — `gsctool -a -I` to read, then `gsctool -a ccd lock`. Script explains what you're giving up.
- `50-final-checklist.sh` — summary of everything done, pointer to physical WP re-enable, test plan.
- `99-unlock.sh` — reverses each: restore VPD from backup, restore GBB flags, restore original `/sbin/clobber-state`, `make_dev_ssd.sh --remove_rootfs_verification` again (it's not symmetric but rootfs-verif can be re-enabled by recovery).

Run `sudo ./00-detect.sh` first — it's the safe, read-only one.

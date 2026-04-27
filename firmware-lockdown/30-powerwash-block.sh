#!/usr/bin/env bash
# Step 3: neutralise the powerwash path from inside ChromeOS.
#
# What gets wiped during a powerwash is decided by /sbin/clobber-state. We
# replace it with a script that logs the attempt and exits 0. The UI thinks
# the wipe succeeded; nothing is actually wiped.
#
# This requires rootfs verification to be temporarily disabled. We disable
# it, install the neutered binary, then the normal dev-mode boot flow will
# accept the modified rootfs because signature checking is off in dev mode.
#
# Reminder: this is ONLY reachable by someone already inside the OS. A
# recovery-USB reinstall re-installs the stock rootfs and bypasses this step.
# See README.md for the honest residual gap.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

require_root
require_devmode
require_wp_off
check_prereq_backup

if [ ! -f /sbin/clobber-state ]; then
  c_err "/sbin/clobber-state missing. Are you sure this is a ChromeOS host shell?"
  exit 1
fi

# --- Disable rootfs verification on the CURRENT partition --------------------
ROOT_DEV=$(rootdev -s 2>/dev/null || true)
if [ -z "$ROOT_DEV" ]; then
  c_err "Could not determine root device via rootdev -s."
  exit 1
fi
# /dev/sda5 -> partition 4 (kernel A), /dev/sda3 -> part 2. Rule: kernel is rootpart - 1.
ROOT_PART_NUM=$(echo "$ROOT_DEV" | grep -oE '[0-9]+$')
KERN_PART=$((ROOT_PART_NUM - 1))

c_bold "Root device        : $ROOT_DEV"
c_bold "Kernel partition   : $KERN_PART"

confirm "I will (1) disable rootfs verification on kernel partition $KERN_PART,
(2) remount / read-write, (3) replace /sbin/clobber-state with a neutered
version that logs attempts and exits 0, (4) install an upstart job to
re-remount / read-only early in boot. Proceed?"

c_bold "[1/4] Disabling rootfs verification..."
if ! /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification --partitions "$KERN_PART"; then
  c_err "make_dev_ssd.sh failed. Cowardly aborting."
  exit 4
fi
c_ok "Verification off for kernel $KERN_PART. A reboot is required before we can write to /."

cat <<EOF

==== REBOOT REQUIRED ====
make_dev_ssd.sh modified the kernel partition but the running kernel still
has verification enabled. Reboot now with:

  sudo reboot

Then re-run this script (./30-powerwash-block.sh). It will detect that
verification is off and continue from step [2/4].
EOF

# If we reach here and / is writable, continue.
if mount | grep -qE '^[^ ]+ on / type [^ ]+ \(.*[, ]rw[, )]'; then
  c_ok "/ is already rw — assuming we were re-run after a reboot."
else
  exit 0
fi

c_bold "[2/4] Remounting / read-write..."
mount -o remount,rw /

c_bold "[3/4] Installing neutered /sbin/clobber-state..."
BACKUP_DIR="$(ls -1dt "$SCRIPT_DIR"/backups/*/ | head -n1)"
if [ -z "${BACKUP_DIR:-}" ] || [ ! -f "$BACKUP_DIR/clobber-state.original" ]; then
  # fall back to saving in place
  cp -a /sbin/clobber-state /sbin/clobber-state.original
else
  cp -a "$BACKUP_DIR/clobber-state.original" /sbin/clobber-state.original
fi

cat > /sbin/clobber-state <<'NEUTERED'
#!/bin/sh
# Installed by chromeos-home-management firmware-lockdown.
# Log the attempt; refuse to wipe.
logger -t lockdown "Powerwash BLOCKED (clobber-state called with args: $*)"
# Write a persistent marker the admin agent can expose via /api/status.
mkdir -p /var/log/lockdown 2>/dev/null || true
date -u +"%Y-%m-%dT%H:%M:%SZ clobber-state args: $*" >> /var/log/lockdown/blocked_wipes.log 2>/dev/null || true
exit 0
NEUTERED
chmod 755 /sbin/clobber-state
chown root:root /sbin/clobber-state

c_bold "[4/4] Installing early-boot remount-ro unit..."
cat > /etc/init/lockdown-remount-ro.conf <<'UPSTART'
# Runs before ui-started so attackers cannot race to touch / during boot.
description "Re-mount rootfs read-only after lockdown init"
start on starting ui
task
script
  /bin/mount -o remount,ro / || true
end script
UPSTART
c_ok "Upstart job installed."

# seal the modified rootfs hash check by leaving verification OFF. In dev
# mode the kernel is signed by the devkeys, which is fine because we are
# pinned in dev mode by VPD block_devmode at boot.
c_ok "All done. Neutered clobber-state installed."

cat <<EOF

Next: sudo ./40-ccd-lock.sh
EOF

#!/usr/bin/env bash
# Reverses every change made by 10..40, using the backup from 00-detect.sh.
#
# REQUIREMENTS:
#   * Hardware WP must still be OFF (crossystem wpsw_cur == 0).
#   * You must still have dev-mode shell access.
#   * The backup directory from 00-detect.sh must still exist on disk.
# If any of the above are false, software reversal isn't possible.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

require_root
require_devmode
require_wp_off

BACKUP_DIR="$(ls -1dt "$SCRIPT_DIR"/backups/*/ 2>/dev/null | head -n1)"
if [ -z "${BACKUP_DIR:-}" ]; then
  c_err "No backup directory found in $SCRIPT_DIR/backups/. Cannot safely reverse."
  exit 1
fi
c_bold "Using backup: $BACKUP_DIR"
confirm "This will restore VPD, GBB flags, clobber-state, and attempt to re-enable rootfs verification. Proceed?"

# --- VPD ---------------------------------------------------------------------
c_bold "[1/4] Restoring RW-VPD..."
vpd -i RW_VPD -s block_devmode=0 || true
vpd -i RW_VPD -s check_enrollment=0 || true
crossystem block_devmode=0 || true

# --- GBB ---------------------------------------------------------------------
if [ -f "$BACKUP_DIR/gbb_flags.txt" ]; then
  FLAGS=$(cat "$BACKUP_DIR/gbb_flags.txt")
  c_bold "[2/4] Restoring GBB flags to $FLAGS..."
  /usr/share/vboot/bin/set_gbb_flags.sh "$FLAGS" || c_warn "GBB restore failed"
else
  c_warn "No gbb_flags.txt in backup; leaving current flags."
fi

# --- clobber-state -----------------------------------------------------------
if mount | grep -qE '^[^ ]+ on / type [^ ]+ \(.*ro[, )]'; then
  mount -o remount,rw /
fi
c_bold "[3/4] Restoring /sbin/clobber-state..."
if [ -f "$BACKUP_DIR/clobber-state.original" ]; then
  cp -a "$BACKUP_DIR/clobber-state.original" /sbin/clobber-state
  chmod 755 /sbin/clobber-state
  c_ok "Restored."
elif [ -f /sbin/clobber-state.original ]; then
  mv /sbin/clobber-state.original /sbin/clobber-state
  c_ok "Restored from in-place backup."
else
  c_warn "No original clobber-state found. Leaving neutered version in place."
fi
rm -f /etc/init/lockdown-remount-ro.conf
mount -o remount,ro / || true

# --- rootfs verification -----------------------------------------------------
c_bold "[4/4] Re-enabling rootfs verification (best effort)..."
ROOT_DEV=$(rootdev -s 2>/dev/null || true)
ROOT_PART_NUM=$(echo "$ROOT_DEV" | grep -oE '[0-9]+$')
KERN_PART=$((ROOT_PART_NUM - 1))
/usr/share/vboot/bin/make_dev_ssd.sh --partitions "$KERN_PART" || c_warn "make_dev_ssd.sh (default, re-enable) failed — you may need to recover via USB"

c_bold "==== UNLOCK COMPLETE ===="
cat <<EOF
Reboot. After reboot:
  * crossystem block_devmode → 0
  * vpd -i RW_VPD -g block_devmode → (empty) or 0
  * /sbin/clobber-state → original file (no "Installed by ..." header)

Then physically remove WP again if you want to re-run the lockdown.
EOF

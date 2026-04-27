#!/usr/bin/env bash
# Step 2: zero out permissive GBB flags.
#
# The Google Binary Block holds boot-time flags. Common ones you want OFF:
#   0x00000001 GBB_FLAG_DEV_SCREEN_SHORT_DELAY
#   0x00000002 GBB_FLAG_LOAD_OPTION_ROMS
#   0x00000004 GBB_FLAG_ENABLE_ALTERNATE_OS
#   0x00000008 GBB_FLAG_FORCE_DEV_SWITCH_ON    (we do NOT want dev forced on)
#   0x00000010 GBB_FLAG_FORCE_DEV_BOOT_USB
#   0x00000020 GBB_FLAG_DISABLE_FW_ROLLBACK_CHECK
#   0x00000040 GBB_FLAG_ENTER_TRIGGERS_TONORM  (we do want this; see below)
#
# We set flags to 0x0, clearing all permissive bits. Note: this touches the
# RO firmware via flashrom under the hood. Requires WP off. If it fails, do
# NOT reboot until you investigate — you may be able to recover with a
# recovery USB.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

require_root
require_devmode
require_wp_off
check_prereq_backup

if ! command -v /usr/share/vboot/bin/set_gbb_flags.sh >/dev/null 2>&1; then
  c_err "/usr/share/vboot/bin/set_gbb_flags.sh not found. Is this ChromeOS?"
  exit 1
fi

CURRENT=$(futility gbb --get --flags 2>/dev/null | awk '{print $NF}' || echo "?")
c_bold "Current GBB flags: $CURRENT"
c_bold "Setting GBB flags to: 0x0"
confirm "This will write to the RO firmware region. WP must be off (it is). Proceed?"

sudo /usr/share/vboot/bin/set_gbb_flags.sh 0x0

AFTER=$(futility gbb --get --flags 2>/dev/null | awk '{print $NF}' || echo "?")
c_ok "New GBB flags: $AFTER"

cat <<EOF

Next: sudo ./30-powerwash-block.sh
EOF

#!/usr/bin/env bash
# Step 5: print the physical-WP re-enable checklist and verification tests.
# No system changes.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

require_root

BOARD="$(awk -F= '/CHROMEOS_RELEASE_BOARD/{print $2}' /etc/lsb-release 2>/dev/null | head -n1)"

c_bold "==== FINAL CHECKLIST ===="
cat <<EOF

Board detected: ${BOARD:-unknown}
HWID          : $(crossystem hwid 2>/dev/null || echo '?')

Current state:
  devsw_boot      : $(crossystem devsw_boot 2>/dev/null || echo '?')
  wpsw_cur        : $(crossystem wpsw_cur 2>/dev/null || echo '?')
  block_devmode   : $(crossystem block_devmode 2>/dev/null || echo '?')
  gbb_flags       : $(futility gbb --get --flags 2>/dev/null | awk '{print $NF}' || echo '?')
  clobber-state   : $(stat -c "%s" /sbin/clobber-state 2>/dev/null) bytes — $(head -c 2 /sbin/clobber-state 2>/dev/null)
  ccd state       : $(gsctool -a -I 2>/dev/null | grep -E '^State:' | head -n1 | awk '{print $2}' || echo '?')

--------------------------------------------------------------------------
PHYSICAL STEP — do this last, with the Chromebook powered off:

EOF

case "${BOARD:-}" in
  hatch|hatch-*|volteer|volteer-*|brya|brya-*|zork|zork-*|nami|nami-*|dedede|dedede-*|keeby|keeby-*|kukui|kukui-*|trogdor|trogdor-*)
    cat <<EOF
  ${BOARD} is a BATTERY-DISCONNECT board.
   1. Power off the Chromebook. Unplug the charger.
   2. Remove the bottom panel (model-specific, usually 8-14 Phillips screws).
   3. Locate the battery cable (a wide ribbon connecting the battery pack
      to the motherboard). GENTLY unplug it.
   4. Press and hold the power button for 30 seconds to drain residual
      charge. This is when WP toggles.
   5. Reconnect the battery cable. Close the device.
   6. Boot. Verify in a root shell: crossystem wpsw_cur  (must print 1).
EOF
    ;;
  octopus|octopus-*|grunt|grunt-*|kahlee|kahlee-*|coral|coral-*|reef|reef-*)
    cat <<EOF
  ${BOARD} is a WP-SCREW board.
   1. Power off and unplug.
   2. Remove the bottom panel.
   3. Find the screw silk-screened "WP" or labeled near the SPI chip. On
      octopus it is usually near the CPU heatsink, under a small Kapton
      tape sticker.
   4. Replace the screw (or re-stick a conductive sticker if the model used
      a sticker instead of a screw).
   5. Close and boot. Verify: crossystem wpsw_cur  (must print 1).
EOF
    ;;
  *)
    cat <<EOF
  Board "${BOARD:-unknown}" isn't in the built-in table. General rule:
   * Phillips screw near the SPI chip or EC labeled "WP" → replace it.
   * Or: disconnect battery, hold power 30s, reconnect.
   * Model-specific guides: https://chromium.googlesource.com/chromiumos/docs/+/HEAD/developer_mode.md
   * After: verify crossystem wpsw_cur == 1.
EOF
    ;;
esac

cat <<EOF

--------------------------------------------------------------------------
VERIFICATION (do these after you reboot with WP physically re-enabled):

  1. crossystem wpsw_cur               → must be 1
  2. crossystem block_devmode          → must be 1
  3. vpd -i RW_VPD -g block_devmode    → must be 1
  4. futility gbb --get --flags        → should be 0x0
  5. sudo flashrom --wp-status          → should report protected
  6. gsctool -a -I | grep -i state     → should include "Locked"
  7. Try Settings → Reset → Powerwash. Confirm. Device reboots. After boot,
     check: tail /var/log/lockdown/blocked_wipes.log  (you should see the
     blocked attempt logged; no wipe occurred).

If all 7 pass, you're done. The device is now locked down to roughly the
same level Chrome Enterprise Upgrade provides, minus the custom-firmware
step (which would close the recovery-USB gap described in README.md).
EOF

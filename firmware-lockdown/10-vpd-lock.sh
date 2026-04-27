#!/usr/bin/env bash
# Step 1: lock the device out of Developer Mode via RW-VPD + crossystem.
#
# Effect: once the device leaves dev mode (or is rebooted after this with
# dev mode off), the firmware will refuse the dev-mode transition because
# check_enrollment=1 is set but no Google Workspace enrollment record exists
# for this device.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

require_root
require_devmode
require_wp_off
check_prereq_backup

c_bold "About to set in RW-VPD:"
echo "  block_devmode=1"
echo "  check_enrollment=1"
echo "and in crossystem:"
echo "  block_devmode=1"
echo
c_warn "After this, once you leave dev mode you CANNOT re-enter it without"
c_warn "either (a) clearing RW-VPD from dev-mode shell, or (b) external SPI flash."
confirm "Proceed?"

vpd -i RW_VPD -s block_devmode=1
vpd -i RW_VPD -s check_enrollment=1
crossystem block_devmode=1

c_ok "VPD updated. Current values:"
vpd -i RW_VPD -g block_devmode || true
vpd -i RW_VPD -g check_enrollment || true
echo "crossystem block_devmode=$(crossystem block_devmode)"

cat <<EOF

Next: sudo ./20-gbb-harden.sh
EOF

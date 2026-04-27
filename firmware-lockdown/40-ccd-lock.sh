#!/usr/bin/env bash
# Step 4: lock Case-Closed Debugging on the Cr50/Ti50 security chip.
#
# CCD exposes AP flashrom, EC flashrom, console UART, etc. Locking it means
# an attacker with the device cannot re-flash it via SuzyQable without first
# performing physical presence (which requires dev mode — which is now
# blocked).

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

require_root

if ! command -v gsctool >/dev/null 2>&1; then
  c_warn "gsctool not found — your device may not have Cr50. Skipping."
  exit 0
fi

c_bold "Current CCD state:"
gsctool -a -I | sed 's/^/  /' || true

c_warn "After locking CCD you will NOT be able to flash AP firmware via SuzyQable"
c_warn "without first performing physical presence (requires dev mode)."
confirm "Lock CCD now?"

gsctool -a -L || c_warn "CCD lock failed (may already be locked)."

c_ok "CCD state after:"
gsctool -a -I | sed 's/^/  /' || true

cat <<EOF

Next: sudo ./50-final-checklist.sh
EOF

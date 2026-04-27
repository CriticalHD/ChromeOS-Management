#!/usr/bin/env bash
# Read-only detection + backup. Run FIRST.
#
# Prints board / hwid / WP status / CCD state / VPD / GBB flags and saves
# backups that the 99-unlock.sh script will use to revert.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$SCRIPT_DIR/backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$BACKUP_ROOT/$STAMP"

c_bold() { printf '\033[1m%s\033[0m\n' "$*"; }
c_warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
c_err()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; }
c_ok()   { printf '\033[1;32m[ok]\033[0m %s\n' "$*"; }

if [ "$(id -u)" -ne 0 ]; then
  c_err "Run as root (use sudo)."
  exit 1
fi

if ! command -v crossystem >/dev/null 2>&1; then
  c_err "crossystem is missing. Are you running this on ChromeOS? (Not in Crostini.)"
  c_err "Open VT2 with Ctrl+Alt+F2 (or Ctrl+Alt+→), log in as 'root', and run this script from there."
  exit 1
fi

mkdir -p "$BACKUP_DIR"
c_bold "==== Chromebook firmware lockdown — detect & backup ===="

c_bold "--- Device identity ---"
echo "hostname       : $(hostname)"
echo "hwid           : $(crossystem hwid 2>/dev/null || echo '?')"
echo "fwid           : $(crossystem fwid 2>/dev/null || echo '?')"
echo "ro_fwid        : $(crossystem ro_fwid 2>/dev/null || echo '?')"
BOARD="$(cat /etc/lsb-release 2>/dev/null | awk -F= '/CHROMEOS_RELEASE_BOARD/{print $2}' | head -n1)"
echo "board          : ${BOARD:-unknown}"

c_bold "--- Security state ---"
echo "devsw_boot     : $(crossystem devsw_boot 2>/dev/null || echo '?')"
echo "mainfw_type    : $(crossystem mainfw_type 2>/dev/null || echo '?')"
echo "wpsw_cur       : $(crossystem wpsw_cur 2>/dev/null || echo '?')   (must be 0 before lockdown, 1 after)"
echo "block_devmode  : $(crossystem block_devmode 2>/dev/null || echo '?')"

DEVSW=$(crossystem devsw_boot 2>/dev/null || echo 0)
WP=$(crossystem wpsw_cur 2>/dev/null || echo 1)

if [ "$DEVSW" != "1" ]; then
  c_err "Not in Developer Mode. Enable dev mode first, then re-run."
  exit 2
fi
if [ "$WP" != "0" ]; then
  c_err "Hardware write-protect is ON. Open the device, disable WP, and re-run."
  exit 3
fi
c_ok "Dev mode on, WP off. Good."

c_bold "--- Cr50 / Ti50 security chip ---"
if command -v gsctool >/dev/null 2>&1; then
  gsctool -a -f -i 2>/dev/null | sed 's/^/  /' || true
  echo
  echo "CCD capabilities:"
  gsctool -a -I 2>/dev/null | sed 's/^/  /' | tee "$BACKUP_DIR/ccd.txt" >/dev/null || true
else
  c_warn "gsctool not found — CCD lock step will be skipped."
fi

c_bold "--- VPD (Vital Product Data) ---"
vpd -i RO_VPD -l > "$BACKUP_DIR/ro_vpd.txt" 2>/dev/null || true
vpd -i RW_VPD -l > "$BACKUP_DIR/rw_vpd.txt" 2>/dev/null || true
echo "RO_VPD keys : $(wc -l <"$BACKUP_DIR/ro_vpd.txt" 2>/dev/null || echo 0)"
echo "RW_VPD keys : $(wc -l <"$BACKUP_DIR/rw_vpd.txt" 2>/dev/null || echo 0)"

c_bold "--- GBB flags ---"
if command -v futility >/dev/null 2>&1; then
  GBB_FLAGS=$(futility gbb --get --flags 2>/dev/null | awk '{print $NF}' || echo 0x0)
  echo "current gbb flags : $GBB_FLAGS"
  echo "$GBB_FLAGS" > "$BACKUP_DIR/gbb_flags.txt"
else
  c_warn "futility not found; GBB flag backup skipped."
fi

c_bold "--- /sbin/clobber-state ---"
if [ -f /sbin/clobber-state ]; then
  sha256sum /sbin/clobber-state | tee "$BACKUP_DIR/clobber-state.sha256"
  cp -a /sbin/clobber-state "$BACKUP_DIR/clobber-state.original"
  c_ok "Original clobber-state backed up."
else
  c_warn "/sbin/clobber-state missing?"
fi

cat <<EOF

Backup written to: $BACKUP_DIR

Next: sudo ./10-vpd-lock.sh
EOF

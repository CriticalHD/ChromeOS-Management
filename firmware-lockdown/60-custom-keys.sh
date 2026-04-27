#!/usr/bin/env bash
# Step 6 (OPTIONAL, ONE-WAY): replace the GBB recovery_key and rootkey with a
# self-generated vboot keypair.
#
# EFFECT
#   * After this runs AND physical WP is re-enabled, the only recovery images
#     and only RW firmware images the Chromebook will accept are ones signed
#     by YOUR private key. Google's signed recovery USBs will be rejected.
#     This closes the "recovery USB bypass" gap that remains after the other
#     lockdown steps.
#
# IRREVERSIBILITY
#   * If you lose the private key, the device becomes unrecoverable without
#     an external SPI programmer. This is permanent.
#   * The script refuses to run without the flag --i-accept-irreversibility.
#   * The private key is saved to ./keys/<hwid>-<timestamp>/ on the device.
#     Copy that directory to a USB stick (or two) and REMOVE IT FROM THE
#     DEVICE before you re-enable WP. If the device is compromised while the
#     key is still on it, everything is for nothing.
#
# WHAT IT DOES
#   1. Generates a new root keypair and a new recovery keypair with futility.
#   2. Reads the current GBB blob, replaces recovery_key (and optionally
#      rootkey), writes it back. Requires WP off.
#   3. Re-signs the installed RW firmware (RW_SECTION_A and RW_SECTION_B)
#      against the new rootkey.
#   4. Optionally (with --build-recovery-usb /dev/sdX) signs a ChromeOS
#      recovery image with your new recovery_key and writes it to a USB
#      stick so you have a "break glass" recovery path that you own.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/_lib.sh"

# -------- arg parsing --------
ACCEPT_IRREV=0
REPLACE_ROOTKEY=1
RECOVERY_IMG=""
RECOVERY_USB=""
for arg in "$@"; do
  case "$arg" in
    --i-accept-irreversibility) ACCEPT_IRREV=1 ;;
    --keep-rootkey) REPLACE_ROOTKEY=0 ;;
    --recovery-image=*) RECOVERY_IMG="${arg#*=}" ;;
    --build-recovery-usb=*) RECOVERY_USB="${arg#*=}" ;;
    -h|--help)
      sed -n '2,40p' "$0"
      exit 0 ;;
    *) c_err "unknown arg: $arg"; exit 2 ;;
  esac
done

if [ "$ACCEPT_IRREV" != "1" ]; then
  c_err "Refusing to run. Pass --i-accept-irreversibility after reading the header of this script."
  exit 1
fi

require_root
require_devmode
require_wp_off
check_prereq_backup

if ! command -v futility >/dev/null 2>&1; then
  c_err "futility not found — can't continue."
  exit 1
fi
if ! command -v flashrom >/dev/null 2>&1; then
  c_err "flashrom not found — can't continue."
  exit 1
fi

HWID="$(crossystem hwid | tr ' /' '__')"
STAMP="$(date +%Y%m%d-%H%M%S)"
KEY_DIR="$SCRIPT_DIR/keys/${HWID}-${STAMP}"
mkdir -p "$KEY_DIR"
chmod 700 "$KEY_DIR"

# -------- step 1: generate new keypair --------
c_bold "[1/4] Generating new vboot keypair in $KEY_DIR"
confirm "Generate a new vboot keypair now?"

(
  cd "$KEY_DIR"
  # Root keypair (8192-bit RSA SHA-512 is the ChromeOS default).
  futility create --desc "chromeos-home-management root" --hash_alg 11 "custom_root" root.vbprivk root.vbpubk
  # Recovery keypair (4096-bit SHA-256 for wider compat).
  futility create --desc "chromeos-home-management recovery" --hash_alg 8 "custom_recovery" recovery.vbprivk recovery.vbpubk
)
c_ok "Generated. IMPORTANT: copy $KEY_DIR to an external USB NOW. If you lose these files the device becomes a brick once WP is re-enabled."

# -------- step 2: patch GBB --------
c_bold "[2/4] Dumping current firmware and patching GBB"
WORK="$KEY_DIR/work"
mkdir -p "$WORK"
flashrom -p host -r "$WORK/bios.bin"
cp "$WORK/bios.bin" "$WORK/bios.orig.bin"

GBB_ARGS=(--set "--recoverykey=$KEY_DIR/recovery.vbpubk")
if [ "$REPLACE_ROOTKEY" = "1" ]; then
  GBB_ARGS+=("--rootkey=$KEY_DIR/root.vbpubk")
fi

futility gbb "${GBB_ARGS[@]}" --outfile "$WORK/bios.patched.bin" "$WORK/bios.bin"
c_ok "GBB patched (recovery key replaced$( [ "$REPLACE_ROOTKEY" = "1" ] && echo ', rootkey replaced' ))."

# -------- step 3: re-sign RW firmware if rootkey changed --------
if [ "$REPLACE_ROOTKEY" = "1" ]; then
  c_bold "[3/4] Re-signing RW firmware against new root key"
  if ! futility sign \
    --signprivate "$KEY_DIR/root.vbprivk" \
    --keyblock "$KEY_DIR/root.vbpubk" \
    "$WORK/bios.patched.bin" \
    "$WORK/bios.signed.bin"; then
    c_err "futility sign failed — refusing to flash unsigned firmware."
    exit 4
  fi
  FINAL_BIN="$WORK/bios.signed.bin"
else
  c_bold "[3/4] Skipping RW re-sign (rootkey kept)"
  FINAL_BIN="$WORK/bios.patched.bin"
fi

# -------- step 4: flash back --------
c_bold "[4/4] Flashing patched firmware back"
c_warn "This is the point of no return. If power is lost during the write the device may brick."
confirm "Flash $FINAL_BIN now?"
flashrom -p host -w "$FINAL_BIN"
c_ok "Flashed. Verify with: futility gbb --get --recoverykey=- $FINAL_BIN | sha256sum"

# -------- optional: build custom recovery USB --------
if [ -n "$RECOVERY_USB" ]; then
  if [ -z "$RECOVERY_IMG" ]; then
    c_err "--build-recovery-usb requires --recovery-image=<path to Google recovery .bin>"
    exit 2
  fi
  c_bold "Building custom-signed recovery USB on $RECOVERY_USB (from $RECOVERY_IMG)"
  CUSTOM_IMG="$KEY_DIR/recovery-custom.bin"
  cp "$RECOVERY_IMG" "$CUSTOM_IMG"
  futility sign \
    --signprivate "$KEY_DIR/recovery.vbprivk" \
    --keyblock "$KEY_DIR/recovery.vbpubk" \
    --kernelkey "$KEY_DIR/recovery.vbpubk" \
    "$CUSTOM_IMG"
  # Validate target device to prevent accidental wipe of system disk.
  if [ ! -b "$RECOVERY_USB" ]; then
    c_err "$RECOVERY_USB is not a block device."
    exit 3
  fi
  SYS_DISK="$(lsblk -ndo PKNAME "$(findmnt -no SOURCE /)" 2>/dev/null || true)"
  USB_BASE="$(basename "$RECOVERY_USB" | sed 's/[0-9]*$//')"
  if [ -n "$SYS_DISK" ] && [ "$USB_BASE" = "$SYS_DISK" ]; then
    c_err "$RECOVERY_USB appears to be the system disk ($SYS_DISK). Refusing."
    exit 3
  fi
  confirm "About to overwrite $RECOVERY_USB with the custom-signed recovery image. Continue?"
  dd if="$CUSTOM_IMG" of="$RECOVERY_USB" bs=4M status=progress conv=fsync
  sync
  c_ok "Custom recovery USB written. Keep it safe — it is your only recovery path."
fi

cat <<EOF

==== CUSTOM-KEYS COMPLETE ====

Private keys are at:
  $KEY_DIR/root.vbprivk
  $KEY_DIR/recovery.vbprivk

Copy this entire directory to EXTERNAL media and delete it from the device
BEFORE re-enabling WP. If you do not, anyone with physical access to the
device can read the keys and undo everything.

Next: sudo ./40-ccd-lock.sh (if you haven't already), then ./50-final-checklist.sh.
EOF

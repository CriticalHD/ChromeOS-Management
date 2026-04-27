# Shared helpers for firmware-lockdown scripts. Sourced by each step.

c_bold() { printf '\033[1m%s\033[0m\n' "$*"; }
c_warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
c_err()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; }
c_ok()   { printf '\033[1;32m[ok]\033[0m %s\n' "$*"; }

confirm() {
  local prompt="${1:-Proceed?}"
  if [ "${CHROMEBOOK_LOCKDOWN_NONINTERACTIVE:-0}" = "1" ]; then
    printf '\033[1;35m%s\033[0m  (auto-confirmed via CHROMEBOOK_LOCKDOWN_NONINTERACTIVE=1)\n' "$prompt"
    return 0
  fi
  printf '\033[1;35m%s\033[0m [y/N] ' "$prompt" >&2
  read -r ans
  case "$ans" in
    y|Y|yes|YES) return 0 ;;
    *) c_err "Aborted."; exit 10 ;;
  esac
}

require_root() {
  if [ "$(id -u)" -ne 0 ]; then c_err "Run as root."; exit 1; fi
}

require_devmode() {
  if ! command -v crossystem >/dev/null 2>&1; then
    c_err "crossystem missing. Must be run on ChromeOS host (not Crostini)."
    exit 1
  fi
  if [ "$(crossystem devsw_boot 2>/dev/null)" != "1" ]; then
    c_err "Not in Developer Mode."
    exit 2
  fi
}

require_wp_off() {
  if [ "$(crossystem wpsw_cur 2>/dev/null)" != "0" ]; then
    c_err "Hardware WP is ON (wpsw_cur=$(crossystem wpsw_cur)). Cannot proceed."
    exit 3
  fi
}

check_prereq_backup() {
  local latest
  latest="$(ls -1dt "$(dirname "${BASH_SOURCE[0]}")"/backups/*/ 2>/dev/null | head -n1 || true)"
  if [ -z "$latest" ]; then
    c_err "No backup found. Run ./00-detect.sh first."
    exit 1
  fi
}

#!/usr/bin/env bash
# chromeos-home-management installer
#
# Usage:
#   ./install.sh home-pc              (run on your home computer)
#   ./install.sh chromebook-crostini  (run inside the Chromebook's Linux terminal)
#   ./install.sh chromebook-host      (run from the Chromebook's dev-mode root shell)
#   ./install.sh --help
#
# The script auto-detects the right mode if you omit the argument.

set -eo pipefail

# When the script is run via `curl | bash`, BASH_SOURCE is empty and there
# is no script file on disk. Clone the repo to a stable location and
# re-exec from there so $SCRIPT_DIR works normally.
REPO_URL="${REPO_URL:-https://github.com/CriticalHD/ChromeOS-Management.git}"
if [ -n "${SUDO_USER:-}" ] && [ "$(id -u)" -eq 0 ]; then
  _BOOTSTRAP_HOME="$(getent passwd "$SUDO_USER" | cut -d: -f6)"
else
  _BOOTSTRAP_HOME="${HOME:-/root}"
fi
REPO_DIR_DEFAULT="$_BOOTSTRAP_HOME/.local/share/chromebook-management/repo"

_self="${BASH_SOURCE[0]:-}"
if [ -z "$_self" ] || [ ! -f "$_self" ]; then
  REPO_DIR="${REPO_DIR:-$REPO_DIR_DEFAULT}"
  mkdir -p "$(dirname "$REPO_DIR")"
  if ! command -v git >/dev/null 2>&1; then
    echo "[bootstrap] git is required but not installed." >&2
    echo "[bootstrap]   On Crostini: sudo apt-get update && sudo apt-get install -y git" >&2
    echo "[bootstrap]   On ChromeOS host shell: git is preinstalled in dev mode; check your PATH." >&2
    exit 1
  fi
  if [ ! -d "$REPO_DIR/.git" ]; then
    echo "[bootstrap] cloning $REPO_URL into $REPO_DIR"
    git clone --depth=1 "$REPO_URL" "$REPO_DIR"
  else
    echo "[bootstrap] updating $REPO_DIR"
    git -C "$REPO_DIR" pull --ff-only || true
  fi
  exec bash "$REPO_DIR/install.sh" "$@"
fi

set -u
SCRIPT_DIR="$(cd "$(dirname "$_self")" && pwd)"
cd "$SCRIPT_DIR"

c_bold() { printf '\033[1;36m==>\033[0m \033[1m%s\033[0m\n' "$*"; }
c_ok()   { printf '\033[1;32m[ok]\033[0m %s\n' "$*"; }
c_warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
c_err()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; }

help() {
  sed -n '2,12p' "$0"
  exit 0
}

autodetect() {
  # Crostini container signals: /mnt/chromeos, SOMMELIER_VERSION, hostname "penguin".
  if [ -d /mnt/chromeos ] || [ "${SOMMELIER_VERSION:-}" != "" ] || grep -qi 'penguin' /etc/hostname 2>/dev/null; then
    echo "chromebook-crostini"
  elif command -v crossystem >/dev/null 2>&1 && grep -qi 'chromeos' /etc/lsb-release 2>/dev/null; then
    echo "chromebook-host"
  else
    echo "home-pc"
  fi
}

MODE="${1:-}"
shift || true
ROLE="managed"  # managed | master
while [ "$#" -gt 0 ]; do
  case "$1" in
    --role)
      if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
        c_err "--role requires a value (master|managed)"; exit 1
      fi
      ROLE="$2"; shift 2 ;;
    --role=*) ROLE="${1#--role=}"; shift ;;
    -h|--help) help ;;
    *) c_err "Unknown flag: $1"; exit 1 ;;
  esac
done
case "$ROLE" in
  master|managed) ;;
  *) c_err "Bad --role: $ROLE (use 'master' or 'managed')"; exit 1 ;;
esac

case "$MODE" in
  -h|--help) help ;;
  "") MODE="$(autodetect)"; c_bold "Auto-detected mode: $MODE" ;;
  home-pc|chromebook-crostini|chromebook-host) ;;
  *) c_err "Unknown mode: $MODE"; sed -n '2,12p' "$0" >&2; exit 1 ;;
esac

# ---------- helpers ----------
need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    c_err "Missing required command: $1"
    exit 1
  fi
}

ensure_python_venv_support() {
  # On Debian/Ubuntu `python3 -m venv` needs the `python3-venv` package.
  # Auto-install it if missing and we have sudo+apt.
  if python3 -c "import ensurepip" >/dev/null 2>&1; then return 0; fi
  if command -v apt-get >/dev/null 2>&1; then
    c_warn "python3-venv missing — installing via apt."
    local SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
    DEBIAN_FRONTEND=noninteractive $SUDO apt-get update -y >/dev/null
    DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y python3-venv python3-pip >/dev/null
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y python3 python3-pip >/dev/null
  elif command -v pacman >/dev/null 2>&1; then
    sudo pacman -S --noconfirm python python-pip >/dev/null
  fi
}

# Idempotent, force-install Python-package installer.
# $1 = component ("agent" or "dashboard")
# $2 = target venv path
install_python_deps() {
  local target="$1"
  local venv="$2"
  ensure_python_venv_support

  # (Re)build the venv if missing or broken.
  if [ ! -x "$venv/bin/pip" ]; then
    rm -rf "$venv"
    if ! python3 -m venv "$venv" 2>/dev/null; then
      c_warn "python3 -m venv failed; trying --without-pip + bootstrap."
      python3 -m venv --without-pip "$venv"
      curl -fsSL https://bootstrap.pypa.io/get-pip.py | "$venv/bin/python" -
    fi
  fi

  local pip="$venv/bin/pip"
  "$pip" install --upgrade pip wheel setuptools >/dev/null 2>&1 || true

  # Try normal install first, then force past PEP 668 / cache corruption.
  if ! "$pip" install --upgrade -e "$SCRIPT_DIR/$target"; then
    c_warn "pip install failed; retrying with --no-build-isolation + --force-reinstall."
    "$pip" install --no-build-isolation --force-reinstall --upgrade -e "$SCRIPT_DIR/$target" \
      || { c_err "Could not install $target into $venv"; return 1; }
  fi

  # Belt & suspenders: if FastAPI is present but python-multipart isn't (old
  # installs / partial caches), force-install it so Form parsing works.
  "$pip" install --upgrade python-multipart >/dev/null 2>&1 || true
}

# ---------- mode: home-pc ----------
install_home_pc() {
  c_bold "Installing chromebook-dashboard on this computer"
  need_cmd python3
  local venv="$HOME/.local/share/chromebook-dashboard/venv"
  mkdir -p "$(dirname "$venv")"
  install_python_deps dashboard "$venv"

  local launcher="$HOME/.local/bin/chromebook-dashboard"
  mkdir -p "$HOME/.local/bin"
  cat > "$launcher" <<EOF
#!/usr/bin/env bash
exec "$venv/bin/chromebook-dashboard" "\$@"
EOF
  chmod +x "$launcher"

  c_ok "Installed launcher: $launcher"
  c_ok "Dashboard data will be stored in: \$HOME/.local/share/chromebook-dashboard/"

  cat <<EOF

Next steps:
  1) Start the dashboard:
       $launcher
     On first run it will print a random admin password and open
     http://127.0.0.1:8765 . Keep the terminal window open while you use it.

  2) On your Chromebook, run either:
       ./install.sh chromebook-crostini     (Linux container; easy mode)
       ./install.sh chromebook-host         (ChromeOS dev-mode shell; firmware lockdown)

  3) Each Chromebook agent will print a "dashboard pair URL" on startup.
     Click "Add device" in the dashboard and paste it.

EOF

  if [ "${CHROMEBOOK_NO_START:-0}" != "1" ]; then
    c_bold "Starting dashboard now. Press Ctrl+C to stop."
    exec "$launcher"
  fi
}

# ---------- mode: chromebook-crostini ----------
install_crostini() {
  c_bold "Installing chromebook-agent inside Crostini"
  need_cmd python3
  need_cmd bash
  sudo apt-get update -y
  sudo apt-get install -y python3-venv python3-pip openssh-server curl
  local venv="$HOME/.local/share/chromebook-agent/venv"
  mkdir -p "$(dirname "$venv")"
  install_python_deps agent "$venv"

  local launcher="$HOME/.local/bin/chromebook-agent"
  mkdir -p "$HOME/.local/bin"
  cat > "$launcher" <<EOF
#!/usr/bin/env bash
exec "$venv/bin/chromebook-agent" "\$@"
EOF
  chmod +x "$launcher"

  # user systemd unit
  mkdir -p "$HOME/.config/systemd/user"
  cp "$SCRIPT_DIR/agent/systemd/chromebook-agent.service" \
      "$HOME/.config/systemd/user/chromebook-agent.service"
  systemctl --user daemon-reload 2>/dev/null || true
  systemctl --user enable --now chromebook-agent.service 2>/dev/null \
      || c_warn "systemd --user not available; start the agent manually: $launcher"

  c_ok "Agent installed. Also recommended:"
  cat <<EOF
    ./chromebook-setup/install-crd.sh        (Chrome Remote Desktop for screen)
    ./chromebook-setup/enable-ssh.sh         (SSH inside Crostini)
    ./chromebook-setup/install-tailscale.sh  (private mesh VPN to your home PC)

  The agent prints its pair URL on startup:
    journalctl --user -u chromebook-agent -n 50
EOF
}

# ---------- mode: chromebook-host ----------
install_chromeos_host() {
  c_bold "Installing chromebook-agent DIRECTLY on the ChromeOS host (role=$ROLE)"
  if [ "$(id -u)" -ne 0 ]; then
    c_err "This mode must run as root. Re-run: sudo $0 chromebook-host --role $ROLE"
    exit 1
  fi
  if ! command -v crossystem >/dev/null 2>&1; then
    c_err "crossystem not found — you're not on the ChromeOS host shell. Maybe you wanted chromebook-crostini?"
    exit 1
  fi

  # ChromeOS rootfs is read-only by default. Remount for installation.
  if findmnt -no OPTIONS / 2>/dev/null | grep -qE '(^|,)ro(,|$)' \
     || mount | grep -qE 'on / type [^ ]+ \(ro([, )])'; then
    c_warn "Root fs is read-only. Running: /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification"
    /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification || true
    c_warn "Rootfs-verification removal takes effect after REBOOT. If this is the first time, reboot and re-run this command."
    mount -o remount,rw / || { c_err "Still read-only; reboot and re-run."; exit 2; }
  fi

  # We don't need apt here — ChromeOS ships python3. We use a venv that lives
  # under /usr/local so it survives /home wipes but not rootfs wipes.
  need_cmd python3
  local base=/usr/local/chromebook-agent
  mkdir -p "$base"
  install_python_deps agent "$base/venv"

  # Copy the firmware-lockdown scripts to a stable location the agent can find.
  local lockdown_dir=/usr/local/share/chromebook-lockdown
  mkdir -p "$lockdown_dir"
  cp -r "$SCRIPT_DIR/firmware-lockdown/." "$lockdown_dir/"
  chmod +x "$lockdown_dir"/*.sh

  # State dir (session token, activity db, policy, peer registry).
  mkdir -p /var/lib/chromebook-agent
  chmod 700 /var/lib/chromebook-agent

  # Launcher.
  local launcher=/usr/local/bin/chromebook-agent
  cat > "$launcher" <<EOF
#!/usr/bin/env bash
export CHROMEBOOK_AGENT_STATE_DIR=/var/lib/chromebook-agent
export CHROMEBOOK_LOCKDOWN_DIR=$lockdown_dir
exec $base/venv/bin/chromebook-agent --host 0.0.0.0 --port 8766 --role $ROLE "\$@"
EOF
  chmod +x "$launcher"

  # Upstart job so it survives reboots.
  cat > /etc/init/chromebook-agent.conf <<'EOF'
description "chromebook-home-management agent (host)"
start on started system-services
stop on stopping system-services
respawn
respawn limit 5 30
exec /usr/local/bin/chromebook-agent
EOF
  initctl reload-configuration || true
  initctl restart chromebook-agent 2>/dev/null || initctl start chromebook-agent || true

  c_ok "Agent installed (role=$ROLE) at http://0.0.0.0:8766"

  if [ "$ROLE" = "master" ]; then
    install_dashboard_on_host
  else
    cat <<EOF

This Chromebook is now a MANAGED peer. Its trust window is open for 5
minutes after first start — go to the master Chromebook's dashboard and
click "Trust" on this device. To re-open the trust window later, run:

    chromebook-agent --reopen-trust

EOF
  fi
}

install_dashboard_on_host() {
  c_bold "Installing chromebook-dashboard on this Chromebook (master role)"
  local dashbase=/usr/local/chromebook-dashboard
  mkdir -p "$dashbase"
  install_python_deps dashboard "$dashbase/venv"

  mkdir -p /var/lib/chromebook-dashboard
  chmod 700 /var/lib/chromebook-dashboard

  local dashlauncher=/usr/local/bin/chromebook-dashboard
  cat > "$dashlauncher" <<EOF
#!/usr/bin/env bash
export CHROMEBOOK_DASHBOARD_STATE_DIR=/var/lib/chromebook-dashboard
exec $dashbase/venv/bin/chromebook-dashboard --host 0.0.0.0 --port 8765 "\$@"
EOF
  chmod +x "$dashlauncher"

  cat > /etc/init/chromebook-dashboard.conf <<'EOF'
description "chromebook-home-management dashboard (master)"
start on started system-services
stop on stopping system-services
respawn
respawn limit 5 30
exec /usr/local/bin/chromebook-dashboard
EOF
  initctl reload-configuration || true
  initctl restart chromebook-dashboard 2>/dev/null || initctl start chromebook-dashboard || true

  local ip
  ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  c_ok "Dashboard installed. Open it from any device on this Wi-Fi:"
  cat <<EOF

    http://${ip:-<this-chromebook-ip>}:8765

The discovered-peers list auto-populates as managed Chromebooks come online.
Install the agent on each managed Chromebook:

    sudo bash install.sh chromebook-host --role managed

EOF
}

case "$MODE" in
  home-pc)              install_home_pc ;;
  chromebook-crostini)  install_crostini ;;
  chromebook-host)      install_chromeos_host ;;
esac

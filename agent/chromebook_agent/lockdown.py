"""Firmware-lockdown helpers exposed by the agent when running on the ChromeOS host.

The agent autodetects whether it is running on the ChromeOS host (dev-mode
shell) or inside the Crostini Linux container. The lockdown endpoints only
actually execute things on the host; in Crostini they return
``available=False`` so the dashboard can explain what to do.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from pathlib import Path


def is_chromeos_host() -> bool:
    """Return True when we're on the ChromeOS host shell (not Crostini, not a regular Linux)."""
    return (
        shutil.which("crossystem") is not None
        and shutil.which("vpd") is not None
        and shutil.which("futility") is not None
    )


def _run(cmd: list[str], check: bool = False) -> tuple[int, str]:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    if check and out.returncode != 0:
        return out.returncode, (out.stdout + out.stderr).strip()
    return out.returncode, (out.stdout + out.stderr).strip()


def _crossystem(key: str) -> str | None:
    rc, text = _run(["crossystem", key])
    if rc != 0:
        return None
    return text.strip() or None


def _vpd_get(region: str, key: str) -> str | None:
    rc, text = _run(["vpd", "-i", region, "-g", key])
    if rc != 0:
        return None
    return text.strip() or None


@dataclass
class LockdownStatus:
    available: bool  # True when running on ChromeOS host
    dev_mode: bool | None
    wp_enabled: bool | None
    block_devmode: bool | None
    check_enrollment: bool | None
    gbb_flags: str | None
    ccd_state: str | None
    clobber_state_hash: str | None
    clobber_state_neutered: bool | None
    board: str | None
    hwid: str | None
    notes: list[str]


def read_status() -> LockdownStatus:
    if not is_chromeos_host():
        return LockdownStatus(
            available=False,
            dev_mode=None,
            wp_enabled=None,
            block_devmode=None,
            check_enrollment=None,
            gbb_flags=None,
            ccd_state=None,
            clobber_state_hash=None,
            clobber_state_neutered=None,
            board=None,
            hwid=None,
            notes=[
                "Agent is not running on the ChromeOS host. Install it with "
                "`sudo ./install.sh chromebook-host` from the ChromeOS dev-mode shell "
                "to expose firmware-lockdown endpoints."
            ],
        )

    notes: list[str] = []
    devsw = _crossystem("devsw_boot")
    wp = _crossystem("wpsw_cur")
    bd = _crossystem("block_devmode")

    block_devmode_vpd = _vpd_get("RW_VPD", "block_devmode")
    check_enrollment = _vpd_get("RW_VPD", "check_enrollment")
    if block_devmode_vpd and bd != "1":
        notes.append(
            f"RW-VPD has block_devmode={block_devmode_vpd} but crossystem block_devmode={bd}; reboot required."
        )

    gbb_flags = None
    rc, text = _run(["futility", "gbb", "--get", "--flags"])
    if rc == 0:
        parts = text.split()
        if parts:
            gbb_flags = parts[-1]

    ccd_state = None
    if shutil.which("gsctool"):
        rc, text = _run(["gsctool", "-a", "-I"])
        if rc == 0:
            for line in text.splitlines():
                if line.startswith("State:"):
                    ccd_state = line.split(":", 1)[1].strip()
                    break

    clobber = Path("/sbin/clobber-state")
    clobber_hash = None
    neutered = None
    if clobber.exists():
        rc, text = _run(["sha256sum", str(clobber)])
        if rc == 0:
            clobber_hash = text.split()[0]
        try:
            head = clobber.read_text(errors="replace")[:500]
            neutered = "Installed by chromeos-home-management" in head
        except OSError:
            neutered = None

    board = None
    try:
        for line in Path("/etc/lsb-release").read_text().splitlines():
            if line.startswith("CHROMEOS_RELEASE_BOARD="):
                board = line.split("=", 1)[1]
                break
    except OSError:
        pass

    hwid = _crossystem("hwid")

    if devsw != "1":
        notes.append("Not in Developer Mode — mutating lockdown steps will refuse to run.")
    if wp != "0":
        notes.append("Hardware WP is ENABLED — mutating lockdown steps will refuse to run.")

    return LockdownStatus(
        available=True,
        dev_mode=devsw == "1",
        wp_enabled=(wp == "1") if wp is not None else None,
        block_devmode=(bd == "1") if bd is not None else None,
        check_enrollment=(check_enrollment == "1") if check_enrollment else False,
        gbb_flags=gbb_flags,
        ccd_state=ccd_state,
        clobber_state_hash=clobber_hash,
        clobber_state_neutered=neutered,
        board=board,
        hwid=hwid,
        notes=notes,
    )


# Map of step name -> path-to-script (relative to the firmware-lockdown dir).
STEPS = {
    "detect": "00-detect.sh",
    "vpd-lock": "10-vpd-lock.sh",
    "gbb-harden": "20-gbb-harden.sh",
    "powerwash-block": "30-powerwash-block.sh",
    "ccd-lock": "40-ccd-lock.sh",
    "final-checklist": "50-final-checklist.sh",
    "custom-keys": "60-custom-keys.sh",
    "unlock": "99-unlock.sh",
}


def scripts_dir() -> Path:
    # When installed on the host, the scripts live alongside the agent:
    # /usr/local/share/chromebook-lockdown/
    env = os.environ.get("CHROMEBOOK_LOCKDOWN_DIR")
    if env:
        return Path(env)
    for candidate in (
        Path("/usr/local/share/chromebook-lockdown"),
        Path("/opt/chromebook-lockdown"),
        Path(__file__).parent.parent.parent / "firmware-lockdown",
    ):
        if candidate.is_dir() and (candidate / "00-detect.sh").exists():
            return candidate
    raise FileNotFoundError("firmware-lockdown scripts not found")


async def run_step(step: str, extra_env: dict[str, str] | None = None) -> AsyncIterator[str]:
    """Run a lockdown script, yielding output lines as they happen.

    Passes ``CHROMEBOOK_LOCKDOWN_NONINTERACTIVE=1`` so the script skips its
    y/N prompts — the confirmation has already happened in the dashboard UI.
    """
    if step not in STEPS:
        yield f"[error] unknown step: {step}\n"
        return
    if not is_chromeos_host():
        yield "[error] agent is not running on the ChromeOS host\n"
        return
    script = scripts_dir() / STEPS[step]
    if not script.exists():
        yield f"[error] script missing: {script}\n"
        return

    env = os.environ.copy()
    env["CHROMEBOOK_LOCKDOWN_NONINTERACTIVE"] = "1"
    if extra_env:
        env.update(extra_env)

    proc = await asyncio.create_subprocess_exec(
        "bash",
        str(script),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    assert proc.stdout is not None
    try:
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            yield line.decode("utf-8", errors="replace")
    finally:
        rc = await proc.wait()
        yield f"\n[exit] {script.name} returned {rc}\n"


def status_dict() -> dict:
    return asdict(read_status())

"""Agent configuration and persistent state paths."""

from __future__ import annotations

import json
import logging
import os
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


def _default_state_dir() -> Path:
    env = os.environ.get("CHROMEBOOK_AGENT_STATE_DIR")
    if env:
        return Path(env)
    return Path.home() / ".local" / "share" / "chromebook-agent"


@dataclass
class AgentConfig:
    """Runtime configuration for the agent.

    Values are loaded from ``config.json`` in the state directory and can be
    overridden by ``CHROMEBOOK_AGENT_*`` environment variables.
    """

    host: str = "0.0.0.0"  # noqa: S104 - LAN-bind required for mDNS pairing; only paired masters can reach API
    port: int = 8766
    device_name: str = field(default_factory=lambda: os.uname().nodename)
    role: str = "managed"  # "master" or "managed"
    pairing_token: str = ""  # session token issued at pair time; never displayed to humans
    state_dir: Path = field(default_factory=_default_state_dir)

    @property
    def activity_db_path(self) -> Path:
        return self.state_dir / "activity.sqlite"

    @property
    def policy_path(self) -> Path:
        return self.state_dir / "policy.json"

    @property
    def config_path(self) -> Path:
        return self.state_dir / "config.json"

    @property
    def trust_window_path(self) -> Path:
        return self.state_dir / "trust-window.json"

    @property
    def peers_path(self) -> Path:
        return self.state_dir / "peers.json"

    def ensure_state(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        if not self.pairing_token:
            self.pairing_token = secrets.token_urlsafe(32)
        self.save()

    def save(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "host": self.host,
            "port": self.port,
            "device_name": self.device_name,
            "role": self.role,
            "pairing_token": self.pairing_token,
        }
        fd, tmp = tempfile.mkstemp(dir=str(self.state_dir), suffix=".tmp")
        try:
            os.write(fd, json.dumps(payload, indent=2).encode())
            os.fsync(fd)
            os.close(fd)
            os.replace(tmp, str(self.config_path))
        except BaseException:
            os.close(fd)
            os.unlink(tmp)
            raise

    @classmethod
    def load(cls) -> AgentConfig:
        cfg = cls()
        if cfg.config_path.exists():
            try:
                data = json.loads(cfg.config_path.read_text())
            except (json.JSONDecodeError, ValueError):
                log.warning("corrupt config.json — using defaults")
                data = {}
            cfg.host = data.get("host", cfg.host)
            cfg.port = int(data.get("port", cfg.port))
            cfg.device_name = data.get("device_name", cfg.device_name)
            cfg.role = data.get("role", cfg.role)
            cfg.pairing_token = data.get("pairing_token", "")
        # environment overrides
        cfg.host = os.environ.get("CHROMEBOOK_AGENT_HOST", cfg.host)
        cfg.port = int(os.environ.get("CHROMEBOOK_AGENT_PORT", cfg.port))
        cfg.device_name = os.environ.get("CHROMEBOOK_AGENT_DEVICE_NAME", cfg.device_name)
        cfg.role = os.environ.get("CHROMEBOOK_AGENT_ROLE", cfg.role)
        env_token = os.environ.get("CHROMEBOOK_AGENT_TOKEN")
        if env_token:
            cfg.pairing_token = env_token
        cfg.ensure_state()
        return cfg

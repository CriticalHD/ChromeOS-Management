"""Persistent registry of paired Chromebooks."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _default_state_dir() -> Path:
    env = os.environ.get("CHROMEBOOK_DASHBOARD_STATE_DIR")
    if env:
        return Path(env)
    return Path.home() / ".local" / "share" / "chromebook-dashboard"


@dataclass
class Device:
    id: str
    label: str
    agent_url: str  # e.g. http://100.64.1.2:8766
    token: str  # session token issued by the peer at pair time
    crd_url: str = "https://remotedesktop.google.com/access"
    notes: str = ""
    role: str = "managed"
    mdns_name: str = ""  # the mDNS service name ("foo._chromemgmt._tcp.local."), if discovered


@dataclass
class Registry:
    path: Path
    devices: dict[str, Device] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None = None) -> Registry:
        path = path or (_default_state_dir() / "devices.json")
        reg = cls(path=path)
        if path.exists():
            data = json.loads(path.read_text())
            for d in data.get("devices", []):
                reg.devices[d["id"]] = Device(**d)
        return reg

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"devices": [asdict(d) for d in self.devices.values()]}
        self.path.write_text(json.dumps(payload, indent=2))

    def add(
        self,
        label: str,
        agent_url: str,
        token: str,
        crd_url: str = "",
        notes: str = "",
        role: str = "managed",
        mdns_name: str = "",
    ) -> Device:
        device = Device(
            id=uuid.uuid4().hex[:12],
            label=label.strip() or "Chromebook",
            agent_url=agent_url.rstrip("/"),
            token=token,
            crd_url=crd_url or "https://remotedesktop.google.com/access",
            notes=notes,
            role=role,
            mdns_name=mdns_name,
        )
        self.devices[device.id] = device
        self.save()
        return device

    def by_mdns_name(self, mdns_name: str) -> Device | None:
        for d in self.devices.values():
            if d.mdns_name == mdns_name:
                return d
        return None

    def remove(self, device_id: str) -> bool:
        if device_id in self.devices:
            del self.devices[device_id]
            self.save()
            return True
        return False

    def get(self, device_id: str) -> Device | None:
        return self.devices.get(device_id)

    def all(self) -> list[Device]:
        return sorted(self.devices.values(), key=lambda d: d.label.lower())

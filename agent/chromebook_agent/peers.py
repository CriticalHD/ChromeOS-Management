"""Track which masters / peers this agent has been paired with.

Each entry is a small JSON record. When a master pairs via the trust window,
its ``master_id`` is stored here. After that the agent only accepts auth'd
requests; the trust window closes immediately.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Peer:
    master_id: str  # 32 bytes random, base64
    master_name: str
    paired_at: float
    last_seen: float = 0.0


class PeerStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._peers: dict[str, Peer] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        for entry in data.get("peers", []):
            try:
                peer = Peer(**entry)
                self._peers[peer.master_id] = peer
            except TypeError:
                continue

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"peers": [asdict(p) for p in self._peers.values()]}
        self.path.write_text(json.dumps(payload, indent=2))

    def add(self, master_id: str, master_name: str) -> Peer:
        peer = Peer(master_id=master_id, master_name=master_name, paired_at=time.time())
        self._peers[master_id] = peer
        self._save()
        return peer

    def has(self, master_id: str) -> bool:
        return master_id in self._peers

    def all(self) -> list[Peer]:
        return list(self._peers.values())

    def touch(self, master_id: str) -> None:
        if master_id in self._peers:
            self._peers[master_id].last_seen = time.time()
            self._save()

    def remove(self, master_id: str) -> bool:
        if master_id in self._peers:
            del self._peers[master_id]
            self._save()
            return True
        return False

    def clear(self) -> int:
        n = len(self._peers)
        self._peers.clear()
        self._save()
        return n

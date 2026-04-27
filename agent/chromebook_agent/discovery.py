"""mDNS service registration + LAN browsing for tokenless local pairing.

Each agent advertises itself on ``_chromemgmt._tcp.local.`` so master agents
can discover peers without typing IPs or pairing tokens. The first 5 minutes
after a fresh agent start, the agent's ``trust_window`` is open and it will
accept a pair request from any LAN device.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from zeroconf import IPVersion, ServiceBrowser, ServiceInfo, ServiceListener, Zeroconf

SERVICE_TYPE = "_chromemgmt._tcp.local."
TRUST_WINDOW_SEC = 300  # 5 minutes

_zc: Zeroconf | None = None
_registered: ServiceInfo | None = None


def _primary_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _zeroconf() -> Zeroconf:
    global _zc
    if _zc is None:
        _zc = Zeroconf(ip_version=IPVersion.V4Only)
    return _zc


@dataclass
class TrustWindow:
    """Tracks whether the agent currently accepts unauthenticated pair requests."""

    state_file: Path
    opened_at: float = 0.0
    duration: int = TRUST_WINDOW_SEC

    def open(self) -> None:
        self.opened_at = time.time()
        self.state_file.write_text(
            json.dumps({"opened_at": self.opened_at, "duration": self.duration})
        )

    def close(self) -> None:
        self.opened_at = 0.0
        if self.state_file.exists():
            self.state_file.unlink()

    def load(self) -> None:
        if not self.state_file.exists():
            self.opened_at = 0.0
            return
        try:
            data = json.loads(self.state_file.read_text())
            self.opened_at = float(data.get("opened_at", 0))
            self.duration = int(data.get("duration", TRUST_WINDOW_SEC))
        except (OSError, ValueError):
            self.opened_at = 0.0

    @property
    def is_open(self) -> bool:
        return time.time() - self.opened_at < self.duration

    @property
    def expires_in(self) -> int:
        if not self.is_open:
            return 0
        return max(0, int(self.duration - (time.time() - self.opened_at)))


def register_service(name: str, port: int, role: str, trust_open: bool) -> None:
    """Advertise this agent on the LAN via mDNS."""
    global _registered
    ip = _primary_ip()
    info = ServiceInfo(
        SERVICE_TYPE,
        f"{name.replace('.', '-')}.{SERVICE_TYPE}",
        addresses=[socket.inet_aton(ip)],
        port=port,
        properties={
            "name": name,
            "role": role,  # "master" or "managed"
            "trust": "open" if trust_open else "closed",
            "v": "0.2.0",
        },
        server=f"{name.replace('.', '-')}.local.",
    )
    if _registered is not None:
        _zeroconf().unregister_service(_registered)
    _zeroconf().register_service(info, allow_name_change=True)
    _registered = info


def update_trust_state(trust_open: bool) -> None:
    """Update the broadcast TXT record when the trust window opens/closes."""
    if _registered is None:
        return
    new_props = dict(_registered.properties)
    new_props[b"trust"] = b"open" if trust_open else b"closed"
    _zeroconf().update_service(
        ServiceInfo(
            _registered.type,
            _registered.name,
            addresses=_registered.addresses,
            port=_registered.port,
            properties=new_props,
            server=_registered.server,
        )
    )


def shutdown() -> None:
    global _zc, _registered
    if _registered is not None and _zc is not None:
        try:
            _zc.unregister_service(_registered)
        except Exception:
            pass
    if _zc is not None:
        try:
            _zc.close()
        except Exception:
            pass
    _zc = None
    _registered = None


# ----- browsing (used by the master role) -----


@dataclass
class DiscoveredPeer:
    name: str
    host: str
    port: int
    role: str
    trust_open: bool
    last_seen: float = field(default_factory=time.time)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"


class _Listener(ServiceListener):
    def __init__(self, peers: dict[str, DiscoveredPeer], lock: threading.Lock) -> None:
        self.peers = peers
        self.lock = lock

    def _decode(self, info: ServiceInfo | None) -> DiscoveredPeer | None:
        if info is None:
            return None
        addrs = info.parsed_addresses() if hasattr(info, "parsed_addresses") else []
        if not addrs:
            return None
        props = {
            (k.decode() if isinstance(k, bytes) else k): (
                v.decode() if isinstance(v, bytes) else v
            )
            for k, v in (info.properties or {}).items()
            if v is not None
        }
        return DiscoveredPeer(
            name=props.get("name") or info.name.split(".")[0],
            host=addrs[0],
            port=info.port or 8766,
            role=props.get("role", "managed"),
            trust_open=props.get("trust") == "open",
        )

    def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        info = zc.get_service_info(type_, name, timeout=1500)
        peer = self._decode(info)
        if peer is None:
            return
        with self.lock:
            self.peers[name] = peer

    def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        self.add_service(zc, type_, name)

    def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        with self.lock:
            self.peers.pop(name, None)


class Browser:
    """Continuously browses the LAN for `_chromemgmt._tcp.local.` peers."""

    def __init__(self) -> None:
        self.peers: dict[str, DiscoveredPeer] = {}
        self.lock = threading.Lock()
        self._browser: ServiceBrowser | None = None

    def start(self) -> None:
        if self._browser is not None:
            return
        listener = _Listener(self.peers, self.lock)
        self._browser = ServiceBrowser(_zeroconf(), SERVICE_TYPE, listener)

    def stop(self) -> None:
        if self._browser is not None:
            self._browser.cancel()
            self._browser = None

    def snapshot(self) -> list[DiscoveredPeer]:
        with self.lock:
            return list(self.peers.values())

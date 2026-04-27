"""Master-side discovery + tokenless pairing helpers.

The dashboard runs an mDNS browser at startup and exposes its own
``master_id`` (a 32-byte random identifier persisted to the state dir).
When the user clicks "Trust" on a discovered peer, we call the peer's
``POST /api/pair`` with our ``master_id`` and a friendly name, and the peer
returns the session token we use for all future calls.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

# We import lazily so dashboard tests can run without zeroconf when needed.
try:
    from chromebook_agent.discovery import Browser, DiscoveredPeer
except ImportError:  # pragma: no cover
    Browser = None  # type: ignore[assignment]
    DiscoveredPeer = None  # type: ignore[assignment]


def _state_dir() -> Path:
    env = os.environ.get("CHROMEBOOK_DASHBOARD_STATE_DIR")
    if env:
        return Path(env)
    return Path.home() / ".local" / "share" / "chromebook-dashboard"


def get_master_id() -> str:
    """Return this dashboard's stable random identifier (creates one on first call)."""
    sd = _state_dir()
    sd.mkdir(parents=True, exist_ok=True)
    p = sd / "master.json"
    if p.exists():
        try:
            return json.loads(p.read_text())["master_id"]
        except (json.JSONDecodeError, ValueError, KeyError) as exc:
            log.warning("corrupt master.json (%s) — backing up and regenerating", exc)
            try:
                p.rename(p.with_suffix(".json.bak"))
            except OSError:
                pass
    master_id = secrets.token_hex(32)
    blob = json.dumps({"master_id": master_id, "name": socket.gethostname()}, indent=2).encode()
    fd, tmp = tempfile.mkstemp(dir=str(sd), suffix=".tmp")
    try:
        os.write(fd, blob)
        os.fsync(fd)
        os.close(fd)
        os.replace(tmp, str(p))
    except BaseException:
        os.close(fd)
        os.unlink(tmp)
        raise
    return master_id


def get_master_name() -> str:
    sd = _state_dir()
    p = sd / "master.json"
    if p.exists():
        try:
            return json.loads(p.read_text()).get("name", socket.gethostname())
        except ValueError:
            pass
    return socket.gethostname()


@dataclass
class PairResult:
    ok: bool
    detail: str
    token: str = ""
    device_name: str = ""
    role: str = ""


async def pair_with_peer(agent_url: str, master_name: str | None = None) -> PairResult:
    """POST /api/pair on the peer's agent. Works only while the peer's trust
    window is open. Returns the session token issued by the peer."""
    body = {
        "master_id": get_master_id(),
        "master_name": master_name or get_master_name(),
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(f"{agent_url.rstrip('/')}/api/pair", json=body)
    except httpx.HTTPError as e:
        return PairResult(ok=False, detail=f"network error: {e}")
    if r.status_code == 403:
        return PairResult(
            ok=False,
            detail="trust window closed on the peer — run `chromebook-agent --reopen-trust` on it",
        )
    if r.status_code != 200:
        return PairResult(ok=False, detail=f"peer returned {r.status_code}: {r.text[:200]}")
    data = r.json()
    return PairResult(
        ok=True,
        detail="paired",
        token=data.get("session_token", ""),
        device_name=data.get("device_name", ""),
        role=data.get("role", "managed"),
    )


_browser_singleton: object | None = None


def get_browser() -> object | None:
    """Return a singleton ``Browser`` (None if zeroconf unavailable)."""
    global _browser_singleton
    if _browser_singleton is not None:
        return _browser_singleton
    if Browser is None:
        return None
    _browser_singleton = Browser()
    _browser_singleton.start()  # type: ignore[attr-defined]
    return _browser_singleton


def stop_browser() -> None:
    global _browser_singleton
    if _browser_singleton is not None:
        try:
            _browser_singleton.stop()  # type: ignore[attr-defined]
        except Exception:
            pass
        _browser_singleton = None

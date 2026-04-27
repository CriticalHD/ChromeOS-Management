"""FastAPI application exposed by the Chromebook agent."""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import time
from dataclasses import asdict

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, WebSocket, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .activity import ActivityEvent, ActivityStore, now_ts
from .auth import require_token
from .config import AgentConfig
from .discovery import (
    TrustWindow,
    register_service,
    update_trust_state,
)
from .discovery import (
    shutdown as mdns_shutdown,
)
from .lockdown import STEPS as LOCKDOWN_STEPS
from .lockdown import is_chromeos_host, run_step, status_dict
from .peers import PeerStore
from .policy import Policy, PolicyStore
from .shell import handle_shell

START_TS = time.time()


class HealthResponse(BaseModel):
    ok: bool
    device_name: str
    agent_version: str
    uptime_s: float
    kernel: str
    python: str


class StatusResponse(BaseModel):
    device_name: str
    uptime_s: float
    load_avg: list[float]
    disk_free_gb: float
    ram_used_pct: float
    chromeos_version: str | None
    crostini: bool


class EventIn(BaseModel):
    ts: float | None = None
    kind: str
    title: str
    detail: str = ""


class EventBatch(BaseModel):
    events: list[EventIn] = Field(default_factory=list)


class PairRequest(BaseModel):
    master_id: str
    master_name: str


class PolicyIn(BaseModel):
    url_blocklist: list[str] = Field(default_factory=list)
    url_allowlist: list[str] = Field(default_factory=list)
    extension_blocklist: list[str] = Field(default_factory=list)
    extension_allowlist: list[str] = Field(default_factory=list)
    app_blocklist: list[str] = Field(default_factory=list)
    extension_allowlist_enforced: bool = False
    url_allowlist_enforced: bool = False
    log_all_visits: bool = True
    notify_user_on_block: bool = True


def _read_chromeos_version() -> str | None:
    path = "/etc/lsb-release"
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            for line in f:
                if line.startswith("CHROMEOS_RELEASE_DESCRIPTION="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        return None
    return None


def _disk_free_gb(path: str = "/") -> float:
    try:
        st = os.statvfs(path)
        return round((st.f_bavail * st.f_frsize) / (1024**3), 2)
    except OSError:
        return 0.0


def _ram_used_pct() -> float:
    try:
        with open("/proc/meminfo") as f:
            info = {
                parts[0].rstrip(":"): int(parts[1])
                for line in f
                if (parts := line.split()) and len(parts) >= 2
            }
    except OSError:
        return 0.0
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0)
    if total <= 0:
        return 0.0
    return round((1 - avail / total) * 100, 1)


def _is_crostini() -> bool:
    # The Crostini container always ships with /dev/.cros_milestone or similar
    # markers. We fall back to checking systemd-detect-virt.
    try:
        out = subprocess.run(
            ["systemd-detect-virt"], capture_output=True, text=True, timeout=2
        )
        return "lxc" in out.stdout.lower() or "wsl" in out.stdout.lower()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return os.path.exists("/dev/.cros_milestone")


def create_app(config: AgentConfig | None = None) -> FastAPI:
    cfg = config or AgentConfig.load()
    activity = ActivityStore(cfg.activity_db_path)
    policy_store = PolicyStore(cfg.policy_path)
    peers = PeerStore(cfg.peers_path)
    trust_window = TrustWindow(cfg.trust_window_path)
    trust_window.load()
    # First-run convenience: open the trust window automatically the first
    # time the agent starts (no peers yet, no window state on disk).
    if not peers.all() and trust_window.opened_at == 0:
        trust_window.open()
    auth = require_token(cfg)

    app = FastAPI(
        title="Chromebook Agent",
        version="0.2.0",
        description="Local management agent for a personal Chromebook (host or Crostini).",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^chrome-extension://.*$",
        allow_origins=[
            "http://127.0.0.1:8765",
            "http://localhost:8765",
            "https://criticalhd.github.io",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # store refs for tests + lifespan handlers
    app.state.config = cfg
    app.state.activity = activity
    app.state.policy_store = policy_store
    app.state.peers = peers
    app.state.trust_window = trust_window

    @app.on_event("startup")
    async def _startup() -> None:
        if os.environ.get("CHROMEBOOK_AGENT_DISABLE_MDNS"):
            return
        # zeroconf can hang on networks without multicast (CI, sandboxes); we
        # run registration in a background thread and swallow any failure so
        # the agent always comes up cleanly.
        def _bg() -> None:
            try:
                register_service(
                    name=cfg.device_name,
                    port=cfg.port,
                    role=cfg.role,
                    trust_open=trust_window.is_open,
                )
            except Exception:
                pass

        import threading

        threading.Thread(target=_bg, daemon=True).start()

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        try:
            mdns_shutdown()
        except Exception:
            pass

    # ---- public, unauthenticated discovery endpoints ----
    @app.get("/api/info")
    def info() -> dict:
        """Public info that the master uses BEFORE pairing.

        Reveals nothing sensitive — just name/role/version/trust-window state.
        """
        return {
            "name": cfg.device_name,
            "role": cfg.role,
            "agent_version": "0.2.0",
            "trust_window_open": trust_window.is_open,
            "trust_window_expires_in": trust_window.expires_in,
            "paired": len(peers.all()),
        }

    @app.post("/api/pair")
    def pair(req: PairRequest) -> dict:
        """Tokenless pair endpoint. Open ONLY while the trust window is open.

        On success: stores the master's id, closes the trust window, returns
        the session token the master will use for all future authed requests.
        """
        if not trust_window.is_open:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="trust window closed")
        if not req.master_id or len(req.master_id) < 16:
            raise HTTPException(status_code=400, detail="bad master_id")
        peers.add(master_id=req.master_id, master_name=req.master_name)
        trust_window.close()
        try:
            update_trust_state(False)
        except Exception:
            pass
        activity.record(
            ActivityEvent(
                ts=now_ts(),
                kind="shell_command",
                title=f"Paired with master '{req.master_name}'",
                detail=f"id={req.master_id[:16]}…",
            )
        )
        return {
            "ok": True,
            "session_token": cfg.pairing_token,
            "device_name": cfg.device_name,
            "agent_version": "0.2.0",
            "role": cfg.role,
        }

    @app.post("/api/trust/reopen")
    def reopen_trust(_: None = Depends(auth)) -> dict:
        trust_window.open()
        try:
            update_trust_state(True)
        except Exception:
            pass
        return {
            "trust_window_open": True,
            "expires_in": trust_window.expires_in,
        }

    @app.get("/api/peers")
    def list_peers(_: None = Depends(auth)) -> dict:
        return {"peers": [{"master_id": p.master_id, "master_name": p.master_name, "paired_at": p.paired_at} for p in peers.all()]}

    @app.get("/healthz", response_model=HealthResponse)
    def healthz() -> HealthResponse:
        return HealthResponse(
            ok=True,
            device_name=cfg.device_name,
            agent_version="0.1.0",
            uptime_s=round(time.time() - START_TS, 2),
            kernel=platform.release(),
            python=platform.python_version(),
        )

    @app.get("/api/status", response_model=StatusResponse)
    def status_endpoint(_: None = Depends(auth)) -> StatusResponse:
        load = list(os.getloadavg()) if hasattr(os, "getloadavg") else [0.0, 0.0, 0.0]
        return StatusResponse(
            device_name=cfg.device_name,
            uptime_s=round(time.time() - START_TS, 2),
            load_avg=[round(x, 2) for x in load],
            disk_free_gb=_disk_free_gb(),
            ram_used_pct=_ram_used_pct(),
            chromeos_version=_read_chromeos_version(),
            crostini=_is_crostini(),
        )

    @app.get("/api/policy")
    def get_policy(_: None = Depends(auth)) -> dict:
        return asdict(policy_store.load())

    # the extension polls this unauthenticated with the token in a query param,
    # because Chrome's declarativeNetRequest updateDynamicRules runs in a service
    # worker that can't always set headers reliably on all ChromeOS versions.
    @app.get("/api/policy/public")
    def get_policy_public(token: str = "") -> dict:
        import hmac as _hmac

        if not _hmac.compare_digest(token, cfg.pairing_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="bad token")
        return asdict(policy_store.load())

    @app.put("/api/policy")
    def put_policy(body: PolicyIn, _: None = Depends(auth)) -> dict:
        policy = Policy(
            url_blocklist=body.url_blocklist,
            url_allowlist=body.url_allowlist,
            extension_blocklist=body.extension_blocklist,
            extension_allowlist=body.extension_allowlist,
            app_blocklist=body.app_blocklist,
            extension_allowlist_enforced=body.extension_allowlist_enforced,
            url_allowlist_enforced=body.url_allowlist_enforced,
            log_all_visits=body.log_all_visits,
            notify_user_on_block=body.notify_user_on_block,
        )
        policy_store.save(policy)
        activity.record(
            ActivityEvent(
                ts=now_ts(),
                kind="policy_block",
                title="Policy updated",
                detail=f"blocklist={len(body.url_blocklist)} ext_block={len(body.extension_blocklist)}",
            )
        )
        return asdict(policy_store.load())

    @app.get("/api/activity")
    def get_activity(limit: int = 200, since: float | None = None, _: None = Depends(auth)) -> dict:
        events = activity.recent(limit=limit, since=since)
        return {"events": [asdict(e) for e in events]}

    @app.post("/api/activity")
    def post_activity(batch: EventBatch, token: str = "") -> dict:
        # Accept a token via query string so the extension can post without
        # custom headers. We still validate.
        import hmac as _hmac

        if not _hmac.compare_digest(token, cfg.pairing_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="bad token")
        events = [
            ActivityEvent(
                ts=e.ts or now_ts(),
                kind=e.kind,  # type: ignore[arg-type]
                title=e.title,
                detail=e.detail,
            )
            for e in batch.events
        ]
        n = activity.record_many(events)
        return {"stored": n}

    @app.delete("/api/activity")
    def delete_activity(_: None = Depends(auth)) -> dict:
        n = activity.clear()
        return {"cleared": n}

    @app.websocket("/ws/shell")
    async def shell_ws(ws: WebSocket) -> None:
        await handle_shell(ws, cfg, activity)

    # ---- firmware lockdown (ChromeOS host only) ----
    @app.get("/api/lockdown/status")
    def lockdown_status(_: None = Depends(auth)) -> dict:
        data = status_dict()
        data["available_steps"] = list(LOCKDOWN_STEPS.keys())
        data["on_chromeos_host"] = is_chromeos_host()
        return data

    @app.websocket("/ws/lockdown/run")
    async def lockdown_run_ws(ws: WebSocket) -> None:
        import hmac as _hmac

        token = ws.query_params.get("token", "")
        if not token or not _hmac.compare_digest(token, cfg.pairing_token):
            await ws.close(code=1008)
            return
        step = ws.query_params.get("step", "")
        if step not in LOCKDOWN_STEPS:
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            activity.record(
                ActivityEvent(
                    ts=now_ts(),
                    kind="shell_command",
                    title=f"Lockdown step started: {step}",
                    detail=LOCKDOWN_STEPS[step],
                )
            )
            async for chunk in run_step(step):
                await ws.send_text(chunk)
        except Exception as e:
            try:
                await ws.send_text(f"\n[agent error] {e}\n")
            except Exception:
                pass
        finally:
            try:
                await ws.close()
            except Exception:
                pass

    return app


def run() -> None:
    parser = argparse.ArgumentParser(prog="chromebook-agent")
    parser.add_argument("--host", default=None, help="bind address (default 0.0.0.0)")
    parser.add_argument("--port", type=int, default=None, help="bind port (default 8766)")
    parser.add_argument(
        "--role",
        choices=["master", "managed"],
        default=None,
        help="role of this device (default: managed)",
    )
    parser.add_argument(
        "--reopen-trust",
        action="store_true",
        help="Reopen the LAN pairing trust window for 5 minutes and exit. "
        "Run this on a managed device when you want to (re-)pair it.",
    )
    args = parser.parse_args()

    cfg = AgentConfig.load()
    if args.host:
        cfg.host = args.host
    if args.port:
        cfg.port = args.port
    if args.role:
        cfg.role = args.role
        cfg.save()
    if args.reopen_trust:
        tw = TrustWindow(cfg.trust_window_path)
        tw.open()
        print(f"Trust window opened for {tw.duration} seconds.")
        print("On the master, click 'Trust' next to this device to pair.")
        return

    app = create_app(cfg)
    print(f"chromebook-agent listening on http://{cfg.host}:{cfg.port}")
    print(f"role: {cfg.role}    device-name: {cfg.device_name}")
    tw = TrustWindow(cfg.trust_window_path)
    tw.load()
    if tw.is_open:
        print(
            f"trust window OPEN for {tw.expires_in}s — master can pair via mDNS without any token"
        )
    else:
        print("trust window closed — run with --reopen-trust to pair another master")
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")


if __name__ == "__main__":
    run()

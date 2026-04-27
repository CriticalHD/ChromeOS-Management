"""Admin-console-style FastAPI dashboard.

Runs on the home computer. Talks to one or more paired Chromebooks over
authenticated HTTP (+ WebSocket for remote shell).
"""

from __future__ import annotations

import argparse
import asyncio
import hmac
import os
import secrets
from dataclasses import asdict
from pathlib import Path

import httpx
import uvicorn
import websockets
from fastapi import Depends, FastAPI, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from starlette.status import HTTP_302_FOUND

from .devices import Registry
from .master import (
    get_browser,
    get_master_id,
    get_master_name,
    pair_with_peer,
    stop_browser,
)

HERE = Path(__file__).parent
TEMPLATES = Jinja2Templates(directory=str(HERE / "templates"))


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


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_app(registry: Registry | None = None, admin_password: str | None = None) -> FastAPI:
    reg = registry or Registry.load()
    password = admin_password  # may be None; when None, no login required

    app = FastAPI(title="Chromebook Home Management", version="0.1.0")
    # Persist the session secret so restarts don't invalidate existing sessions.
    secret_file = Path(os.environ.get("CHROMEBOOK_DASHBOARD_STATE_DIR", "") or (Path.home() / ".local" / "share" / "chromebook-dashboard")) / ".session-secret"
    try:
        session_secret = secret_file.read_text().strip()
    except (FileNotFoundError, OSError):
        session_secret = secrets.token_urlsafe(32)
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        secret_file.write_text(session_secret)
    app.add_middleware(SessionMiddleware, secret_key=session_secret, https_only=False)
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    app.state.registry = reg
    app.state.password = password

    @app.on_event("startup")
    async def _start_browser() -> None:
        if os.environ.get("CHROMEBOOK_DASHBOARD_DISABLE_MDNS"):
            return
        # zeroconf can hang or blow up on networks/sandboxes without proper
        # multicast; we start the browser in a thread and never let a failure
        # take down the dashboard.
        def _bg() -> None:
            try:
                get_browser()
            except Exception:
                pass

        import threading

        threading.Thread(target=_bg, daemon=True).start()

    @app.on_event("shutdown")
    async def _stop_browser() -> None:
        try:
            stop_browser()
        except Exception:
            pass

    def require_login(request: Request) -> None:
        if password is None:
            return
        if request.session.get("auth") == "ok":
            return
        raise HTTPException(status_code=HTTP_302_FOUND, headers={"Location": "/login"})

    # ---- auth ----
    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request):
        return TEMPLATES.TemplateResponse(request, "login.html", {"error": None})

    @app.post("/login")
    def login_submit(request: Request, password_input: str = Form(...)):
        if password is None or hmac.compare_digest(password_input, password):
            request.session["auth"] = "ok"
            return RedirectResponse("/", status_code=HTTP_302_FOUND)
        return TEMPLATES.TemplateResponse(
            request, "login.html", {"error": "Wrong password"}, status_code=401
        )

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=HTTP_302_FOUND)

    # ---- pages ----
    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, _: None = Depends(require_login)):
        flash_ok = request.session.pop("pair_ok", None)
        flash_err = request.session.pop("pair_error", None)
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {
                "devices": reg.all(),
                "active": "devices",
                "no_auth": password is None,
                "flash_ok": flash_ok,
                "flash_err": flash_err,
                "master_name": get_master_name(),
            },
        )

    @app.post("/devices")
    def add_device(
        request: Request,
        label: str = Form(...),
        agent_url: str = Form(...),
        token: str = Form(...),
        notes: str = Form(""),
        _: None = Depends(require_login),
    ):
        # Manual fallback for already-paired peers (e.g. importing from another
        # master). Most users add devices via /devices/pair instead.
        reg.add(label=label, agent_url=agent_url, token=token, notes=notes)
        return RedirectResponse("/", status_code=HTTP_302_FOUND)

    # ---- mDNS discovery + tokenless pairing ----
    @app.get("/api/discovered")
    async def api_discovered(_: None = Depends(require_login)) -> dict:
        browser = get_browser()
        peers: list[dict] = []
        if browser is None:
            return {"peers": [], "error": "mDNS unavailable on this dashboard host"}
        # Filter out devices we've already paired with (by mdns_name)
        paired_names = {d.mdns_name for d in reg.all() if d.mdns_name}
        for p in browser.snapshot():  # type: ignore[attr-defined]
            paired = any(
                d.mdns_name == p.name or d.agent_url == p.url for d in reg.all()
            )
            peers.append(
                {
                    "name": p.name,
                    "host": p.host,
                    "port": p.port,
                    "url": p.url,
                    "role": p.role,
                    "trust_open": p.trust_open,
                    "already_paired": paired,
                }
            )
        return {
            "peers": peers,
            "master_id": get_master_id(),
            "master_name": get_master_name(),
            "discovered_count": len(peers),
            "paired_count": len(paired_names),
        }

    @app.post("/devices/pair")
    async def pair_device(
        request: Request,
        agent_url: str = Form(...),
        mdns_name: str = Form(""),
        label: str = Form(""),
        _: None = Depends(require_login),
    ):
        result = await pair_with_peer(agent_url)
        if not result.ok:
            # send back to home with an error flash via session
            request.session["pair_error"] = result.detail
            return RedirectResponse("/", status_code=HTTP_302_FOUND)
        reg.add(
            label=label or result.device_name or "Chromebook",
            agent_url=agent_url,
            token=result.token,
            role=result.role,
            mdns_name=mdns_name,
        )
        request.session["pair_ok"] = result.device_name or "device"
        return RedirectResponse("/", status_code=HTTP_302_FOUND)

    @app.post("/devices/{device_id}/delete")
    def delete_device(device_id: str, _: None = Depends(require_login)):
        reg.remove(device_id)
        return RedirectResponse("/", status_code=HTTP_302_FOUND)

    @app.get("/devices/{device_id}", response_class=HTMLResponse)
    async def device_view(request: Request, device_id: str, _: None = Depends(require_login)):
        device = reg.get(device_id)
        if not device:
            raise HTTPException(404)
        status_data: dict | None = None
        policy_data: dict | None = None
        error = None
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r_status = await client.get(
                    f"{device.agent_url}/api/status", headers=_auth_headers(device.token)
                )
                if r_status.status_code == 200:
                    status_data = r_status.json()
                r_policy = await client.get(
                    f"{device.agent_url}/api/policy", headers=_auth_headers(device.token)
                )
                if r_policy.status_code == 200:
                    policy_data = r_policy.json()
        except httpx.HTTPError as e:
            error = f"Cannot reach agent: {e}"
        return TEMPLATES.TemplateResponse(
            request,
            "device.html",
            {
                "device": device,
                "status": status_data,
                "policy": policy_data,
                "error": error,
            },
        )

    @app.post("/devices/{device_id}/policy")
    async def save_policy(
        request: Request,
        device_id: str,
        url_blocklist: str = Form(""),
        url_allowlist: str = Form(""),
        extension_blocklist: str = Form(""),
        extension_allowlist: str = Form(""),
        app_blocklist: str = Form(""),
        extension_allowlist_enforced: str = Form(""),
        url_allowlist_enforced: str = Form(""),
        log_all_visits: str = Form("on"),
        notify_user_on_block: str = Form("on"),
        _: None = Depends(require_login),
    ):
        device = reg.get(device_id)
        if not device:
            raise HTTPException(404)

        def _split(raw: str) -> list[str]:
            return [line.strip() for line in raw.splitlines() if line.strip()]

        payload = PolicyIn(
            url_blocklist=_split(url_blocklist),
            url_allowlist=_split(url_allowlist),
            extension_blocklist=_split(extension_blocklist),
            extension_allowlist=_split(extension_allowlist),
            app_blocklist=_split(app_blocklist),
            extension_allowlist_enforced=bool(extension_allowlist_enforced),
            url_allowlist_enforced=bool(url_allowlist_enforced),
            log_all_visits=log_all_visits == "on",
            notify_user_on_block=notify_user_on_block == "on",
        ).model_dump()

        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.put(
                f"{device.agent_url}/api/policy",
                headers=_auth_headers(device.token),
                json=payload,
            )
        return RedirectResponse(f"/devices/{device_id}", status_code=HTTP_302_FOUND)

    @app.get("/devices/{device_id}/activity", response_class=HTMLResponse)
    async def device_activity(request: Request, device_id: str, _: None = Depends(require_login)):
        device = reg.get(device_id)
        if not device:
            raise HTTPException(404)
        events: list[dict] = []
        error = None
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(
                    f"{device.agent_url}/api/activity?limit=500",
                    headers=_auth_headers(device.token),
                )
                if r.status_code == 200:
                    events = r.json().get("events", [])
                else:
                    error = f"agent returned {r.status_code}"
        except httpx.HTTPError as e:
            error = str(e)
        return TEMPLATES.TemplateResponse(
            request,
            "activity.html",
            {"device": device, "events": events, "error": error},
        )

    @app.get("/devices/{device_id}/shell", response_class=HTMLResponse)
    async def device_shell(request: Request, device_id: str, _: None = Depends(require_login)):
        device = reg.get(device_id)
        if not device:
            raise HTTPException(404)
        return TEMPLATES.TemplateResponse(
            request, "shell.html", {"device": device}
        )

    @app.get("/devices/{device_id}/lockdown", response_class=HTMLResponse)
    async def device_lockdown(
        request: Request, device_id: str, _: None = Depends(require_login)
    ):
        device = reg.get(device_id)
        if not device:
            raise HTTPException(404)
        status_data: dict | None = None
        error = None
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(
                    f"{device.agent_url}/api/lockdown/status",
                    headers=_auth_headers(device.token),
                )
                if r.status_code == 200:
                    status_data = r.json()
                else:
                    error = f"agent returned {r.status_code}: {r.text}"
        except httpx.HTTPError as e:
            error = f"Cannot reach agent: {e}"
        return TEMPLATES.TemplateResponse(
            request,
            "lockdown.html",
            {"device": device, "lockdown": status_data, "error": error},
        )

    # ---- JSON API mirror (useful for scripts / tests) ----
    @app.get("/api/devices")
    def api_devices(_: None = Depends(require_login)) -> JSONResponse:
        return JSONResponse([asdict(d) for d in reg.all()])

    def _ws_check_auth(ws: WebSocket) -> bool:
        """Return True if auth passes for a WebSocket upgrade."""
        if password is None:
            return True
        session = ws.scope.get("session", {})
        return session.get("auth") == "ok"

    # ---- WebSocket lockdown-run proxy ----
    @app.websocket("/ws/devices/{device_id}/lockdown/{step}")
    async def ws_lockdown(ws: WebSocket, device_id: str, step: str) -> None:
        if not _ws_check_auth(ws):
            await ws.close(code=4401)
            return
        device = reg.get(device_id)
        if not device:
            await ws.close(code=4404)
            return
        agent_ws = device.agent_url.replace("http://", "ws://").replace("https://", "wss://")
        target = f"{agent_ws}/ws/lockdown/run?token={device.token}&step={step}"
        await ws.accept()
        try:
            async with websockets.connect(target, open_timeout=5) as upstream:
                async for raw in upstream:
                    if isinstance(raw, bytes):
                        await ws.send_bytes(raw)
                    else:
                        await ws.send_text(raw)
        except Exception as e:
            try:
                await ws.send_text(f"\n[dashboard] upstream error: {e}\n")
            except Exception:
                pass
        finally:
            try:
                await ws.close()
            except Exception:
                pass

    # ---- WebSocket shell proxy ----
    @app.websocket("/ws/devices/{device_id}/shell")
    async def ws_shell(ws: WebSocket, device_id: str) -> None:
        if not _ws_check_auth(ws):
            await ws.close(code=4401)
            return
        device = reg.get(device_id)
        if not device:
            await ws.close(code=4404)
            return
        # Convert http(s)://host:port -> ws(s)://host:port
        agent_ws = device.agent_url.replace("http://", "ws://").replace("https://", "wss://")
        target = f"{agent_ws}/ws/shell?token={device.token}"
        await ws.accept()
        try:
            async with websockets.connect(target, open_timeout=5) as upstream:

                async def c2s() -> None:
                    try:
                        while True:
                            msg = await ws.receive_json()
                            await upstream.send(__import__("json").dumps(msg))
                    except WebSocketDisconnect:
                        return

                async def s2c() -> None:
                    try:
                        async for raw in upstream:
                            if isinstance(raw, bytes):
                                await ws.send_bytes(raw)
                            else:
                                await ws.send_text(raw)
                    except Exception:
                        return

                done, pending = await asyncio.wait(
                    {asyncio.create_task(c2s()), asyncio.create_task(s2c())},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()
        except Exception as e:
            try:
                await ws.send_text(f"\r\n[dashboard] upstream error: {e}\r\n")
            except Exception:
                pass
        finally:
            try:
                await ws.close()
            except Exception:
                pass

    return app


def run() -> None:
    parser = argparse.ArgumentParser(prog="chromebook-dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--password",
        default=None,
        help="Optional dashboard password. If omitted, no login is required.",
    )
    args = parser.parse_args()
    app = create_app(admin_password=args.password)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    run()

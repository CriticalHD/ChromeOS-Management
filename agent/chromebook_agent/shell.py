"""Remote-shell endpoint backed by a real PTY inside the Crostini container.

The dashboard connects over a WebSocket; the agent spawns ``bash`` in a
pseudo-terminal and forwards bytes in both directions. Authentication is the
same bearer token used for the REST endpoints, supplied as the ``?token=``
query parameter because browsers cannot set headers on WebSocket connects.
"""

from __future__ import annotations

import asyncio
import fcntl
import hmac
import os
import pty
import signal
import struct
import termios
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect, status

from .activity import ActivityEvent, ActivityStore, now_ts
from .config import AgentConfig


async def _read_from_pty(fd: int, ws: WebSocket) -> None:
    loop = asyncio.get_running_loop()
    try:
        while True:
            data = await loop.run_in_executor(None, _safe_read, fd)
            if not data:
                break
            await ws.send_bytes(data)
    except Exception:
        return


def _safe_read(fd: int) -> bytes:
    try:
        return os.read(fd, 4096)
    except OSError:
        return b""


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


async def handle_shell(ws: WebSocket, config: AgentConfig, activity: ActivityStore) -> None:
    token = ws.query_params.get("token", "")
    if not token or not hmac.compare_digest(token, config.pairing_token):
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await ws.accept()
    pid, fd = pty.fork()
    if pid == 0:  # child
        try:
            env = os.environ.copy()
            env.setdefault("TERM", "xterm-256color")
            shell = os.environ.get("SHELL", "/bin/bash")
            os.execvpe(shell, [shell, "-l"], env)
        except Exception:
            os._exit(127)
    activity.record(
        ActivityEvent(
            ts=now_ts(),
            kind="shell_command",
            title="Remote shell opened",
            detail=f"pid={pid}",
        )
    )
    reader_task = asyncio.create_task(_read_from_pty(fd, ws))
    try:
        while True:
            msg: dict[str, Any] = await ws.receive_json()
            if msg.get("type") == "input":
                data: str = msg.get("data", "")
                os.write(fd, data.encode("utf-8", errors="replace"))
            elif msg.get("type") == "resize":
                rows = int(msg.get("rows", 24))
                cols = int(msg.get("cols", 80))
                _set_winsize(fd, rows, cols)
            elif msg.get("type") == "close":
                break
    except WebSocketDisconnect:
        pass
    finally:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass
        reader_task.cancel()
        try:
            await reader_task
        except Exception:
            pass
        for _ in range(10):
            try:
                os.waitpid(pid, os.WNOHANG)
                break
            except ChildProcessError:
                break
            except OSError:
                break
        else:
            try:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            except (ProcessLookupError, ChildProcessError, OSError):
                pass

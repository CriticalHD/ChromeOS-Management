"""Bearer-token authentication for the agent API."""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, status

from .config import AgentConfig


def require_token(config: AgentConfig):
    """FastAPI dependency factory that validates ``Authorization: Bearer <token>``."""

    async def _dep(authorization: str | None = Header(default=None)) -> None:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        provided = authorization.split(" ", 1)[1].strip()
        if not hmac.compare_digest(provided, config.pairing_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Invalid pairing token"
            )

    return _dep

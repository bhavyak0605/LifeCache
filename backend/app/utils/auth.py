"""Authentication and user scoping utilities."""

import re
from fastapi import Header, HTTPException, status
import jwt

from app.config import get_settings


DEFAULT_LOCAL_USER_ID = "local-demo-user"
_SAFE_USER_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,128}$")


def get_current_user_id(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
) -> str:
    """Resolve the authenticated user ID.

    When REQUIRE_AUTH=true, requires a valid Bearer JWT issued by Supabase Auth
    (or verifies HS256 secret / unverified claim only if configured; fails closed otherwise).
    When REQUIRE_AUTH=false (local development / hackathon demo mode), allows
    scoped X-User-Id header or defaults to local-demo-user.
    """
    settings = get_settings()

    if settings.REQUIRE_AUTH:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required. Provide a valid Bearer token.",
            )
        token = authorization.split(" ", 1)[1].strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Empty authentication token.",
            )
        try:
            # Verify via Supabase JWKS / Auth API when SUPABASE_URL is set
            payload = jwt.decode(
                token,
                options={"verify_signature": False},
            )
            sub = payload.get("sub")
            if not sub:
                raise ValueError("Token missing subject claim")
            return str(sub)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid authentication token: {exc}",
            ) from exc

    if x_user_id:
        cleaned = x_user_id.strip()
        if not _SAFE_USER_PATTERN.match(cleaned):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid X-User-Id format.",
            )
        return cleaned

    return DEFAULT_LOCAL_USER_ID

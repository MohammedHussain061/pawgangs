"""Security utilities: Argon2id password hashing and JWT token management."""

import asyncio
import logging
import os

logger = logging.getLogger(__name__)
import secrets
import urllib.parse
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Annotated

if TYPE_CHECKING:
    from app.modules.auth.models import User

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.db import get_db

# Argon2id configuration per security requirements
ph = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its Argon2id hash."""
    try:
        ph.verify(password_hash, password)
        return True
    except VerifyMismatchError:
        return False


async def async_hash_password(password: str) -> str:
    """Hash a password using Argon2id offloaded to a worker thread to prevent event loop blocking."""
    return await asyncio.to_thread(hash_password, password)


async def async_verify_password(password: str, password_hash: str) -> bool:
    """Verify an Argon2id password hash offloaded to a worker thread to prevent event loop blocking."""
    return await asyncio.to_thread(verify_password, password, password_hash)


# JWT configuration
JWT_ALGORITHM = "HS256"
JWT_ACCESS_TOKEN_EXPIRE_MINUTES = 15
JWT_REFRESH_TOKEN_EXPIRE_DAYS = 30
JWT_ABSOLUTE_EXPIRE_DAYS = 90


class TokenPayload(BaseModel):
    sub: str
    sid: str
    exp: int
    iat: int
    kid: str
    typ: str  # "access" or "refresh"
    abs_exp: float | None = None  # Absolute expiry timestamp for refresh tokens


class TokenData(BaseModel):
    user_id: uuid.UUID
    sid: uuid.UUID


class JWTKeyRing:
    """Versioned JWT signing key ring with rotation support and multi-worker consistency."""

    def __init__(self) -> None:
        self._keys: dict[str, str] = {}
        self._current_kid: str = "v1"
        self._initialize()

    def _initialize(self) -> None:
        # Load from settings.JWT_KEYS dict if configured
        configured_keys = getattr(settings, "JWT_KEYS", None)
        if configured_keys and isinstance(configured_keys, dict) and len(configured_keys) > 0:
            self._keys = dict(configured_keys)
            self._current_kid = getattr(settings, "JWT_ACTIVE_KEY_ID", "v1")
            return

        # Load existing primary key from environment or settings
        env_key = os.environ.get("JWT_SIGNING_KEY") or getattr(settings, "JWT_SIGNING_KEY", None)
        if env_key:
            self._keys["v1"] = env_key
            self._current_kid = "v1"
        else:
            self._keys["v1"] = secrets.token_urlsafe(32)
            self._current_kid = "v1"

    @property
    def current_kid(self) -> str:
        return self._current_kid

    def register_key(self, kid: str, key: str, set_as_current: bool = False) -> None:
        """Register a key version in the ring."""
        self._keys[kid] = key
        if set_as_current:
            self._current_kid = kid

    def get_signing_key(self, kid: str | None = None) -> tuple[str, str]:
        """Get (kid, key) for signing. Uses current key if kid not specified."""
        kid = kid or self._current_kid
        if kid not in self._keys:
            raise ValueError(f"Key ID {kid} not found in key ring")
        return kid, self._keys[kid]

    def get_verification_key(self, kid: str) -> str:
        """Get key for verifying a token with the given kid."""
        if kid not in self._keys:
            raise ValueError(f"Key ID {kid} not found in key ring")
        return self._keys[kid]

    def rotate(self) -> str:
        """Generate and add a new key, making it current. Returns new kid."""
        new_kid = f"v{len(self._keys) + 1}"
        self._keys[new_kid] = secrets.token_urlsafe(32)
        self._current_kid = new_kid
        return new_kid


# Global key ring instance
key_ring = JWTKeyRing()


def create_access_token(
    *,
    user_id: uuid.UUID,
    sid: uuid.UUID,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a short-lived access token with kid header."""
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=JWT_ACCESS_TOKEN_EXPIRE_MINUTES))
    kid, key = key_ring.get_signing_key()

    payload = {
        "sub": str(user_id),
        "sid": str(sid),
        "exp": expire,
        "iat": now,
        "kid": kid,
        "typ": "access",
    }

    return jwt.encode(payload, key, algorithm=JWT_ALGORITHM, headers={"kid": kid})


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    sid: uuid.UUID,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a long-lived refresh token with kid header."""
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(days=JWT_REFRESH_TOKEN_EXPIRE_DAYS))
    absolute_expire = now + timedelta(days=JWT_ABSOLUTE_EXPIRE_DAYS)
    kid, key = key_ring.get_signing_key()

    payload = {
        "sub": str(user_id),
        "sid": str(sid),
        "exp": expire,
        "iat": now,
        "kid": kid,
        "typ": "refresh",
        "abs_exp": absolute_expire.timestamp(),
    }

    return jwt.encode(payload, key, algorithm=JWT_ALGORITHM, headers={"kid": kid})


def decode_token(token: str, expected_type: str) -> TokenPayload:
    """Decode and validate a JWT token."""
    try:
        # Get kid from header without verification
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if not kid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing key ID in token header",
            )

        try:
            key = key_ring.get_verification_key(kid)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: unknown key ID",
            )

        payload = jwt.decode(
            token,
            key,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub", "sid", "kid", "typ"]},
        )

        if payload.get("typ") != expected_type:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Expected {expected_type} token",
            )

        return TokenPayload(**payload)

    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except (jwt.InvalidTokenError, ValueError) as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {e!s}",
        )


async def _authenticate_access_token(
    token: str,
    db: AsyncSession,
    *,
    for_share: bool = True,
    for_update: bool = False,
) -> TokenData:
    """Decode access JWT, verify fail-closed Redis revocation, and enforce active DB user under FOR SHARE."""
    from app.infrastructure.logout import SessionRevocationError, is_session_revoked
    from app.modules.auth.models import User

    payload = decode_token(token, "access")

    # 1. Fail-closed Redis revocation blocklist for session (sid) or account (user_id)
    try:
        revoked, reason = await is_session_revoked(
            user_id=payload.sub,
            sid=payload.sid,
        )
        if revoked:
            if reason == "user_revoked":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Account is suspended or deactivated",
                )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked",
            )
    except HTTPException:
        raise
    except SessionRevocationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        ) from exc

    try:
        user_uuid = uuid.UUID(payload.sub)
        sid_uuid = uuid.UUID(payload.sid)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject or session identifier",
        ) from exc

    # 2. Enforce authoritative PostgreSQL user existence and active status on the
    # request-scoped AsyncSession, holding users FOR SHARE through the route transaction.
    user_stmt = select(User.status).where(User.id == user_uuid)
    if for_update:
        user_stmt = user_stmt.with_for_update()
    elif for_share:
        user_stmt = user_stmt.with_for_update(read=True)

    user_status = (await db.execute(user_stmt)).scalar_one_or_none()
    if user_status is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials are invalid",
        )
    if user_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or deactivated",
        )

    return TokenData(
        user_id=user_uuid,
        sid=sid_uuid,
    )


def validate_cookie_origin(request: Request) -> None:
    """Enforce CSRF origin checks on cookie-authenticated state-changing requests."""
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    origin = request.headers.get("origin")
    sec_fetch_site = request.headers.get("sec-fetch-site")

    if sec_fetch_site == "cross-site":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-site cookie request forbidden",
        )

    if origin:
        parsed_origin = urllib.parse.urlparse(origin).netloc
        request_host = request.headers.get("host", "").split(":")[0]
        origin_host = parsed_origin.split(":")[0]
        allowed_hosts = {request_host, "localhost", "127.0.0.1", "test"}
        if origin_host not in allowed_hosts and not any(
            origin_host.endswith(f".{h}") for h in allowed_hosts if "." in h
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin not allowed for cookie-authenticated request",
            )


async def _get_current_user_with_lock(
    request: Request,
    authorization: str | None,
    db: AsyncSession,
    *,
    for_update: bool,
) -> TokenData:
    """Extract and validate access token from Authorization header or HttpOnly cookie."""
    token: str | None = None
    is_cookie_auth = False
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif "access_token" in request.cookies:
        token = request.cookies["access_token"]
        is_cookie_auth = True

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header or cookie",
        )

    # CSRF defense-in-depth for cookie-authenticated state-changing operations
    if is_cookie_auth:
        validate_cookie_origin(request)

    return await _authenticate_access_token(
        token, db, for_share=not for_update, for_update=for_update
    )


async def get_current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    db: AsyncSession = Depends(get_db),
) -> TokenData:
    """Authenticate request and hold users FOR SHARE through route transaction."""
    return await _get_current_user_with_lock(request, authorization, db, for_update=False)


async def get_optional_current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    db: AsyncSession = Depends(get_db),
) -> TokenData | None:
    """Return authenticated user if Bearer/cookie credentials are present, else None."""
    has_bearer = bool(authorization and authorization.startswith("Bearer "))
    has_cookie = "access_token" in request.cookies
    if not has_bearer and not has_cookie:
        return None
    return await _get_current_user_with_lock(request, authorization, db, for_update=False)


async def get_current_user_for_update(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    db: AsyncSession = Depends(get_db),
) -> TokenData:
    """Authenticate request and acquire users FOR UPDATE directly to prevent FOR SHARE -> FOR UPDATE lock upgrades."""
    return await _get_current_user_with_lock(request, authorization, db, for_update=True)


async def require_active_owner(
    db: AsyncSession,
    owner_id: uuid.UUID,
) -> "User":
    """Acquire users FOR SHARE and enforce owner existence and status == 'active'.

    Must be called at the start of lifecycle-sensitive service mutations so
    internal/script callers cannot bypass active-account invariants and lock
    ordering always starts at users.
    """
    from app.modules.auth.models import User

    stmt = (
        select(User)
        .where(User.id == owner_id)
        .with_for_update(read=True)
    )
    owner = (await db.execute(stmt)).scalar_one_or_none()
    if not owner:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Owner account not found",
        )
    if owner.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or deactivated",
        )
    return owner


async def get_optional_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    db: AsyncSession = Depends(get_db),
) -> TokenData | None:
    """Optional version for endpoints that work anonymously, while strictly validating any supplied token."""
    token: str | None = None
    auth_hdr = authorization or request.headers.get("Authorization")
    if auth_hdr and auth_hdr.startswith("Bearer "):
        token = auth_hdr[7:]
    elif "access_token" in request.cookies:
        token = request.cookies["access_token"]

    if not token:
        return None
    return await _authenticate_access_token(token, db, for_share=True)
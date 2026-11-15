"""Security utilities: Argon2id password hashing and JWT token management."""

import asyncio
import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Header, HTTPException, Request, status
from pydantic import BaseModel

from app.core.config import settings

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


# In-memory key ring for development; production should use a proper secret manager
class JWTKeyRing:
    """Versioned JWT signing key ring with rotation support."""

    def __init__(self) -> None:
        self._keys: dict[str, str] = {}
        self._current_kid: str = ""
        self._initialize()

    def _initialize(self) -> None:
        # Load existing keys from environment or settings or generate new
        env_key = os.environ.get("JWT_SIGNING_KEY") or getattr(settings, "JWT_SIGNING_KEY", None)
        if env_key:
            self._keys["v1"] = env_key
            self._current_kid = "v1"
        else:
            # Generate initial key for development
            self._keys["v1"] = secrets.token_urlsafe(32)
            self._current_kid = "v1"

    @property
    def current_kid(self) -> str:
        return self._current_kid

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


async def get_current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> TokenData:
    """Extract and validate access token from Authorization header."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )

    token = authorization[7:]  # Remove "Bearer "
    payload = decode_token(token, "access")

    return TokenData(
        user_id=uuid.UUID(payload.sub),
        sid=uuid.UUID(payload.sid),
    )


def get_optional_user(
    authorization: Annotated[str | None, Header()] = None,
) -> TokenData | None:
    """Optional version for endpoints that work with or without auth."""
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        token = authorization[7:]
        payload = decode_token(token, "access")
        return TokenData(
            user_id=uuid.UUID(payload.sub),
            sid=uuid.UUID(payload.sid),
        )
    except HTTPException:
        return None
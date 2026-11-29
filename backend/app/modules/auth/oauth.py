"""OAuth 2.0 / OpenID Connect service module for Google and Apple Sign In.

Supports Authorization Code flow with PKCE (for Google), secure state & nonce replay
protection in Redis, Apple ES256 client secret generation, Apple JWKS validation,
Apple private relay emails, and strict account takeover collision prevention.
"""

import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.parse
import uuid
from datetime import UTC, datetime
from typing import Any, cast

import httpx
import jwt
import redis.asyncio as redis
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.auth.models import ConsentRecord, OAuthIdentity, User

logger = logging.getLogger(__name__)

# Cached JWKS clients
_google_jwks_client: jwt.PyJWKClient | None = None
_apple_jwks_client: jwt.PyJWKClient | None = None


class OAuthAccountCollisionError(Exception):
    """Raised when an OAuth login attempts to use an email matching an unlinked local account."""

    def __init__(self, message: str, email: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.email = email


class OAuthConsentRequiredError(Exception):
    """Raised when a new OAuth registration has not confirmed age and legal terms consent."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def normalize_pem_key(key: str) -> str:
    """Ensure PEM key string has real newlines and trimmed whitespace."""
    k = key.strip()
    if "\\n" in k and "\n" not in k:
        k = k.replace("\\n", "\n")
    return k


def generate_pkce() -> tuple[str, str]:
    """Generate PKCE code_verifier and code_challenge (S256)."""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return code_verifier, code_challenge


def get_google_jwks_client() -> jwt.PyJWKClient:
    """Return singleton PyJWKClient for Google."""
    global _google_jwks_client
    if _google_jwks_client is None:
        _google_jwks_client = jwt.PyJWKClient(
            "https://www.googleapis.com/oauth2/v3/certs", cache_keys=True
        )
    return _google_jwks_client


def get_apple_jwks_client() -> jwt.PyJWKClient:
    """Return singleton PyJWKClient for Apple."""
    global _apple_jwks_client
    if _apple_jwks_client is None:
        _apple_jwks_client = jwt.PyJWKClient(
            "https://appleid.apple.com/auth/keys", cache_keys=True
        )
    return _apple_jwks_client


async def create_oauth_state(
    redis_conn: redis.Redis,
    *,
    provider: str,
    action: str = "login",
    user_id: uuid.UUID | None = None,
    redirect_url: str | None = None,
) -> tuple[str, str, str | None, str | None]:
    """Create a cryptographically secure OAuth state and nonce, storing metadata in Redis.

    Returns (state, nonce, code_challenge, code_verifier)
    """
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)

    code_verifier: str | None = None
    code_challenge: str | None = None
    if provider == "google":
        code_verifier, code_challenge = generate_pkce()

    data = {
        "provider": provider,
        "action": action,
        "nonce": nonce,
        "code_verifier": code_verifier,
        "user_id": str(user_id) if user_id else None,
        "redirect_url": redirect_url,
    }

    key = f"oauth:state:{state}"
    # TTL: 10 minutes (600 seconds)
    await redis_conn.set(key, json.dumps(data), ex=600)

    return state, nonce, code_challenge, code_verifier


async def verify_and_consume_oauth_state(
    redis_conn: redis.Redis,
    *,
    provider: str,
    state: str,
) -> dict[str, Any]:
    """Verify and atomically consume the OAuth state from Redis. Single-use only."""
    key = f"oauth:state:{state}"
    raw = await redis_conn.get(key)
    if not raw:
        raise ValueError("Invalid or expired OAuth state")

    # Single-use: delete immediately
    await redis_conn.delete(key)

    parsed = json.loads(raw if isinstance(raw, str) else raw.decode())
    if not isinstance(parsed, dict) or parsed.get("provider") != provider:
        raise ValueError("OAuth provider mismatch for state")

    return cast(dict[str, Any], parsed)


def get_google_authorization_url(
    state: str,
    nonce: str,
    code_challenge: str,
) -> str:
    """Generate the Google OAuth 2.0 authorization URL."""
    client_id = settings.GOOGLE_CLIENT_ID or settings.GOOGLE_OAUTH_CLIENT_ID
    redirect_uri = settings.GOOGLE_REDIRECT_URI or settings.GOOGLE_OAUTH_REDIRECT_URI
    if not client_id:
        raise ValueError("Google OAuth client ID is not configured")

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"


def get_apple_authorization_url(
    state: str,
    nonce: str,
) -> str:
    """Generate the Apple Sign In authorization URL."""
    if not settings.APPLE_CLIENT_ID:
        raise ValueError("Apple OAuth client ID (Services ID) is not configured")

    params = {
        "client_id": settings.APPLE_CLIENT_ID,
        "redirect_uri": settings.APPLE_REDIRECT_URI,
        "response_type": "code id_token",
        "response_mode": "form_post",
        "scope": "name email",
        "state": state,
        "nonce": nonce,
    }
    return f"https://appleid.apple.com/auth/authorize?{urllib.parse.urlencode(params)}"


def generate_apple_client_secret(
    *,
    team_id: str | None = None,
    client_id: str | None = None,
    key_id: str | None = None,
    private_key: str | None = None,
    expires_in_seconds: int = 300,
) -> str:
    """Generate ES256 signed JWT client secret for Apple Developer API."""
    target_team_id = team_id or settings.APPLE_TEAM_ID
    target_client_id = client_id or settings.APPLE_CLIENT_ID
    target_key_id = key_id or settings.APPLE_KEY_ID
    target_private_key = private_key or settings.APPLE_PRIVATE_KEY

    if not all([target_team_id, target_client_id, target_key_id, target_private_key]):
        raise ValueError("Apple OAuth credentials (team, client, key_id, private_key) are incomplete")

    assert target_team_id is not None
    assert target_client_id is not None
    assert target_key_id is not None
    assert target_private_key is not None

    pem_key = normalize_pem_key(target_private_key)
    now = int(time.time())
    headers = {
        "kid": target_key_id,
        "alg": "ES256",
    }
    claims = {
        "iss": target_team_id,
        "iat": now,
        "exp": now + expires_in_seconds,
        "aud": "https://appleid.apple.com",
        "sub": target_client_id,
    }
    return jwt.encode(claims, key=pem_key, algorithm="ES256", headers=headers)


async def exchange_google_code(
    code: str,
    code_verifier: str,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Exchange authorization code with Google token endpoint."""
    client_id = settings.GOOGLE_CLIENT_ID or settings.GOOGLE_OAUTH_CLIENT_ID
    client_secret = settings.GOOGLE_CLIENT_SECRET or settings.GOOGLE_OAUTH_CLIENT_SECRET
    redirect_uri = settings.GOOGLE_REDIRECT_URI or settings.GOOGLE_OAUTH_REDIRECT_URI
    if not client_id or not client_secret:
        raise ValueError("Google OAuth credentials are not configured")

    payload = {
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }

    if http_client:
        response = await http_client.post("https://oauth2.googleapis.com/token", data=payload)
    else:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post("https://oauth2.googleapis.com/token", data=payload)

    if response.status_code != 200:
        logger.warning(
            "Google token exchange failed: status=%s body=%s",
            response.status_code,
            response.text,
        )
        raise ValueError("Failed to exchange authorization code with Google")

    return cast(dict[str, Any], response.json())


async def exchange_apple_code(
    code: str,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Exchange authorization code with Apple token endpoint."""
    client_secret = generate_apple_client_secret()

    payload = {
        "client_id": settings.APPLE_CLIENT_ID,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": settings.APPLE_REDIRECT_URI,
    }

    if http_client:
        response = await http_client.post("https://appleid.apple.com/auth/token", data=payload)
    else:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post("https://appleid.apple.com/auth/token", data=payload)

    if response.status_code != 200:
        logger.warning(
            "Apple token exchange failed: status=%s body=%s",
            response.status_code,
            response.text,
        )
        raise ValueError("Failed to exchange authorization code with Apple")

    return cast(dict[str, Any], response.json())


def verify_google_id_token(
    id_token: str,
    *,
    expected_nonce: str | None = None,
    jwks_client: jwt.PyJWKClient | None = None,
    signing_key: Any = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verify Google OpenID Connect ID token signature, issuer, audience, and nonce."""
    target_client_id = client_id or settings.GOOGLE_CLIENT_ID or settings.GOOGLE_OAUTH_CLIENT_ID
    if not target_client_id:
        raise ValueError("Google OAuth client ID is not configured")

    if signing_key is not None:
        key = signing_key
    else:
        client = jwks_client or get_google_jwks_client()
        key = client.get_signing_key_from_jwt(id_token).key

    payload = jwt.decode(
        id_token,
        key=key,
        algorithms=["RS256"],
        audience=target_client_id,
        issuer=["https://accounts.google.com", "accounts.google.com"],
        leeway=10,
    )

    if not expected_nonce or not isinstance(payload.get("nonce"), str) or payload["nonce"] != expected_nonce:
        raise ValueError("Invalid ID token nonce")

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise ValueError("Missing Google subject identifier")

    email = payload.get("email")
    if not isinstance(email, str) or not email.strip():
        raise ValueError("Google account did not provide an email address")

    email_verified = payload.get("email_verified", False)
    if isinstance(email_verified, str):
        email_verified = email_verified.lower() == "true"
    if not bool(email_verified):
        raise ValueError("Google account email is not verified")

    return {
        "sub": sub.strip(),
        "email": email.strip(),
        "email_verified": True,
        "name": payload.get("name"),
    }


def verify_apple_id_token(
    id_token: str,
    *,
    expected_nonce: str | None = None,
    jwks_client: jwt.PyJWKClient | None = None,
    signing_key: Any = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verify Apple Sign In ID token signature, issuer, audience, and nonce."""
    target_client_id = client_id or settings.APPLE_CLIENT_ID
    if not target_client_id:
        raise ValueError("Apple client ID is not configured")

    if signing_key is not None:
        key = signing_key
    else:
        client = jwks_client or get_apple_jwks_client()
        key = client.get_signing_key_from_jwt(id_token).key

    payload = jwt.decode(
        id_token,
        key=key,
        algorithms=["RS256"],
        audience=target_client_id,
        issuer="https://appleid.apple.com",
        leeway=10,
    )

    if expected_nonce and payload.get("nonce") != expected_nonce:
        raise ValueError("Invalid ID token nonce")

    email = payload.get("email")
    email_verified = payload.get("email_verified", True)  # Apple emails are verified
    if isinstance(email_verified, str):
        email_verified = email_verified.lower() == "true"

    return {
        "sub": payload["sub"],
        "email": email,
        "email_verified": bool(email_verified),
    }


async def authenticate_or_link_oauth_user(
    db: AsyncSession,
    *,
    provider: str,
    provider_subject: str,
    email: str | None,
    email_verified: bool,
    current_user_id: uuid.UUID | None = None,
    action: str = "login",
    is_adult_confirmed: bool = False,
    consent_version: str | None = None,
    require_consent_for_new_user: bool = False,
) -> tuple[User, str]:
    """Authenticate or link user based on validated OAuth claims.

    Returns (user, action_result) where action_result in:
      - "authenticated": existing OAuth identity logged in
      - "created": new user account created with OAuth identity
      - "linked": existing authenticated user linked new OAuth provider
      - "already_linked": provider already linked to the current user
    """
    if action == "link":
        if not current_user_id:
            raise ValueError("Authentication required to link an OAuth provider")

        # Check if this provider_subject is already linked to ANY user
        stmt_ident = select(OAuthIdentity).where(
            OAuthIdentity.provider == provider,
            OAuthIdentity.provider_subject == provider_subject,
        )
        res_ident = await db.execute(stmt_ident)
        existing_ident = res_ident.scalar_one_or_none()
        if existing_ident:
            if existing_ident.user_id != current_user_id:
                raise ValueError("This OAuth account is already linked to a different Furever user.")
            user = (
                await db.execute(select(User).where(User.id == current_user_id))
            ).scalar_one()
            return user, "already_linked"

        # Check if the user already linked this provider type
        stmt_user_prov = select(OAuthIdentity).where(
            OAuthIdentity.user_id == current_user_id,
            OAuthIdentity.provider == provider,
        )
        res_user_prov = await db.execute(stmt_user_prov)
        if res_user_prov.scalar_one_or_none():
            raise ValueError(f"You have already linked a {provider.title()} account.")

        linked_user = (
            await db.execute(select(User).where(User.id == current_user_id))
        ).scalar_one_or_none()
        if not linked_user or linked_user.status != "active":
            raise ValueError("User account is not active.")

        now = datetime.now(UTC)
        new_ident = OAuthIdentity(
            id=uuid.uuid4(),
            user_id=linked_user.id,
            provider=provider,
            provider_subject=provider_subject,
            email=email.lower() if email else None,
            email_verified=email_verified,
            created_at=now,
            updated_at=now,
        )
        db.add(new_ident)
        await db.commit()
        return linked_user, "linked"

    # Action: "login"
    stmt_ident = select(OAuthIdentity).where(
        OAuthIdentity.provider == provider,
        OAuthIdentity.provider_subject == provider_subject,
    )
    existing_ident = (await db.execute(stmt_ident)).scalar_one_or_none()
    if existing_ident:
        existing_user = (
            await db.execute(select(User).where(User.id == existing_ident.user_id))
        ).scalar_one_or_none()
        if not existing_user or existing_user.status != "active":
            raise ValueError("Account is suspended or inactive.")
        return existing_user, "authenticated"

    # New identity for this provider. Verify email exists and is verified.
    if not email:
        raise ValueError("Email was not provided by the identity provider.")
    if not email_verified:
        raise ValueError("Email is not verified by the identity provider.")

    normalized_email = email.strip().lower()

    # Check for collision with an existing user email
    stmt_user = select(User).where(func.lower(User.email) == normalized_email)
    existing_user = (await db.execute(stmt_user)).scalar_one_or_none()
    if existing_user:
        # ANTI-ACCOUNT-TAKEOVER: An unlinked local account exists with this email.
        # Reject automatic linking!
        raise OAuthAccountCollisionError(
            "An account with this email already exists. Please sign in with your password to link your account.",
            email=normalized_email,
        )

    if require_consent_for_new_user and (
        not is_adult_confirmed or not consent_version or not consent_version.strip()
    ):
        raise OAuthConsentRequiredError(
            "Please confirm you are 18+ and accept the Terms of Service and Privacy Policy to create an account."
        )

    # Clean new user creation
    now = datetime.now(UTC)
    new_user = User(
        id=uuid.uuid4(),
        email=normalized_email,
        hashed_password=None,
        status="active",
        email_verified_at=now,
        created_at=now,
        updated_at=now,
    )
    new_ident = OAuthIdentity(
        id=uuid.uuid4(),
        user=new_user,
        provider=provider,
        provider_subject=provider_subject,
        email=normalized_email,
        email_verified=True,
        created_at=now,
        updated_at=now,
    )
    db.add(new_user)
    db.add(new_ident)
    if is_adult_confirmed and consent_version and consent_version.strip():
        db.add(
            ConsentRecord(
                id=uuid.uuid4(),
                user=new_user,
                purpose="terms_of_service",
                policy_version=consent_version.strip(),
                decision="granted",
                occurred_at=now,
                metadata_json={"is_adult_confirmed": True, "auth_provider": provider},
            )
        )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing_identity = (
            await db.execute(
                select(OAuthIdentity).where(
                    OAuthIdentity.provider == provider,
                    OAuthIdentity.provider_subject == provider_subject,
                )
            )
        ).scalar_one_or_none()
        if existing_identity:
            concurrent_user = (
                await db.execute(select(User).where(User.id == existing_identity.user_id))
            ).scalar_one_or_none()
            if concurrent_user and concurrent_user.status == "active":
                return concurrent_user, "authenticated"
        raise

    return new_user, "created"

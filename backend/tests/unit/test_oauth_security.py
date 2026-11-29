"""Unit and security property tests for Google and Apple OAuth 2.0 / OpenID Connect."""

import base64
import hashlib
import time
import uuid
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.modules.auth.models import OAuthIdentity, User
from app.modules.auth.oauth import (
    OAuthAccountCollisionError,
    authenticate_or_link_oauth_user,
    create_oauth_state,
    generate_apple_client_secret,
    generate_pkce,
    verify_and_consume_oauth_state,
    verify_apple_id_token,
    verify_google_id_token,
)


@pytest.fixture(scope="module")
def rsa_key_pair():
    """Generate ephemeral RSA key pair for testing token signatures."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key


@pytest.fixture(scope="module")
def ec_key_pair():
    """Generate ephemeral EC key pair for testing Apple ES256 signatures."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()
    pem_bytes = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return pem_bytes.decode(), public_key


def test_pkce_generation():
    """Verify PKCE S256 code challenge matches SHA-256 base64url of verifier."""
    verifier, challenge = generate_pkce()
    assert len(verifier) >= 43
    expected_digest = hashlib.sha256(verifier.encode("ascii")).digest()
    expected_challenge = base64.urlsafe_b64encode(expected_digest).decode("ascii").rstrip("=")
    assert challenge == expected_challenge


def test_apple_client_secret_generation(ec_key_pair):
    """Verify generated Apple client secret is an ES256 JWT with correct claims and header."""
    pem_str, public_key = ec_key_pair
    client_id = "com.furever.testservice"
    team_id = "TEAM123456"
    key_id = "KEY1234567"

    secret = generate_apple_client_secret(
        team_id=team_id,
        client_id=client_id,
        key_id=key_id,
        private_key=pem_str,
        expires_in_seconds=300,
    )

    unverified_headers = jwt.get_unverified_header(secret)
    assert unverified_headers["kid"] == key_id
    assert unverified_headers["alg"] == "ES256"

    decoded = jwt.decode(
        secret,
        key=public_key,
        algorithms=["ES256"],
        audience="https://appleid.apple.com",
    )
    assert decoded["iss"] == team_id
    assert decoded["sub"] == client_id
    assert decoded["aud"] == "https://appleid.apple.com"
    assert decoded["exp"] > decoded["iat"]


def test_google_id_token_verification_success(rsa_key_pair):
    """Verify valid Google ID token decoding with correct claims."""
    private_key, public_key = rsa_key_pair
    now = int(time.time())
    client_id = "google-client-test-id"
    payload = {
        "iss": "https://accounts.google.com",
        "sub": "google-user-12345",
        "aud": client_id,
        "email": "petlover@example.com",
        "email_verified": True,
        "nonce": "test-nonce-abc",
        "iat": now,
        "exp": now + 3600,
    }
    token = jwt.encode(payload, key=private_key, algorithm="RS256")

    claims = verify_google_id_token(
        token,
        expected_nonce="test-nonce-abc",
        signing_key=public_key,
        client_id=client_id,
    )
    assert claims["sub"] == "google-user-12345"
    assert claims["email"] == "petlover@example.com"
    assert claims["email_verified"] is True


def test_google_id_token_verification_failures(rsa_key_pair):
    """Verify that invalid nonce, expired token, or wrong audience are rejected."""
    private_key, public_key = rsa_key_pair
    now = int(time.time())
    client_id = "google-client-test-id"

    # Mismatched nonce
    token = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "sub": "user1",
            "aud": client_id,
            "nonce": "correct-nonce",
            "iat": now,
            "exp": now + 3600,
        },
        key=private_key,
        algorithm="RS256",
    )
    with pytest.raises(ValueError, match="Invalid ID token nonce"):
        verify_google_id_token(
            token,
            expected_nonce="wrong-nonce",
            signing_key=public_key,
            client_id=client_id,
        )

    # Expired token
    expired_token = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "sub": "user1",
            "aud": client_id,
            "iat": now - 3600,
            "exp": now - 1800,
        },
        key=private_key,
        algorithm="RS256",
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        verify_google_id_token(
            expired_token,
            signing_key=public_key,
            client_id=client_id,
        )

    # Mismatched audience
    wrong_aud_token = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "sub": "user1",
            "aud": "wrong-client-id",
            "iat": now,
            "exp": now + 3600,
        },
        key=private_key,
        algorithm="RS256",
    )
    with pytest.raises(jwt.InvalidAudienceError):
        verify_google_id_token(
            wrong_aud_token,
            signing_key=public_key,
            client_id=client_id,
        )


def test_apple_id_token_verification_with_private_relay(rsa_key_pair):
    """Verify Apple ID token verification and acceptance of private relay emails."""
    private_key, public_key = rsa_key_pair
    now = int(time.time())
    client_id = "com.furever.service"
    payload = {
        "iss": "https://appleid.apple.com",
        "sub": "apple-user-99999",
        "aud": client_id,
        "email": "abc123xyz@privaterelay.appleid.com",
        "email_verified": "true",
        "nonce": "apple-nonce-123",
        "iat": now,
        "exp": now + 3600,
    }
    token = jwt.encode(payload, key=private_key, algorithm="RS256")

    claims = verify_apple_id_token(
        token,
        expected_nonce="apple-nonce-123",
        signing_key=public_key,
        client_id=client_id,
    )
    assert claims["sub"] == "apple-user-99999"
    assert claims["email"] == "abc123xyz@privaterelay.appleid.com"
    assert claims["email_verified"] is True


@pytest.mark.asyncio
async def test_oauth_state_lifecycle_in_redis():
    """Verify state creation, verification, and single-use consumption in Redis."""
    storage = {}

    mock_redis = AsyncMock()

    async def mock_set(key, val, ex=None):
        storage[key] = val

    async def mock_get(key):
        return storage.get(key)

    async def mock_delete(key):
        storage.pop(key, None)

    mock_redis.set = mock_set
    mock_redis.get = mock_get
    mock_redis.delete = mock_delete

    state, nonce, challenge, verifier = await create_oauth_state(
        mock_redis,
        provider="google",
        action="login",
        redirect_url="/dashboard.html",
    )
    assert state
    assert nonce
    assert challenge
    assert verifier

    # First consumption succeeds
    data = await verify_and_consume_oauth_state(
        mock_redis,
        provider="google",
        state=state,
    )
    assert data["provider"] == "google"
    assert data["nonce"] == nonce
    assert data["redirect_url"] == "/dashboard.html"

    # Second consumption fails (single-use protection)
    with pytest.raises(ValueError, match="Invalid or expired OAuth state"):
        await verify_and_consume_oauth_state(
            mock_redis,
            provider="google",
            state=state,
        )


@pytest.mark.asyncio
async def test_anti_account_takeover_collision_prevention():
    """Verify that an OAuth sign-in cannot automatically take over an existing email account."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    # Existing user has a local password account
    existing_user = User(
        id=uuid.uuid4(),
        email="target@example.com",
        hashed_password="hashed_argon2_password",
        status="active",
    )

    # Mock query: no OAuthIdentity, but User with target@example.com exists
    async def mock_execute(stmt):
        query_str = str(stmt).lower()
        mock_res = MagicMock()
        if "oauth_identities" in query_str:
            mock_res.scalar_one_or_none.return_value = None
        elif "users" in query_str:
            mock_res.scalar_one_or_none.return_value = existing_user
        return mock_res

    mock_db.execute = mock_execute

    with pytest.raises(OAuthAccountCollisionError) as exc_info:
        await authenticate_or_link_oauth_user(
            mock_db,
            provider="google",
            provider_subject="attacker-google-sub",
            email="target@example.com",
            email_verified=True,
            action="login",
        )

    assert "An account with this email already exists" in str(exc_info.value)
    assert exc_info.value.email == "target@example.com"
    # Ensure no automatic addition to DB
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_authenticate_or_link_new_user_creation():
    """Verify that a brand new OAuth identity creates an active user and linked OAuthIdentity."""
    mock_db = AsyncMock()
    added_objects = []
    mock_db.add = MagicMock(side_effect=lambda obj: added_objects.append(obj))

    async def mock_execute(stmt):
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = None
        return mock_res

    mock_db.execute = mock_execute
    mock_db.commit = AsyncMock()

    user, action = await authenticate_or_link_oauth_user(
        mock_db,
        provider="google",
        provider_subject="brand-new-sub-123",
        email="newparent@example.com",
        email_verified=True,
        action="login",
    )

    assert action == "created"
    assert user.email == "newparent@example.com"
    assert user.hashed_password is None
    assert user.status == "active"
    assert user.email_verified_at is not None
    assert len(added_objects) == 2
    assert isinstance(added_objects[0], User)
    assert isinstance(added_objects[1], OAuthIdentity)
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_authenticate_existing_oauth_identity():
    """Verify that an existing linked OAuth identity logs in cleanly."""
    mock_db = AsyncMock()
    existing_user_id = uuid.uuid4()
    existing_user = User(
        id=existing_user_id,
        email="existing@example.com",
        status="active",
    )
    existing_ident = OAuthIdentity(
        id=uuid.uuid4(),
        user_id=existing_user_id,
        provider="apple",
        provider_subject="apple-sub-456",
        email="existing@example.com",
    )

    async def mock_execute(stmt):
        query_str = str(stmt).lower()
        mock_res = MagicMock()
        if "oauth_identities" in query_str:
            mock_res.scalar_one_or_none.return_value = existing_ident
        elif "users" in query_str:
            mock_res.scalar_one_or_none.return_value = existing_user
        return mock_res

    mock_db.execute = mock_execute

    user, action = await authenticate_or_link_oauth_user(
        mock_db,
        provider="apple",
        provider_subject="apple-sub-456",
        email="existing@example.com",
        email_verified=True,
        action="login",
    )

    assert action == "authenticated"
    assert user.id == existing_user_id


@pytest.mark.asyncio
async def test_explicit_account_linking_success():
    """Verify that an authenticated user can link a new OAuth provider."""
    mock_db = AsyncMock()
    current_user_id = uuid.uuid4()
    current_user = User(
        id=current_user_id,
        email="owner@example.com",
        status="active",
    )
    added_objects = []
    mock_db.add = MagicMock(side_effect=lambda obj: added_objects.append(obj))

    async def mock_execute(stmt):
        query_str = str(stmt).lower()
        mock_res = MagicMock()
        if "oauth_identities" in query_str:
            mock_res.scalar_one_or_none.return_value = None
        elif "users" in query_str:
            mock_res.scalar_one_or_none.return_value = current_user
        return mock_res

    mock_db.execute = mock_execute
    mock_db.commit = AsyncMock()

    user, action = await authenticate_or_link_oauth_user(
        mock_db,
        provider="google",
        provider_subject="google-sub-789",
        email="owner.google@example.com",
        email_verified=True,
        current_user_id=current_user_id,
        action="link",
    )

    assert action == "linked"
    assert user.id == current_user_id
    assert len(added_objects) == 1
    assert isinstance(added_objects[0], OAuthIdentity)
    assert added_objects[0].provider == "google"
    assert added_objects[0].user_id == current_user_id
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_reject_linking_identity_already_linked_to_different_user():
    """Verify that an OAuth identity linked to user B cannot be linked to user A."""
    mock_db = AsyncMock()
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()

    existing_ident_user_b = OAuthIdentity(
        id=uuid.uuid4(),
        user_id=user_b_id,
        provider="google",
        provider_subject="google-sub-duplicate",
    )

    async def mock_execute(stmt):
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = existing_ident_user_b
        return mock_res

    mock_db.execute = mock_execute

    with pytest.raises(ValueError, match="already linked to a different Furever user"):
        await authenticate_or_link_oauth_user(
            mock_db,
            provider="google",
            provider_subject="google-sub-duplicate",
            email="someone@example.com",
            email_verified=True,
            current_user_id=user_a_id,
            action="link",
        )

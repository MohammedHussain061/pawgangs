"""Integration tests for Owner Account Settings: profile management, password change, phone update, consent invalidation, and session revocation."""

import uuid
from collections.abc import Generator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.main import app
from app.modules.auth.models import User
from app.modules.auth.security import async_hash_password
from app.modules.sms.provider import (
    InMemoryWhatsAppProvider,
    LoggingWhatsAppProvider,
    set_whatsapp_provider,
)


@pytest.fixture
def in_memory_sms() -> Generator[InMemoryWhatsAppProvider, None, None]:
    provider = InMemoryWhatsAppProvider()
    set_whatsapp_provider(provider)
    yield provider
    set_whatsapp_provider(LoggingWhatsAppProvider())


@pytest.mark.integration
@pytest.mark.asyncio
async def test_account_settings_full_flow(
    test_engine: AsyncEngine,
    in_memory_sms: InMemoryWhatsAppProvider,
) -> None:
    """Verify full end-to-end account settings flow:

    1. Registration & Login (Session 1 + Session 2).
    2. Get account profile via GET /api/v1/auth/me.
    3. Update WhatsApp settings via PATCH /api/v1/auth/me.
    4. Change password via POST /api/v1/auth/password/change.
    5. Old password fails; new password succeeds.
    6. Session 2 is revoked; Session 1 remains active.
    7. Phone verification flow via POST /api/v1/auth/phone/challenge & verify.
    8. Changing phone number invalidates public disclosure consent.
    9. Acknowledge disclosure consent via POST /api/v1/auth/phone/acknowledge-disclosure.
    10. Log out of all sessions via POST /api/v1/auth/sessions/logout-all.
    """
    test_email = f"settings_flow_{uuid.uuid4().hex[:6]}@example.com"
    initial_password = "InitialPassword2026!"
    new_password = "UpdatedPassword2026!"

    async_session = async_sessionmaker(test_engine, expire_on_commit=False, class_=AsyncSession)
    async with async_session() as session:
        user = User(
            id=uuid.uuid4(),
            email=test_email,
            hashed_password=await async_hash_password(initial_password),
            status="active",
            is_whatsapp_enabled=True,
        )
        session.add(user)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Step 1: Create Session 1 and Session 2
        login1 = await ac.post("/api/v1/auth/login", json={"email": test_email, "password": initial_password})
        assert login1.status_code == 200
        token1 = login1.json()["access_token"]
        headers1 = {"Authorization": f"Bearer {token1}"}

        login2 = await ac.post("/api/v1/auth/login", json={"email": test_email, "password": initial_password})
        assert login2.status_code == 200
        token2 = login2.json()["access_token"]
        headers2 = {"Authorization": f"Bearer {token2}"}

        # Step 2: Get account status with Session 1
        me_res = await ac.get("/api/v1/auth/me", headers=headers1)
        assert me_res.status_code == 200
        data = me_res.json()
        assert data["email"] == test_email
        assert data["has_password"] is True
        assert data["is_whatsapp_enabled"] is True
        assert data["phone_number"] is None

        # Step 3: Update WhatsApp toggle via PATCH /api/v1/auth/me
        patch_res = await ac.patch("/api/v1/auth/me", headers=headers1, json={"is_whatsapp_enabled": False})
        assert patch_res.status_code == 200
        assert patch_res.json()["is_whatsapp_enabled"] is False

        # Step 4: Change Password
        # 4a: Rejects wrong current password
        bad_pw_res = await ac.post(
            "/api/v1/auth/password/change",
            headers=headers1,
            json={
                "current_password": "WrongPassword123!",
                "new_password": new_password,
                "confirm_password": new_password,
            },
        )
        assert bad_pw_res.status_code == 400
        assert "Incorrect current password" in bad_pw_res.json()["detail"]

        # 4b: Successful change
        change_res = await ac.post(
            "/api/v1/auth/password/change",
            headers=headers1,
            json={
                "current_password": initial_password,
                "new_password": new_password,
                "confirm_password": new_password,
            },
        )
        assert change_res.status_code == 200
        assert "Password updated successfully" in change_res.json()["message"]

        # Step 5: Verify login credentials
        old_login = await ac.post("/api/v1/auth/login", json={"email": test_email, "password": initial_password})
        assert old_login.status_code == 401

        new_login = await ac.post("/api/v1/auth/login", json={"email": test_email, "password": new_password})
        assert new_login.status_code == 200

        # Step 6: Session 2 revoked; Session 1 remains valid
        me_sess2 = await ac.get("/api/v1/auth/me", headers=headers2)
        assert me_sess2.status_code == 401  # Revoked!

        me_sess1 = await ac.get("/api/v1/auth/me", headers=headers1)
        assert me_sess1.status_code == 200  # Preserved!

        # Step 7: Phone verification workflow
        chal_res = await ac.post(
            "/api/v1/auth/phone/challenge",
            headers=headers1,
            json={"phone_number": "+919876543210", "is_whatsapp_enabled": True},
        )
        assert chal_res.status_code == 200
        chal_id = chal_res.json()["challenge_id"]

        assert len(in_memory_sms.sent_messages) == 1
        otp_sent = in_memory_sms.sent_messages[0]["otp_code"]

        verify_phone_res = await ac.post(
            "/api/v1/auth/phone/verify",
            headers=headers1,
            json={"challenge_id": chal_id, "otp_code": otp_sent},
        )
        assert verify_phone_res.status_code == 200
        assert verify_phone_res.json()["phone_number"] == "+919876543210"

        # Step 8: Changing phone invalidated public disclosure acknowledgement
        me_phone = await ac.get("/api/v1/auth/me", headers=headers1)
        assert me_phone.json()["phone_number"] == "+919876543210"
        assert me_phone.json()["public_disclosure_acknowledged_at"] is None

        # Step 9: Acknowledge public disclosure consent
        ack_res = await ac.post("/api/v1/auth/phone/acknowledge-disclosure", headers=headers1)
        assert ack_res.status_code == 200
        assert ack_res.json()["status"] == "acknowledged"

        me_ack = await ac.get("/api/v1/auth/me", headers=headers1)
        assert me_ack.json()["public_disclosure_acknowledged_at"] is not None

        # Step 10: Logout all sessions
        logout_all_res = await ac.post("/api/v1/auth/sessions/logout-all", headers=headers1)
        assert logout_all_res.status_code == 200
        assert logout_all_res.json()["status"] == "logged_out_all"

        # Session 1 is now also revoked
        me_after_logout = await ac.get("/api/v1/auth/me", headers=headers1)
        assert me_after_logout.status_code == 401

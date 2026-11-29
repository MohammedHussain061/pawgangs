"""Phase 6A.1 real PostgreSQL concurrency & deletion-safety integration tests."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import User
from app.modules.email.provider import EmailProvider, InMemoryEmailProvider
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import NotificationOutbox
from app.modules.notifications.services import process_outbox_queue
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag


class BlockingEmailProvider(EmailProvider):
    """Fake email provider that pauses mid-dispatch using asyncio.Events."""

    def __init__(
        self,
        entered_event: asyncio.Event,
        release_event: asyncio.Event,
    ) -> None:
        self.entered_event = entered_event
        self.release_event = release_event
        self.calls: list[dict[str, str | None]] = []

    async def send_verification_email(
        self, to_email: str, verification_url: str, otp_code: str
    ) -> bool:
        return True

    async def send_password_reset_email(
        self, to_email: str, reset_url: str
    ) -> bool:
        return True

    async def send_scan_alert_email(
        self,
        to_email: str,
        pet_name: str,
        scan_time: str,
        coarse_location: str | None = None,
        dashboard_url: str = "http://localhost:3000/dashboard",
    ) -> bool:
        self.calls.append(
            {
                "to_email": to_email,
                "pet_name": pet_name,
                "scan_time": scan_time,
                "coarse_location": coarse_location,
            }
        )
        self.entered_event.set()
        await self.release_event.wait()
        return True


async def _seed_outbox_fixture(
    session: AsyncSession,
    *,
    user_status: str = "active",
    outbox_status: str = "pending",
    attempts: int = 0,
    max_attempts: int = 5,
    next_attempt_at: datetime | None = None,
) -> tuple[User, NotificationOutbox]:
    """Create a User, Pet, Tag, ScanEvent, and NotificationOutbox row in furever_test."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        id=uuid.uuid4(),
        email=f"owner_{suffix}@example.com",
        status=user_status,
    )
    pet = Pet(
        id=uuid.uuid4(),
        owner_id=user.id,
        name=f"Pet_{suffix}",
        species="dog",
    )
    tag = Tag(
        id=uuid.uuid4(),
        display_serial=f"PL-{suffix.upper()}",
        serial_lookup_hmac=uuid.uuid4().hex + uuid.uuid4().hex,
        state="claimed",
    )
    scan = ScanEvent(
        id=uuid.uuid4(),
        tag_id=tag.id,
        pet_id=pet.id,
    )
    outbox = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=user.id,
        scan_event_id=scan.id,
        tag_id=tag.id,
        notification_type="scan_alert_email",
        recipient=user.email,
        payload={
            "pet_name": pet.name,
            "scan_time": datetime.now(UTC).isoformat(),
            "tag_serial": tag.display_serial,
        },
        status=outbox_status,
        attempts=attempts,
        max_attempts=max_attempts,
        next_attempt_at=next_attempt_at or (datetime.now(UTC) - timedelta(seconds=5)),
    )
    session.add(user)
    await session.flush()
    session.add_all([pet, tag])
    await session.flush()
    session.add(scan)
    await session.flush()
    session.add(outbox)
    await session.commit()
    return user, outbox


@pytest.mark.integration
@pytest.mark.asyncio
async def test_worker_lock_first_blocks_deactivation_until_dispatch_finishes(
    test_engine: AsyncEngine,
) -> None:
    """1. Worker acquires FOR SHARE first; concurrent deactivation blocks until dispatch commits."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        user, outbox = await _seed_outbox_fixture(seed_db)

    entered = asyncio.Event()
    release = asyncio.Event()
    deactivation_locked_user = asyncio.Event()
    deactivation_committed = asyncio.Event()
    provider = BlockingEmailProvider(entered, release)

    async def run_worker() -> int:
        async with session_factory() as worker_db:
            return await process_outbox_queue(worker_db, email_provider=provider)

    async def run_deactivation() -> None:
        await entered.wait()
        async with session_factory() as deact_db:
            # Follows Phase 6C contract: FOR UPDATE on users first
            locked_user = (
                await deact_db.execute(
                    select(User).where(User.id == user.id).with_for_update()
                )
            ).scalar_one()
            deactivation_locked_user.set()
            locked_user.status = "inactive"
            await deact_db.execute(
                text(
                    "UPDATE notification_outbox "
                    "SET status = 'cancelled', recipient = '[redacted]', payload = '{}'::json "
                    "WHERE owner_id = :owner_id AND status IN ('pending', 'processing')"
                ),
                {"owner_id": user.id},
            )
            await deact_db.commit()
            deactivation_committed.set()

    worker_task = asyncio.create_task(run_worker())
    deact_task = asyncio.create_task(run_deactivation())

    await entered.wait()
    # Deactivation must remain blocked on users FOR UPDATE while worker holds FOR SHARE
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(deactivation_locked_user.wait(), timeout=0.2)
    assert not deactivation_committed.is_set()

    # Allow provider call to finish and worker transaction to commit
    release.set()
    processed = await worker_task
    await deact_task

    assert processed == 1
    assert len(provider.calls) == 1
    assert deactivation_committed.is_set()

    async with session_factory() as check_db:
        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        refreshed_user = (
            await check_db.execute(select(User).where(User.id == user.id))
        ).scalar_one()
        assert row.status == "sent"
        assert refreshed_user.status == "inactive"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_deactivation_lock_first_prevents_dispatch_and_cancels_outbox(
    test_engine: AsyncEngine,
) -> None:
    """2. Deactivation holds FOR UPDATE first; worker blocks, then observes inactive status and cancels."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        user, outbox = await _seed_outbox_fixture(seed_db)

    deact_holding_lock = asyncio.Event()
    allow_deact_commit = asyncio.Event()
    provider = InMemoryEmailProvider()

    async def run_deactivation() -> None:
        async with session_factory() as deact_db:
            locked_user = (
                await deact_db.execute(
                    select(User).where(User.id == user.id).with_for_update()
                )
            ).scalar_one()
            locked_user.status = "inactive"
            deact_holding_lock.set()
            await allow_deact_commit.wait()
            await deact_db.execute(
                text(
                    "UPDATE notification_outbox "
                    "SET status = 'cancelled', recipient = '[redacted]', payload = '{}'::json "
                    "WHERE owner_id = :owner_id AND status IN ('pending', 'processing')"
                ),
                {"owner_id": user.id},
            )
            await deact_db.commit()

    async def run_worker() -> int:
        await deact_holding_lock.wait()
        async with session_factory() as worker_db:
            return await process_outbox_queue(worker_db, email_provider=provider)

    deact_task = asyncio.create_task(run_deactivation())
    worker_task = asyncio.create_task(run_worker())

    await deact_holding_lock.wait()
    # Give worker time to claim 'processing' and block on users FOR SHARE
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(asyncio.shield(worker_task), timeout=0.2)
    assert len(provider.sent_challenges) == 0

    allow_deact_commit.set()
    await deact_task
    processed = await worker_task

    assert processed == 0
    assert len(provider.sent_challenges) == 0

    async with session_factory() as check_db:
        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        assert row.status == "cancelled"
        assert row.recipient == "[redacted]"
        assert row.payload == {}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_multiple_workers_cannot_dispatch_same_outbox_twice(
    test_engine: AsyncEngine,
) -> None:
    """3. Two concurrent worker sessions cannot dispatch the same outbox row twice."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        _, outbox = await _seed_outbox_fixture(seed_db)

    entered = asyncio.Event()
    release = asyncio.Event()
    blocking_provider = BlockingEmailProvider(entered, release)
    second_provider = InMemoryEmailProvider()

    async def worker_one() -> int:
        async with session_factory() as db1:
            return await process_outbox_queue(db1, email_provider=blocking_provider)

    async def worker_two() -> int:
        await entered.wait()
        async with session_factory() as db2:
            return await process_outbox_queue(db2, email_provider=second_provider)

    t1 = asyncio.create_task(worker_one())
    t2 = asyncio.create_task(worker_two())

    await entered.wait()
    res2 = await t2
    release.set()
    res1 = await t1

    assert res1 == 1
    assert res2 == 0
    assert len(blocking_provider.calls) == 1
    assert len(second_provider.sent_challenges) == 0

    async with session_factory() as check_db:
        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        assert row.status == "sent"
        assert row.attempts == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_independent_owners_not_blocked_by_each_other(
    test_engine: AsyncEngine,
) -> None:
    """4. Locking Owner A's user row does not block Owner B's notification dispatch."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        user_a, _ = await _seed_outbox_fixture(seed_db, outbox_status="sent")
        user_b, outbox_b = await _seed_outbox_fixture(seed_db, outbox_status="pending")

    holding_a = asyncio.Event()
    release_a = asyncio.Event()
    provider = InMemoryEmailProvider()

    async def hold_owner_a() -> None:
        async with session_factory() as db_a:
            await db_a.execute(
                select(User).where(User.id == user_a.id).with_for_update()
            )
            holding_a.set()
            await release_a.wait()
            await db_a.rollback()

    lock_task = asyncio.create_task(hold_owner_a())
    await holding_a.wait()

    try:
        async with session_factory() as db_b:
            processed = await asyncio.wait_for(
                process_outbox_queue(db_b, email_provider=provider),
                timeout=2.0,
            )
        assert processed == 1
        assert len(provider.sent_challenges) == 1
        assert provider.sent_challenges["scan_alert_0"]["to_email"] == user_b.email

        async with session_factory() as check_db:
            row_b = (
                await check_db.execute(
                    select(NotificationOutbox).where(NotificationOutbox.id == outbox_b.id)
                )
            ).scalar_one()
            assert row_b.status == "sent"
    finally:
        release_a.set()
        await lock_task


@pytest.mark.integration
@pytest.mark.asyncio
async def test_inactive_owner_never_calls_provider_and_cancels_task(
    test_engine: AsyncEngine,
) -> None:
    """5. Inactive owner task is cancelled and redacted without calling provider."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        _, outbox = await _seed_outbox_fixture(seed_db, user_status="suspended")

    provider = InMemoryEmailProvider()
    async with session_factory() as worker_db:
        processed = await process_outbox_queue(worker_db, email_provider=provider)

    assert processed == 0
    assert len(provider.sent_challenges) == 0

    async with session_factory() as check_db:
        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        assert row.status == "cancelled"
        assert row.recipient == "[redacted]"
        assert row.payload == {}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_missing_owner_never_calls_provider(
    test_engine: AsyncEngine,
) -> None:
    """6. Owner hard-deleted before FOR SHARE lock completes: no provider call and safe cleanup."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        user, _ = await _seed_outbox_fixture(seed_db)

    holding_delete = asyncio.Event()
    allow_delete_commit = asyncio.Event()
    provider = InMemoryEmailProvider()

    async def delete_owner_tx() -> None:
        async with session_factory() as del_db:
            locked_user = (
                await del_db.execute(
                    select(User).where(User.id == user.id).with_for_update()
                )
            ).scalar_one()
            holding_delete.set()
            await allow_delete_commit.wait()
            await del_db.delete(locked_user)
            await del_db.commit()

    del_task = asyncio.create_task(delete_owner_tx())
    await holding_delete.wait()

    async def run_worker() -> int:
        async with session_factory() as worker_db:
            return await process_outbox_queue(worker_db, email_provider=provider)

    worker_task = asyncio.create_task(run_worker())
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(asyncio.shield(worker_task), timeout=0.2)

    allow_delete_commit.set()
    await del_task
    processed = await worker_task

    assert processed == 0
    assert len(provider.sent_challenges) == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_cancelled_task_never_dispatched_or_retried(
    test_engine: AsyncEngine,
) -> None:
    """7. Cancelled outbox tasks are terminal and never selected for dispatch or retry."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        _, outbox = await _seed_outbox_fixture(
            seed_db,
            user_status="active",
            outbox_status="cancelled",
            attempts=0,
        )

    provider = InMemoryEmailProvider()
    async with session_factory() as worker_db:
        processed = await process_outbox_queue(worker_db, email_provider=provider)

    assert processed == 0
    assert len(provider.sent_challenges) == 0

    async with session_factory() as check_db:
        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        assert row.status == "cancelled"
        assert row.attempts == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_provider_timeout_schedules_retry_and_releases_locks(
    test_engine: AsyncEngine,
) -> None:
    """8. Provider timeout resets task to pending with backoff and releases user FOR SHARE lock."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        user, outbox = await _seed_outbox_fixture(seed_db, attempts=0, max_attempts=5)

    timeout_provider = AsyncMock(spec=EmailProvider)
    timeout_provider.send_scan_alert_email.side_effect = httpx.TimeoutException(
        "SendGrid timed out"
    )

    before = datetime.now(UTC)
    async with session_factory() as worker_db:
        processed = await process_outbox_queue(worker_db, email_provider=timeout_provider)

    assert processed == 0

    async with session_factory() as check_db:
        # User row lock must be released after worker outcome commit
        locked = (
            await check_db.execute(
                select(User.id).where(User.id == user.id).with_for_update(nowait=True)
            )
        ).scalar_one()
        assert locked == user.id

        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        assert row.status == "pending"
        assert row.attempts == 1
        assert row.next_attempt_at > before + timedelta(seconds=20)
        assert "SendGrid timed out" in (row.last_error or "")
        await check_db.rollback()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_provider_accepts_but_commit_fails_recovers_after_lease(
    test_engine: AsyncEngine,
) -> None:
    """9. If DB commit fails after provider accepts, session rolls back, releases locks, and keeps lease."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        user, outbox = await _seed_outbox_fixture(seed_db)

    provider = InMemoryEmailProvider()

    async with session_factory() as worker_db:
        original_commit = worker_db.commit
        commit_calls = 0

        async def fail_second_commit() -> None:
            nonlocal commit_calls
            commit_calls += 1
            if commit_calls == 2:
                raise OperationalError("simulated connection drop", {}, Exception("lost"))
            await original_commit()

        worker_db.commit = fail_second_commit  # type: ignore[method-assign]
        processed = await process_outbox_queue(worker_db, email_provider=provider)

    # Provider accepted once; DB commit failed so processed count stays 0
    assert processed == 0
    assert len(provider.sent_challenges) == 1

    async with session_factory() as check_db:
        # Lock must be released despite commit failure
        locked = (
            await check_db.execute(
                select(User.id).where(User.id == user.id).with_for_update(nowait=True)
            )
        ).scalar_one()
        assert locked == user.id

        row = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox.id)
            )
        ).scalar_one()
        # Task stays in 'processing' with bounded lease for at-least-once recovery
        assert row.status == "processing"
        assert row.next_attempt_at > datetime.now(UTC)
        await check_db.rollback()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_active_owner_delivery_and_max_attempts_failed_semantics(
    test_engine: AsyncEngine,
) -> None:
    """10. Regression: active delivery marks 'sent'; exhausted retries mark 'failed' (distinct from 'cancelled')."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as seed_db:
        _, outbox_ok = await _seed_outbox_fixture(seed_db, attempts=0, max_attempts=5)
        _, outbox_fail = await _seed_outbox_fixture(seed_db, attempts=4, max_attempts=5)

    ok_provider = InMemoryEmailProvider()
    async with session_factory() as db_ok:
        # Process only first or both via custom providers: first run with ok_provider on outbox_ok only
        await db_ok.execute(
            text("UPDATE notification_outbox SET next_attempt_at = now() + interval '1 hour' WHERE id = :id"),
            {"id": outbox_fail.id},
        )
        await db_ok.commit()
        sent_count = await process_outbox_queue(db_ok, email_provider=ok_provider)
    assert sent_count == 1

    failing_provider = AsyncMock(spec=EmailProvider)
    failing_provider.send_scan_alert_email.return_value = False
    async with session_factory() as db_fail:
        await db_fail.execute(
            text("UPDATE notification_outbox SET next_attempt_at = now() - interval '5 seconds' WHERE id = :id"),
            {"id": outbox_fail.id},
        )
        await db_fail.commit()
        fail_count = await process_outbox_queue(db_fail, email_provider=failing_provider)
    assert fail_count == 0

    async with session_factory() as check_db:
        row_ok = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox_ok.id)
            )
        ).scalar_one()
        row_fail = (
            await check_db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox_fail.id)
            )
        ).scalar_one()
        assert row_ok.status == "sent"
        assert row_ok.sent_at is not None
        assert row_fail.status == "failed"
        assert row_fail.attempts == 5

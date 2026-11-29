"""Phase 6B PostgreSQL schema & migration 016 verification tests (furever_test)."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import AccountDeletionAudit, User
from app.modules.email.provider import InMemoryEmailProvider
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import NotificationOutbox
from app.modules.notifications.services import process_outbox_queue
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag


@pytest.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Provide an AsyncSession bound to the isolated furever_test engine."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


@pytest.mark.integration
@pytest.mark.asyncio
async def test_alembic_revision_is_016_and_user_lifecycle_columns_exist(
    db_session: AsyncSession,
) -> None:
    """Verify migration 016 is applied and users lifecycle columns are nullable TIMESTAMPTZ."""
    rev = (
        await db_session.execute(text("SELECT version_num FROM alembic_version"))
    ).scalar_one()
    assert int(rev) >= 16

    cols_res = await db_session.execute(
        text(
            "SELECT column_name, data_type, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'users' "
            "AND column_name IN ('deletion_requested_at', 'scheduled_purge_at', 'deleted_at') "
            "ORDER BY column_name"
        )
    )
    cols = {row[0]: (row[1], row[2]) for row in cols_res.fetchall()}
    assert cols == {
        "deleted_at": ("timestamp with time zone", "YES"),
        "deletion_requested_at": ("timestamp with time zone", "YES"),
        "scheduled_purge_at": ("timestamp with time zone", "YES"),
    }


@pytest.mark.integration
@pytest.mark.asyncio
async def test_user_lifecycle_fields_and_statuses_compatible(
    db_session: AsyncSession,
) -> None:
    """Existing/new users work with NULL timestamps and pending_deletion/deleted statuses."""
    u_active = User(
        id=uuid.uuid4(),
        email=f"active_{uuid.uuid4().hex[:8]}@example.com",
        status="active",
    )
    now = datetime.now(UTC)
    u_pending_del = User(
        id=uuid.uuid4(),
        email=f"pendel_{uuid.uuid4().hex[:8]}@example.com",
        status="pending_deletion",
        deletion_requested_at=now,
        scheduled_purge_at=now + timedelta(days=30),
    )
    u_deleted = User(
        id=uuid.uuid4(),
        email=f"deleted_{uuid.uuid4().hex[:8]}@example.com",
        status="deleted",
        deletion_requested_at=now - timedelta(days=30),
        scheduled_purge_at=now,
        deleted_at=now,
    )
    db_session.add_all([u_active, u_pending_del, u_deleted])
    await db_session.commit()

    fetched = (
        await db_session.execute(select(User).where(User.id == u_active.id))
    ).scalar_one()
    assert fetched.deletion_requested_at is None
    assert fetched.scheduled_purge_at is None
    assert fetched.deleted_at is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_account_deletion_audits_indexes_and_fk_restrict(
    db_session: AsyncSession,
) -> None:
    """Verify indexes, ON DELETE RESTRICT foreign key, and ORM mapping."""
    idx_res = await db_session.execute(
        text(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = 'account_deletion_audits'"
        )
    )
    indexes = {row[0]: row[1] for row in idx_res.fetchall()}
    assert "ix_account_deletion_audits_user_id" in indexes
    assert "ix_account_deletion_audits_pending_purge" in indexes
    assert "uq_account_deletion_audits_one_pending_per_user" in indexes
    assert "WHERE ((status)::text = 'pending'::text)" in indexes["ix_account_deletion_audits_pending_purge"]

    user = User(
        id=uuid.uuid4(),
        email=f"restrict_{uuid.uuid4().hex[:8]}@example.com",
        status="active",
    )
    db_session.add(user)
    await db_session.flush()

    now = datetime.now(UTC)
    audit = AccountDeletionAudit(
        id=uuid.uuid4(),
        user_id=user.id,
        status="pending",
        requested_at=now,
        scheduled_purge_at=now + timedelta(days=14),
    )
    db_session.add(audit)
    await db_session.commit()

    user_id = user.id
    audit_id = audit.id

    # Relationship check
    db_session.expire_all()
    loaded_user = (
        await db_session.execute(select(User).where(User.id == user_id))
    ).scalar_one()
    assert len(loaded_user.account_deletion_audits) == 1
    assert loaded_user.account_deletion_audits[0].id == audit_id

    # Deleting referenced user must be restricted by ON DELETE RESTRICT
    with pytest.raises(IntegrityError):
        await db_session.execute(
            text("DELETE FROM users WHERE id = :uid"),
            {"uid": user_id},
        )
    await db_session.rollback()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_multiple_audit_records_allowed_across_cancellations(
    db_session: AsyncSession,
) -> None:
    """A user can have multiple historical cancelled audits plus one active pending/finalized audit."""
    user = User(
        id=uuid.uuid4(),
        email=f"multi_{uuid.uuid4().hex[:8]}@example.com",
        status="active",
    )
    db_session.add(user)
    await db_session.flush()

    now = datetime.now(UTC)
    a1 = AccountDeletionAudit(
        id=uuid.uuid4(),
        user_id=user.id,
        status="cancelled",
        requested_at=now - timedelta(days=10),
        scheduled_purge_at=now + timedelta(days=20),
        cancelled_at=now - timedelta(days=9),
    )
    a2 = AccountDeletionAudit(
        id=uuid.uuid4(),
        user_id=user.id,
        status="cancelled",
        requested_at=now - timedelta(days=5),
        scheduled_purge_at=now + timedelta(days=25),
        cancelled_at=now - timedelta(days=4),
    )
    a3 = AccountDeletionAudit(
        id=uuid.uuid4(),
        user_id=user.id,
        status="pending",
        requested_at=now,
        scheduled_purge_at=now + timedelta(days=30),
    )
    db_session.add_all([a1, a2, a3])
    await db_session.commit()

    rows = (
        await db_session.execute(
            select(AccountDeletionAudit).where(AccountDeletionAudit.user_id == user.id)
        )
    ).scalars().all()
    assert len(rows) == 3

    # Second simultaneous pending request for the same user must be rejected
    dup_pending = AccountDeletionAudit(
        id=uuid.uuid4(),
        user_id=user.id,
        status="pending",
        requested_at=now,
        scheduled_purge_at=now + timedelta(days=30),
    )
    db_session.add(dup_pending)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_invalid_audit_lifecycle_states_rejected_by_constraints(
    db_session: AsyncSession,
) -> None:
    """Database CHECK constraints reject contradictory statuses and timestamps."""
    user = User(
        id=uuid.uuid4(),
        email=f"ck_{uuid.uuid4().hex[:8]}@example.com",
        status="active",
    )
    db_session.add(user)
    await db_session.commit()

    now = datetime.now(UTC)
    invalid_cases = [
        # Invalid status value
        AccountDeletionAudit(
            id=uuid.uuid4(),
            user_id=user.id,
            status="unknown",
            requested_at=now,
            scheduled_purge_at=now + timedelta(days=7),
        ),
        # Pending with cancelled_at set
        AccountDeletionAudit(
            id=uuid.uuid4(),
            user_id=user.id,
            status="pending",
            requested_at=now,
            scheduled_purge_at=now + timedelta(days=7),
            cancelled_at=now,
        ),
        # Cancelled without cancelled_at
        AccountDeletionAudit(
            id=uuid.uuid4(),
            user_id=user.id,
            status="cancelled",
            requested_at=now,
            scheduled_purge_at=now + timedelta(days=7),
            cancelled_at=None,
        ),
        # Finalized without finalized_at
        AccountDeletionAudit(
            id=uuid.uuid4(),
            user_id=user.id,
            status="finalized",
            requested_at=now,
            scheduled_purge_at=now + timedelta(days=7),
            finalized_at=None,
        ),
        # Finalized with cancelled_at also set
        AccountDeletionAudit(
            id=uuid.uuid4(),
            user_id=user.id,
            status="finalized",
            requested_at=now,
            scheduled_purge_at=now + timedelta(days=7),
            cancelled_at=now,
            finalized_at=now,
        ),
        # scheduled_purge_at earlier than requested_at
        AccountDeletionAudit(
            id=uuid.uuid4(),
            user_id=user.id,
            status="pending",
            requested_at=now,
            scheduled_purge_at=now - timedelta(minutes=1),
        ),
    ]

    for invalid in invalid_cases:
        db_session.add(invalid)
        with pytest.raises(IntegrityError):
            await db_session.flush()
        await db_session.rollback()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_outbox_cancelled_state_remains_valid_and_terminal_on_016(
    db_session: AsyncSession,
) -> None:
    """Outbox 'cancelled' status remains valid and is never selected by process_outbox_queue."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        id=uuid.uuid4(),
        email=f"ob_{suffix}@example.com",
        status="active",
    )
    pet = Pet(id=uuid.uuid4(), owner_id=user.id, name="Max", species="dog")
    tag = Tag(
        id=uuid.uuid4(),
        display_serial=f"PL-{suffix.upper()}",
        serial_lookup_hmac=uuid.uuid4().hex + uuid.uuid4().hex,
        state="claimed",
    )
    scan = ScanEvent(id=uuid.uuid4(), tag_id=tag.id, pet_id=pet.id)
    outbox = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=user.id,
        scan_event_id=scan.id,
        tag_id=tag.id,
        notification_type="scan_alert_email",
        recipient="[redacted]",
        payload={},
        status="cancelled",
        next_attempt_at=datetime.now(UTC) - timedelta(seconds=10),
    )
    db_session.add(user)
    await db_session.flush()
    db_session.add_all([pet, tag])
    await db_session.flush()
    db_session.add(scan)
    await db_session.flush()
    db_session.add(outbox)
    await db_session.commit()

    email_prov = InMemoryEmailProvider()
    processed = await process_outbox_queue(db_session, email_provider=email_prov)
    assert processed == 0
    assert len(email_prov.sent_challenges) == 0

"""SQLAlchemy models for auth module."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_whatsapp_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    sms_alerts_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    sms_alerts_enabled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    whatsapp_alerts_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    whatsapp_alerts_enabled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    public_disclosure_acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deletion_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    scheduled_purge_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # Relationships
    refresh_sessions: Mapped[list["RefreshSession"]] = relationship(
        back_populates="user", lazy="selectin"
    )
    consent_records: Mapped[list["ConsentRecord"]] = relationship(
        back_populates="user", lazy="selectin"
    )
    oauth_identities: Mapped[list["OAuthIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )
    password_reset_challenges: Mapped[list["PasswordResetChallenge"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )
    account_deletion_audits: Mapped[list["AccountDeletionAudit"]] = relationship(
        back_populates="user", lazy="selectin"
    )

    __table_args__ = (
        # Case-insensitive unique index on email matching migration 002
        Index("uq_users_email_case_insensitive", func.lower(email), unique=True),
    )


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    token_family_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False
    )
    consumer_state: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="active"
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    sid: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )

    user: Mapped["User"] = relationship(back_populates="refresh_sessions")

    __table_args__ = (
        Index("ix_refresh_sessions_token_family", "token_family_id"),
        CheckConstraint(
            "(consumed_at IS NULL AND revoked_at IS NULL) OR "
            "(consumed_at IS NOT NULL AND revoked_at IS NULL) OR "
            "(consumed_at IS NULL AND revoked_at IS NOT NULL)",
            name="ck_refresh_sessions_state",
        ),
    )


class EmailVerificationChallenge(Base):
    __tablename__ = "email_verification_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    destination_hmac: Mapped[str] = mapped_column(String(256), nullable=False)
    otp_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    consumer_state: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="active"
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["User"] = relationship(lazy="selectin")

    __table_args__ = (
        CheckConstraint(
            "consumer_state IN ('active', 'consumed', 'revoked')",
            name="ck_challenge_state",
        ),
        CheckConstraint(
            "(consumer_state = 'active' AND consumed_at IS NULL AND revoked_at IS NULL) OR "
            "(consumer_state = 'consumed' AND consumed_at IS NOT NULL AND revoked_at IS NULL) OR "
            "(consumer_state = 'revoked' AND revoked_at IS NOT NULL AND consumed_at IS NULL)",
            name="ck_challenge_state_timestamps",
        ),
    )


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(100), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # 'granted', 'withdrawn'
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)

    user: Mapped["User"] = relationship(back_populates="consent_records")

    __table_args__ = (
        CheckConstraint(
            "decision IN ('granted', 'withdrawn')",
            name="ck_consent_decision",
        ),
        CheckConstraint(
            "policy_version IS NOT NULL",
            name="ck_consent_policy_version",
        ),
    )


class PhoneVerificationChallenge(Base):
    """Phone verification OTP challenge with rate-limiting, attempt tracking, and state isolation."""

    __tablename__ = "phone_verification_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    is_whatsapp_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    consumer_state: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active", nullable=False
    )  # 'active', 'consumed', 'revoked', 'expired'
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["User"] = relationship()

    __table_args__ = (
        Index("ix_phone_challenges_user_state", "user_id", "consumer_state"),
        Index("ix_phone_challenges_phone_created", "phone_number", "created_at"),
        CheckConstraint(
            "consumer_state IN ('active', 'consumed', 'revoked', 'expired')",
            name="ck_phone_challenge_state",
        ),
    )


class OAuthIdentity(Base):
    """External OAuth identity linked to a Furever user account."""

    __tablename__ = "oauth_identities"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_verified: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="oauth_identities")

    __table_args__ = (
        UniqueConstraint("provider", "provider_subject", name="uq_oauth_identities_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_oauth_identities_user_provider"),
    )


class PasswordResetChallenge(Base):
    """Password reset token challenge with single-use, rate-limiting, and state isolation."""

    __tablename__ = "password_reset_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    consumer_state: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active", nullable=False
    )  # 'active', 'consumed', 'revoked', 'expired'
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="password_reset_challenges")

    __table_args__ = (
        Index("ix_password_reset_user_state", "user_id", "consumer_state"),
        CheckConstraint(
            "consumer_state IN ('active', 'consumed', 'revoked', 'expired')",
            name="ck_password_reset_challenge_state",
        ),
    )


class AccountDeletionAudit(Base):
    """Pseudonymous audit ledger for staged account deletion requests.

    Supports multiple requests per user over an account's lifetime (e.g., if
    an earlier request was cancelled) while preventing concurrent pending requests
    and preserving audit history via ON DELETE RESTRICT.
    """

    __tablename__ = "account_deletion_audits"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )  # 'pending', 'cancelled', 'finalized'
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    scheduled_purge_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finalized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="account_deletion_audits")

    __table_args__ = (
        Index("ix_account_deletion_audits_user_id", "user_id"),
        Index(
            "ix_account_deletion_audits_pending_purge",
            "scheduled_purge_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "uq_account_deletion_audits_one_pending_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        CheckConstraint(
            "status IN ('pending', 'cancelled', 'finalized')",
            name="ck_account_deletion_audits_status",
        ),
        CheckConstraint(
            "(status = 'pending' AND cancelled_at IS NULL AND finalized_at IS NULL) OR "
            "(status = 'cancelled' AND cancelled_at IS NOT NULL AND finalized_at IS NULL) OR "
            "(status = 'finalized' AND finalized_at IS NOT NULL AND cancelled_at IS NULL)",
            name="ck_account_deletion_audits_lifecycle_timestamps",
        ),
        CheckConstraint(
            "scheduled_purge_at >= requested_at",
            name="ck_account_deletion_audits_schedule_after_request",
        ),
    )


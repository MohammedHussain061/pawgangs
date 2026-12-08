"""Pydantic schemas for auth module."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

COMMON_WEAK_PASSWORDS: set[str] = {
    "password12345",
    "password123456",
    "password1234567",
    "password12345678",
    "123456789012",
    "12345678901234",
    "123456789012345",
    "1234567890123456",
    "qwertyuiop123",
    "qwertyuiop12345",
    "qwerty123456",
    "furrever12345",
    "furrever123456",
    "furrever1234567",
    "pawgangs1234567",
    "administrator1",
    "administrator12",
    "admin12345678",
    "welcome123456",
    "welcome12345678",
    "changeme12345",
    "letmein123456",
}


def _validate_new_password(v: str) -> str:
    """Reject whitespace, common weak passwords, or overly repetitive passwords without mandating character classes."""
    if any(ch.isspace() for ch in v):
        raise ValueError(
            "Password must contain 15–128 characters and cannot contain spaces or whitespace characters."
        )
    if v.lower() in COMMON_WEAK_PASSWORDS:
        raise ValueError("Password is too common or easily guessable")
    if len(set(v)) < 4:
        raise ValueError("Password is too simple or repetitive")
    return v


class RegisterRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=15, max_length=128)]
    is_adult_confirmed: bool
    consent_version: str

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        return _validate_new_password(v)

    @field_validator("is_adult_confirmed")
    @classmethod
    def validate_adult(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Adult confirmation is required")
        return v

    @field_validator("consent_version")
    @classmethod
    def validate_consent_version(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Consent version is required")
        return v.strip()


class RegisterResponse(BaseModel):
    email: str
    status: str = "pending"
    message: str = "Registration successful. Please check your email to verify your account."


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class WebLoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]
    remember_me: bool = False


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900  # 15 minutes


class EmailVerificationRequest(BaseModel):
    challenge_id: str
    otp: Annotated[str, Field(min_length=6, max_length=6, pattern=r"^\d{6}$")]



class EmailVerificationResponse(BaseModel):
    activated: bool
    message: str


class EmailChallengeRequest(BaseModel):
    email: EmailStr


class EmailChallengeResponse(BaseModel):
    message: str = "If an account exists, a verification email will be sent."


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    sid: uuid.UUID


class UserStatusResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    status: str
    email_verified_at: datetime | None
    phone_number: str | None = None
    phone_verified_at: datetime | None = None
    is_whatsapp_enabled: bool = True
    sms_alerts_enabled: bool = False
    sms_alerts_enabled_at: datetime | None = None
    whatsapp_alerts_enabled: bool = False
    whatsapp_alerts_enabled_at: datetime | None = None
    public_disclosure_acknowledged_at: datetime | None = None
    is_adult_confirmed: bool
    consent_version: str
    created_at: datetime
    has_password: bool = True
    linked_providers: list[str] = Field(default_factory=list)


class UpdateAccountSettingsRequest(BaseModel):
    is_whatsapp_enabled: bool | None = Field(
        default=None,
        description="Toggle whether WhatsApp contact is enabled for finder notifications",
    )
    sms_alerts_enabled: bool | None = Field(
        default=None,
        description="Explicit opt-in to receive automated SMS alerts when tag is scanned. Requires verified phone.",
    )
    whatsapp_alerts_enabled: bool | None = Field(
        default=None,
        description="Explicit opt-in to receive automated WhatsApp alerts when tag is scanned. Requires verified WhatsApp-capable phone.",
    )


class PhoneChallengeRequest(BaseModel):
    phone_number: str = Field(
        description="E.164 phone number including international country code (e.g. +919876543210 or +15551234567)"
    )
    is_whatsapp_enabled: bool = Field(
        default=True,
        description="Owner confirmation that this phone number is WhatsApp-enabled for finder contact",
    )


class PhoneChallengeResponse(BaseModel):
    challenge_id: uuid.UUID
    masked_phone: str
    cooldown_seconds: int = 60
    expires_in_seconds: int = 600
    message: str = "Verification OTP sent successfully."


class PhoneVerifyRequest(BaseModel):
    challenge_id: uuid.UUID
    otp_code: Annotated[str, Field(min_length=6, max_length=6, pattern=r"^\d{6}$")]


class PhoneVerifyResponse(BaseModel):
    verified: bool
    phone_number: str
    is_whatsapp_enabled: bool
    message: str = "Phone number successfully verified and set as primary recovery contact."


class PhoneResendRequest(BaseModel):
    challenge_id: uuid.UUID


class GoogleOAuthExchangeRequest(BaseModel):
    code: str = Field(description="Authorization code from Google")
    code_verifier: str = Field(description="PKCE code verifier")
    state: str = Field(description="OAuth state for CSRF and replay protection")


class AppleOAuthExchangeRequest(BaseModel):
    code: str = Field(description="Authorization code from Apple")
    state: str = Field(description="OAuth state for CSRF and replay protection")
    id_token: str | None = Field(default=None, description="Optional ID token provided by Apple")
    user: dict[str, Any] | None = Field(default=None, description="Optional user details sent on first authorization")


class OAuthLinkRequest(BaseModel):
    code: str = Field(description="Authorization code from provider")
    state: str = Field(description="OAuth state token")
    code_verifier: str | None = Field(default=None, description="PKCE code verifier for Google")
    password: str = Field(min_length=1, max_length=128, description="Current password for re-authentication")


class OAuthLinkResponse(BaseModel):
    provider: str
    status: str = "linked"
    message: str = "OAuth account successfully linked."


class OAuthIdentityResponse(BaseModel):
    provider: str
    email: str | None = None
    created_at: datetime | None = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(description="Account email address")


class ForgotPasswordResponse(BaseModel):
    message: str = (
        "If an eligible account exists, password reset instructions will be sent to its registered email address."
    )


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, description="Cryptographic password reset token")
    new_password: str = Field(
        min_length=15,
        max_length=128,
        description="New password (minimum 15 characters)",
    )
    confirm_password: str = Field(
        min_length=15,
        max_length=128,
        description="Confirmation of new password",
    )

    @field_validator("new_password")
    @classmethod
    def validate_password_complexity(cls, v: str) -> str:
        return _validate_new_password(v)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "ResetPasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class ResetPasswordResponse(BaseModel):
    message: str = "Password has been reset successfully. Please log in with your new password."


class VerifyPasswordResetOtpRequest(BaseModel):
    email: EmailStr = Field(description="Account email address")
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$", description="6-digit OTP code")


class VerifyPasswordResetOtpResponse(BaseModel):
    valid: bool = True
    message: str = "Password reset code verified."


class ResetPasswordOtpRequest(BaseModel):
    email: EmailStr = Field(description="Account email address")
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$", description="6-digit OTP code")
    new_password: str = Field(
        min_length=15,
        max_length=128,
        description="New password (minimum 15 characters)",
    )
    confirm_password: str = Field(
        min_length=15,
        max_length=128,
        description="Confirmation of new password",
    )

    @field_validator("new_password")
    @classmethod
    def validate_password_complexity(cls, v: str) -> str:
        return _validate_new_password(v)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "ResetPasswordOtpRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(
        min_length=1,
        max_length=128,
        description="Current account password",
    )
    new_password: str = Field(
        min_length=15,
        max_length=128,
        description="New password (minimum 15 characters)",
    )
    confirm_password: str = Field(
        min_length=15,
        max_length=128,
        description="Confirmation of new password",
    )

    @field_validator("new_password")
    @classmethod
    def validate_password_complexity(cls, v: str) -> str:
        return _validate_new_password(v)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "ChangePasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class ChangePasswordResponse(BaseModel):
    message: str = "Password updated successfully. Other active sessions have been logged out."


class GoogleCredentialRequest(BaseModel):
    credential: Annotated[str, Field(min_length=10, description="Google Identity Services ID token")]
    nonce: str | None = Field(default=None, description="Optional OIDC nonce")
    is_adult_confirmed: bool = False
    consent_version: str | None = None


class OAuthUnlinkResponse(BaseModel):
    provider: str
    status: str = "unlinked"
    message: str


class LogoutAllSessionsResponse(BaseModel):
    status: str = "logged_out_all"
    revoked_count: int
    message: str = "All active sessions have been revoked. Please sign in again."



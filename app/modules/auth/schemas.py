"""Pydantic schemas for auth module."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=12, max_length=128)]
    is_adult_confirmed: bool
    consent_version: str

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
    password: Annotated[str, Field(min_length=12, max_length=128)]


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
    is_adult_confirmed: bool
    consent_version: str
    created_at: datetime
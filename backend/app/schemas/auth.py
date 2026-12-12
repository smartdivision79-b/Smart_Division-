"""Authentication request and response schemas."""

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import UserStatus

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    """Trim, lowercase, and validate basic email structure."""
    cleaned = value.strip().lower()
    if not EMAIL_REGEX.match(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


class RegisterRequest(BaseModel):
    """Account registration payload."""

    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be blank.")
        return cleaned


class LoginRequest(BaseModel):
    """Account sign-in payload."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_email(value)


class UserRead(BaseModel):
    """Public user profile representation (never exposes password hash)."""

    id: str
    email: str
    display_name: str
    status: UserStatus
    created_at: datetime


class TokenResponse(BaseModel):
    """Bearer access token paired with authenticated user info."""

    access_token: str
    token_type: str = "bearer"
    user: UserRead

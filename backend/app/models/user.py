"""User and organization models."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.enums import OrganizationType, UserStatus


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class User(SQLModel, table=True):
    """Registered user account."""

    __tablename__ = "users"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    email: str = Field(unique=True, index=True, max_length=320)
    password_hash: str = Field(max_length=512)
    display_name: str = Field(max_length=120)
    preferred_language: str = Field(default="en", max_length=16)
    status: UserStatus = Field(default=UserStatus.ACTIVE, max_length=32)
    created_at: datetime = Field(default_factory=utc_now)


class Organization(SQLModel, table=True):
    """Optional organization or professional team workspace."""

    __tablename__ = "organizations"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    name: str = Field(max_length=200)
    type: OrganizationType = Field(default=OrganizationType.OTHER, max_length=40)
    created_at: datetime = Field(default_factory=utc_now)


class OrganizationMember(SQLModel, table=True):
    """Membership linking a user to an organization."""

    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_member"),)

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    organization_id: str = Field(foreign_key="organizations.id", index=True, max_length=36)
    user_id: str = Field(foreign_key="users.id", index=True, max_length=36)
    role: str = Field(default="member", max_length=40)
    created_at: datetime = Field(default_factory=utc_now)

"""Sign-up, team and invitation shapes (frontend/src/types/domain.ts)."""

import uuid
from typing import Literal

from pydantic import Field, field_validator

from app.db.enums import UserRole
from app.schemas.common import OMIT_IF_NONE, CamelModel, OptionalText, RequiredText, UtcDateTime


class SignupIn(CamelModel):
    business_name: RequiredText = Field(max_length=120)
    name: RequiredText = Field(max_length=120)
    email: str = Field(max_length=320)
    phone: OptionalText = Field(default=None, max_length=32)
    password: str = Field(max_length=1024)


class EmailIn(CamelModel):
    email: str = Field(max_length=320)


class TokenIn(CamelModel):
    token: str = Field(min_length=10, max_length=200)


class ResetPasswordIn(CamelModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=1024)


class MessageOut(CamelModel):
    message: str


class TeamMemberOut(CamelModel):
    id: uuid.UUID  # membership id
    user_id: uuid.UUID
    name: str
    email: str
    role: UserRole
    staff_id: uuid.UUID | None = Field(**OMIT_IF_NONE)
    active: bool
    last_login_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    is_you: bool


class InvitationOut(CamelModel):
    id: uuid.UUID
    email: str
    name: str | None = Field(**OMIT_IF_NONE)
    role: UserRole
    staff_id: uuid.UUID | None = Field(**OMIT_IF_NONE)
    expires_at: UtcDateTime
    expired: bool
    sent_at: UtcDateTime
    created_at: UtcDateTime


class TeamOut(CamelModel):
    members: list[TeamMemberOut]
    invitations: list[InvitationOut]


class InviteIn(CamelModel):
    email: str = Field(max_length=320)
    role: Literal[UserRole.RECEPTIONIST, UserRole.STAFF]
    staff_id: uuid.UUID | None = None
    name: OptionalText = Field(default=None, max_length=120)


class InvitationPreviewOut(CamelModel):
    business_name: str
    role: UserRole
    email: str
    name: str | None = Field(**OMIT_IF_NONE)
    invited_by: str | None = Field(**OMIT_IF_NONE)
    # True when this email already has a VoxDesk login (they confirm with that password).
    has_account: bool


class AcceptInviteIn(CamelModel):
    name: OptionalText = Field(default=None, max_length=120)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("password")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Enter a password.")
        return v

from datetime import datetime
from typing import Literal
from uuid import UUID

from ninja import Schema
from pydantic import EmailStr, Field


class CsrfOut(Schema):
    csrf_token: str


class RegisterIn(Schema):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    role: Literal["programmer", "client"]
    preferred_language: Literal["ar", "en"] = "ar"
    turnstile_token: str | None = None


class LoginIn(Schema):
    email: EmailStr
    password: str = Field(max_length=128)
    turnstile_token: str | None = None


class MeOut(Schema):
    id: UUID
    email: str
    full_name: str
    phone: str
    preferred_language: str
    roles: list[str]
    email_verified: bool
    date_joined: datetime

    @staticmethod
    def resolve_email_verified(obj) -> bool:
        return obj.email_verified_at is not None

    @staticmethod
    def resolve_date_joined(obj) -> datetime:
        return obj.created_at


class MeUpdateIn(Schema):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=32)
    preferred_language: Literal["ar", "en"] | None = None


class PasswordChangeIn(Schema):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class AddRoleIn(Schema):
    role: Literal["programmer", "client"]


class AdminUserOut(MeOut):
    is_active: bool


class AdminRolesIn(Schema):
    is_reviewer: bool | None = None
    is_active: bool | None = None


class TokenIn(Schema):
    token: str = Field(max_length=500)


class EmailIn(Schema):
    email: EmailStr
    turnstile_token: str | None = None


class PasswordResetConfirmIn(Schema):
    uid: str = Field(max_length=100)
    token: str = Field(max_length=100)
    new_password: str = Field(min_length=10, max_length=128)

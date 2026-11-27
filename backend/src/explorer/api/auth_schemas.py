"""Dạng dữ liệu vào/ra của API đăng nhập, hồ sơ, lời mời và quản trị thành viên."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["admin", "developer"]
RepoRole = Literal["viewer", "maintainer"]
AccessMode = Literal["tenant", "manual"]  # "github" đặt được khi làm cách C


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    job_title: str | None
    role: str
    tenant_id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    plan: str  # gói của workspace, xem core.plans
    has_password: bool
    github_login: str | None
    google_email: str | None
    # session: đăng nhập thật; test-account: không có cookie, chạy dưới tài khoản test.
    auth: Literal["session", "test-account"]


class RegisterIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    remember: bool = True


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=200)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class SessionOut(_Out):
    id: uuid.UUID
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    current: bool = False


class InviteCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: Role = "developer"
    name: str = Field(default="", max_length=200)
    job_title: str | None = Field(default=None, max_length=200)


class InviteOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    status: Literal["pending", "accepted", "revoked", "expired"]
    created_at: datetime
    expires_at: datetime
    invited_by: uuid.UUID | None


class InviteCreated(InviteOut):
    # Chỉ trả đúng một lần lúc tạo; DB không lưu link.
    link: str


class InvitePreview(BaseModel):
    email: str
    name: str
    role: str
    tenant_name: str
    expires_at: datetime


class InviteAcceptIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    job_title: str | None
    role: str
    is_active: bool
    has_password: bool
    github_login: str | None
    created_at: datetime
    last_login_at: datetime | None


class UserPatch(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class RepoAccessIn(BaseModel):
    role: RepoRole = "viewer"


class RepoAccessOut(_Out):
    user_id: uuid.UUID
    role: str
    source: str
    created_at: datetime


class RepoPatch(BaseModel):
    access_mode: AccessMode

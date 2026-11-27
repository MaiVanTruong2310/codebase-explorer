"""Hoàn tất hồ sơ ở lần đăng nhập đầu bằng GitHub/Google.

Khi tạo tài khoản qua GitHub/Google, hệ thống chỉ biết email đã xác minh và tên hiển thị, và
người dùng chưa tự tay đồng ý điều khoản. Bước còn thiếu (`MeOut.onboarding`):

- `workspace`: tài khoản chưa thuộc workspace nào (đăng ký không qua lời mời, hoặc đã bị gỡ
  khỏi mọi workspace). Người dùng xác nhận họ tên và **tạo workspace đầu tiên** (là owner),
  giống bước "Create an organization" của Supabase.
- `profile`: vào workspace có sẵn qua lời mời; chỉ xác nhận họ tên, chức danh và điều khoản.

Chỉ hỏi những gì nhà cung cấp không cho biết, không thu thêm dữ liệu cá nhân.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from ..store.models import User
from .sessions import now
from .workspaces import create_workspace


class OnboardingError(ValueError):
    """Lỗi người dùng sửa được; thông điệp hiển thị thẳng cho người dùng."""


def accept_terms(user: User) -> None:
    user.terms_accepted_at = now()


def onboarding_step(user: User, *, has_workspace: bool) -> str | None:
    """Bước còn thiếu của tài khoản; None khi không cần làm gì."""
    if user.onboarding:
        return user.onboarding
    return None if has_workspace else "workspace"


def complete_onboarding(db: Session, user: User, *, has_workspace: bool, name: str,
                        job_title: str | None, company_name: str | None,
                        accepted_terms: bool) -> uuid.UUID | None:
    """Ghi hồ sơ, tạo workspace (bước `workspace`) và xoá cờ onboarding. Trả id workspace vừa
    tạo để phiên chuyển sang đó; None nếu không tạo."""
    step = onboarding_step(user, has_workspace=has_workspace)
    if step is None:
        raise OnboardingError("tài khoản đã hoàn tất hồ sơ")
    if not accepted_terms:
        raise OnboardingError("cần đồng ý Điều khoản dịch vụ và Chính sách bảo mật")
    clean_name = name.strip()
    if not clean_name:
        raise OnboardingError("thiếu họ tên")

    created: uuid.UUID | None = None
    if step == "workspace":
        company = (company_name or "").strip()
        if len(company) < 2:
            raise OnboardingError("tên workspace cần ít nhất 2 ký tự")
        created = create_workspace(db, user, company).tenant.id

    user.name = clean_name[:200]
    user.job_title = (job_title or "").strip()[:200] or None
    accept_terms(user)
    user.onboarding = None
    db.flush()
    return created

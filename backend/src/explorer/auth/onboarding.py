"""Kiểm tra hồ sơ còn thiếu và trang hoàn tất hồ sơ (/welcome).

Mỗi lần nạp hồ sơ (`GET /api/me`, sau mọi kiểu đăng nhập: mật khẩu, GitHub, Google, lời
mời), `profile_gaps` kiểm tra dữ liệu thật của tài khoản. Còn thiếu mục nào thì `MeOut`
có `onboarding` khác None và giao diện đưa người dùng tới /welcome, cho tới khi đủ.

Mục bắt buộc (`ProfileGap`):

- `workspace`: tài khoản chưa thuộc workspace nào đang hoạt động (đăng ký qua GitHub/Google
  không có lời mời, hoặc đã bị gỡ khỏi mọi workspace). Người dùng **tạo workspace đầu tiên**
  (là owner), giống bước "Create an organization" của Supabase.
- `name`: họ tên trống, ngắn hơn 2 ký tự, hoặc chỉ là email (GitHub/Google không có tên).
- `terms`: chưa có thời điểm đồng ý Điều khoản dịch vụ và Chính sách bảo mật
  (`users.terms_accepted_at`), ví dụ tài khoản tạo trước khi hệ thống ghi lại việc đồng ý.

Bước (`MeOut.onboarding`): thiếu workspace là `workspace` (trang hỏi thêm tên workspace);
chỉ thiếu họ tên hoặc điều khoản là `profile`. Chức danh không bắt buộc. Kết quả tính từ dữ
liệu, không từ cờ lưu sẵn, nên tài khoản cũ thiếu thông tin cũng được hỏi lại, và người vừa
được mời vào workspace thì không bị bắt tạo thêm workspace.

Chỉ hỏi những gì cần cho dịch vụ, không thu thêm dữ liệu cá nhân.
"""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy.orm import Session

from ..store.models import User
from .sessions import now
from .workspaces import create_workspace

ProfileGap = Literal["workspace", "name", "terms"]
NAME_MIN_LEN = 2


class OnboardingError(ValueError):
    """Lỗi người dùng sửa được; thông điệp hiển thị thẳng cho người dùng."""


def accept_terms(user: User) -> None:
    user.terms_accepted_at = now()


def is_valid_name(name: str, email: str) -> bool:
    """Họ tên dùng được: ít nhất 2 ký tự và không phải chính email."""
    clean = (name or "").strip()
    return len(clean) >= NAME_MIN_LEN and clean.lower() != email.strip().lower()


def profile_gaps(user: User, *, has_workspace: bool) -> list[ProfileGap]:
    """Các mục bắt buộc còn thiếu của tài khoản, theo thứ tự hỏi trên trang /welcome."""
    gaps: list[ProfileGap] = []
    if not has_workspace:
        gaps.append("workspace")
    if not is_valid_name(user.name, user.email):
        gaps.append("name")
    if user.terms_accepted_at is None:
        gaps.append("terms")
    return gaps


def onboarding_step(user: User, *, has_workspace: bool) -> str | None:
    """Bước còn thiếu của tài khoản; None khi hồ sơ đã đủ."""
    gaps = profile_gaps(user, has_workspace=has_workspace)
    if "workspace" in gaps:
        return "workspace"
    return "profile" if gaps else None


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
    if not is_valid_name(clean_name, user.email):
        raise OnboardingError("họ tên cần ít nhất 2 ký tự và không phải là email")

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

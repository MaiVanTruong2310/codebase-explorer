"""Mô hình dữ liệu của core: tenant, người dùng, phiên, lời mời, repo, quyền repo và đồ thị
(node, cạnh, ref). Thiết kế auth: docs/design/auth-and-access.md.

Mọi bảng có `tenant_id`. Bảng đồ thị dùng khóa ghép (tenant_id, repo_id, ...) nên một
cạnh không thể trỏ sang node của repo hay tenant khác.
Không lưu nội dung code, chỉ lưu tên, đường dẫn tương đối và số dòng.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint("plan_cycle IS NULL OR plan_cycle IN ('monthly', 'annual')",
                        name="ck_tenants_plan_cycle"),
        Index("ix_tenants_plan_expires_at", "plan_expires_at",
              postgresql_where=text("plan_expires_at IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    # Gói dịch vụ, xem core.plans. Workspace mới bắt đầu ở Starter.
    plan: Mapped[str] = mapped_column(String(20), default="starter",
                                      server_default="starter")
    # Kỳ hạn gói trả phí (billing/period.py). `plan_expires_at` NULL: không có kỳ hạn.
    # `plan_started_at`: ngày đăng ký gói hiện tại, giữ nguyên qua các lần gia hạn.
    plan_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plan_cycle: Mapped[str | None] = mapped_column(String(10))
    plan_seats: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


# Vai trò trong một workspace (bảng memberships), theo mô hình tổ chức của Supabase:
# owner: toàn quyền, gồm gói dịch vụ và quản lý owner khác; admin: quản lý thành viên (trừ
# owner), lời mời, repo và cài đặt workspace; developer: xem repo theo quyền; read_only: chỉ xem.
ROLES = ("owner", "admin", "developer", "read_only")
INVITE_ROLES = ("admin", "developer", "read_only")  # owner chỉ được trao khi đã là thành viên
REPO_ROLES = ("viewer", "maintainer")
# tenant: mọi thành viên thấy; manual: admin và người có dòng repo_access;
# github: theo quyền trên GitHub (cách C, chưa làm; hiện chỉ admin thấy).
ACCESS_MODES = ("tenant", "manual", "github")
ACCESS_SOURCES = ("manual", "github")
# workspace: vừa tạo workspace mới, cần đặt tên workspace, họ tên và đồng ý điều khoản;
# profile: vào workspace có sẵn qua lời mời, chỉ cần họ tên và đồng ý điều khoản.
ONBOARDING_STEPS = ("workspace", "profile")
# personal: tự đăng ký, nhiều workspace. managed: tài khoản do công ty Enterprise cấp, bị khoá
# vào đúng một công ty (`users.managed_tenant_id`), xem docs/design/enterprise-plan.md.
ACCOUNT_KINDS = ("personal", "managed")
LEAD_TOPICS = ("enterprise", "teams", "support", "security")
LEAD_STATUSES = ("new", "contacted", "closed")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    """Tài khoản người dùng, không gắn với workspace nào; quan hệ với workspace nằm ở
    `memberships`. Email luôn lưu dạng chữ thường; index unique trên lower(email) chặn trùng."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"onboarding IS NULL OR {_in('onboarding', ONBOARDING_STEPS)}",
                        name="ck_users_onboarding"),
        CheckConstraint(_in("account_kind", ACCOUNT_KINDS), name="ck_users_account_kind"),
        # Tài khoản managed luôn thuộc một công ty; tài khoản personal thì không.
        CheckConstraint("(account_kind = 'managed') = (managed_tenant_id IS NOT NULL)",
                        name="ck_users_managed_tenant"),
        Index("ix_users_managed_tenant", "managed_tenant_id",
              postgresql_where=text("managed_tenant_id IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    job_title: Mapped[str | None] = mapped_column(String(200))
    # None khi tài khoản chỉ đăng nhập bằng GitHub/Google, hoặc là tài khoản test.
    password_hash: Mapped[str | None] = mapped_column(Text)
    # Khoá cả tài khoản (mọi workspace). Admin workspace chỉ khoá membership, không khoá cột này.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                        onupdate=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Thời điểm người dùng tự tay đồng ý Điều khoản dịch vụ và Chính sách bảo mật.
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Thời điểm chứng minh được quyền sở hữu email: bấm link xác minh, đặt lại mật khẩu qua
    # email, hoặc đăng nhập GitHub/Google bằng chính email đó (nhà cung cấp đã xác minh).
    # None: email chưa xác minh, chưa được dùng để nhận lời mời (auth/email_flow.py).
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Ghi nhận lúc tạo tài khoản qua GitHub/Google (workspace/profile). Không còn quyết định
    # việc hỏi lại: auth/onboarding.py tính các mục còn thiếu từ dữ liệu thật mỗi lần đăng nhập.
    onboarding: Mapped[str | None] = mapped_column(String(16))
    # Tài khoản cá nhân chọn hiện IP đầy đủ ở danh sách phiên của mình; mặc định ẩn. Tài
    # khoản thuộc workspace công ty luôn chỉ thấy phần đuôi IP (auth/login_ips.py).
    show_login_ips: Mapped[bool] = mapped_column(Boolean, default=False,
                                                 server_default=text("false"))
    # Ảnh đại diện tự tải lên (api/routers/me.py): đã giới hạn dung lượng và kiểm tra định
    # dạng. `avatar_data` được tải trì hoãn để không kéo theo ảnh mỗi lần đọc User.
    avatar_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    avatar_type: Mapped[str | None] = mapped_column(String(32))
    avatar_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    account_kind: Mapped[str] = mapped_column(String(16), default="personal",
                                              server_default="personal")
    # Công ty sở hữu tài khoản managed; xoá công ty thì xoá luôn tài khoản của nhân viên (họ
    # không có workspace nào khác để đi).
    managed_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"))
    # Mật khẩu hiện tại là mật khẩu tạm do công ty/Operator cấp: phải đổi trước khi dùng
    # workspace (api/deps.py::get_principal). Quá `temp_password_expires_at` thì không đăng
    # nhập được cho tới khi được cấp lại (auth/managed.py).
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False,
                                                       server_default=text("false"))
    temp_password_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("ux_users_email_lower", func.lower(User.email), unique=True)


class Membership(Base):
    """Một tài khoản thuộc một workspace (tenant) với một vai trò. Mọi quyền trong workspace
    tính theo dòng này của workspace đang chọn, không theo tài khoản.

    `is_active = False`: admin tạm khoá người này trong workspace (giữ lại quyền repo để mở
    khoá sau); tài khoản vẫn dùng được ở workspace khác."""

    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint(_in("role", ROLES), name="ck_memberships_role"),
        Index("ix_memberships_user", "user_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                               primary_key=True)
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class AuthSession(Base):
    """Phiên đăng nhập web. Cookie chứa token gốc; DB chỉ lưu SHA-256 của token.

    `tenant_id` là workspace đang chọn trong phiên này (chuyển workspace thì đổi cột này);
    None khi tài khoản chưa thuộc workspace nào."""

    __tablename__ = "sessions"
    __table_args__ = (
        Index("ix_sessions_user_active", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                   server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Thời điểm phiên qua bước xác thực 2 lớp (đăng nhập có mã, hoặc vừa bật MFA trong phiên
    # này). None: phiên của tài khoản chưa bật MFA, hoặc tạo trước khi có MFA.
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # IP lúc đăng nhập và IP gần nhất của phiên (đã chuẩn hoá, xem auth/login_ips.py). Xoá
    # về None khi phiên quá hạn lưu giữ `login_ip_retention_days`.
    login_ip: Mapped[str | None] = mapped_column(String(45))
    last_ip: Mapped[str | None] = mapped_column(String(45))
    # Lần cuối ghi `login_ips` cho phiên này: IP, workspace và lúc ghi. Chỉ để giới hạn tần
    # suất ghi (auth/login_ips.py::note_access), không hiển thị.
    ip_noted: Mapped[str | None] = mapped_column(String(45))
    ip_noted_tenant_id: Mapped[uuid.UUID | None] = mapped_column()
    ip_noted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginIp(Base):
    """IP một phiên đã dùng khi làm việc trong một workspace công ty (gói Teams/Enterprise).

    Ghi theo workspace, không theo tài khoản: một người làm cho nhiều công ty thì admin công
    ty A chỉ thấy IP lúc người đó mở workspace A. Workspace cá nhân không được ghi ở đây.
    Xoá sau `login_ip_retention_days` ngày không thấy lại (auth/login_ips.py)."""

    __tablename__ = "login_ips"
    __table_args__ = (
        UniqueConstraint("tenant_id", "session_id", "ip", name="uq_login_ips_session_ip"),
        Index("ix_login_ips_tenant_user", "tenant_id", "user_id", "last_seen_at"),
        Index("ix_login_ips_last_seen", "last_seen_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    ip: Mapped[str] = mapped_column(String(45))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                    server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                   server_default=func.now())


# Cách đăng nhập đã qua bước 1 trước khi phải nhập mã xác thực 2 lớp (bảng mfa_challenges).
MFA_METHODS = ("password", "github", "google")


class UserMfa(Base):
    """Xác thực 2 lớp bằng ứng dụng Authenticator (TOTP) của một tài khoản (auth/mfa.py).

    Thuộc tài khoản, không thuộc workspace. Secret được mã hoá AES-GCM (AAD là `user_id`),
    DB không giữ secret gốc. `enabled_at` None là bản thiết lập chưa xác nhận mã đầu tiên,
    hết hạn ở `setup_expires_at`. `last_used_step` là bước thời gian của mã hợp lệ gần nhất,
    để không dùng lại được một mã."""

    __tablename__ = "user_mfa"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                               primary_key=True)
    secret_ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    secret_nonce: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(Integer, default=1)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    setup_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_step: Mapped[int | None] = mapped_column(BigInteger)
    # Đổi thiết bị: secret mới chờ xác nhận (hạn ở `setup_expires_at`); secret cũ vẫn dùng
    # được tới khi mã từ thiết bị mới đúng.
    pending_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    pending_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                        onupdate=func.now())


class MfaRecoveryCode(Base):
    """Mã khôi phục dùng một lần khi mất ứng dụng Authenticator. DB chỉ lưu SHA-256."""

    __tablename__ = "mfa_recovery_codes"
    __table_args__ = (
        UniqueConstraint("user_id", "code_hash", name="uq_mfa_recovery_codes_user_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MfaChallenge(Base):
    """Đăng nhập dở dang: đã qua mật khẩu hoặc GitHub/Google, còn chờ mã xác thực 2 lớp.
    Cookie `cbx_mfa` chứa token gốc; DB chỉ lưu SHA-256. Dùng một lần, sống vài phút, bị huỷ
    sau một số lần nhập sai (auth/mfa.py)."""

    __tablename__ = "mfa_challenges"
    __table_args__ = (
        CheckConstraint(_in("method", MFA_METHODS), name="ck_mfa_challenges_method"),
        Index("ix_mfa_challenges_user", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Workspace sẽ mở khi tạo phiên (GitHub/Google kèm lời mời); None: workspace gần nhất.
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"))
    method: Mapped[str] = mapped_column(String(16))
    remember: Mapped[bool] = mapped_column(Boolean, default=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invite(Base):
    """Lời mời vào tenant. Link chứa token gốc; DB chỉ lưu SHA-256. Gắn với một email."""

    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint(_in("role", INVITE_ROLES), name="ck_invites_role"),
        Index("ux_invites_pending_email", "tenant_id", text("lower(email)"), unique=True,
              postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    job_title: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


EMAIL_TOKEN_PURPOSES = ("verify_email", "reset_password")


class EmailToken(Base):
    """Token trong link gửi qua email (xác minh email, đặt lại mật khẩu). Link chứa token gốc;
    DB chỉ lưu SHA-256. Dùng một lần, có hạn; `email` là địa chỉ lúc gửi, đổi email thì token
    cũ hết hiệu lực."""

    __tablename__ = "email_tokens"
    __table_args__ = (
        CheckConstraint(_in("purpose", EMAIL_TOKEN_PURPOSES), name="ck_email_tokens_purpose"),
        Index("ix_email_tokens_user", "user_id", "purpose"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


PLAN_REQUEST_STATUSES = ("pending", "approved", "rejected", "cancelled")
PLAN_REQUEST_CYCLES = ("monthly", "annual")


class PlanRequest(Base):
    """Yêu cầu nâng gói trả bằng chuyển khoản VietQR (billing/plan_requests.py).

    Owner tạo yêu cầu và chuyển khoản với nội dung `reference`. `tenants.plan` chỉ đổi khi
    Operator đối chiếu sao kê rồi duyệt. Mỗi workspace có tối đa một yêu cầu `pending`.
    `amount_vnd` chốt lúc tạo, đổi bảng giá sau đó không làm đổi số tiền."""

    __tablename__ = "plan_requests"
    __table_args__ = (
        CheckConstraint(_in("status", PLAN_REQUEST_STATUSES), name="ck_plan_requests_status"),
        CheckConstraint(_in("cycle", PLAN_REQUEST_CYCLES), name="ck_plan_requests_cycle"),
        CheckConstraint("amount_vnd > 0 AND seats > 0", name="ck_plan_requests_positive"),
        Index("uq_plan_requests_one_pending", "tenant_id", unique=True,
              postgresql_where=text("status = 'pending'")),
        Index("ix_plan_requests_status", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    from_plan: Mapped[str] = mapped_column(String(20))
    to_plan: Mapped[str] = mapped_column(String(20))
    cycle: Mapped[str] = mapped_column(String(10))
    seats: Mapped[int] = mapped_column(Integer)
    amount_vnd: Mapped[int] = mapped_column(BigInteger)
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="pending",
                                        server_default="pending")
    operator_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Kỳ được cấp khi duyệt (billing/period.py); NULL nếu chưa duyệt.
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def kind(self) -> str:
        """renewal: gia hạn cùng gói; upgrade: lên gói cao hơn."""
        return "renewal" if self.from_plan == self.to_plan else "upgrade"


class ContactLead(Base):
    """Yêu cầu tư vấn gửi từ trang Liên hệ (api/routers/contact.py). Chưa thuộc workspace nào.
    Không lưu IP; chống spam bằng giới hạn tần suất trong bộ nhớ. Operator xử lý ở /ops/leads."""

    __tablename__ = "contact_leads"
    __table_args__ = (
        CheckConstraint(_in("topic", LEAD_TOPICS), name="ck_contact_leads_topic"),
        CheckConstraint(_in("status", LEAD_STATUSES), name="ck_contact_leads_status"),
        Index("ix_contact_leads_status", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    topic: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    company: Mapped[str | None] = mapped_column(String(200))
    size: Mapped[str | None] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="new", server_default="new")
    operator_note: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                        onupdate=func.now())


class TenantContract(Base):
    """Hợp đồng Enterprise của một công ty: hạn mức ghi đè gói (billing/contracts.py). Cột để
    trống (NULL) là dùng hạn mức mặc định của gói. Hợp đồng và hoá đơn nằm ngoài hệ thống;
    đây chỉ là bản ghi để áp hạn mức. `ends_at` chưa tự hạ gói (làm ở giai đoạn E4)."""

    __tablename__ = "tenant_contracts"
    __table_args__ = (
        CheckConstraint("seat_limit IS NULL OR seat_limit >= 1", name="ck_contract_seats"),
        CheckConstraint("repo_limit IS NULL OR repo_limit >= 1", name="ck_contract_repos"),
        CheckConstraint("max_files IS NULL OR max_files >= 1", name="ck_contract_files"),
        CheckConstraint("temp_password_ttl_hours BETWEEN 1 AND 168", name="ck_contract_ttl"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 primary_key=True)
    seat_limit: Mapped[int | None] = mapped_column(Integer)
    repo_limit: Mapped[int | None] = mapped_column(Integer)
    max_files: Mapped[int | None] = mapped_column(Integer)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                server_default=func.now())
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Đã gửi thư nhắc hết hạn (30 ngày, 7 ngày, và khi đã hết hạn) hay chưa; xoá khi gia hạn
    # (billing/contract_reminders.py).
    reminder_30_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_7_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Hạn của mật khẩu tạm khi cấp tài khoản cho nhân viên (giờ).
    temp_password_ttl_hours: Mapped[int] = mapped_column(Integer, default=72,
                                                         server_default=text("72"))
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                        onupdate=func.now())


class TenantDomain(Base):
    """Domain email của công ty: tài khoản managed phải dùng email thuộc domain đã xác minh.
    Một domain chỉ thuộc một công ty. `verified_by`: operator (Operator xác minh với khách) hoặc
    dns (tự động, làm sau)."""

    __tablename__ = "tenant_domains"
    __table_args__ = (
        CheckConstraint("verified_by IN ('operator', 'dns')", name="ck_tenant_domains_by"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 primary_key=True)
    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[str | None] = mapped_column(String(10))
    # Mã để chứng minh sở hữu domain bằng bản ghi TXT (auth/dns_verify.py); chỉ có khi chưa xác
    # minh. Domain chưa xác minh không chiếm chỗ: nhiều công ty có thể cùng thử một domain, chỉ
    # công ty chứng minh được trước mới giữ.
    verify_token: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


Index("ux_tenant_domains_domain", TenantDomain.domain, unique=True,
      postgresql_where=text("verified_at IS NOT NULL"))


class TenantPolicy(Base):
    """Chính sách bảo mật của công ty Enterprise, do admin đặt (api/routers/admin_access.py).
    Dòng không có nghĩa là mặc định: không bắt buộc MFA, phiên theo mặc định của hệ thống."""

    __tablename__ = "tenant_policies"
    __table_args__ = (
        CheckConstraint("session_max_hours IS NULL OR session_max_hours BETWEEN 1 AND 720",
                        name="ck_tenant_policies_session"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 primary_key=True)
    # Thành viên chưa bật xác thực 2 lớp bị chặn dùng workspace cho tới khi bật.
    require_mfa: Mapped[bool] = mapped_column(Boolean, default=False,
                                              server_default=text("false"))
    # Thời gian tối đa của một phiên kể từ lúc đăng nhập (giờ); None: theo mặc định hệ thống.
    session_max_hours: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class AuditEvent(Base):
    """Nhật ký hoạt động: ai làm gì, với ai, lúc nào (auth/audit.py).

    `tenant_id` None là sự kiện của tài khoản (đổi mật khẩu...), không thuộc workspace nào.
    Xoá workspace thì xoá luôn nhật ký của nó. Xoá tài khoản thì giữ dòng, chỉ bỏ liên kết
    (`actor_user_id`/`target_user_id` thành NULL). `details` chỉ chứa giá trị cần để đọc
    nhật ký (vai trò cũ/mới, email được mời, tên repo), không chứa token hay mật khẩu.
    Danh sách `action` nằm ở `auth/audit.py::AuditAction`; DB không ràng buộc để thêm loại
    mới không cần migration."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_tenant", "tenant_id", text("created_at DESC"), text("id DESC")),
        Index("ix_audit_events_target", "target_user_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict,
                                                    server_default=text("'{}'::jsonb"))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class Notification(Base):
    """Thông báo trong console cho một người (notifications/service.py), sinh cùng giao dịch
    với sự kiện nhật ký tương ứng.

    Khác `audit_events`: gắn với người nhận, có trạng thái đã đọc và được xoá dần (giữ 90
    ngày, tối đa 200 dòng mỗi người). `tenant_id` None là thông báo của tài khoản (đổi mật
    khẩu, MFA). Không lưu câu chữ: frontend dựng câu từ `kind` và `params`. `params` chỉ
    chứa giá trị cần hiển thị (vai trò, tên repo, tên người làm), không chứa token, mật
    khẩu, IP hay nội dung code. Danh sách `kind` nằm ở `notifications/service.py`."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user", "user_id", text("created_at DESC"), text("id DESC")),
        Index("ix_notifications_unread", "user_id", postgresql_where=text("read_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict,
                                                   server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlatformSetting(Base):
    """Cài đặt của cả nền tảng, không thuộc workspace nào (ops/maintenance.py). Chỉ Operator
    đổi được, qua API /api/ops. Ví dụ `key = 'maintenance'`."""

    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict,
                                                  server_default=text("'{}'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class UserIdentity(Base):
    """Danh tính bên ngoài (GitHub, Google) gắn với user. Khoá là id cố định của nhà cung
    cấp (id số của GitHub, `sub` của Google), không đổi khi người dùng đổi tên hay email.
    Không lưu token của nhà cung cấp. `login`: username GitHub, hoặc email với Google."""

    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint("user_id", "provider"),
        CheckConstraint(_in("provider", ("github", "google")),
                        name="ck_user_identities_provider"),
    )

    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    provider_user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    login: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Repo(Base):
    __tablename__ = "repos"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        UniqueConstraint("tenant_id", "id"),  # đích của khóa ngoại ghép từ bảng đồ thị
        CheckConstraint(_in("access_mode", ACCESS_MODES), name="ck_repos_access_mode"),
        # Một repo GitHub chỉ thêm một lần trong workspace (kể cả hai request đồng thời).
        Index("ux_repos_tenant_github_repo", "tenant_id", "github_repo_id", unique=True,
              postgresql_where=text("github_repo_id IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    access_mode: Mapped[str] = mapped_column(String(16), default="tenant",
                                             server_default="tenant")
    # Nguồn của repo: thư mục cục bộ (`source_path`) hoặc GitHub công khai (`source_url`,
    # dạng https://github.com/<owner>/<repo>, và `source_ref` là nhánh/tag đã chọn; None là
    # nhánh mặc định). Đúng một trong hai được đặt.
    source_path: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Lúc một lần quét chiếm repo (worker/scan_orchestrator.py::_claim). Có giá trị khi
    # status = 'scanning'; quá STALE_AFTER thì coi là tiến trình quét đã chết và cho chiếm lại.
    scanning_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Đồ thị hiện có được dựng từ commit nào (None nếu thư mục không phải repo git) và bởi
    # phiên bản pipeline nào. Cho biết kết quả truy vấn mô tả mã nguồn ở thời điểm nào.
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    pipeline_version: Mapped[str | None] = mapped_column(String(16))
    # Tóm tắt thay đổi của lần quét gần nhất so với lần trước (worker/scan_changes.py): commit
    # và pipeline của hai bản, số node thêm/sửa/xoá, giới hạn. None trước khi có lần quét lại.
    changes_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Repo GitHub đọc qua GitHub App (kể cả private): installation dùng để xin token khi quét
    # và khi đọc code, và id số của repo trên GitHub. None: repo công khai đọc không token.
    github_installation_id: Mapped[int | None] = mapped_column(BigInteger)
    github_repo_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class GitHubInstallation(Base):
    """Một lần cài GitHub App được gắn vào workspace (docs/design/github-private-repos-plan.md).

    Chỉ gắn sau khi xác minh bằng token của chính người dùng rằng installation thuộc tài khoản
    GitHub của họ (không tin `installation_id` trên URL). Không lưu token nào: token của
    installation được xin lại khi cần và hết hạn sau 1 giờ. Hiện chỉ nhận tài khoản cá nhân
    (`account_type = 'User'`); organization làm sau.
    """

    __tablename__ = "github_installations"
    __table_args__ = (Index("ix_github_installations_installation", "installation_id"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    installation_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger)
    account_login: Mapped[str] = mapped_column(String(100))
    account_type: Mapped[str] = mapped_column(String(20))
    linked_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RepoAccess(Base):
    """Quyền xem repo của một user, dùng khi `repos.access_mode = 'manual'`.

    `source = 'github'` dành cho cách C: đồng bộ từ GitHub chỉ ghi và xoá dòng của nó.
    """

    __tablename__ = "repo_access"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                             ondelete="CASCADE"),
        # Rời workspace (xoá membership) thì mất luôn quyền repo trong workspace đó.
        ForeignKeyConstraint(["tenant_id", "user_id"],
                             ["memberships.tenant_id", "memberships.user_id"],
                             ondelete="CASCADE"),
        CheckConstraint(_in("role", REPO_ROLES), name="ck_repo_access_role"),
        CheckConstraint(_in("source", ACCESS_SOURCES), name="ck_repo_access_source"),
        Index("ix_repo_access_user", "tenant_id", "user_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    source: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MemberGroup(Base):
    """Nhóm thành viên của một workspace Enterprise, để cấp quyền repo cho cả nhóm
    (auth/groups.py). Tên không phân biệt hoa thường trong cùng workspace."""

    __tablename__ = "member_groups"
    __table_args__ = (
        Index("ux_member_groups_name", "tenant_id", text("lower(name)"), unique=True),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class MemberGroupMember(Base):
    """Một thành viên thuộc một nhóm. Rời workspace (xoá membership) thì rời luôn nhóm."""

    __tablename__ = "member_group_members"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "group_id"],
                             ["member_groups.tenant_id", "member_groups.id"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "user_id"],
                             ["memberships.tenant_id", "memberships.user_id"],
                             ondelete="CASCADE"),
        Index("ix_member_group_members_user", "tenant_id", "user_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    group_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class RepoGroupAccess(Base):
    """Quyền xem (và quét lại, với `maintainer`) một repo của cả nhóm, dùng khi
    `repos.access_mode = 'manual'`. Quyền hiệu lực của một người là quyền cao nhất trong
    quyền cấp riêng (`repo_access`) và quyền qua các nhóm của họ."""

    __tablename__ = "repo_group_access"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "group_id"],
                             ["member_groups.tenant_id", "member_groups.id"],
                             ondelete="CASCADE"),
        CheckConstraint(_in("role", REPO_ROLES), name="ck_repo_group_access_role"),
        Index("ix_repo_group_access_group", "tenant_id", "group_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    group_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class Node(Base):
    __tablename__ = "nodes"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                             ondelete="CASCADE"),
        Index("ix_nodes_parent", "tenant_id", "repo_id", "parent_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)  # xem explorer.analysis.graph
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[str | None] = mapped_column(Text)
    qualname: Mapped[str | None] = mapped_column(Text)
    line: Mapped[int | None] = mapped_column(Integer)
    end_line: Mapped[int | None] = mapped_column(Integer)
    has_error: Mapped[bool] = mapped_column(Boolean, default=False)
    # Tên decorator (không kèm đối số), ví dụ ["mcp.tool"]; rỗng với thư mục và file.
    # Bài test của pytest hoặc unittest, tính lúc quét (explorer.analysis.test_detection).
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    decorators: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list,
                                                  server_default="{}")
    # Hash thân node (analysis/fingerprint.py), không phải nội dung code. NULL với thư mục,
    # node MCP, và đồ thị quét trước pipeline 6.
    body_hash: Mapped[str | None] = mapped_column(String(16))


SCAN_CHANGE_KINDS = ("added", "modified", "removed")


class ScanChange(Base):
    """Node thêm, sửa hoặc xoá so với lần quét thành công trước đó của repo
    (worker/scan_changes.py). Mỗi lần quét thành công thay toàn bộ các dòng của repo.

    Không có khoá ngoại tới `nodes`: node đã xoá không còn trong đồ thị. `name`, `path`,
    `line` là của bản mới (thêm, sửa) hoặc bản cũ (xoá)."""

    __tablename__ = "scan_changes"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                             ondelete="CASCADE"),
        CheckConstraint(_in("change", SCAN_CHANGE_KINDS), name="ck_scan_changes_change"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    node_id: Mapped[str] = mapped_column(Text, primary_key=True)
    change: Mapped[str] = mapped_column(String(10))
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    line: Mapped[int | None] = mapped_column(Integer)


class Edge(Base):
    __tablename__ = "edges"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id", "source_id"],
                             ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "repo_id", "target_id"],
                             ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                             ondelete="CASCADE"),
        # Tìm ngược (ai gọi X) cho impact.
        Index("ix_edges_target", "tenant_id", "repo_id", "target_id", "kind"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    target_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # CALLS | IMPORTS | MCP_CALLS | DISPATCHES (xem explorer.analysis.graph)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    confidence: Mapped[str | None] = mapped_column(String(8))  # high | medium | low
    lines: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)


class Ref(Base):
    """Lời gọi ambiguous có quá nhiều ứng viên để vẽ thành cạnh."""

    __tablename__ = "refs"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id", "source_id"],
                             ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                             ondelete="CASCADE"),
        Index("ix_refs_source", "tenant_id", "repo_id", "source_id"),
        Index("ix_refs_candidates", "candidates", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column()
    repo_id: Mapped[uuid.UUID] = mapped_column()
    source_id: Mapped[str] = mapped_column(Text)
    line: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    via: Mapped[str] = mapped_column(String(32))
    candidates: Mapped[list[str]] = mapped_column(ARRAY(Text))


class OpsSession(Base):
    """Phiên đăng nhập khu Operator trên web (ops/operator_auth.py), tách khỏi phiên người
    dùng. Cookie `cbx_ops` chứa token gốc; DB chỉ lưu SHA-256. Chỉ tạo sau khi đã qua mật khẩu
    và mã TOTP. Hết hạn khi quá `expires_at` hoặc không thao tác quá thời gian chờ."""

    __tablename__ = "ops_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    login: Mapped[str] = mapped_column(String(200))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthClient(Base):
    """Client OAuth của MCP connector (connector/oauth_store.py), ví dụ Claude tự đăng ký qua
    Dynamic Client Registration (RFC 7591). Client là public client (không có secret), luôn
    dùng PKCE S256. Không gắn với tenant: tenant gắn ở mã uỷ quyền và token."""

    __tablename__ = "oauth_clients"

    client_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_name: Mapped[str | None] = mapped_column(String(200))
    redirect_uris: Mapped[list[str]] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthCode(Base):
    """Mã uỷ quyền dùng một lần, sống vài phút. DB chỉ lưu SHA-256 của mã."""

    __tablename__ = "oauth_codes"

    code_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    client_id: Mapped[str] = mapped_column(
        ForeignKey("oauth_clients.client_id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(String(200))
    redirect_uri: Mapped[str] = mapped_column(Text)
    code_challenge: Mapped[str] = mapped_column(String(128))
    resource: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Họ token cấp từ mã này; mã bị dùng lại thì thu hồi họ đó (RFC 6749 mục 4.1.2).
    family_id: Mapped[uuid.UUID | None] = mapped_column()


class McpToken(Base):
    """Cặp access/refresh token của MCP connector: của một người trong một workspace.

    DB chỉ lưu SHA-256. Refresh token xoay vòng: mỗi lần refresh thu hồi dòng cũ và tạo dòng
    mới cùng `family_id`; dùng lại refresh token đã thu hồi thì thu hồi cả họ (dấu hiệu bị
    lộ). Quyền thật vẫn kiểm lại ở mỗi request (connector/principal.py)."""

    __tablename__ = "mcp_tokens"
    __table_args__ = (
        Index("ix_mcp_tokens_family", "family_id"),
        Index("ix_mcp_tokens_user", "user_id", "tenant_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column()
    client_id: Mapped[str] = mapped_column(
        ForeignKey("oauth_clients.client_id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(String(200))
    access_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    refresh_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    access_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    refresh_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    # Lúc cấp token đầu tiên của họ (đổi mã lấy token); giữ nguyên qua các lần refresh.
    family_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                        server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

"""Dạng dữ liệu vào/ra của API đăng nhập, hồ sơ, lời mời và quản trị thành viên."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Vai trò trong workspace (store.models.ROLES); lời mời không trao được owner.
WorkspaceRole = Literal["owner", "admin", "developer", "read_only"]
Role = WorkspaceRole
InviteRole = Literal["admin", "developer", "read_only"]


def workspace_role(value: str) -> WorkspaceRole:
    """Vai trò đọc từ DB (memberships.role). DB đã chặn giá trị lạ bằng CHECK; gặp giá trị
    lạ thì báo lỗi thay vì lặng lẽ đổi sang vai trò khác."""
    if value not in get_args(WorkspaceRole):
        raise ValueError(f"vai trò không hợp lệ: {value!r}")
    return cast(WorkspaceRole, value)


def invite_role(value: str) -> InviteRole:
    """Vai trò của lời mời đọc từ DB (invites.role)."""
    if value not in get_args(InviteRole):
        raise ValueError(f"vai trò lời mời không hợp lệ: {value!r}")
    return cast(InviteRole, value)
RepoRole = Literal["viewer", "maintainer"]
AccessMode = Literal["tenant", "manual"]  # "github" đặt được khi làm cách C
OnboardingStep = Literal["workspace", "profile"]  # khớp store.models.ONBOARDING_STEPS
ProfileGap = Literal["workspace", "name", "terms"]  # khớp auth.onboarding.ProfileGap


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MeOut(BaseModel):
    """Tài khoản và workspace đang chọn. `role` và các trường tenant_* là None khi tài khoản
    chưa thuộc workspace nào (khi đó `onboarding` là "workspace")."""

    id: uuid.UUID
    email: str
    name: str
    job_title: str | None
    role: WorkspaceRole | None  # vai trò trong workspace đang chọn
    tenant_id: uuid.UUID | None
    tenant_name: str | None
    tenant_slug: str | None
    plan: str | None  # gói của workspace, xem core.plans
    has_password: bool
    github_login: str | None
    google_email: str | None
    # session: đăng nhập thật; test-account: không có cookie, chạy dưới tài khoản test.
    auth: Literal["session", "test-account"]
    # Bước hoàn tất hồ sơ còn thiếu (auth/onboarding.py); None khi hồ sơ đã đủ.
    onboarding: OnboardingStep | None = None
    # Các mục bắt buộc còn thiếu, để trang /welcome nói rõ cần bổ sung gì.
    profile_missing: list[ProfileGap] = Field(default_factory=list)
    # Email đã xác minh chưa (auth/email_flow.py); chưa thì chưa nhận được lời mời.
    email_verified: bool = False
    # Đã bật xác thực 2 lớp bằng ứng dụng Authenticator chưa (auth/mfa.py).
    mfa_enabled: bool = False
    # Owner/admin phải kết nối GitHub cho workspace đang chọn trước khi dùng Repo & Explorer:
    # máy chủ đã cấu hình GitHub App và workspace chưa có installation nào đọc được repo.
    # Giao diện đưa thẳng tới bước kết nối ngay sau đăng nhập
    # (docs/design/github-private-repos-plan.md).
    github_connect_required: bool = False
    # Đường dẫn ảnh đại diện (kèm số phiên bản để trình duyệt tải lại khi đổi); None: chưa đặt.
    avatar_url: str | None = None
    # Tài khoản do công ty Enterprise cấp (khoá vào một công ty) hay tài khoản cá nhân.
    account_kind: Literal["personal", "managed"] = "personal"
    # Đang dùng mật khẩu tạm: giao diện bắt đổi mật khẩu trước khi dùng workspace.
    must_change_password: bool = False
    # Workspace Enterprise: trạng thái hợp đồng (active, expiring, grace, expired) và hạn; công
    # ty bắt buộc MFA mà tài khoản chưa bật (phải thiết lập trước khi dùng workspace).
    contract_state: Literal["active", "expiring", "grace", "expired"] | None = None
    contract_ends_at: datetime | None = None
    mfa_setup_required: bool = False


class MfaRequiredOut(BaseModel):
    """Đăng nhập đã qua bước 1 nhưng tài khoản bật xác thực 2 lớp: chưa có phiên. Cookie
    `cbx_mfa` giữ bước chờ; giao diện hỏi mã rồi gọi `POST /api/auth/mfa/verify`."""

    mfa_required: Literal[True] = True
    # Thời gian còn lại để nhập mã, giây.
    expires_in: int


class MfaVerifyIn(BaseModel):
    """Đúng một trong hai: mã 6 số từ ứng dụng, hoặc một mã khôi phục."""

    code: str | None = Field(default=None, min_length=1, max_length=20)
    recovery_code: str | None = Field(default=None, min_length=1, max_length=40)

    @model_validator(mode="after")
    def _one_of(self) -> MfaVerifyIn:
        if (self.code is None) == (self.recovery_code is None):
            raise ValueError("cần đúng một trong hai: code hoặc recovery_code")
        return self


class MfaStatusOut(BaseModel):
    enabled: bool
    enabled_at: datetime | None
    recovery_codes_left: int
    # Máy chủ đã cấu hình khoá mã hoá chưa; False thì không bật được MFA.
    available: bool


class MfaSetupIn(BaseModel):
    # Bắt buộc với tài khoản có mật khẩu. Tài khoản chỉ có GitHub/Google: phiên phải mới
    # đăng nhập trong 10 phút.
    password: str | None = Field(default=None, max_length=256)


class MfaSetupOut(BaseModel):
    """Chỉ trả một lần lúc bắt đầu thiết lập; DB chỉ giữ bản mã hoá của secret."""

    secret: str  # khoá nhập tay khi không quét được QR
    otpauth_uri: str
    qr_svg: str  # ảnh QR dạng data:image/svg+xml
    expires_at: datetime


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)


class MfaDisableIn(MfaVerifyIn):
    # Bắt buộc với tài khoản có mật khẩu.
    password: str | None = Field(default=None, max_length=256)


class RecoveryCodesOut(BaseModel):
    """Bộ mã khôi phục mới, chỉ hiện một lần."""

    codes: list[str]


class TokenIn(BaseModel):
    """Token trong link gửi qua email (xác minh email)."""

    token: str = Field(min_length=10, max_length=200)


class ForgotPasswordIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class RegisterIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    # true khi người dùng đã tick ô đồng ý điều khoản; khi đó lưu `terms_accepted_at`.
    accept_terms: bool = False


class OnboardingIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=200)
    # Bắt buộc ở bước `workspace`, bỏ qua ở bước `profile`.
    company_name: str | None = Field(default=None, max_length=200)
    accept_terms: bool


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


class SessionOut(BaseModel):
    """Phiên của chính người gọi. Không dựng từ ORM (`from_attributes`) để IP gốc không lọt
    ra: `ip`/`login_ip` đã qua `auth.login_ips.present` theo `view`."""

    id: uuid.UUID
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    current: bool = False
    ip: str | None = None  # IP gần nhất
    login_ip: str | None = None  # IP lúc đăng nhập


IpView = Literal["full", "hidden", "masked"]  # khớp auth.login_ips.IpView


class LoginIpsOut(BaseModel):
    """IP các phiên của chính người gọi. `view`: full (cá nhân, đang hiện), hidden (cá nhân,
    đang ẩn: ip là None), masked (thuộc workspace công ty: chỉ phần đuôi). `can_toggle`:
    chỉ tài khoản cá nhân đổi được hiện/ẩn."""

    view: IpView
    can_toggle: bool
    retention_days: int
    sessions: list[SessionOut]


class McpGrantOut(BaseModel):
    """Một kết nối MCP (ví dụ Claude) đang có quyền đọc workspace thay người gọi."""

    family_id: uuid.UUID
    client_name: str | None
    workspace_id: uuid.UUID
    workspace_name: str
    scope: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime


class LoginIpsPrefIn(BaseModel):
    show: bool


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    plan: str
    role: WorkspaceRole
    current: bool  # workspace đang chọn trong phiên này


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class WorkspacePatch(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class WorkspaceDelete(BaseModel):
    # Gõ lại đúng tên workspace để xác nhận, như Supabase.
    confirm_name: str = Field(min_length=1, max_length=200)


class InviteCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: InviteRole = "developer"
    name: str = Field(default="", max_length=200)
    job_title: str | None = Field(default=None, max_length=200)


class InviteOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: InviteRole
    status: Literal["pending", "accepted", "revoked", "expired"]
    created_at: datetime
    expires_at: datetime
    invited_by: uuid.UUID | None


class InviteCreated(InviteOut):
    # Chỉ trả đúng một lần lúc tạo; DB không lưu link.
    link: str
    # Đã gửi được email chứa link tới người được mời chưa; False thì admin tự gửi link.
    email_sent: bool = False


class InvitePreview(BaseModel):
    email: str
    name: str
    role: InviteRole
    tenant_name: str
    # Gói của workspace: giao diện nêu rõ chủ nhà thấy gì ở workspace hợp tác (Teams).
    plan: str
    expires_at: datetime
    # Email đã có tài khoản: giao diện mời đăng nhập rồi tham gia, thay vì tạo tài khoản.
    has_account: bool = False


class InviteAcceptIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=256)
    # true khi người dùng đã tick ô đồng ý điều khoản; khi đó lưu `terms_accepted_at`.
    accept_terms: bool = False


class UserOut(BaseModel):
    """Một thành viên của workspace: thông tin tài khoản cộng vai trò và trạng thái trong
    workspace này (`role`, `is_active`, `joined_at` lấy từ membership)."""

    id: uuid.UUID
    email: str
    name: str
    job_title: str | None
    role: WorkspaceRole
    is_active: bool
    has_password: bool
    github_login: str | None
    created_at: datetime
    last_login_at: datetime | None
    joined_at: datetime | None = None
    # Email đã được chứng minh thuộc về người này (auth/email_flow.py). False: có thể là người
    # khác đăng ký bằng email đó; admin nên xem xét trước khi trao quyền cao.
    email_verified: bool = False
    # Tài khoản do công ty Enterprise cấp; `pending_activation`: chưa đổi mật khẩu tạm lần nào
    # (hoặc vừa được cấp lại), `temp_password_expires_at` là hạn của mật khẩu tạm đó.
    account_kind: Literal["personal", "managed"] = "personal"
    pending_activation: bool = False
    temp_password_expires_at: datetime | None = None


class MemberCreate(BaseModel):
    """Admin Enterprise cấp một tài khoản cho nhân viên. `ttl_hours` để trống: dùng hạn mặc
    định của hợp đồng (auth/managed.py: 1 tới 168 giờ)."""

    email: str = Field(min_length=3, max_length=320)
    name: str = Field(default="", max_length=200)
    job_title: str | None = Field(default=None, max_length=200)
    role: InviteRole = "developer"
    ttl_hours: int | None = Field(default=None, ge=1, le=168)


class MemberCredential(BaseModel):
    """Tài khoản vừa cấp kèm mật khẩu tạm. Mật khẩu chỉ trả đúng một lần; DB chỉ lưu hash."""

    user: UserOut
    temp_password: str
    expires_at: datetime


class MemberBulkIn(BaseModel):
    members: list[MemberCreate] = Field(min_length=1, max_length=100)


class MemberBulkRow(BaseModel):
    email: str
    ok: bool
    error: str | None = None
    credential: MemberCredential | None = None


class MemberBulkOut(BaseModel):
    results: list[MemberBulkRow]


class TempPasswordIn(BaseModel):
    ttl_hours: int | None = Field(default=None, ge=1, le=168)


class AuditUserOut(BaseModel):
    """Người thực hiện hoặc người bị tác động. None khi tài khoản đã bị xoá."""

    id: uuid.UUID
    email: str
    name: str


class AuditEventOut(BaseModel):
    id: uuid.UUID
    action: str  # xem auth/audit.py::AuditAction
    created_at: datetime
    actor: AuditUserOut | None
    target: AuditUserOut | None
    details: dict[str, object]
    ip: str | None


class MemberIpOut(BaseModel):
    ip: str
    first_seen_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    session_active: bool


class MemberIpsOut(BaseModel):
    user: AuditUserOut
    role: WorkspaceRole
    is_active: bool
    items: list[MemberIpOut]


class WorkspaceLoginIpsOut(BaseModel):
    """IP thành viên dùng trong workspace công ty, theo từng người. `hidden_owners`: số owner
    không hiện vì người xem là admin (chỉ owner xem IP của owner)."""

    retention_days: int
    members: list[MemberIpsOut]
    hidden_owners: int


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    # id của sự kiện cuối trang, truyền vào `before` để lấy trang sau; None khi hết.
    next_before: uuid.UUID | None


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


class NotificationOut(BaseModel):
    """Một thông báo trong chuông (notifications/service.py). Frontend dựng câu từ `kind` và
    `params`; `tenant_name` None với thông báo của tài khoản."""

    id: uuid.UUID
    kind: str  # xem notifications/service.py::NotificationKind
    created_at: datetime
    read_at: datetime | None
    tenant_id: uuid.UUID | None
    tenant_name: str | None
    params: dict[str, object]


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    # id của thông báo cuối trang, truyền vào `before` để lấy trang sau; None khi hết.
    next_before: uuid.UUID | None
    unread_count: int


class UnreadCountOut(BaseModel):
    unread_count: int

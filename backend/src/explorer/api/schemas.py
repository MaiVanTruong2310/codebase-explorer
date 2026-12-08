"""Dạng dữ liệu vào/ra của API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.plans import BillingCycle, PlanId

Confidence = Literal["high", "medium", "low"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PlanOut(BaseModel):
    """Gói của workspace hiện tại và hạn mức đang áp (xem core.plans)."""

    plan: PlanId
    name: str
    max_repos: int | None  # None: không giới hạn
    max_files: int
    max_depth: int
    features: list[str]  # tính năng phân tích nâng cao được dùng
    repo_count: int
    max_members: int | None = None  # số seat; None: không giới hạn
    seats_used: int = 0  # thành viên (kể cả bị khoá) + lời mời đang chờ
    mcp_enabled: bool = True  # kết nối MCP (Starter không có)
    repo_access: bool = False  # phân quyền theo repo (Teams, Enterprise)
    # Kỳ hạn (billing/period.py). `plan_expires_at` None: gói không có kỳ hạn.
    plan_started_at: datetime | None = None  # ngày đăng ký gói hiện tại
    plan_expires_at: datetime | None = None
    renew_by: datetime | None = None  # hạn chót gia hạn; quá mốc này về Starter
    grace_days: int = 0
    plan_cycle: BillingCycle | None = None
    plan_seats: int | None = None  # số seat đã trả (Teams)
    renewable: bool = False  # gói hiện tại tự gia hạn được bằng chuyển khoản
    workspace_created_at: datetime | None = None


class PlanIn(BaseModel):
    plan: PlanId


class PlanRequestIn(BaseModel):
    """Yêu cầu nâng gói (billing/plan_requests.py). `seats` chỉ dùng cho Teams."""

    plan: PlanId
    cycle: BillingCycle = "monthly"
    seats: int = Field(default=1, ge=1, le=10_000)


class PlanRequestDecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class BillingStatusOut(BaseModel):
    """Đã cấu hình tài khoản nhận tiền chưa (billing/payee.py); chưa thì không tạo được QR."""

    available: bool


class PaymentOut(BaseModel):
    """Thông tin chuyển khoản và ảnh VietQR (data URI SVG) của một yêu cầu đang chờ."""

    bank_bin: str
    bank_name: str
    account_no: str
    account_name: str
    amount_vnd: int
    memo: str  # nội dung chuyển khoản, phải ghi đúng để Operator đối chiếu
    qr_payload: str
    qr_svg: str


class PlanRequestOut(_Out):
    id: uuid.UUID
    from_plan: str
    to_plan: str
    cycle: str
    seats: int
    amount_vnd: int
    reference: str
    status: Literal["pending", "approved", "rejected", "cancelled"]
    operator_note: str | None
    created_at: datetime
    decided_at: datetime | None
    kind: Literal["upgrade", "renewal"] = "upgrade"
    period_start: datetime | None = None  # kỳ được cấp khi duyệt
    period_end: datetime | None = None
    payment: PaymentOut | None = None  # chỉ có khi đang chờ


class OpsPlanRequestOut(PlanRequestOut):
    """Bản cho Operator: thêm workspace và email người yêu cầu để đối chiếu."""

    tenant_id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    tenant_plan: str
    requested_by_email: str | None


class PlanPriceIn(BaseModel):
    """Giá mỗi tháng của một gói (billing/pricing.py). Teams tính mỗi seat."""

    monthly: int = Field(ge=0)
    annual: int = Field(ge=0)


class PriceTableIn(BaseModel):
    pro: PlanPriceIn
    teams: PlanPriceIn


class PricePublishIn(BaseModel):
    prices: PriceTableIn
    note: str = Field(min_length=3, max_length=200)


class PriceVersionOut(BaseModel):
    """Một phiên bản bảng giá đã phát hành."""

    version: int
    prices: dict[str, dict[str, int]]  # {"pro": {"monthly":.., "annual":..}, "teams": {...}}
    note: str
    published_at: str


class PriceHistoryOut(BaseModel):
    versions: list[PriceVersionOut]


class RepoOut(_Out):
    id: uuid.UUID
    name: str
    access_mode: str = "tenant"  # tenant | manual | github, xem explorer.auth.rbac
    status: str
    error: str | None
    stats: dict[str, Any] | None
    scanned_at: datetime | None
    commit_sha: str | None = None  # commit mà đồ thị hiện có được dựng từ đó
    pipeline_version: str | None = None
    # Repo quét từ GitHub: URL (không chứa thông tin đăng nhập) và nhánh/tag đã chọn.
    source_url: str | None = None
    source_ref: str | None = None
    # Tóm tắt thay đổi của lần quét gần nhất so với lần trước (worker/scan_changes.py).
    changes_summary: dict[str, Any] | None = None
    # Repo đọc qua GitHub App (có thể là private). Không trả id installation ra API.
    github_repo_id: int | None = None
    created_at: datetime


class RepoUpdatesOut(BaseModel):
    """Repo có bản mới hơn đồ thị đang có không (worker/upstream.py)."""

    source: str  # github | local
    current_commit: str | None  # commit của đồ thị đang có
    latest_commit: str | None  # commit mới nhất của nguồn; None: không biết
    # None: không biết (thư mục không phải repo git, GitHub lỗi hay giới hạn tốc độ).
    has_update: bool | None
    checked_at: datetime
    error: str | None = None


class ScanChangeOut(BaseModel):
    node_id: str
    change: str  # added | modified | removed
    kind: str
    name: str
    path: str
    line: int | None


class ScanUpdatesOut(BaseModel):
    summary: dict[str, Any] | None
    items: list[ScanChangeOut]
    total: int
    limitations: list[str]


class RepoCreate(BaseModel):
    path: str = Field(min_length=1, description="thư mục repo trên máy chạy backend")
    name: str | None = Field(default=None, min_length=1, max_length=200)


class RepoGitHubCreate(BaseModel):
    url: str = Field(min_length=1, max_length=300,
                     description="https://github.com/<owner>/<repo>; repo private cần đã "
                                 "kết nối GitHub App")
    ref: str | None = Field(default=None, min_length=1, max_length=200,
                            description="nhánh hoặc tag; bỏ trống là nhánh mặc định")
    name: str | None = Field(default=None, min_length=1, max_length=200)


class NodeOut(_Out):
    id: str
    kind: str
    name: str
    path: str
    parent_id: str | None
    qualname: str | None
    line: int | None
    end_line: int | None
    has_error: bool
    has_children: bool | None = None
    decorators: list[str] = []
    entry_decorator: str | None = None  # xem NodeInfo.entry_decorator
    is_test: bool = False  # bài test theo quy ước pytest, xem store.queries.is_test_case


class EdgeOut(_Out):
    source: str
    target: str
    kind: str
    confidence: str | None
    lines: list[int]


class RefOut(_Out):
    source: str
    line: int
    name: str
    via: str
    candidates: list[str]


class GraphOut(BaseModel):
    center: NodeOut
    members: list[str]  # center và node con được tính làm điểm xuất phát (class, file)
    nodes: list[NodeOut]
    edges: list[EdgeOut]
    refs: list[RefOut]


class ImpactItemOut(BaseModel):
    node: NodeOut
    distance: int


class ImpactOut(BaseModel):
    root: NodeOut
    depth: int
    min_confidence: str
    changed_count: int
    affected_total: int
    affected: list[ImpactItemOut]  # tối đa `limit`, gần nhất trước
    possible_refs_total: int
    possible_refs: list[RefOut]  # tối đa `limit`
    truncated: bool
    affected_tests_total: int  # số bài test trong toàn bộ vùng ảnh hưởng (trước khi cắt)
    affected_entries: dict[str, int]  # số node điểm vào theo tên decorator


class FileNeighborOut(_Out):
    file: NodeOut
    imports: bool
    edge_count: int
    call_site_count: int
    via_mcp: bool


class FileNeighborsOut(_Out):
    file: NodeOut
    min_confidence: str
    outgoing: list[FileNeighborOut]  # file này phụ thuộc vào
    incoming: list[FileNeighborOut]  # phụ thuộc vào file này


class TestItemOut(_Out):
    node: NodeOut
    distance: int
    confidence: Confidence


class TestsForOut(BaseModel):
    root: NodeOut
    depth: int
    min_confidence: str
    total: int
    tests: list[TestItemOut]  # tối đa `limit`, gần nhất trước
    truncated: bool
    limitations: list[str]


class TraceOut(_Out):
    source: NodeOut
    target: NodeOut
    depth: int
    min_confidence: str
    distance: int | None  # None: không có đường trong `depth` bước
    paths: list[list[str]]
    nodes: list[NodeOut]
    edges: list[EdgeOut]
    truncated: bool


class HotspotOut(_Out):
    node: NodeOut
    fan_in: int
    fan_out: int


class ArchitectureOut(_Out):
    node_counts: dict[str, int]
    edge_counts: dict[str, int]
    tests_total: int
    entries: dict[str, int]
    hotspots: list[HotspotOut]
    import_cycles: list[list[str]]  # tối đa `limit` vòng
    import_cycles_total: int
    min_confidence: str


class DeadCodeOut(BaseModel):
    total: int
    candidates: list[NodeOut]  # tối đa `limit`; ứng viên để xem lại, không phải kết luận
    truncated: bool
    limitations: list[str]


class FileChangeIn(BaseModel):
    path: str = Field(min_length=1, description="đường dẫn tương đối dạng posix")
    lines: list[tuple[int, int]] = Field(
        default_factory=list, description="các khoảng [đầu, cuối]; rỗng nghĩa là cả file")


class ChangesIn(BaseModel):
    files: list[FileChangeIn] = Field(min_length=1, max_length=500)
    depth: int = Field(default=5, ge=1, le=10)
    min_confidence: Confidence = "medium"
    limit: int = Field(default=200, ge=1, le=2000)
    # Như tham số follow_overrides của /impact.
    follow_overrides: bool = True


class ChangesOut(BaseModel):
    depth: int
    min_confidence: str
    changed: list[NodeOut]
    unknown_files: list[str]
    affected_total: int
    affected: list[ImpactItemOut]  # tối đa `limit`
    affected_tests_total: int
    affected_tests: list[ImpactItemOut]  # tối đa `limit`
    changed_tests: list[NodeOut]
    affected_entries: dict[str, int]
    truncated: bool


class CodeOut(_Out):
    path: str
    start_line: int
    end_line: int
    text: str
    truncated: bool


class GitHubInstallationOut(_Out):
    installation_id: int
    account_login: str
    account_type: str
    suspended_at: datetime | None
    created_at: datetime


class GitHubStatusOut(BaseModel):
    """Trạng thái kết nối GitHub của workspace đang chọn.

    `connect_required`: workspace phải kết nối GitHub trước khi thêm repo và chưa có
    installation nào đọc được repo (`Settings.github_connect_enforced`). Có thể đúng cả khi
    `app_enabled` sai: máy chủ chưa cấu hình App thì vẫn chặn, giao diện báo lỗi cấu hình.
    Upload thư mục là cách thứ hai nhưng chưa làm."""

    app_enabled: bool
    connected: bool
    connect_required: bool
    # Được thêm repo bằng đường dẫn thư mục trên máy chạy backend (chỉ khi chạy cục bộ).
    local_scan: bool = False
    can_manage: bool  # owner/admin: được kết nối và gỡ kết nối
    installations: list[GitHubInstallationOut]


class GitHubRepoOut(BaseModel):
    id: int
    owner: str
    name: str
    full_name: str
    private: bool
    default_branch: str | None
    url: str
    added_repo_id: uuid.UUID | None  # repo này đã được thêm vào workspace


class GitHubReposOut(BaseModel):
    repos: list[GitHubRepoOut]
    truncated: bool  # tài khoản có quá nhiều repo, danh sách bị cắt
    # Installation không đọc được (đã gỡ hoặc tạm ngưng trên GitHub), theo login tài khoản.
    unavailable: list[str]

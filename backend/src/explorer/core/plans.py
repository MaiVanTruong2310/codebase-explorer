"""Gói dịch vụ của workspace (tenant) và quyền tương ứng.

Hạn mức phải khớp mô tả trên trang Bảng giá
(`frontend/src/features/pricing/pricingData.ts`, `PLAN_SUMMARY`); đổi một bên thì đổi cả
bên kia.

Số người (seat) = thành viên (kể cả đang bị khoá, vì khoá giữ chỗ để mở lại) + lời mời đang
chờ chưa hết hạn. Kiểm tra khi tạo lời mời và khi nhận lời mời (auth/seats.py). `PLANS` ghi
mức trần 500 của Teams; hạn mức thật là số seat đã trả (billing/contracts.py::limits_for).
Workspace đã vượt hạn mức từ trước (hạ gói, hoặc có trước khi áp seat) giữ nguyên thành viên, chỉ không
mời thêm được.

Router gọi các hàm `require_*` / `check_*`; vi phạm ném `PlanLimitError`, app trả 403.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

from .errors import PlanLimitError

PlanId = Literal["starter", "pro", "teams", "enterprise"]
PLAN_IDS: tuple[PlanId, ...] = get_args(PlanId)

# Workspace tạo mới (khách tự đăng ký) bắt đầu ở Starter.
DEFAULT_PLAN: PlanId = "starter"
# Số workspace Starter (miễn phí) một tài khoản được làm owner. Không có trần này thì một người
# tạo vô số workspace, mỗi cái một repo và một kết nối GitHub, để né hạn mức 1 repo của Starter.
MAX_FREE_WORKSPACES = 1

# Tính năng phân tích nâng cao; call graph, cây, tìm kiếm, file lân cận và xem code thì gói
# nào cũng có.
Feature = Literal["impact", "tests_for", "trace", "architecture", "dead_code"]
ADVANCED_FEATURES: frozenset[Feature] = frozenset(get_args(Feature))

# Giới hạn kỹ thuật chung, phải bằng `analysis/discover/limits.py::DEFAULT_MAX_FILES` và
# `store/queries/rows.py::MAX_DEPTH` (có test kiểm tra). Không import trực tiếp để `core`
# không phụ thuộc `analysis` và `store`.
TECH_MAX_FILES = 20_000
TECH_MAX_DEPTH = 10
# Trần seat của Teams trên bảng giá ("2 – 500 seat"). Hạn mức của từng workspace là số seat
# đã mua (`tenants.plan_seats`, billing/contracts.py::teams_seat_limit).
TEAMS_MAX_SEATS = 500
# Teams chỉ có chủ nhà (owner) và thành viên (developer).
TEAMS_ROLES: frozenset[str] = frozenset({"owner", "developer"})

PLAN_NAMES: dict[PlanId, str] = {
    "starter": "Starter (Free)",
    "pro": "Pro",
    "teams": "Teams",
    "enterprise": "Enterprise BYOK",
}

FEATURE_NAMES: dict[Feature, str] = {
    "impact": "phân tích ảnh hưởng (impact)",
    "tests_for": "tìm bài test liên quan (tests-for)",
    "trace": "truy vết đường gọi (trace)",
    "architecture": "tổng quan kiến trúc",
    "dead_code": "tìm code chết (dead-code)",
}


@dataclass(frozen=True, slots=True)
class PlanLimits:
    plan: PlanId
    max_repos: int | None  # None: không giới hạn
    max_files: int  # số file mã nguồn mỗi repo
    max_depth: int  # độ sâu duyệt đồ thị
    features: frozenset[Feature]
    max_members: int | None = None  # số seat; None: không giới hạn
    # Vai trò gán được trong workspace; None: mọi vai trò. Teams là nhóm hợp tác kiểu Google
    # Family (chủ nhà + thành viên), không có admin hay read_only.
    roles: frozenset[str] | None = None
    # Owner/admin khoá được tài khoản thành viên trong workspace. Teams không có: chủ nhà chỉ
    # gỡ người khỏi workspace, không kiểm soát tài khoản của họ (docs/design/enterprise-plan.md).
    can_suspend_members: bool = True
    # Vai trò developer một mình đủ để quét lại repo. Enterprise: chỉ owner/admin và người có
    # quyền maintainer trên repo (auth/rbac.py::can_rescan).
    members_can_rescan: bool = True
    # Nhóm thành viên, ma trận quyền repo và xuất nhật ký (chỉ Enterprise).
    access_groups: bool = False
    # MCP connector (Claude, Cursor): cấp token và gọi tool. Starter không có.
    mcp_enabled: bool = True
    # Quản lý quyền xem từng repo (chế độ `manual` và cấp quyền cho người): Teams và Enterprise.
    repo_access: bool = False

    @property
    def name(self) -> str:
        return PLAN_NAMES[self.plan]


PLANS: dict[PlanId, PlanLimits] = {
    # Starter và Pro một người, nhưng workspace hạ từ Teams/Enterprise vẫn giữ thành viên cũ:
    # không mở vai trò admin/read_only hay khoá thành viên ở gói thấp hơn Teams.
    "starter": PlanLimits("starter", max_repos=1, max_files=500, max_depth=3,
                          features=frozenset(), max_members=1, roles=TEAMS_ROLES,
                          can_suspend_members=False, mcp_enabled=False),
    "pro": PlanLimits("pro", max_repos=10, max_files=TECH_MAX_FILES,
                      max_depth=TECH_MAX_DEPTH, features=ADVANCED_FEATURES, max_members=1,
                      roles=TEAMS_ROLES, can_suspend_members=False),
    "teams": PlanLimits("teams", max_repos=None, max_files=TECH_MAX_FILES,
                        max_depth=TECH_MAX_DEPTH, features=ADVANCED_FEATURES,
                        max_members=TEAMS_MAX_SEATS, roles=TEAMS_ROLES,
                        can_suspend_members=False, repo_access=True),
    # Bảng giá ghi "tùy chỉnh theo hợp đồng"; tới khi có hợp đồng thì dùng giới hạn kỹ thuật.
    "enterprise": PlanLimits("enterprise", max_repos=None, max_files=TECH_MAX_FILES,
                             max_depth=TECH_MAX_DEPTH, features=ADVANCED_FEATURES,
                             members_can_rescan=False, access_groups=True, repo_access=True),
}


BillingCycle = Literal["monthly", "annual"]
BILLING_CYCLES: tuple[BillingCycle, ...] = get_args(BillingCycle)
MONTHS: dict[BillingCycle, int] = {"monthly": 1, "annual": 12}

# Giá mỗi tháng (VND) theo chu kỳ, phải khớp `monthlyPriceVnd` / `annualPriceVnd` trong
# `pricingData.ts`. Gói năm tính giá tháng ưu đãi × 12. Teams tính theo seat, tối thiểu 2.
# Starter miễn phí, Enterprise báo giá theo hợp đồng nên không tự nâng được.
PAID_PLAN_PRICES_VND: dict[PlanId, dict[BillingCycle, int]] = {
    "pro": {"monthly": 390_000, "annual": 312_000},
    "teams": {"monthly": 690_000, "annual": 552_000},
}
TEAMS_MIN_SEATS = 2


def plan_rank(plan: str) -> int:
    """Thứ tự gói từ thấp tới cao; giá trị lạ tính như gói mặc định."""
    return PLAN_IDS.index(limits_of(plan).plan)


def upgrade_amount_vnd(plan: PlanId, cycle: BillingCycle, seats: int,
                       prices: dict[str, dict[str, int]] | None = None) -> int:
    """Số tiền phải chuyển cho một lần nâng gói; `seats` là số seat tính tiền (chỉ Teams,
    người gọi đã áp `TEAMS_MIN_SEATS`). `prices` là bảng giá đang áp dụng (billing/pricing.py);
    bỏ trống thì dùng giá mặc định `PAID_PLAN_PRICES_VND`. Ném ValueError nếu gói không mua
    trực tiếp được."""
    table = prices if prices is not None else PAID_PLAN_PRICES_VND
    row = table.get(plan)
    if row is None:
        raise ValueError(f"gói {PLAN_NAMES[plan]} không mua trực tiếp được")
    return row[cycle] * MONTHS[cycle] * (seats if plan == "teams" else 1)


def limits_of(plan: str) -> PlanLimits:
    """Giá trị lạ trong DB rơi về gói mặc định (ít quyền nhất), không mở rộng quyền."""
    for limits in PLANS.values():
        if limits.plan == plan:
            return limits
    return PLANS[DEFAULT_PLAN]


def require_feature(limits: PlanLimits, feature: Feature) -> None:
    if feature not in limits.features:
        raise PlanLimitError(
            f"Gói {limits.name} chưa có {FEATURE_NAMES[feature]}. Nâng cấp lên Pro để dùng.",
            limits.plan)


def check_depth(limits: PlanLimits, depth: int) -> None:
    if depth > limits.max_depth:
        raise PlanLimitError(
            f"Gói {limits.name} chỉ duyệt đồ thị tới độ sâu {limits.max_depth}.", limits.plan)


def check_new_repo(limits: PlanLimits, current_repos: int) -> None:
    if limits.max_repos is not None and current_repos >= limits.max_repos:
        raise PlanLimitError(
            f"Gói {limits.name} cho tối đa {limits.max_repos} repo; workspace đã có "
            f"{current_repos}. Xóa bớt repo hoặc nâng cấp gói.", limits.plan)


def check_member_role(limits: PlanLimits, role: str) -> None:
    """Vai trò `role` có gán được trong workspace của gói này không (mời hoặc đổi vai trò)."""
    if limits.roles is not None and role not in limits.roles:
        raise PlanLimitError(
            f"Gói {limits.name} chỉ có chủ nhà (owner) và thành viên (developer); vai trò "
            f"{role} chỉ có ở gói Enterprise.", limits.plan)


def require_access_groups(limits: PlanLimits) -> None:
    """Nhóm, ma trận quyền repo và xuất nhật ký: chỉ gói Enterprise."""
    if not limits.access_groups:
        raise PlanLimitError(
            f"Gói {limits.name} chưa có nhóm thành viên và ma trận quyền repo; các tính năng "
            "này chỉ có ở gói Enterprise.", limits.plan)


def check_can_suspend(limits: PlanLimits) -> None:
    """Khoá tài khoản thành viên trong workspace: chỉ gói có quyền kiểm soát (Enterprise)."""
    if not limits.can_suspend_members:
        raise PlanLimitError(
            f"Gói {limits.name} không khoá được thành viên; chủ nhà chỉ gỡ họ khỏi workspace. "
            "Khoá tài khoản chỉ có ở gói Enterprise.", limits.plan)


def require_mcp(limits: PlanLimits) -> None:
    """MCP connector (cấp token, gọi tool): từ gói Pro trở lên."""
    if not limits.mcp_enabled:
        raise PlanLimitError(
            f"Gói {limits.name} chưa có kết nối MCP. Nâng cấp lên Pro để dùng.", limits.plan)


def require_repo_access(limits: PlanLimits) -> None:
    """Giới hạn quyền xem từng repo (chế độ `manual`, cấp quyền cho người): Teams trở lên."""
    if not limits.repo_access:
        raise PlanLimitError(
            f"Gói {limits.name} chưa có phân quyền theo repo; tính năng này có từ gói Teams.",
            limits.plan)


def check_seats_fit(limits: PlanLimits, seats_used: int) -> None:
    """Hạ xuống gói `limits` chỉ được khi số seat đang dùng (thành viên + lời mời chờ) nằm trong
    hạn mức của gói đó. Nếu không, workspace vừa trả giá gói thấp vừa giữ nguyên cả nhóm."""
    if limits.max_members is not None and seats_used > limits.max_members:
        raise PlanLimitError(
            f"Gói {limits.name} cho tối đa {limits.max_members} người nhưng workspace đang dùng "
            f"{seats_used} chỗ (gồm lời mời đang chờ). Gỡ bớt thành viên hoặc thu hồi lời mời "
            "trước khi hạ gói.", limits.plan)


def check_new_member(limits: PlanLimits, seats_used: int) -> None:
    """`seats_used`: thành viên + lời mời đang chờ, không tính lời mời đang được nhận."""
    if limits.max_members is not None and seats_used >= limits.max_members:
        raise PlanLimitError(
            f"Gói {limits.name} cho tối đa {limits.max_members} người; workspace đã dùng "
            f"{seats_used} chỗ (gồm lời mời đang chờ). Thu hồi lời mời, gỡ bớt thành viên hoặc "
            "nâng cấp gói.",
            limits.plan)

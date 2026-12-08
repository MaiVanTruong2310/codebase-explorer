"""Workspace hiện tại: xem gói, hạ gói, và yêu cầu nâng gói.

Chưa có thanh toán tự động nên owner không tự nâng gói được. Nâng gói đi qua yêu cầu
chuyển khoản VietQR, và chỉ Operator duyệt mới đổi gói (billing/plan_requests.py,
api/routers/ops.py). Hạ gói không tốn tiền nên owner vẫn tự làm được, có hiệu lực ngay.
Chỉ owner của workspace được đổi gói hay tạo yêu cầu (như mục Billing của Supabase).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy.orm import Session

from ...auth.audit import record
from ...auth.seats import lock_tenant, seats_used
from ...billing import payee, period, plan_requests
from ...billing.contracts import limits_for
from ...core.plans import (
    DEFAULT_PLAN,
    PAID_PLAN_PRICES_VND,
    BillingCycle,
    check_seats_fit,
    limits_of,
    plan_rank,
)
from ...store.models import PlanRequest, Tenant
from ...tenancy import count_repos
from ..deps import ContextDep, OwnerDep, SessionDep, TenantDep, client_ip
from ..schemas import BillingStatusOut, PaymentOut, PlanIn, PlanOut, PlanRequestIn, PlanRequestOut

router = APIRouter(prefix="/tenant", tags=["tenant"])


def _plan_out(session: Session, tenant: Tenant, repo_count: int) -> PlanOut:
    limits = limits_for(session, tenant)
    cycle: BillingCycle | None = ("annual" if tenant.plan_cycle == "annual"
                                  else "monthly" if tenant.plan_cycle == "monthly" else None)
    return PlanOut(plan=limits.plan, name=limits.name, max_repos=limits.max_repos,
                   max_files=limits.max_files, max_depth=limits.max_depth,
                   features=sorted(limits.features), repo_count=repo_count,
                   max_members=limits.max_members, seats_used=seats_used(session, tenant.id),
                   mcp_enabled=limits.mcp_enabled, repo_access=limits.repo_access,
                   plan_started_at=tenant.plan_started_at,
                   plan_expires_at=tenant.plan_expires_at,
                   renew_by=period.renew_by(tenant.plan_expires_at),
                   grace_days=period.GRACE_DAYS, plan_cycle=cycle,
                   plan_seats=tenant.plan_seats,
                   renewable=limits.plan in PAID_PLAN_PRICES_VND,
                   workspace_created_at=tenant.created_at)


def request_out(session: Session, req: PlanRequest, *, with_payment: bool) -> PlanRequestOut:
    out = PlanRequestOut.model_validate(req)
    if with_payment and req.status == "pending":
        try:
            info = plan_requests.payment_info(session, req)
        except plan_requests.PlanRequestError:
            return out  # bỏ cấu hình tài khoản nhận tiền sau khi tạo: vẫn liệt kê được

        out.payment = PaymentOut(bank_bin=info.payee.bank_bin, bank_name=info.payee.bank_name,
                                 account_no=info.payee.account_no,
                                 account_name=info.payee.account_name,
                                 amount_vnd=info.amount_vnd, memo=info.memo,
                                 qr_payload=info.qr_payload, qr_svg=info.qr_svg)
    return out


@router.get("/plan")
def get_plan(tenant: TenantDep, session: SessionDep, ctx: ContextDep) -> PlanOut:
    return _plan_out(session, tenant, count_repos(session, ctx))


@router.put("/plan")
def set_plan(body: PlanIn, request: Request, admin: OwnerDep, session: SessionDep) -> PlanOut:
    """Chỉ hạ gói (hoặc giữ nguyên). Nâng gói trả 402: phải tạo yêu cầu thanh toán.

    Hạ gói không xóa repo: repo vượt hạn mức vẫn xem được call graph trong giới hạn gói mới,
    chỉ không thêm được repo cho tới khi nằm trong hạn mức. Số người thì phải nằm trong hạn
    mức gói mới ngay lúc hạ (403 nếu còn vượt): owner gỡ bớt thành viên hoặc thu hồi lời mời
    trước. Workspace tự hết hạn (không do owner chọn) vẫn giữ thành viên cũ, chỉ không mời
    thêm được."""
    # Khoá dòng tenant trước (cùng thứ tự với plan_requests.approve: tenant rồi tới yêu cầu) và
    # đọc lại gói sau khi giữ khoá: Operator có thể vừa duyệt nâng gói, không được ghi đè mất.
    # Phải đọc kết quả (scalar): populate_existing chỉ nạp lại đối tượng khi hàng được fetch;
    # `execute` mà bỏ kết quả thì chỉ lấy khoá, `admin.tenant.plan` vẫn là giá trị cũ.
    lock_tenant(session, admin.tenant.id)
    old = admin.tenant.plan
    if old == "enterprise" and body.plan != "enterprise":
        # Hạ gói Enterprise làm mất hợp đồng, khoá hết hạn, chính sách MFA và phép chặn lời mời
        # (tài khoản do công ty cấp nằm lại trong một workspace Teams). Chỉ Operator đổi được.
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Gói Enterprise do Operator quản lý theo hợp đồng; liên hệ để đổi gói.")
    if plan_rank(body.plan) > plan_rank(old):
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            "Nâng gói cần thanh toán: tạo yêu cầu nâng gói, chuyển khoản theo "
                            "mã VietQR và chờ duyệt.")
    if body.plan != old:
        # Không cho hạ khi số người còn vượt hạn mức của gói mới (Teams nhiều người xuống Pro
        # một người): nếu không, cả nhóm vẫn dùng đủ tính năng với giá một người.
        check_seats_fit(limits_of(body.plan), seats_used(session, admin.tenant.id))
    admin.tenant.plan = body.plan
    if body.plan == DEFAULT_PLAN:
        period.clear(admin.tenant)  # về gói miễn phí thì không còn kỳ hạn
    elif body.plan != old:
        # Teams xuống Pro: giữ ngày hết hạn đã trả, Pro không tính theo seat.
        admin.tenant.plan_seats = 1
    if body.plan != old:
        record(session, "workspace.plan_changed", tenant_id=admin.tenant.id,
               actor_id=admin.user.id, details={"from": old, "to": body.plan},
               ip=client_ip(request))
        # Đã hạ gói thì yêu cầu nâng gói đang chờ (tính theo gói cũ) không còn đúng.
        pending = plan_requests.pending_of(session, admin.tenant.id)
        if pending is not None:
            plan_requests.cancel(session, admin.tenant.id, pending.id, actor_id=admin.user.id,
                                 ip=client_ip(request))
    session.commit()
    return _plan_out(session, admin.tenant, count_repos(session, admin.context))


@router.get("/billing")
def billing_status(_owner: OwnerDep, session: SessionDep) -> BillingStatusOut:
    """Cho trang nâng gói biết trước có tạo được mã VietQR không, để không cho owner điền
    form rồi mới nhận 503. Không trả số tài khoản: số đó chỉ hiện cùng một yêu cầu cụ thể."""
    return BillingStatusOut(available=payee.current(session) is not None)


@router.get("/plan-requests")
def list_plan_requests(owner: OwnerDep, session: SessionDep) -> list[PlanRequestOut]:
    """Yêu cầu nâng gói gần đây của workspace; yêu cầu đang chờ kèm mã VietQR."""
    rows = plan_requests.list_for_tenant(session, owner.tenant.id)
    return [request_out(session, r, with_payment=True) for r in rows]


@router.post("/plan-requests", status_code=status.HTTP_201_CREATED)
def create_plan_request(body: PlanRequestIn, request: Request, owner: OwnerDep,
                        session: SessionDep) -> PlanRequestOut:
    req = plan_requests.create(session, owner.tenant, actor_id=owner.user.id, plan=body.plan,
                               cycle=body.cycle, seats=body.seats, ip=client_ip(request))
    session.commit()
    return request_out(session, req, with_payment=True)


@router.post("/plan-requests/{request_id}/cancel")
def cancel_plan_request(request_id: uuid.UUID, request: Request, owner: OwnerDep,
                        session: SessionDep) -> PlanRequestOut:
    req = plan_requests.cancel(session, owner.tenant.id, request_id, actor_id=owner.user.id,
                               ip=client_ip(request))
    session.commit()
    return request_out(session, req, with_payment=False)

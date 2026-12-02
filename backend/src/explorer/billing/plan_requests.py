"""Yêu cầu nâng gói trả bằng chuyển khoản, Operator duyệt.

Chưa có cổng thanh toán tự động nên không có gì xác nhận tiền đã về. Vì vậy:

- Owner chỉ tạo được yêu cầu (`create`). Hệ thống chốt số tiền theo bảng giá
  (`core/plans.py::upgrade_amount_vnd`) và sinh mã nội dung chuyển khoản `reference`, rồi
  hiện mã VietQR (billing/vietqr.py) cho tài khoản nhận tiền ở billing/payee.py.
  `tenants.plan` chưa đổi.
- Operator (khoá `X-Ops-Key`) đối chiếu sao kê theo `reference` và số tiền, rồi `approve`
  (đổi gói) hoặc `reject`. Owner có thể huỷ yêu cầu đang chờ (`cancel`).
- Hạ gói không cần trả tiền nên owner vẫn tự làm được (api/routers/tenant.py).

Mọi hàm chỉ thêm thay đổi và sự kiện nhật ký vào phiên DB; router commit.

Gia hạn là một yêu cầu cho chính gói đang dùng (`from_plan == to_plan`, `PlanRequest.kind`).
Kỳ hạn được cấp khi duyệt: billing/period.py.

Giới hạn: số seat của Teams chỉ dùng để tính tiền, hạn mức seat vẫn là trần chung
`TEAMS_MAX_SEATS`.
"""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth.audit import record
from ..core.plans import (
    PAID_PLAN_PRICES_VND,
    PLAN_NAMES,
    TEAMS_MAX_SEATS,
    TEAMS_MIN_SEATS,
    BillingCycle,
    PlanId,
    plan_rank,
    upgrade_amount_vnd,
)
from ..store.models import PlanRequest, Tenant
from . import payee as payee_mod
from . import period, pricing, vietqr

# Bỏ ký tự dễ nhầm (0/O, 1/I/L) vì Operator đọc mã này trên sao kê.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
REFERENCE_PREFIX = "CEX"
REFERENCE_LEN = 8


class PlanRequestError(Exception):
    """Lỗi nghiệp vụ; `code` ổn định để giao diện hiện thông báo, `status` là mã HTTP."""

    def __init__(self, message: str, code: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True, slots=True)
class PaymentInfo:
    payee: payee_mod.Payee
    amount_vnd: int
    memo: str
    qr_payload: str
    qr_svg: str


def new_reference() -> str:
    return REFERENCE_PREFIX + "".join(secrets.choice(_ALPHABET) for _ in range(REFERENCE_LEN))


def payee(db: Session) -> payee_mod.Payee:
    """Tài khoản nhận tiền (billing/payee.py); chưa cấu hình thì 503."""
    to = payee_mod.current(db)
    if to is None:
        raise PlanRequestError("Chưa cấu hình tài khoản nhận thanh toán; liên hệ hỗ trợ.",
                               "billing_unavailable", 503)
    return to


def payment_info(db: Session, req: PlanRequest) -> PaymentInfo:
    to = payee(db)
    transfer = vietqr.Transfer(bank_bin=to.bank_bin, account_no=to.account_no,
                               amount_vnd=req.amount_vnd, memo=req.reference)
    try:
        data = vietqr.payload(transfer)
    except vietqr.VietQRError as exc:
        raise PlanRequestError(f"Cấu hình tài khoản nhận thanh toán sai: {exc}",
                               "billing_unavailable", 503) from exc
    return PaymentInfo(payee=to, amount_vnd=req.amount_vnd, memo=req.reference,
                       qr_payload=data, qr_svg=vietqr.svg_data_uri(data))


def pending_of(db: Session, tenant_id: uuid.UUID) -> PlanRequest | None:
    return db.scalar(select(PlanRequest).where(PlanRequest.tenant_id == tenant_id,
                                               PlanRequest.status == "pending"))


def list_for_tenant(db: Session, tenant_id: uuid.UUID, limit: int = 20) -> list[PlanRequest]:
    rows = db.scalars(select(PlanRequest).where(PlanRequest.tenant_id == tenant_id)
                      .order_by(PlanRequest.created_at.desc()).limit(limit))
    return list(rows)


def create(db: Session, tenant: Tenant, *, actor_id: uuid.UUID, plan: PlanId,
           cycle: BillingCycle, seats: int, ip: str | None) -> PlanRequest:
    payee(db)  # chưa cấu hình thì dừng trước khi ghi gì
    if plan not in PAID_PLAN_PRICES_VND:
        raise PlanRequestError(
            f"Gói {PLAN_NAMES[plan]} không mua trực tiếp được; gửi yêu cầu qua trang Liên hệ.",
            "plan_not_purchasable")
    if plan_rank(plan) < plan_rank(tenant.plan):
        raise PlanRequestError("Không tạo yêu cầu cho gói thấp hơn gói hiện tại; hạ gói không "
                               "cần thanh toán.", "not_an_upgrade")
    if plan == "teams" and not 1 <= seats <= TEAMS_MAX_SEATS:
        raise PlanRequestError(f"Số seat phải từ 1 tới {TEAMS_MAX_SEATS}.", "invalid_seats")
    if pending_of(db, tenant.id) is not None:
        raise PlanRequestError("Workspace đã có yêu cầu nâng gói đang chờ duyệt; huỷ yêu cầu đó "
                               "trước khi tạo yêu cầu mới.", "request_pending", 409)
    # Teams dưới mức tối thiểu vẫn tính tiền TEAMS_MIN_SEATS; `seats` lưu số seat tính tiền.
    billed_seats = max(seats, TEAMS_MIN_SEATS) if plan == "teams" else 1
    # Giá đang áp dụng do Operator phát hành (billing/pricing.py); chốt vào amount_vnd ngay.
    amount = upgrade_amount_vnd(plan, cycle, billed_seats, pricing.latest_price_table(db))
    req = PlanRequest(tenant_id=tenant.id, requested_by=actor_id, from_plan=tenant.plan,
                      to_plan=plan, cycle=cycle, seats=billed_seats, amount_vnd=amount,
                      reference=new_reference(), status="pending")
    db.add(req)
    try:
        db.flush()
    except IntegrityError as exc:
        # Hai yêu cầu cùng lúc: unique index chỉ cho một yêu cầu đang chờ.
        db.rollback()
        raise PlanRequestError("Workspace đã có yêu cầu nâng gói đang chờ duyệt.",
                               "request_pending", 409) from exc
    record(db, "billing.plan_requested", tenant_id=tenant.id, actor_id=actor_id,
           details=_details(req), ip=ip)
    return req


def cancel(db: Session, tenant_id: uuid.UUID, request_id: uuid.UUID, *, actor_id: uuid.UUID,
           ip: str | None) -> PlanRequest:
    req = _locked(db, request_id)
    if req is None or req.tenant_id != tenant_id:
        raise PlanRequestError("không tìm thấy", "not_found", 404)
    _require_pending(req)
    req.status = "cancelled"
    req.decided_at = datetime.now(UTC)
    record(db, "billing.plan_request_cancelled", tenant_id=tenant_id, actor_id=actor_id,
           details=_details(req), ip=ip)
    return req


def approve(db: Session, request_id: uuid.UUID, *, note: str | None,
            ip: str | None) -> PlanRequest:
    """Operator xác nhận đã nhận đủ tiền: đổi gói của workspace trong cùng giao dịch."""
    # Khoá tenant trước rồi mới tới yêu cầu, cùng thứ tự với `set_plan` (đổi thứ tự thì hai thao
    # tác đồng thời có thể deadlock). Khoá dòng tenant như khi đếm seat (auth/seats.py).
    tenant_id = db.scalar(select(PlanRequest.tenant_id).where(PlanRequest.id == request_id))
    if tenant_id is None:
        raise PlanRequestError("không tìm thấy", "not_found", 404)
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    assert tenant is not None  # FK ondelete CASCADE: tenant còn thì yêu cầu mới còn
    req = _locked(db, request_id)
    if req is None:
        raise PlanRequestError("không tìm thấy", "not_found", 404)
    _require_pending(req)
    if plan_rank(req.to_plan) < plan_rank(tenant.plan):
        # Workspace đã lên gói cao hơn từ lúc tạo yêu cầu (duyệt yêu cầu khác trước): duyệt yêu
        # cầu cũ này sẽ hạ gói. Operator từ chối rồi hoàn tiền thay vì hạ gói.
        raise PlanRequestError(
            f"Workspace đã ở gói {tenant.plan}, cao hơn gói của yêu cầu này.", "plan_outdated", 409)
    old = tenant.plan
    now = datetime.now(UTC)
    period.apply_approved(tenant, req, now)
    req.status = "approved"
    req.operator_note = note
    req.decided_at = now
    record(db, "billing.plan_request_approved", tenant_id=tenant.id, details=_details(req),
           ip=ip)
    if old != req.to_plan:
        record(db, "workspace.plan_changed", tenant_id=tenant.id,
               details={"from": old, "to": req.to_plan, "via": "operator",
                        "reference": req.reference}, ip=ip)
    return req


def reject(db: Session, request_id: uuid.UUID, *, note: str | None,
           ip: str | None) -> PlanRequest:
    req = _locked(db, request_id)
    if req is None:
        raise PlanRequestError("không tìm thấy", "not_found", 404)
    _require_pending(req)
    req.status = "rejected"
    req.operator_note = note
    req.decided_at = datetime.now(UTC)
    record(db, "billing.plan_request_rejected", tenant_id=req.tenant_id,
           details={**_details(req), "note": note}, ip=ip)
    return req


def _locked(db: Session, request_id: uuid.UUID) -> PlanRequest | None:
    return db.scalar(select(PlanRequest).where(PlanRequest.id == request_id)
                     .with_for_update())


def _require_pending(req: PlanRequest) -> None:
    if req.status != "pending":
        raise PlanRequestError(f"Yêu cầu đã ở trạng thái {req.status}.", "not_pending", 409)


def _details(req: PlanRequest) -> dict[str, object]:
    return {"request_id": str(req.id), "from": req.from_plan, "to": req.to_plan,
            "cycle": req.cycle, "seats": req.seats, "amount_vnd": req.amount_vnd,
            "reference": req.reference, "kind": req.kind,
            "period_end": req.period_end.isoformat() if req.period_end else None}

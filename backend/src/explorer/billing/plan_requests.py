"""Yêu cầu nâng gói trả bằng chuyển khoản, Operator duyệt.

Chưa có cổng thanh toán tự động nên không có gì xác nhận tiền đã về. Vì vậy:

- Owner chỉ tạo được yêu cầu (`create`). Hệ thống chốt số tiền theo bảng giá
  (`core/plans.py::upgrade_amount_vnd`) và sinh mã nội dung chuyển khoản `reference`, rồi
  hiện mã VietQR (billing/vietqr.py). `tenants.plan` chưa đổi.
- Operator (khoá `X-Ops-Key`) đối chiếu sao kê theo `reference` và số tiền, rồi `approve`
  (đổi gói) hoặc `reject`. Owner có thể huỷ yêu cầu đang chờ (`cancel`).
- Hạ gói không cần trả tiền nên owner vẫn tự làm được (api/routers/tenant.py).

Mọi hàm chỉ thêm thay đổi và sự kiện nhật ký vào phiên DB; router commit.

Giới hạn: số seat của Teams chỉ dùng để tính tiền, hạn mức seat vẫn là trần chung
`TEAMS_MAX_SEATS`. Gói chưa có ngày hết hạn, nên chưa có gia hạn hay tự hạ gói khi hết kỳ.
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
from ..core.config import get_settings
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
from . import vietqr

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
class Payee:
    bank_bin: str
    bank_name: str
    account_no: str
    account_name: str


@dataclass(frozen=True, slots=True)
class PaymentInfo:
    payee: Payee
    amount_vnd: int
    memo: str
    qr_payload: str
    qr_svg: str


def new_reference() -> str:
    return REFERENCE_PREFIX + "".join(secrets.choice(_ALPHABET) for _ in range(REFERENCE_LEN))


def payee() -> Payee:
    """Tài khoản nhận tiền từ cấu hình; chưa cấu hình thì 503."""
    s = get_settings()
    if not s.billing_bank_bin or not s.billing_account_no:
        raise PlanRequestError("Chưa cấu hình tài khoản nhận thanh toán; liên hệ hỗ trợ.",
                               "billing_unavailable", 503)
    return Payee(bank_bin=s.billing_bank_bin.strip(), bank_name=s.billing_bank_name.strip(),
                 account_no=s.billing_account_no.strip(),
                 account_name=s.billing_account_name.strip())


def payment_info(req: PlanRequest) -> PaymentInfo:
    to = payee()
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
    payee()  # chưa cấu hình thì dừng trước khi ghi gì
    if plan not in PAID_PLAN_PRICES_VND:
        raise PlanRequestError(
            f"Gói {PLAN_NAMES[plan]} không mua trực tiếp được; gửi yêu cầu qua trang Liên hệ.",
            "plan_not_purchasable")
    if plan_rank(plan) <= plan_rank(tenant.plan):
        raise PlanRequestError("Chỉ tạo yêu cầu khi nâng lên gói cao hơn gói hiện tại.",
                               "not_an_upgrade")
    if plan == "teams" and not 1 <= seats <= TEAMS_MAX_SEATS:
        raise PlanRequestError(f"Số seat phải từ 1 tới {TEAMS_MAX_SEATS}.", "invalid_seats")
    if pending_of(db, tenant.id) is not None:
        raise PlanRequestError("Workspace đã có yêu cầu nâng gói đang chờ duyệt; huỷ yêu cầu đó "
                               "trước khi tạo yêu cầu mới.", "request_pending", 409)
    # Teams dưới mức tối thiểu vẫn tính tiền TEAMS_MIN_SEATS; `seats` lưu số seat tính tiền.
    billed_seats = max(seats, TEAMS_MIN_SEATS) if plan == "teams" else 1
    req = PlanRequest(tenant_id=tenant.id, requested_by=actor_id, from_plan=tenant.plan,
                      to_plan=plan, cycle=cycle, seats=billed_seats,
                      amount_vnd=upgrade_amount_vnd(plan, cycle, billed_seats),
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
    req = _locked(db, request_id)
    if req is None:
        raise PlanRequestError("không tìm thấy", "not_found", 404)
    _require_pending(req)
    # Khoá dòng tenant như khi đếm seat (auth/seats.py) để không chen với thao tác đổi gói khác.
    tenant = db.scalar(select(Tenant).where(Tenant.id == req.tenant_id).with_for_update())
    assert tenant is not None  # FK ondelete CASCADE: tenant còn thì yêu cầu mới còn
    old = tenant.plan
    tenant.plan = req.to_plan
    req.status = "approved"
    req.operator_note = note
    req.decided_at = datetime.now(UTC)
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
            "reference": req.reference}

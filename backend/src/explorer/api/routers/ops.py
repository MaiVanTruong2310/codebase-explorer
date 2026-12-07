"""API của Operator (chủ nền tảng) và trạng thái bảo trì công khai.

- `GET /maintenance`: công khai, không cần đăng nhập; trang bảo trì đọc để biết khi nào xong.
- `GET|POST|DELETE /ops/session`: đăng nhập khu Operator trên web bằng tên, mật khẩu và mã
  TOTP (ops/operator_auth.py); cấp cookie `cbx_ops`. Sai quá nhiều lần theo IP thì 429.
- Mọi API `/ops/*` khác cần phiên Operator (cookie) hoặc header `X-Ops-Key` khớp
  `OPS_KEY_SHA256` (ops/keys.py, cho script). Chưa cấu hình cả tài khoản lẫn khoá thì trả
  404 như không có API này.
- `GET /ops/overview`: số liệu tổng hợp mọi workspace cho trang Tổng quan và Công ty.
- `GET|PUT /ops/maintenance`: bật/tắt bảo trì.
- `GET|PUT|DELETE /ops/billing-payee`: tài khoản nhận tiền in trên mã VietQR
  (billing/payee.py). Chưa có thì owner không tạo được yêu cầu nâng gói.
- `GET /ops/plan-requests`, `POST /ops/plan-requests/{id}/approve|reject`: duyệt yêu cầu
  nâng gói trả bằng chuyển khoản (billing/plan_requests.py). Đây là đường duy nhất để
  workspace lên gói cao hơn.

Giao diện không tự quyết quyền Operator: mọi kiểm tra nằm ở backend.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth.audit import record
from ...billing import payee, period, plan_requests, pricing
from ...core.config import get_settings
from ...ops import operator_auth, overview
from ...ops.keys import key_matches
from ...ops.maintenance import MAX_MESSAGE, MaintenanceCache, MaintenanceState, write_state
from ...store.models import OpsSession, PlanRequest, Tenant, User
from ..deps import LimiterDep, SessionDep, client_ip
from ..schemas import (
    OpsPlanRequestOut,
    PlanRequestDecisionIn,
    PlanRequestOut,
    PriceHistoryOut,
    PricePublishIn,
    PriceVersionOut,
)

router = APIRouter(tags=["ops"])


class MaintenanceOut(BaseModel):
    enabled: bool
    message: str
    ends_at: datetime | None
    updated_at: datetime | None = None


class MaintenanceIn(BaseModel):
    enabled: bool
    message: str | None = Field(default=None, max_length=MAX_MESSAGE)
    ends_at: datetime | None = None


def _cache(request: Request) -> MaintenanceCache:
    cache: MaintenanceCache = request.app.state.maintenance
    return cache


def _out(state: MaintenanceState, *, with_updated: bool) -> MaintenanceOut:
    return MaintenanceOut(enabled=state.enabled, message=state.message, ends_at=state.ends_at,
                          updated_at=state.updated_at if with_updated else None)


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "không tìm thấy")


def _ip_key(request: Request) -> str:
    return f"ops:{client_ip(request)}"


def require_operator(request: Request, session: SessionDep, limiter: LimiterDep,
                     x_ops_key: Annotated[str | None, Header()] = None) -> None:
    """Phiên Operator trên web (cookie, đã qua MFA) hoặc khoá `X-Ops-Key` cho script."""
    raw = request.cookies.get(operator_auth.COOKIE_NAME)
    if raw and operator_auth.resolve_session(session, raw) is not None:
        return
    expected = get_settings().ops_key_sha256
    if not expected and operator_auth.account() is None:
        raise _not_found()
    if x_ops_key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "chưa đăng nhập Operator")
    if limiter.blocked(_ip_key(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "sai khoá quá nhiều lần")
    if not key_matches(x_ops_key, expected):
        limiter.fail(_ip_key(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "khoá Operator không đúng")


OperatorDep = Annotated[None, Depends(require_operator)]


# --- Đăng nhập khu Operator trên web ---

class OpsLoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=1, max_length=20)


class OpsSessionOut(BaseModel):
    login: str
    expires_at: datetime
    # Phiên hết hạn nếu không thao tác quá số giây này.
    idle_timeout_seconds: int


def _session_out(row: OpsSession) -> OpsSessionOut:
    return OpsSessionOut(login=row.login, expires_at=row.expires_at,
                         idle_timeout_seconds=int(operator_auth.SESSION_IDLE.total_seconds()))


@router.get("/ops/session")
def ops_session(request: Request, session: SessionDep) -> OpsSessionOut:
    """Phiên Operator hiện tại. 404 khi máy chủ chưa cấu hình tài khoản, 401 khi chưa đăng
    nhập hoặc phiên đã hết hạn."""
    if operator_auth.account() is None:
        raise _not_found()
    raw = request.cookies.get(operator_auth.COOKIE_NAME)
    row = operator_auth.resolve_session(session, raw) if raw else None
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "chưa đăng nhập Operator")
    return _session_out(row)


@router.post("/ops/session")
def ops_login(body: OpsLoginIn, request: Request, response: Response, session: SessionDep,
              limiter: LimiterDep) -> OpsSessionOut:
    """Đăng nhập bằng tên, mật khẩu và mã 6 số từ ứng dụng Authenticator. Sai bất kỳ phần nào
    đều trả cùng một lỗi 401; sai quá nhiều lần theo IP thì 429."""
    if operator_auth.account() is None:
        raise _not_found()
    ip = client_ip(request)
    if limiter.blocked(_ip_key(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "sai quá nhiều lần, thử lại sau")
    if not operator_auth.verify_login(session, body.login, body.password, body.code):
        session.rollback()
        limiter.fail(_ip_key(request))
        record(session, "platform.operator_login_failed", ip=ip)
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            "thông tin đăng nhập hoặc mã xác thực không đúng")
    limiter.reset(_ip_key(request))
    raw = operator_auth.create_session(session, body.login, ip=ip,
                                       user_agent=request.headers.get("user-agent"))
    record(session, "platform.operator_login", ip=ip)
    session.commit()
    response.set_cookie(operator_auth.COOKIE_NAME, raw, httponly=True, samesite="strict",
                        secure=get_settings().cookie_secure, path=operator_auth.COOKIE_PATH)
    row = operator_auth.resolve_session(session, raw)
    assert row is not None
    return _session_out(row)


@router.delete("/ops/session", status_code=status.HTTP_204_NO_CONTENT)
def ops_logout(request: Request, session: SessionDep) -> Response:
    """Thu hồi phiên Operator (nếu có) và xoá cookie. Luôn thành công."""
    raw = request.cookies.get(operator_auth.COOKIE_NAME)
    if raw and operator_auth.revoke_session(session, raw):
        record(session, "platform.operator_logout", ip=client_ip(request))
        session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(operator_auth.COOKIE_NAME, path=operator_auth.COOKIE_PATH)
    return response


@router.get("/maintenance")
def public_maintenance(request: Request) -> MaintenanceOut:
    """Trạng thái bảo trì cho mọi người (không lộ thời điểm cập nhật)."""
    state = _cache(request).get(request.app.state.session_factory)
    return _out(state, with_updated=False)


@router.get("/ops/maintenance")
def get_maintenance(request: Request, _op: OperatorDep) -> MaintenanceOut:
    cache = _cache(request)
    cache.invalidate()
    return _out(cache.get(request.app.state.session_factory), with_updated=True)


@router.put("/ops/maintenance")
def set_maintenance(body: MaintenanceIn, request: Request, session: SessionDep,
                    _op: OperatorDep) -> MaintenanceOut:
    """Bật hoặc tắt bảo trì. Có hiệu lực ngay ở tiến trình này, và sau tối đa vài giây ở các
    tiến trình khác (ops/maintenance.py::CACHE_SECONDS). Ghi nhật ký (sự kiện nền tảng,
    không thuộc workspace nào)."""
    state = write_state(session, enabled=body.enabled, message=body.message,
                        ends_at=body.ends_at)
    record(session,
           "platform.maintenance_enabled" if body.enabled else "platform.maintenance_disabled",
           details={"message": state.message,
                    "ends_at": state.ends_at.isoformat() if state.ends_at else None},
           ip=client_ip(request))
    session.commit()
    _cache(request).invalidate()
    return _out(state, with_updated=True)


# --- Tài khoản nhận tiền nâng gói (in trên mã VietQR) ---

class BillingPayeeIn(BaseModel):
    bank_bin: str = Field(min_length=6, max_length=6)
    account_no: str = Field(min_length=6, max_length=40)
    bank_name: str | None = Field(default=None, max_length=payee.MAX_NAME)
    account_name: str | None = Field(default=None, max_length=payee.MAX_NAME)


class BillingPayeeOut(BaseModel):
    """`source`: settings (nhập ở /ops), env (biến môi trường) hoặc None (chưa cấu hình,
    owner không tạo được yêu cầu nâng gói). `env_configured`: còn cấu hình ở biến môi
    trường để quay về nếu xoá bản trong DB."""

    configured: bool
    source: Literal["settings", "env"] | None
    bank_bin: str
    bank_name: str
    account_no: str
    account_name: str
    updated_at: datetime | None
    env_configured: bool


def _payee_out(session: Session) -> BillingPayeeOut:
    cur = payee.current(session)
    env = payee.from_env() is not None
    if cur is None:
        return BillingPayeeOut(configured=False, source=None, bank_bin="", bank_name="",
                               account_no="", account_name="", updated_at=None,
                               env_configured=env)
    return BillingPayeeOut(configured=True, source=cur.source, bank_bin=cur.bank_bin,
                           bank_name=cur.bank_name, account_no=cur.account_no,
                           account_name=cur.account_name, updated_at=cur.updated_at,
                           env_configured=env)


@router.get("/ops/billing-payee")
def get_billing_payee(session: SessionDep, _op: OperatorDep) -> BillingPayeeOut:
    return _payee_out(session)


@router.put("/ops/billing-payee")
def set_billing_payee(body: BillingPayeeIn, request: Request, session: SessionDep,
                      _op: OperatorDep) -> BillingPayeeOut:
    """Lưu tài khoản nhận tiền vào DB; có hiệu lực ngay với yêu cầu mới và với mã QR của yêu
    cầu đang chờ (mã QR được tạo lại mỗi lần owner mở trang)."""
    try:
        saved = payee.save(session, bank_bin=body.bank_bin, account_no=body.account_no,
                           bank_name=body.bank_name, account_name=body.account_name)
    except payee.PayeeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    record(session, "platform.billing_payee_updated",
           details={"bank_bin": saved.bank_bin, "bank_name": saved.bank_name,
                    "account": saved.masked_account},
           ip=client_ip(request))
    session.commit()
    return _payee_out(session)


@router.delete("/ops/billing-payee")
def clear_billing_payee(request: Request, session: SessionDep,
                        _op: OperatorDep) -> BillingPayeeOut:
    """Xoá bản trong DB; còn biến môi trường thì quay về dùng nó, không thì ngừng nhận nâng
    gói."""
    if payee.clear(session):
        record(session, "platform.billing_payee_cleared", ip=client_ip(request))
        session.commit()
    return _payee_out(session)


# --- Duyệt yêu cầu nâng gói ---

PlanRequestStatus = Literal["pending", "approved", "rejected", "cancelled"]
MAX_PLAN_REQUESTS = 200


def _ops_out(session: Session, req: PlanRequest) -> OpsPlanRequestOut:
    tenant = session.get(Tenant, req.tenant_id)
    assert tenant is not None
    user = session.get(User, req.requested_by) if req.requested_by else None
    base = PlanRequestOut.model_validate(req).model_dump()
    return OpsPlanRequestOut(**base, tenant_id=tenant.id, tenant_name=tenant.name,
                             tenant_slug=tenant.slug,
                             tenant_plan=period.effective_plan(tenant),
                             requested_by_email=user.email if user else None)


@router.get("/ops/plan-requests")
def list_plan_requests(session: SessionDep, _op: OperatorDep,
                       status_filter: Annotated[PlanRequestStatus | Literal["all"],
                                                Query(alias="status")] = "pending",
                       ) -> list[OpsPlanRequestOut]:
    """Mặc định chỉ yêu cầu đang chờ, cũ nhất trước (đối chiếu sao kê theo thứ tự);
    trạng thái khác hoặc `all` thì mới nhất trước. Tối đa MAX_PLAN_REQUESTS dòng."""
    stmt = select(PlanRequest)
    if status_filter != "all":
        stmt = stmt.where(PlanRequest.status == status_filter)
    order = (PlanRequest.created_at.asc() if status_filter == "pending"
             else PlanRequest.created_at.desc())
    rows = session.scalars(stmt.order_by(order).limit(MAX_PLAN_REQUESTS))
    return [_ops_out(session, r) for r in rows]


@router.post("/ops/plan-requests/{request_id}/approve")
def approve_plan_request(request_id: uuid.UUID, body: PlanRequestDecisionIn,
                         request: Request, session: SessionDep,
                         _op: OperatorDep) -> OpsPlanRequestOut:
    """Chỉ duyệt sau khi đã thấy khoản chuyển đúng số tiền và nội dung `reference`."""
    req = plan_requests.approve(session, request_id, note=body.note, ip=client_ip(request))
    session.commit()
    return _ops_out(session, req)


@router.post("/ops/plan-requests/{request_id}/reject")
def reject_plan_request(request_id: uuid.UUID, body: PlanRequestDecisionIn,
                        request: Request, session: SessionDep,
                        _op: OperatorDep) -> OpsPlanRequestOut:
    req = plan_requests.reject(session, request_id, note=body.note, ip=client_ip(request))
    session.commit()
    return _ops_out(session, req)


# --- Bảng giá (billing/pricing.py) ---

def _version_out(v: dict[str, object]) -> PriceVersionOut:
    return PriceVersionOut.model_validate(v)


@router.get("/pricing")
def public_pricing(session: SessionDep) -> PriceVersionOut:
    """Giá đang áp dụng, công khai (trang Bảng giá, đăng ký đọc). Không cần đăng nhập."""
    return _version_out(pricing.latest_version(session))


@router.get("/ops/pricing")
def get_pricing_history(session: SessionDep, _op: OperatorDep) -> PriceHistoryOut:
    """Toàn bộ lịch sử phiên bản giá, mới nhất trước."""
    versions = [_version_out(v) for v in pricing.read_versions(session)]
    versions.reverse()
    return PriceHistoryOut(versions=versions)


@router.post("/ops/pricing")
def publish_pricing(body: PricePublishIn, request: Request, session: SessionDep,
                    _op: OperatorDep) -> PriceVersionOut:
    """Phát hành một phiên bản giá mới. Áp cho khách đăng ký/nâng gói sau thời điểm này."""
    new = pricing.publish(session, body.prices.model_dump(), body.note, ip=client_ip(request))
    session.commit()
    return _version_out(new)


# --- Tổng quan nền tảng (ops/overview.py) ---

class TenantOverviewOut(BaseModel):
    tenant_id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    plan: str
    members: int
    active_members: int
    admins: int
    mfa_members: int
    cycle: str | None
    # Doanh thu tháng ước tính; None: Enterprise báo giá riêng.
    mrr: int | None


@router.get("/ops/overview")
def get_overview(session: SessionDep, _op: OperatorDep) -> list[TenantOverviewOut]:
    """Mọi workspace với số liệu tổng hợp, mới nhất trước. Không có email, repo hay mã nguồn."""
    return [TenantOverviewOut(**vars(r)) for r in overview.platform_overview(session)]

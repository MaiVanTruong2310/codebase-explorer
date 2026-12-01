"""API Operator cho công ty Enterprise và yêu cầu tư vấn (docs/design/enterprise-plan.md).

Enterprise không tự đăng ký: khách gửi yêu cầu ở trang Liên hệ (`/contact`), Operator tư vấn và
ký hợp đồng ngoài hệ thống, rồi tạo công ty ở đây.

- `GET|PATCH /ops/leads`: xử lý yêu cầu tư vấn.
- `POST /ops/companies`: tạo công ty (gói Enterprise), domain email, hợp đồng và owner đầu tiên
  là tài khoản managed với mật khẩu tạm. Mật khẩu tạm chỉ trả đúng một lần.
- `GET /ops/companies[/{id}]`, `PUT /ops/companies/{id}/contract`: xem và đổi hạn mức hợp đồng.
- `POST /ops/companies/{id}/owners`: cấp lại owner khi công ty mất owner (có lý do bắt buộc,
  ghi nhật ký). Cấp mật khẩu tạm mới và thu hồi mọi phiên của tài khoản đó.

Quyền Operator kiểm tra ở `ops.require_operator`. Mọi thay đổi ghi nhật ký của workspace (hiện
cho owner/admin công ty đó), nên công ty thấy Operator đã làm gì.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth import managed
from ...auth.accounts import AccountError, find_user_by_email, normalize_email, unique_slug
from ...auth.audit import record
from ...auth.rbac import OWNER
from ...auth.seats import seats_used
from ...auth.sessions import now, revoke_all
from ...auth.workspaces import WorkspaceError, add_member, membership_of
from ...billing.contracts import contract_status
from ...core.plans import TECH_MAX_FILES
from ...store.models import (
    LEAD_STATUSES,
    ContactLead,
    Membership,
    Tenant,
    TenantContract,
    TenantDomain,
    User,
)
from ..deps import SessionDep, client_ip
from .ops import OperatorDep

router = APIRouter(tags=["ops"])

LeadStatus = Literal["new", "contacted", "closed"]
MAX_LIST = 200


def _bad(exc: Exception, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(code, str(exc))


_CONFLICTS = ("email đã có tài khoản", "email thuộc tài khoản không phải của công ty này")


def _status_of(exc: Exception) -> int:
    """409 khi xung đột với dữ liệu có sẵn (email đã có tài khoản...), 400 khi dữ liệu sai."""
    if isinstance(exc, WorkspaceError) or str(exc) in _CONFLICTS:
        return status.HTTP_409_CONFLICT
    return status.HTTP_400_BAD_REQUEST


# --- Yêu cầu tư vấn ---

class LeadOut(BaseModel):
    id: uuid.UUID
    topic: str
    name: str
    email: str
    company: str | None
    size: str | None
    message: str
    status: LeadStatus
    operator_note: str | None
    created_at: datetime
    updated_at: datetime | None


class LeadPatch(BaseModel):
    status: LeadStatus | None = None
    operator_note: str | None = Field(default=None, max_length=1000)


def _lead_out(lead: ContactLead) -> LeadOut:
    return LeadOut(id=lead.id, topic=lead.topic, name=lead.name, email=lead.email,
                   company=lead.company, size=lead.size, message=lead.message,
                   status=lead.status,  # type: ignore[arg-type]
                   operator_note=lead.operator_note, created_at=lead.created_at,
                   updated_at=lead.updated_at)


@router.get("/ops/leads")
def list_leads(session: SessionDep, _op: OperatorDep,
               status_filter: Annotated[LeadStatus | Literal["all"],
                                        Query(alias="status")] = "new") -> list[LeadOut]:
    """Mặc định chỉ yêu cầu mới, cũ nhất trước; trạng thái khác hoặc `all` thì mới nhất trước."""
    stmt = select(ContactLead)
    if status_filter != "all":
        stmt = stmt.where(ContactLead.status == status_filter)
    order = (ContactLead.created_at.asc() if status_filter == "new"
             else ContactLead.created_at.desc())
    return [_lead_out(x) for x in session.scalars(stmt.order_by(order).limit(MAX_LIST))]


@router.patch("/ops/leads/{lead_id}")
def patch_lead(lead_id: uuid.UUID, body: LeadPatch, session: SessionDep,
               _op: OperatorDep) -> LeadOut:
    lead = session.get(ContactLead, lead_id)
    if lead is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "không tìm thấy")
    if body.status is not None:
        assert body.status in LEAD_STATUSES
        lead.status = body.status
    if "operator_note" in body.model_fields_set:
        lead.operator_note = (body.operator_note or "").strip() or None
    session.commit()
    return _lead_out(lead)


# --- Công ty Enterprise ---

class ContractIn(BaseModel):
    """Cột để trống (null) là dùng hạn mức mặc định của gói Enterprise."""

    seat_limit: int | None = Field(default=None, ge=1, le=1_000_000)
    repo_limit: int | None = Field(default=None, ge=1, le=1_000_000)
    max_files: int | None = Field(default=None, ge=1, le=TECH_MAX_FILES)
    ends_at: datetime | None = None
    temp_password_ttl_hours: int = Field(default=managed.TTL_DEFAULT_HOURS,
                                         ge=managed.TTL_MIN_HOURS, le=managed.TTL_MAX_HOURS)
    note: str = Field(default="", max_length=2000)


class CompanyCreate(ContractIn):
    name: str = Field(min_length=2, max_length=200)
    domain: str = Field(min_length=4, max_length=255)
    owner_email: str = Field(min_length=3, max_length=320)
    owner_name: str = Field(default="", max_length=200)


class CompanyOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    plan: str
    created_at: datetime
    domains: list[str]
    owners: list[str]
    seats_used: int
    seat_limit: int | None
    repo_limit: int | None
    max_files: int | None
    ends_at: datetime | None
    # active, expiring (còn dưới 30 ngày), grace (đã hết hạn, còn ân hạn), expired (khoá chờ
    # gia hạn); xem billing/contracts.py.
    contract_state: str
    days_left: int | None
    locks_at: datetime | None
    temp_password_ttl_hours: int
    note: str


class TempCredential(BaseModel):
    """Chỉ trả đúng một lần lúc cấp; DB chỉ lưu hash nên không đọc lại được."""

    email: str
    temp_password: str
    expires_at: datetime


class CompanyCreated(BaseModel):
    company: CompanyOut
    owner: TempCredential


class OwnerIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = Field(default="", max_length=200)
    # Lý do cấp lại owner (đã xác minh với ai): bắt buộc, ghi vào nhật ký.
    reason: str = Field(min_length=10, max_length=500)


def _company_out(db: Session, tenant: Tenant) -> CompanyOut:
    contract = db.get(TenantContract, tenant.id)
    domains = db.scalars(select(TenantDomain.domain).where(TenantDomain.tenant_id == tenant.id)
                         .order_by(TenantDomain.domain))
    owners = db.scalars(select(User.email).join(Membership, Membership.user_id == User.id)
                        .where(Membership.tenant_id == tenant.id, Membership.role == OWNER,
                               Membership.is_active.is_(True)).order_by(User.email))
    status_ = contract_status(contract, now())
    return CompanyOut(
        id=tenant.id, name=tenant.name, slug=tenant.slug, plan=tenant.plan,
        created_at=tenant.created_at, domains=list(domains), owners=list(owners),
        seats_used=seats_used(db, tenant.id),
        seat_limit=contract.seat_limit if contract else None,
        repo_limit=contract.repo_limit if contract else None,
        max_files=contract.max_files if contract else None,
        ends_at=contract.ends_at if contract else None,
        contract_state=status_.state, days_left=status_.days_left, locks_at=status_.locks_at,
        temp_password_ttl_hours=(contract.temp_password_ttl_hours if contract
                                 else managed.TTL_DEFAULT_HOURS),
        note=contract.note if contract else "")


def _enterprise(db: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None or tenant.plan != "enterprise":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "không tìm thấy công ty Enterprise")
    return tenant


def _apply_contract(contract: TenantContract, body: ContractIn) -> None:
    contract.seat_limit = body.seat_limit
    contract.repo_limit = body.repo_limit
    contract.max_files = body.max_files
    if contract.ends_at != body.ends_at:
        # Hạn mới (gia hạn): nhắc lại từ đầu cho kỳ hạn mới.
        contract.reminder_30_at = contract.reminder_7_at = contract.reminder_expired_at = None
    contract.ends_at = body.ends_at
    contract.temp_password_ttl_hours = body.temp_password_ttl_hours
    contract.note = body.note.strip()


@router.get("/ops/companies")
def list_companies(session: SessionDep, _op: OperatorDep,
                   within_days: Annotated[int | None, Query(ge=0, le=3650)] = None,
                   ) -> list[CompanyOut]:
    """Mọi công ty Enterprise, mới nhất trước. `within_days`: chỉ công ty có hợp đồng hết hạn
    trong ngần ấy ngày tới (kể cả đã hết hạn), hết hạn sớm nhất trước, để gia hạn kịp."""
    tenants = session.scalars(select(Tenant).where(Tenant.plan == "enterprise")
                              .order_by(Tenant.created_at.desc()).limit(MAX_LIST))
    rows = [_company_out(session, t) for t in tenants]
    if within_days is None:
        return rows
    horizon = now() + timedelta(days=within_days)
    due = [r for r in rows if r.ends_at is not None and r.ends_at <= horizon]
    return sorted(due, key=lambda r: r.ends_at or horizon)


@router.get("/ops/companies/{tenant_id}")
def get_company(tenant_id: uuid.UUID, session: SessionDep, _op: OperatorDep) -> CompanyOut:
    return _company_out(session, _enterprise(session, tenant_id))


@router.post("/ops/companies", status_code=status.HTTP_201_CREATED)
def create_company(body: CompanyCreate, request: Request, session: SessionDep,
                   _op: OperatorDep) -> CompanyCreated:
    """Tạo công ty Enterprise cùng owner đầu tiên (tài khoản managed, mật khẩu tạm). Mọi bước
    trong một giao dịch: lỗi ở bước nào thì không tạo gì."""
    try:
        domain = managed.normalize_domain(body.domain)
        owner_email = normalize_email(body.owner_email)
    except AccountError as exc:
        raise _bad(exc) from exc
    if managed.email_domain(owner_email) != domain:
        raise _bad(AccountError("email owner phải thuộc domain của công ty"))
    if session.scalar(select(TenantDomain.domain)
                      .where(TenantDomain.domain == domain,
                             TenantDomain.verified_at.is_not(None))):
        raise _bad(AccountError("domain này đã thuộc một công ty"), status.HTTP_409_CONFLICT)

    at = now()
    clean = body.name.strip()
    tenant = Tenant(slug=unique_slug(session, clean), name=clean[:200], plan="enterprise")
    session.add(tenant)
    session.flush()
    session.add(TenantDomain(tenant_id=tenant.id, domain=domain, verified_at=at,
                             verified_by="operator"))
    contract = TenantContract(tenant_id=tenant.id)
    _apply_contract(contract, body)
    session.add(contract)
    session.flush()
    try:
        user, password, expires = managed.create_managed_account(
            session, tenant, email=owner_email, name=body.owner_name,
            ttl_hours=body.temp_password_ttl_hours, at=at)
        add_member(session, tenant.id, user, OWNER)
    except WorkspaceError as exc:
        session.rollback()
        raise _bad(exc) from exc
    except AccountError as exc:
        session.rollback()
        raise _bad(exc, _status_of(exc)) from exc
    record(session, "platform.tenant_provisioned", tenant_id=tenant.id, target_id=user.id,
           details={"name": tenant.name, "domain": domain, "owner": owner_email,
                    "seat_limit": body.seat_limit, "repo_limit": body.repo_limit,
                    "max_files": body.max_files}, ip=client_ip(request))
    session.commit()
    return CompanyCreated(company=_company_out(session, tenant),
                          owner=TempCredential(email=owner_email, temp_password=password,
                                               expires_at=expires))


@router.put("/ops/companies/{tenant_id}/contract")
def update_contract(tenant_id: uuid.UUID, body: ContractIn, request: Request,
                    session: SessionDep, _op: OperatorDep) -> CompanyOut:
    tenant = _enterprise(session, tenant_id)
    contract = session.get(TenantContract, tenant.id)
    if contract is None:
        contract = TenantContract(tenant_id=tenant.id)
        session.add(contract)
    before = {"seat_limit": contract.seat_limit, "repo_limit": contract.repo_limit,
              "max_files": contract.max_files}
    _apply_contract(contract, body)
    record(session, "platform.contract_updated", tenant_id=tenant.id,
           details={"from": before,
                    "to": {"seat_limit": body.seat_limit, "repo_limit": body.repo_limit,
                           "max_files": body.max_files}}, ip=client_ip(request))
    session.commit()
    return _company_out(session, tenant)


class CompanyDelete(BaseModel):
    confirm_name: str = Field(min_length=1, max_length=200)


@router.delete("/ops/companies/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(tenant_id: uuid.UUID, body: CompanyDelete, request: Request,
                   session: SessionDep, _op: OperatorDep) -> Response:
    """Xoá công ty Enterprise cùng mọi dữ liệu và tài khoản nhân viên của nó (không hoàn tác
    được). Phải gõ đúng tên công ty. Nhật ký ghi ở cấp nền tảng vì công ty không còn."""
    tenant = _enterprise(session, tenant_id)
    if body.confirm_name.strip() != tenant.name:
        raise _bad(AccountError("tên xác nhận không khớp"))
    record(session, "platform.tenant_deleted", details={"name": tenant.name, "slug": tenant.slug},
           ip=client_ip(request))
    session.delete(tenant)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/ops/companies/{tenant_id}/owners")
def reissue_owner(tenant_id: uuid.UUID, body: OwnerIn, request: Request, session: SessionDep,
                  _op: OperatorDep) -> TempCredential:
    """Cấp lại owner cho công ty (mất owner, hoặc owner quên mật khẩu và không tự khôi phục
    được). Email mới: tạo tài khoản managed. Email là tài khoản managed của công ty này: đặt
    làm owner (nếu chưa) và cấp mật khẩu tạm mới. Tài khoản của công ty khác hoặc tài khoản
    cá nhân: từ chối, vì tài khoản managed không chuyển đổi hay đổi công ty."""
    tenant = _enterprise(session, tenant_id)
    try:
        email = normalize_email(body.email)
        existing = find_user_by_email(session, email)
        at = now()
        ttl = managed.ttl_hours_of(session, tenant.id)
        if existing is None:
            user, password, expires = managed.create_managed_account(
                session, tenant, email=email, name=body.name, ttl_hours=ttl, at=at)
        else:
            if existing.account_kind != "managed" or existing.managed_tenant_id != tenant.id:
                raise AccountError("email thuộc tài khoản không phải của công ty này")
            user = existing
            password, expires = managed.issue_temp_password(user, ttl_hours=ttl, at=at)
            revoke_all(session, user.id)
            user.is_active = True
        member = membership_of(session, tenant.id, user.id)
        if member is None:
            add_member(session, tenant.id, user, OWNER)
        else:
            member.role = OWNER
            member.is_active = True
    except (AccountError, WorkspaceError) as exc:
        session.rollback()
        raise _bad(exc, _status_of(exc)) from exc
    record(session, "platform.owner_reissued", tenant_id=tenant.id, target_id=user.id,
           details={"email": email, "reason": body.reason.strip()}, ip=client_ip(request))
    session.commit()
    return TempCredential(email=email, temp_password=password, expires_at=expires)

"""Quyền repo chặt cho workspace Enterprise: nhóm thành viên, ma trận "ai thấy repo nào", khoá
chặt mọi repo, và xuất nhật ký (docs/design/enterprise-plan.md mục 5).

- Nhóm: owner/admin tạo nhóm, thêm thành viên, cấp quyền viewer/maintainer của cả nhóm trên repo.
  Quyền hiệu lực của một người là quyền cao nhất trong quyền cấp riêng và quyền qua nhóm
  (`auth/rbac.py::repo_role_of`). Chỉ có tác dụng khi repo ở chế độ `manual`.
- Ma trận (`GET /admin/access-matrix`): với mỗi thành viên không phải owner/admin, repo nào họ
  thấy, ở mức nào và do đâu (cấp riêng, tên nhóm, hay cả workspace).
- Xuất nhật ký CSV hoặc JSON, ghi lại việc xuất.

Mọi API ở đây chỉ dành cho gói có `access_groups` (Enterprise) và cho owner/admin.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...auth import dns_verify, mfa
from ...auth.accounts import AccountError
from ...auth.audit import AuditAction, list_events, record
from ...auth.managed import normalize_domain
from ...auth.policy import members_without_mfa, policy_of
from ...auth.rate_limit import SendLimiter
from ...auth.rbac import ADMIN, MAINTAINER, OWNER
from ...auth.seats import lock_tenant
from ...auth.sessions import now
from ...billing.contracts import limits_for, tenant_contract_status
from ...core.errors import NotFoundError
from ...core.plans import require_access_groups
from ...store.models import (
    MemberGroup,
    MemberGroupMember,
    Membership,
    Repo,
    RepoAccess,
    RepoGroupAccess,
    TenantDomain,
    TenantPolicy,
    User,
)
from ..auth_schemas import RepoAccessIn
from ..deps import AdminDep, Principal, SessionDep, client_ip
from .admin_users import audit_ip_rule

router = APIRouter(prefix="/admin", tags=["admin"])

MAX_EXPORT = 50_000
EXPORT_PAGE = 100


def _enterprise(session: Session, admin: Principal) -> None:
    require_access_groups(limits_for(session, admin.tenant))


def _commit_or_conflict(session: Session, message: str) -> None:
    """Commit; vi phạm ràng buộc duy nhất (hai request cùng lúc vượt qua bước kiểm tra trước) thì
    409 thay vì 500."""
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from exc


# --- Nhóm ---

class GroupIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=300)


class GroupPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=300)


class GroupRepoGrant(BaseModel):
    repo_id: uuid.UUID
    role: Literal["viewer", "maintainer"]


class GroupOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    created_at: datetime
    member_ids: list[uuid.UUID]
    repos: list[GroupRepoGrant]


def _group(session: Session, tenant_id: uuid.UUID, group_id: uuid.UUID) -> MemberGroup:
    group = session.get(MemberGroup, (tenant_id, group_id))
    if group is None:
        raise NotFoundError("group")
    return group


def _group_out(session: Session, group: MemberGroup) -> GroupOut:
    members = session.scalars(select(MemberGroupMember.user_id)
                              .where(MemberGroupMember.tenant_id == group.tenant_id,
                                     MemberGroupMember.group_id == group.id))
    repos = session.execute(select(RepoGroupAccess.repo_id, RepoGroupAccess.role)
                            .where(RepoGroupAccess.tenant_id == group.tenant_id,
                                   RepoGroupAccess.group_id == group.id)).all()
    return GroupOut(id=group.id, name=group.name, description=group.description,
                    created_at=group.created_at, member_ids=sorted(members),
                    repos=[GroupRepoGrant(repo_id=r, role=role)  # type: ignore[arg-type]
                           for r, role in repos])


def _name_taken(session: Session, tenant_id: uuid.UUID, name: str,
                except_id: uuid.UUID | None = None) -> bool:
    stmt = select(MemberGroup.id).where(MemberGroup.tenant_id == tenant_id,
                                        func.lower(MemberGroup.name) == name.lower())
    found = session.scalar(stmt)
    return found is not None and found != except_id


@router.get("/groups")
def list_groups(session: SessionDep, admin: AdminDep) -> list[GroupOut]:
    _enterprise(session, admin)
    groups = session.scalars(select(MemberGroup).where(MemberGroup.tenant_id == admin.tenant.id)
                             .order_by(func.lower(MemberGroup.name)))
    return [_group_out(session, g) for g in groups]


@router.post("/groups", status_code=status.HTTP_201_CREATED)
def create_group(body: GroupIn, request: Request, session: SessionDep,
                 admin: AdminDep) -> GroupOut:
    _enterprise(session, admin)
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "tên nhóm cần ít nhất 2 ký tự")
    if _name_taken(session, admin.tenant.id, name):
        raise HTTPException(status.HTTP_409_CONFLICT, "đã có nhóm cùng tên")
    group = MemberGroup(id=uuid.uuid4(), tenant_id=admin.tenant.id, name=name,
                        description=body.description.strip())
    session.add(group)
    record(session, "group.created", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"group_id": str(group.id), "name": name}, ip=client_ip(request))
    _commit_or_conflict(session, "đã có nhóm cùng tên")
    return _group_out(session, group)


@router.patch("/groups/{group_id}")
def patch_group(group_id: uuid.UUID, body: GroupPatch, request: Request, session: SessionDep,
                admin: AdminDep) -> GroupOut:
    _enterprise(session, admin)
    group = _group(session, admin.tenant.id, group_id)
    old = group.name
    if body.name is not None:
        name = body.name.strip()
        if len(name) < 2:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "tên nhóm cần ít nhất 2 ký tự")
        if _name_taken(session, admin.tenant.id, name, except_id=group.id):
            raise HTTPException(status.HTTP_409_CONFLICT, "đã có nhóm cùng tên")
        group.name = name
    if body.description is not None:
        group.description = body.description.strip()
    record(session, "group.updated", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"group_id": str(group.id), "from": old, "name": group.name},
           ip=client_ip(request))
    _commit_or_conflict(session, "đã có nhóm cùng tên")
    return _group_out(session, group)


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(group_id: uuid.UUID, request: Request, session: SessionDep,
                 admin: AdminDep) -> Response:
    """Xoá nhóm: mọi thành viên mất quyền repo mà nhóm đã cấp cho họ."""
    _enterprise(session, admin)
    group = _group(session, admin.tenant.id, group_id)
    record(session, "group.deleted", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"group_id": str(group.id), "name": group.name}, ip=client_ip(request))
    session.delete(group)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/groups/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def add_group_member(group_id: uuid.UUID, user_id: uuid.UUID, request: Request,
                     session: SessionDep, admin: AdminDep) -> Response:
    _enterprise(session, admin)
    group = _group(session, admin.tenant.id, group_id)
    if session.get(Membership, (admin.tenant.id, user_id)) is None:
        raise NotFoundError("user")
    if session.get(MemberGroupMember, (admin.tenant.id, group.id, user_id)) is None:
        session.add(MemberGroupMember(tenant_id=admin.tenant.id, group_id=group.id,
                                      user_id=user_id))
        record(session, "group.member_added", tenant_id=admin.tenant.id,
               actor_id=admin.user.id, target_id=user_id,
               details={"group_id": str(group.id), "name": group.name}, ip=client_ip(request))
    # Hai request thêm cùng người cùng lúc (trùng khoá chính), hoặc người đó vừa bị gỡ khỏi
    # workspace (khoá ngoại).
    _commit_or_conflict(session, "thành viên đã ở trong nhóm hoặc không còn trong workspace")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/groups/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_group_member(group_id: uuid.UUID, user_id: uuid.UUID, request: Request,
                        session: SessionDep, admin: AdminDep) -> Response:
    _enterprise(session, admin)
    group = _group(session, admin.tenant.id, group_id)
    row = session.get(MemberGroupMember, (admin.tenant.id, group.id, user_id))
    if row is None:
        raise NotFoundError("member")
    record(session, "group.member_removed", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           target_id=user_id, details={"group_id": str(group.id), "name": group.name},
           ip=client_ip(request))
    session.delete(row)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/groups/{group_id}/repos/{repo_id}")
def grant_group_repo(group_id: uuid.UUID, repo_id: uuid.UUID, body: RepoAccessIn,
                     request: Request, session: SessionDep, admin: AdminDep) -> GroupOut:
    """Cấp (hoặc đổi) quyền của cả nhóm trên một repo; có hiệu lực khi repo ở chế độ manual."""
    _enterprise(session, admin)
    group = _group(session, admin.tenant.id, group_id)
    repo = session.get(Repo, repo_id)
    if repo is None or repo.tenant_id != admin.tenant.id:
        raise NotFoundError("repo")
    row = session.get(RepoGroupAccess, (admin.tenant.id, repo.id, group.id))
    old = None if row is None else row.role
    if row is None:
        session.add(RepoGroupAccess(tenant_id=admin.tenant.id, repo_id=repo.id,
                                    group_id=group.id, role=body.role,
                                    granted_by=admin.user.id))
    else:
        row.role = body.role
    if old != body.role:
        record(session, "group.repo_granted", tenant_id=admin.tenant.id,
               actor_id=admin.user.id,
               details={"group_id": str(group.id), "group": group.name,
                        "repo_id": str(repo.id), "name": repo.name, "role": body.role,
                        "from": old}, ip=client_ip(request))
    _commit_or_conflict(session, "quyền của nhóm trên repo vừa được đổi; tải lại rồi thử lại")
    return _group_out(session, group)


@router.delete("/groups/{group_id}/repos/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_group_repo(group_id: uuid.UUID, repo_id: uuid.UUID, request: Request,
                      session: SessionDep, admin: AdminDep) -> Response:
    _enterprise(session, admin)
    group = _group(session, admin.tenant.id, group_id)
    row = session.get(RepoGroupAccess, (admin.tenant.id, repo_id, group.id))
    if row is None:
        raise NotFoundError("access")
    repo = session.get(Repo, repo_id)
    record(session, "group.repo_revoked", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"group_id": str(group.id), "group": group.name, "repo_id": str(repo_id),
                    "name": repo.name if repo else "", "role": row.role},
           ip=client_ip(request))
    session.delete(row)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Ma trận quyền ---

class MatrixRepo(BaseModel):
    id: uuid.UUID
    name: str
    access_mode: str


class MatrixMember(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    is_active: bool
    groups: list[str]


class MatrixCell(BaseModel):
    user_id: uuid.UUID
    repo_id: uuid.UUID
    access: Literal["viewer", "maintainer"]
    # Do đâu có quyền: "workspace" (repo ở chế độ tenant), "direct" (cấp riêng) hoặc tên nhóm.
    via: list[str]


class MatrixOut(BaseModel):
    repos: list[MatrixRepo]
    members: list[MatrixMember]
    cells: list[MatrixCell]
    note: str


MATRIX_NOTE = ("Owner và admin thấy mọi repo nên không có trong ma trận. Repo ở chế độ `github` "
               "chỉ owner/admin thấy.")


@router.get("/access-matrix")
def access_matrix(session: SessionDep, admin: AdminDep) -> MatrixOut:
    """Ai thấy repo nào, ở mức nào và do đâu (chỉ thành viên không phải owner/admin)."""
    _enterprise(session, admin)
    tid = admin.tenant.id
    repos = list(session.scalars(select(Repo).where(Repo.tenant_id == tid).order_by(Repo.name)))
    rows = session.execute(select(User, Membership)
                           .join(Membership, Membership.user_id == User.id)
                           .where(Membership.tenant_id == tid)
                           .order_by(User.email)).all()
    people = [(u, m) for u, m in rows if m.role not in (OWNER, ADMIN)]
    group_names = {g.id: g.name for g in session.scalars(
        select(MemberGroup).where(MemberGroup.tenant_id == tid))}
    groups_of: dict[uuid.UUID, list[uuid.UUID]] = {}
    for gm in session.scalars(select(MemberGroupMember)
                              .where(MemberGroupMember.tenant_id == tid)):
        groups_of.setdefault(gm.user_id, []).append(gm.group_id)
    direct: dict[tuple[uuid.UUID, uuid.UUID], str] = {
        (a.repo_id, a.user_id): a.role for a in session.scalars(
            select(RepoAccess).where(RepoAccess.tenant_id == tid,
                                     RepoAccess.source == "manual"))}
    grants: dict[uuid.UUID, dict[uuid.UUID, str]] = {}
    for g in session.scalars(select(RepoGroupAccess).where(RepoGroupAccess.tenant_id == tid)):
        grants.setdefault(g.repo_id, {})[g.group_id] = g.role

    cells: list[MatrixCell] = []
    for user, _member in people:
        mine = groups_of.get(user.id, [])
        for repo in repos:
            if repo.access_mode == "github":
                continue
            roles: list[str] = []
            via: list[str] = []
            if (repo.id, user.id) in direct:
                roles.append(direct[(repo.id, user.id)])
                via.append("direct")
            for gid in mine:
                role = grants.get(repo.id, {}).get(gid)
                if role is not None:
                    roles.append(role)
                    via.append(group_names.get(gid, "nhóm"))
            if repo.access_mode == "tenant":
                via.insert(0, "workspace")
            elif not roles:
                continue
            access: Literal["viewer", "maintainer"] = (
                "maintainer" if MAINTAINER in roles else "viewer")
            cells.append(MatrixCell(user_id=user.id, repo_id=repo.id, access=access, via=via))
    return MatrixOut(
        repos=[MatrixRepo(id=r.id, name=r.name, access_mode=r.access_mode) for r in repos],
        members=[MatrixMember(id=u.id, email=u.email, name=u.name, role=m.role,
                              is_active=m.is_active and u.is_active,
                              groups=sorted(group_names[g] for g in groups_of.get(u.id, [])
                                            if g in group_names))
                 for u, m in people],
        cells=cells, note=MATRIX_NOTE)


class LockdownOut(BaseModel):
    changed: int


@router.post("/access/lockdown")
def lockdown(request: Request, session: SessionDep, admin: AdminDep) -> LockdownOut:
    """Đưa mọi repo đang ở chế độ `tenant` (ai trong workspace cũng thấy) về `manual`: chỉ
    owner/admin và người được cấp mới thấy. Dùng cho workspace có repo tạo trước khi repo mới
    mặc định là manual."""
    _enterprise(session, admin)
    repos = list(session.scalars(select(Repo).where(Repo.tenant_id == admin.tenant.id,
                                                    Repo.access_mode == "tenant")))
    for repo in repos:
        repo.access_mode = "manual"
        record(session, "repo.access_mode_changed", tenant_id=admin.tenant.id,
               actor_id=admin.user.id,
               details={"repo_id": str(repo.id), "name": repo.name, "from": "tenant",
                        "to": "manual"}, ip=client_ip(request))
    session.commit()
    return LockdownOut(changed=len(repos))


# --- Chính sách bảo mật ---

class PolicyIn(BaseModel):
    require_mfa: bool = False
    # None: theo mặc định hệ thống (30 ngày, trượt).
    session_max_hours: int | None = Field(default=None, ge=1, le=720)


class PolicyOut(PolicyIn):
    # Thành viên đang hoạt động chưa bật MFA: bật `require_mfa` thì họ bị chặn tới khi thiết lập.
    members_without_mfa: int
    contract_state: str
    contract_ends_at: datetime | None
    contract_locks_at: datetime | None


def _policy_out(session: Session, admin: Principal) -> PolicyOut:
    policy = policy_of(session, admin.tenant.id)
    contract = tenant_contract_status(session, admin.tenant, now())
    assert contract is not None  # đã qua _enterprise
    return PolicyOut(
        require_mfa=policy.require_mfa if policy else False,
        session_max_hours=policy.session_max_hours if policy else None,
        members_without_mfa=members_without_mfa(session, admin.tenant.id),
        contract_state=contract.state, contract_ends_at=contract.ends_at,
        contract_locks_at=contract.locks_at)


@router.get("/policy")
def get_policy(session: SessionDep, admin: AdminDep) -> PolicyOut:
    _enterprise(session, admin)
    return _policy_out(session, admin)


@router.put("/policy")
def set_policy(body: PolicyIn, request: Request, session: SessionDep,
               admin: AdminDep) -> PolicyOut:
    """Đặt chính sách bảo mật của công ty. Bật `require_mfa`: thành viên chưa bật MFA bị chặn
    dùng workspace (403 `mfa_setup_required`) cho tới khi thiết lập; họ vẫn vào được trang tài
    khoản để làm việc đó."""
    _enterprise(session, admin)
    policy = policy_of(session, admin.tenant.id)
    before = {"require_mfa": policy.require_mfa if policy else False,
              "session_max_hours": policy.session_max_hours if policy else None}
    if body.require_mfa and not before["require_mfa"]:
        # Tránh khoá cả công ty: máy chủ phải hỗ trợ MFA, và người bật phải đã bật MFA (nếu
        # không chính họ bị chặn ngay và không tắt lại được chính sách).
        if not mfa.is_available():
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "máy chủ chưa cấu hình xác thực 2 lớp nên chưa bật bắt buộc MFA được")
        if not mfa.is_enabled(session, admin.user.id):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "bạn cần bật MFA cho tài khoản của mình trước khi bắt buộc MFA "
                                "cho cả công ty")
    if policy is None:
        policy = TenantPolicy(tenant_id=admin.tenant.id)
        session.add(policy)
    policy.require_mfa = body.require_mfa
    policy.session_max_hours = body.session_max_hours
    after = {"require_mfa": body.require_mfa, "session_max_hours": body.session_max_hours}
    if before != after:
        record(session, "workspace.policy_changed", tenant_id=admin.tenant.id,
               actor_id=admin.user.id, details={"from": before, "to": after},
               ip=client_ip(request))
    # Hai admin lưu chính sách lần đầu cùng lúc: cả hai cùng chèn dòng tenant_policies.
    _commit_or_conflict(session, "chính sách vừa được người khác lưu, tải lại rồi thử lại")
    return _policy_out(session, admin)


# --- Domain công ty (xác minh bằng bản ghi TXT) ---

class DomainOut(BaseModel):
    domain: str
    verified: bool
    verified_by: str | None
    # Bản ghi cần thêm ở DNS khi chưa xác minh.
    txt_name: str | None
    txt_value: str | None
    # Số thành viên đang dùng email thuộc domain này (chặn xoá khi còn người dùng).
    accounts: int


class DomainIn(BaseModel):
    domain: str = Field(min_length=4, max_length=255)


def _domain_out(session: Session, tenant_id: uuid.UUID, row: TenantDomain) -> DomainOut:
    accounts = session.scalar(
        select(func.count()).select_from(Membership).join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == tenant_id,
               func.lower(User.email).like(f"%@{row.domain}"))) or 0
    verified = row.verified_at is not None
    return DomainOut(
        domain=row.domain, verified=verified, verified_by=row.verified_by,
        txt_name=None if verified else dns_verify.record_name(row.domain),
        txt_value=(None if verified or row.verify_token is None
                   else dns_verify.record_value(row.verify_token)),
        accounts=accounts)


def _domain_row(session: Session, tenant_id: uuid.UUID, domain: str) -> TenantDomain:
    # Chuẩn hoá như `normalize_domain` (`acme.com.` và `@acme.com` là `acme.com`), nhưng không
    # chặn domain miễn phí hay sai định dạng: chỉ để tìm dòng đã có.
    row = session.get(TenantDomain, (tenant_id, domain.strip().lower().lstrip("@").rstrip(".")))
    if row is None:
        raise NotFoundError("domain")
    return row


@router.get("/domains")
def list_domains(session: SessionDep, admin: AdminDep) -> list[DomainOut]:
    _enterprise(session, admin)
    rows = session.scalars(select(TenantDomain).where(TenantDomain.tenant_id == admin.tenant.id)
                           .order_by(TenantDomain.domain))
    return [_domain_out(session, admin.tenant.id, r) for r in rows]


@router.post("/domains", status_code=status.HTTP_201_CREATED)
def add_domain(body: DomainIn, request: Request, session: SessionDep,
               admin: AdminDep) -> DomainOut:
    """Thêm domain chờ xác minh. Chưa xác minh thì chưa cấp được tài khoản theo domain này."""
    _enterprise(session, admin)
    try:
        domain = normalize_domain(body.domain)
    except AccountError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    # Khoá tenant để đếm giới hạn domain đúng khi hai request thêm domain song song.
    lock_tenant(session, admin.tenant.id)
    row = session.get(TenantDomain, (admin.tenant.id, domain))
    if row is not None:
        return _domain_out(session, admin.tenant.id, row)
    if session.scalar(select(TenantDomain.domain)
                      .where(TenantDomain.domain == domain,
                             TenantDomain.verified_at.is_not(None))):
        raise HTTPException(status.HTTP_409_CONFLICT, "domain này đã thuộc một công ty")
    count = session.scalar(select(func.count()).select_from(TenantDomain)
                           .where(TenantDomain.tenant_id == admin.tenant.id)) or 0
    if count >= dns_verify.MAX_DOMAINS_PER_TENANT:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"tối đa {dns_verify.MAX_DOMAINS_PER_TENANT} domain; xoá domain "
                            "không dùng trước")
    row = TenantDomain(tenant_id=admin.tenant.id, domain=domain,
                       verify_token=dns_verify.new_token())
    session.add(row)
    record(session, "domain.added", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"domain": domain}, ip=client_ip(request))
    _commit_or_conflict(session, "domain vừa được thêm; tải lại trang")
    return _domain_out(session, admin.tenant.id, row)


@router.post("/domains/{domain}/verify")
def verify_domain(domain: str, request: Request, session: SessionDep,
                  admin: AdminDep) -> DomainOut:
    """Hỏi DNS xem bản ghi TXT đã có chưa. 422 khi chưa thấy bản ghi đúng (DNS có thể chưa kịp
    cập nhật; thử lại sau). 429 khi bấm quá nhiều lần (`dns_limiter`).

    Việc hỏi DNS có thể mất tới 5 giây: kết thúc giao dịch (trả kết nối DB về pool) trước khi
    hỏi, rồi đọc lại dòng domain sau đó."""
    _enterprise(session, admin)
    # Đọc id trước commit: sau commit đối tượng ORM hết hạn, đọc lại sẽ truy vấn thêm.
    tenant_id, actor_id = admin.tenant.id, admin.user.id
    row = _domain_row(session, tenant_id, domain)
    if row.verified_at is not None:
        return _domain_out(session, tenant_id, row)
    limiter: SendLimiter = request.app.state.dns_limiter
    if not limiter.allow(f"dns:{tenant_id}", client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "đã thử xác minh nhiều lần, thử lại sau ít phút")
    name, token = dns_verify.record_name(row.domain), row.verify_token or ""
    session.commit()
    resolver: dns_verify.Resolver = request.app.state.dns
    proven = bool(token) and dns_verify.is_proven(resolver(name), token)
    row = _domain_row(session, tenant_id, domain)
    if row.verified_at is not None:
        # Request khác (bấm hai lần, hai tab) vừa xác minh xong trong lúc chờ DNS.
        return _domain_out(session, tenant_id, row)
    if not proven or row.verify_token != token:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"chưa thấy bản ghi TXT {name} với giá trị đúng; DNS có thể cần vài "
                            "phút để cập nhật")
    if session.scalar(select(TenantDomain.domain)
                      .where(TenantDomain.domain == row.domain,
                             TenantDomain.verified_at.is_not(None))):
        raise HTTPException(status.HTTP_409_CONFLICT, "domain này đã thuộc một công ty")
    row.verified_at = now()
    row.verified_by = "dns"
    row.verify_token = None
    record(session, "domain.verified", tenant_id=tenant_id, actor_id=actor_id,
           details={"domain": row.domain}, ip=client_ip(request))
    # Unique index chỉ cho một công ty xác minh mỗi domain: công ty khác vừa xác minh trước.
    _commit_or_conflict(session, "domain này đã thuộc một công ty")
    return _domain_out(session, tenant_id, row)


@router.delete("/domains/{domain}", status_code=status.HTTP_204_NO_CONTENT)
def delete_domain(domain: str, request: Request, session: SessionDep,
                  admin: AdminDep) -> Response:
    _enterprise(session, admin)
    # Khoá dòng tenant như khi cấp tài khoản (auth/provisioning.py đếm seat dưới cùng khoá), để
    # không xoá domain đúng lúc một tài khoản mới trên domain đó đang được tạo.
    lock_tenant(session, admin.tenant.id)
    row = _domain_row(session, admin.tenant.id, domain)
    if _domain_out(session, admin.tenant.id, row).accounts > 0:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "còn tài khoản dùng email thuộc domain này; gỡ họ trước")
    record(session, "domain.removed", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"domain": row.domain}, ip=client_ip(request))
    session.delete(row)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Xuất nhật ký ---

_CSV_COLUMNS = ["time", "action", "actor", "target", "ip", "details"]


def _csv_safe(value: str) -> str:
    """Ô bắt đầu bằng = + - @ bị Excel/Sheets hiểu là công thức: thêm dấu nháy phía trước."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _aware(value: datetime | None) -> datetime | None:
    """Thời điểm không có múi giờ (`?since=2026-01-01T00:00`) hiểu là UTC; so sánh thời điểm có
    và không có múi giờ làm Python lỗi (500)."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


@router.get("/audit/export")
def export_audit(request: Request, session: SessionDep, admin: AdminDep,
                 format: Literal["csv", "json"] = "csv",
                 since: Annotated[datetime | None, Query()] = None,
                 until: Annotated[datetime | None, Query()] = None,
                 action: Annotated[AuditAction | None, Query()] = None) -> Response:
    """Xuất nhật ký của workspace (mới nhất trước), tối đa `MAX_EXPORT` dòng. `since` / `until`
    lọc theo thời gian (không ghi múi giờ thì hiểu là UTC), lọc ngay trong SQL. IP ẩn theo cùng
    quy tắc với trang nhật ký (`audit_ip_rule`). Việc xuất cũng được ghi vào nhật ký."""
    _enterprise(session, admin)
    since, until = _aware(since), _aware(until)
    show_ip = audit_ip_rule(session, admin)
    rows: list[dict[str, object]] = []
    before: uuid.UUID | None = None
    while len(rows) < MAX_EXPORT:
        page = list_events(session, admin.tenant.id, limit=EXPORT_PAGE, before=before,
                           action=action, since=since, until=until)
        if not page:
            break
        for item in page:
            e = item.event
            rows.append({
                "time": e.created_at.isoformat(), "action": e.action,
                "actor": item.actor.email if item.actor else None,
                "target": item.target.email if item.target else None,
                "ip": e.ip if show_ip(e) else None, "details": dict(e.details or {})})
            if len(rows) >= MAX_EXPORT:
                break
        before = page[-1].event.id
        if len(page) < EXPORT_PAGE:
            break
    record(session, "audit.exported", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"format": format, "rows": len(rows)}, ip=client_ip(request))
    session.commit()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    headers = {"Content-Disposition": f'attachment; filename="audit-{stamp}.{format}"'}
    if format == "json":
        return Response(json.dumps({"items": rows}, ensure_ascii=False),
                        media_type="application/json", headers=headers)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_CSV_COLUMNS)
    for r in rows:
        writer.writerow([
            _csv_safe(str(r["time"])), _csv_safe(str(r["action"])),
            _csv_safe(str(r["actor"] or "")), _csv_safe(str(r["target"] or "")),
            _csv_safe(str(r["ip"] or "")),
            _csv_safe(json.dumps(r["details"], ensure_ascii=False))])
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers=headers)

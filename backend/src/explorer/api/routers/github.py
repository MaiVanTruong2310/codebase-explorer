"""Kết nối GitHub của workspace: trạng thái, danh sách repo App được đọc, gỡ kết nối, webhook.

Bước kết nối (cài App, cấp quyền) nằm ở `routers/auth.py` vì dùng chung luồng OAuth với
đăng nhập GitHub. Thiết kế: docs/design/github-private-repos-plan.md.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ...auth.audit import record
from ...auth.rbac import is_admin
from ...core.config import get_settings
from ...core.errors import NotFoundError
from ...github.app_auth import InstallationGoneError
from ...github.installations import (
    remove_installation,
    repos_by_github_id,
    set_suspended,
    tenant_installations,
)
from ...github.webhook_verify import verify_signature
from ...store.models import GitHubInstallation
from ..body import BodyTooLargeError, read_limited
from ..deps import AdminDep, PrincipalDep, SessionDep, client_ip
from ..schemas import GitHubInstallationOut, GitHubRepoOut, GitHubReposOut, GitHubStatusOut
from .auth import GitHubAppDep

router = APIRouter(tags=["github"])
log = logging.getLogger(__name__)

# Body webhook lớn hơn mức này thì bỏ (GitHub giới hạn 25 MB; sự kiện cần xử lý rất nhỏ).
MAX_WEBHOOK_BYTES = 1_000_000


@router.get("/github/status")
def github_status(session: SessionDep, principal: PrincipalDep,
                  app: GitHubAppDep) -> GitHubStatusOut:
    rows = tenant_installations(session, principal.tenant.id)
    connected = any(r.suspended_at is None for r in rows)
    settings = get_settings()
    return GitHubStatusOut(
        app_enabled=app is not None, connected=connected,
        connect_required=settings.github_connect_enforced and not connected,
        local_scan=settings.local_scan_allowed,
        can_manage=is_admin(principal.context),
        installations=[GitHubInstallationOut.model_validate(r) for r in rows])


@router.get("/github/repos")
def github_repos(session: SessionDep, admin: AdminDep, app: GitHubAppDep) -> GitHubReposOut:
    """Repo (kể cả private) mà các installation của workspace đọc được, để chọn repo quét.
    Chỉ owner/admin, vì chỉ họ thêm repo."""
    if app is None:
        raise NotFoundError("github app")
    tenant_id = admin.tenant.id
    added = repos_by_github_id(session, tenant_id)
    out: list[GitHubRepoOut] = []
    seen: set[int] = set()
    truncated = False
    unavailable: list[str] = []
    for row in tenant_installations(session, tenant_id):
        if row.suspended_at is not None:
            unavailable.append(row.account_login)
            continue
        try:
            listing = app.list_repositories(row.installation_id)
        except InstallationGoneError:
            unavailable.append(row.account_login)
            continue
        truncated = truncated or listing.truncated
        for r in listing.repos:
            if r.id in seen:
                continue
            seen.add(r.id)
            repo = added.get(r.id)
            out.append(GitHubRepoOut(id=r.id, owner=r.owner, name=r.name,
                                     full_name=r.full_name, private=r.private,
                                     default_branch=r.default_branch, url=r.url,
                                     added_repo_id=repo.id if repo else None))
    out.sort(key=lambda r: r.full_name.lower())
    return GitHubReposOut(repos=out, truncated=truncated, unavailable=unavailable)


@router.delete("/github/installations/{installation_id}",
               status_code=status.HTTP_204_NO_CONTENT)
def disconnect(installation_id: int, request: Request, session: SessionDep,
               admin: AdminDep, app: GitHubAppDep) -> Response:
    """Gỡ installation khỏi workspace (không gỡ App trên GitHub). Đồ thị của repo đã quét vẫn
    xem được; đọc code, kiểm commit mới và quét lại trả 409 cho tới khi kết nối lại
    (`app_auth.ensure_repo_access`)."""
    rows = remove_installation(session, installation_id, admin.tenant.id)
    if not rows:
        raise NotFoundError("installation")
    record(session, "github.disconnected", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"account": rows[0].account_login, "installation": installation_id,
                    "reason": "workspace"}, ip=client_ip(request))
    session.commit()
    if app is not None and not session.scalar(
            select(GitHubInstallation.installation_id)
            .where(GitHubInstallation.installation_id == installation_id).limit(1)):
        app.forget(installation_id)  # không còn workspace nào dùng: bỏ token đang cache
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/github/webhook", status_code=status.HTTP_204_NO_CONTENT)
async def webhook(request: Request, session: SessionDep, app: GitHubAppDep,
                  x_github_event: str | None = Header(default=None),
                  x_hub_signature_256: str | None = Header(default=None)) -> Response:
    """Sự kiện của GitHub App. Kiểm chữ ký trước khi đọc body. Hiện xử lý trực tiếp (chỉ vài
    câu lệnh DB); khi có hàng đợi job thì chuyển sang hàng đợi.

    - `installation` deleted: gỡ installation khỏi mọi workspace.
    - `installation` suspend / unsuspend: đánh dấu tạm ngưng.
    - Sự kiện khác: bỏ qua (204).
    """
    secret = get_settings().github_webhook_secret.get_secret_value().encode()
    if not secret:
        raise NotFoundError("webhook")
    try:
        body = await read_limited(request, MAX_WEBHOOK_BYTES)
    except BodyTooLargeError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "chữ ký không hợp lệ") from None
    if not verify_signature(secret, body, x_hub_signature_256):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "chữ ký không hợp lệ")
    try:
        payload: Any = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body không phải JSON") from exc
    if x_github_event != "installation" or not isinstance(payload, dict):
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    inst = payload.get("installation")
    iid = inst.get("id") if isinstance(inst, dict) else None
    action = payload.get("action")
    if not isinstance(iid, int):
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    if app is not None:
        app.forget(iid)
    # Lệnh DB đồng bộ: chạy trong threadpool, không chặn event loop.
    await run_in_threadpool(_apply_installation_event, session, iid, action)
    log.info("github webhook: installation %s %s", iid, action)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _apply_installation_event(session: Session, iid: int, action: object) -> None:
    if action == "deleted":
        for row in remove_installation(session, iid):
            record(session, "github.disconnected", tenant_id=row.tenant_id,
                   details={"account": row.account_login, "installation": iid,
                            "reason": "uninstalled"})
    elif action in ("suspend", "unsuspend"):
        set_suspended(session, iid, action == "suspend")
    session.commit()

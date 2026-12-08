"""Xoá hẳn một workspace (tenant) cùng mọi dữ liệu của nó: dùng chung cho owner tự xoá
workspace và Operator xoá công ty."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.seats import lock_tenant
from ..github.app_auth import GitHubApp
from ..store.models import GitHubInstallation, Repo, Tenant
from ..worker.scan_orchestrator import is_scanning


def delete_tenant(session: Session, tenant_id: uuid.UUID, app: GitHubApp | None,
                  before_delete: Callable[[Tenant], None] | None = None) -> bool:
    """Khoá dòng tenant và mọi repo (FOR UPDATE), 409 khi còn repo đang quét (như xoá một repo,
    api/routers/repos.py::delete_repo), rồi xoá và commit. Sau khi xoá, bỏ token GitHub App
    đang cache của các installation không còn workspace nào dùng. `before_delete` chạy trong
    cùng giao dịch, ngay trước lệnh xoá (ví dụ ghi nhật ký). False khi tenant không còn."""
    tenant = lock_tenant(session, tenant_id)
    if tenant is None:
        return False
    repos = session.scalars(select(Repo).where(Repo.tenant_id == tenant_id).with_for_update())
    if any(is_scanning(r) for r in repos):
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "còn repo đang quét, thử lại sau")
    installations = set(session.scalars(select(GitHubInstallation.installation_id)
                                        .where(GitHubInstallation.tenant_id == tenant_id)))
    if before_delete is not None:
        before_delete(tenant)
    session.delete(tenant)
    session.commit()
    if app is not None and installations:
        still_used = set(session.scalars(
            select(GitHubInstallation.installation_id)
            .where(GitHubInstallation.installation_id.in_(installations))))
        for iid in installations - still_used:
            app.forget(iid)
    return True

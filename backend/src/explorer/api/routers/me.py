"""Người dùng hiện tại (tài khoản test khi chưa có auth)."""

from __future__ import annotations

from fastapi import APIRouter

from ...core.errors import NotFoundError
from ...store.models import User
from ..deps import ContextDep, SessionDep
from ..schemas import MeOut

router = APIRouter(tags=["me"])


@router.get("/me")
def me(session: SessionDep, ctx: ContextDep) -> MeOut:
    user = session.get(User, ctx.user_id)
    if user is None:
        raise NotFoundError("user")
    return MeOut.model_validate(user)

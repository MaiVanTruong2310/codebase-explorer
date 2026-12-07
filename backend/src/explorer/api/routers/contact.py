"""Trang Liên hệ: khách gửi yêu cầu tư vấn (Enterprise, Teams, hỗ trợ, bảo mật).

Công khai, không cần đăng nhập. Yêu cầu lưu vào `contact_leads` để Operator xử lý ở /ops/leads.
Không lưu IP; chống spam bằng giới hạn tần suất theo email và theo IP (trong bộ nhớ một tiến
trình, như các thao tác gửi email khác). Không gửi email xác nhận cho khách ở bước này.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from ...auth.accounts import AccountError, normalize_email
from ...store.models import ContactLead
from ..deps import SendLimitDep, SessionDep, client_ip

router = APIRouter(tags=["contact"])

Topic = Literal["enterprise", "teams", "support", "security"]


class ContactIn(BaseModel):
    # Bỏ khoảng trắng hai đầu trước khi kiểm độ dài: tên/nội dung chỉ toàn dấu cách bị từ chối.
    model_config = ConfigDict(str_strip_whitespace=True)

    topic: Topic = "enterprise"
    name: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    company: str | None = Field(default=None, max_length=200)
    size: str | None = Field(default=None, max_length=32)
    message: str = Field(min_length=5, max_length=4000)


class ContactOut(BaseModel):
    accepted: bool = True
    # Mã tham chiếu hiển thị cho khách (đoạn đầu của id yêu cầu).
    reference: str


@router.post("/contact", status_code=status.HTTP_201_CREATED)
def send_contact(body: ContactIn, request: Request, session: SessionDep,
                 limiter: SendLimitDep) -> ContactOut:
    try:
        email = normalize_email(body.email)
    except AccountError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if not limiter.allow(f"contact:{email}", client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "đã gửi nhiều yêu cầu, thử lại sau ít phút")
    lead = ContactLead(topic=body.topic, name=body.name.strip(), email=email,
                       company=(body.company or "").strip() or None,
                       size=(body.size or "").strip() or None, message=body.message.strip())
    session.add(lead)
    session.commit()
    return ContactOut(reference=f"CE-{lead.id.hex[:8].upper()}")

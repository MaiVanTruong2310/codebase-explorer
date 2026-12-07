"""Trợ lý tư vấn (cáo tuyết) trên trang công khai.

Công khai, không cần đăng nhập, nên có hai lớp chặn lạm dụng và chi phí: trần lượt hỏi theo IP
và toàn hệ thống mỗi giờ (`Settings.assistant_*`, đếm trong bộ nhớ một tiến trình như các thao
tác gửi email), và giới hạn độ dài đầu vào/đầu ra (assistant/service.py).

Không lưu hội thoại và không ghi nội dung câu hỏi vào log. Giao diện gửi kèm vài lượt gần nhất
mỗi lần hỏi; backend không giữ trạng thái giữa các lần.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session, sessionmaker

from ...assistant import service
from ...assistant.llm import Turn
from ...billing.pricing import latest_price_table
from ...core.config import get_settings
from ..deps import AssistantLimitDep, AssistantLlmDep, client_ip

router = APIRouter(tags=["assistant"])


class TurnIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=service.MAX_TURN_CHARS)

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("nội dung trống")
        return value


class ChatIn(BaseModel):
    messages: list[TurnIn] = Field(min_length=1, max_length=service.MAX_TURNS)

    @model_validator(mode="after")
    def _last_is_user(self) -> ChatIn:
        if self.messages[-1].role != "user":
            raise ValueError("lượt cuối phải là của khách")
        return self


class ChatOut(BaseModel):
    reply: str
    # "ai": mô hình trả lời; "faq": lấy từ tài liệu theo từ khoá (giao diện ghi chú cho khách).
    source: Literal["ai", "faq"]
    suggestions: list[str] = []


class StatusOut(BaseModel):
    available: bool
    mode: Literal["ai", "faq"]


@router.get("/assistant/status")
def assistant_status(llm: AssistantLlmDep) -> StatusOut:
    """Giao diện hỏi trước khi hiện khung chat: tắt bằng ASSISTANT_ENABLED thì ẩn hẳn."""
    return StatusOut(available=get_settings().assistant_enabled,
                     mode="ai" if llm is not None else "faq")


@router.post("/assistant/chat")
def chat(body: ChatIn, request: Request, limiter: AssistantLimitDep,
         llm: AssistantLlmDep) -> ChatOut:
    """Không nhận `SessionDep`: phiên DB đó sống tới hết request, tức là giữ một kết nối trong
    pool suốt lúc chờ DeepSeek (tới 20 giây). Bảng giá được đọc trong một phiên ngắn, đóng
    trước khi gọi AI; số lượt gọi AI cùng lúc có trần (assistant/llm.py)."""
    if not get_settings().assistant_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "không tìm thấy")
    if not limiter.allow("assistant", client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "bạn hỏi hơi nhanh, thử lại sau ít phút nhé")
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        prices = latest_price_table(session)
    reply = service.answer([Turn(m.role, m.content) for m in body.messages], prices, llm)
    return ChatOut(reply=reply.text, source=reply.source, suggestions=list(reply.suggestions))

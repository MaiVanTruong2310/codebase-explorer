"""IP đăng nhập: ghi lại, che bớt và quyết định ai được xem.

Chính sách (docs/design/login-ips.md):

- Workspace công ty là workspace gói Enterprise (`COMPANY_PLANS`). Starter, Pro và Teams là
  workspace cá nhân / hợp tác: không ghi và không cho ai xem IP của người khác.
- Tài khoản cá nhân (không là thành viên đang hoạt động của workspace công ty nào) tự chọn
  hiện hay ẩn IP ở danh sách phiên của mình (`users.show_login_ips`, mặc định ẩn).
- Tài khoản thuộc ít nhất một workspace công ty chỉ thấy phần đuôi IP của chính mình
  (`mask_ip`), không đổi được.
- Owner/admin của workspace công ty xem IP đầy đủ của thành viên, theo từng người, nhưng chỉ
  những IP ghi được khi người đó làm việc trong chính workspace này (bảng `login_ips`); IP
  dùng ở workspace khác hay workspace cá nhân không lộ ra. Admin không xem được IP của owner
  (giống quy tắc `rbac.can_manage_member`). Mỗi lần xem ghi một sự kiện audit.
- IP chỉ giữ `login_ip_retention_days` ngày kể từ lần cuối thấy (`purge_expired`).

Giới hạn: IP lấy từ `request.client.host`, do `api/client_ip.py` đặt từ một header duy nhất
mà proxy biên ghi đè (Railway: `X-Real-IP`), không bao giờ từ `X-Forwarded-For` client tự
khai. Request đi qua rewrite của Vercel thì IP là IP máy của Vercel, không phải của người
dùng. Vì vậy IP ở đây là "IP mà máy chủ thấy", không phải bằng chứng.
"""

from __future__ import annotations

import ipaddress
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import AuthSession, LoginIp, Membership, Tenant, User

# Chỉ Enterprise là workspace công ty (công ty quản lý tài khoản nhân viên). Teams là nhóm
# hợp tác giữa các tài khoản cá nhân, kiểu Google Family: chủ nhà không xem IP của thành viên.
COMPANY_PLANS = ("enterprise",)

# Cách tài khoản thấy IP của chính mình: full (cá nhân, đã chọn hiện), hidden (cá nhân, đang
# ẩn), masked (thuộc workspace công ty, chỉ thấy phần đuôi).
IpView = Literal["full", "hidden", "masked"]

_MASK = "*"


def is_company(tenant: Tenant | None) -> bool:
    return tenant is not None and tenant.plan in COMPANY_PLANS


def normalize_ip(raw: str | None) -> str | None:
    """IP chuẩn hoá (IPv6 dạng rút gọn, IPv4 nhúng trong IPv6 đổi về IPv4); None nếu không
    phải IP hợp lệ (ví dụ "-" hay "testclient")."""
    if not raw:
        return None
    try:
        addr = ipaddress.ip_address(raw.strip().split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return str(addr)


def mask_ip(ip: str | None) -> str | None:
    """Chỉ giữ phần đuôi: IPv4 giữ octet cuối (`*.*.*.78`), IPv6 giữ nhóm cuối
    (`*:*:*:*:*:*:*:1a2b`). Phần đầu (mạng, nhà cung cấp, vị trí) bị che."""
    if ip is None:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv4Address):
        return ".".join([_MASK] * 3 + [ip.rsplit(".", 1)[1]])
    last = addr.exploded.rsplit(":", 1)[1].lstrip("0") or "0"
    return ":".join([_MASK] * 7 + [last])


def is_company_member(db: Session, user_id: uuid.UUID) -> bool:
    """Tài khoản là thành viên đang hoạt động của ít nhất một workspace công ty."""
    return bool(db.scalar(select(exists().where(
        Membership.user_id == user_id, Membership.is_active.is_(True),
        Membership.tenant_id == Tenant.id, Tenant.plan.in_(COMPANY_PLANS)))))


def own_view(db: Session, user: User) -> IpView:
    if is_company_member(db, user.id):
        return "masked"
    return "full" if user.show_login_ips else "hidden"


def present(ip: str | None, view: IpView) -> str | None:
    """IP như tài khoản được thấy theo `view`."""
    if view == "full":
        return ip
    if view == "masked":
        return mask_ip(ip)
    return None


# Cập nhật lại `login_ips.last_seen_at` của cùng (workspace, phiên, IP) tối đa một lần mỗi
# khoảng này, để request thường không ghi DB.
_NOTE_EVERY = timedelta(hours=1)


def note_access(db: Session, sess: AuthSession, tenant: Tenant, at: datetime) -> bool:
    """Phiên vừa dùng IP hiện tại (`sess.last_ip`) để làm việc trong `tenant`. Ghi vào
    `login_ips` nếu là workspace công ty và (workspace, IP) khác lần ghi trước hoặc đã quá
    `_NOTE_EVERY`. Trả True nếu có thay đổi cần commit.

    Chỉ gọi từ request dùng dữ liệu của workspace (api/deps.py::get_principal), không gọi
    từ request cấp tài khoản (/me, danh sách / tạo / chuyển workspace): mở app ở nhà rồi
    chuyển ngay sang workspace riêng thì IP ở nhà không bị ghi cho công ty."""
    ip = sess.last_ip
    if ip is None or not is_company(tenant):
        return False
    if (sess.ip_noted == ip and sess.ip_noted_tenant_id == tenant.id
            and sess.ip_noted_at is not None and at - sess.ip_noted_at < _NOTE_EVERY):
        return False
    stmt = insert(LoginIp).values(id=uuid.uuid4(), tenant_id=tenant.id, user_id=sess.user_id,
                                  session_id=sess.id, ip=ip, first_seen_at=at,
                                  last_seen_at=at)
    db.execute(stmt.on_conflict_do_update(constraint="uq_login_ips_session_ip",
                                          set_={"last_seen_at": at}))
    sess.ip_noted, sess.ip_noted_tenant_id, sess.ip_noted_at = ip, tenant.id, at
    return True


def purge_expired(db: Session, at: datetime) -> None:
    """Xoá IP quá hạn lưu giữ. Gọi lúc tạo phiên (đăng nhập không thường xuyên nên chi phí
    nhỏ, và không cần job nền). Không commit."""
    cutoff = at - timedelta(days=get_settings().login_ip_retention_days)
    db.execute(delete(LoginIp).where(LoginIp.last_seen_at < cutoff))
    db.execute(update(AuthSession)
               .where(AuthSession.last_seen_at < cutoff,
                      (AuthSession.login_ip.is_not(None)) | (AuthSession.last_ip.is_not(None)))
               .values(login_ip=None, last_ip=None, ip_noted=None))


@dataclass(frozen=True, slots=True)
class MemberIp:
    ip: str
    first_seen_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    session_active: bool


def member_ips(db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID],
               at: datetime) -> dict[uuid.UUID, list[MemberIp]]:
    """IP từng thành viên đã dùng trong workspace `tenant_id`, mới nhất trước."""
    if not user_ids:
        return {}
    rows = db.execute(
        select(LoginIp, AuthSession.user_agent, AuthSession.revoked_at, AuthSession.expires_at)
        .join(AuthSession, AuthSession.id == LoginIp.session_id)
        .where(LoginIp.tenant_id == tenant_id, LoginIp.user_id.in_(user_ids))
        .order_by(LoginIp.last_seen_at.desc())).all()
    out: dict[uuid.UUID, list[MemberIp]] = {uid: [] for uid in user_ids}
    for row, agent, revoked_at, expires_at in rows:
        out[row.user_id].append(MemberIp(
            ip=row.ip, first_seen_at=row.first_seen_at, last_seen_at=row.last_seen_at,
            user_agent=agent, session_active=revoked_at is None and expires_at > at))
    return out

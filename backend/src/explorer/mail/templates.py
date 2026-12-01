"""Nội dung các email giao dịch (tiếng Việt): bản chữ thường và bản HTML theo theme ZeroSalary
(`theme.py`).

Mọi giá trị do người dùng nhập (tên, tên workspace) đều được escape trong bản HTML để không
chèn được mã HTML vào thư. Thư không chứa dữ liệu nào ngoài những gì cần cho hành động.
Tiêu đề thư được gom về một dòng: tên workspace có thể chứa xuống dòng.
"""

from __future__ import annotations

from html import escape

from .sender import MailMessage
from .theme import PRODUCT, TEAM
from .theme import render as _render

_ROLE_LABEL = {"owner": "Owner", "admin": "Admin", "developer": "Developer",
               "read_only": "Read-only"}
_SIGNATURE = f"-- {TEAM} · {PRODUCT}"


def _subject(text: str) -> str:
    """Một dòng, tối đa 200 ký tự: tên workspace hay tên người mời có thể chứa xuống dòng."""
    return " ".join(text.split())[:200]


def _plain(*parts: str) -> str:
    """Ghép các đoạn của bản chữ thường, kèm chữ ký."""
    return "\n\n".join(parts) + f"\n\n{_SIGNATURE}"


def _strong(value: str) -> str:
    return f"<strong>{escape(value)}</strong>"


def _duration(minutes: int) -> str:
    """"60 phút" thành "1 giờ", "1440 phút" thành "1 ngày": số tròn đọc tự nhiên hơn."""
    if minutes >= 1440 and minutes % 1440 == 0:
        return f"{minutes // 1440} ngày"
    if minutes >= 60 and minutes % 60 == 0:
        return f"{minutes // 60} giờ"
    return f"{minutes} phút"


def _greeting(name: str) -> str:
    return f"Chào {name}," if name else "Chào bạn,"


def verify_email(to: str, name: str, link: str, ttl_hours: int) -> MailMessage:
    greeting = _greeting(name)
    ttl = _duration(ttl_hours * 60)
    text = _plain(greeting,
                  f"Xác nhận địa chỉ email này cho tài khoản {PRODUCT} bằng cách mở link sau "
                  f"(hết hạn sau {ttl}):\n{link}",
                  "Nếu bạn không tạo tài khoản, hãy bỏ qua thư này.")
    html = _render(title="Xác minh email của bạn", kicker="Tài khoản",
                   preheader=f"Xác nhận email để dùng đầy đủ {PRODUCT}.",
                   paragraphs=[escape(greeting),
                               (f"Xác nhận địa chỉ email này cho tài khoản {escape(PRODUCT)} "
                                "để nhận lời mời vào workspace và các thông báo bảo mật.")],
                   callout=f"Link có hiệu lực {ttl}.",
                   button_text="Xác minh email", link=link,
                   note="Nếu bạn không tạo tài khoản, hãy bỏ qua thư này.")
    return MailMessage(to=to, subject=_subject(f"Xác minh email cho {PRODUCT}"), text=text,
                       html=html, kind="verify_email")


def reset_password(to: str, name: str, link: str, ttl_minutes: int) -> MailMessage:
    greeting = _greeting(name)
    ttl = _duration(ttl_minutes)
    text = _plain(greeting,
                  f"Có yêu cầu đặt lại mật khẩu cho tài khoản {PRODUCT} của bạn. Mở link sau "
                  f"để đặt mật khẩu mới (hết hạn sau {ttl}, dùng một lần):\n{link}",
                  "Nếu bạn không yêu cầu, hãy bỏ qua thư này; mật khẩu hiện tại không đổi.")
    html = _render(title="Đặt lại mật khẩu", kicker="Bảo mật",
                   preheader="Link đặt mật khẩu mới, dùng một lần.",
                   paragraphs=[escape(greeting),
                               ("Có yêu cầu đặt lại mật khẩu cho tài khoản "
                                f"{escape(PRODUCT)} của bạn.")],
                   callout=f"Link hết hạn sau {ttl} và chỉ dùng được một lần.",
                   button_text="Đặt mật khẩu mới", link=link, tone="security",
                   note="Nếu bạn không yêu cầu, hãy bỏ qua thư này; mật khẩu hiện tại không "
                        "đổi.")
    return MailMessage(to=to, subject=_subject(f"Đặt lại mật khẩu {PRODUCT}"), text=text,
                       html=html, kind="reset_password")


def invite(to: str, inviter: str, workspace: str, role: str, link: str,
           ttl_days: int) -> MailMessage:
    role_label = _ROLE_LABEL.get(role, role)
    who = inviter or "Một thành viên"
    text = _plain(f"{who} mời bạn vào workspace \"{workspace}\" trên {PRODUCT} với vai trò "
                  f"{role_label}.",
                  f"Mở link sau để tham gia (hết hạn sau {ttl_days} ngày):\n{link}",
                  "Lời mời gắn với địa chỉ email này. Nếu bạn không quen người mời, hãy bỏ "
                  "qua thư.")
    html = _render(title=f"Lời mời vào {_subject(workspace)}", kicker="Lời mời",
                   preheader=f"{_subject(who)} mời bạn tham gia với vai trò {role_label}.",
                   paragraphs=[(f"{_strong(who)} mời bạn vào workspace {_strong(workspace)} "
                                f"trên {escape(PRODUCT)} với vai trò {_strong(role_label)}.")],
                   callout=f"Lời mời hết hạn sau {ttl_days} ngày.",
                   button_text="Xem lời mời", link=link,
                   note="Lời mời gắn với địa chỉ email này. Nếu bạn không quen người mời, hãy "
                        "bỏ qua thư.")
    return MailMessage(to=to, subject=_subject(f"{who} mời bạn vào {workspace} trên {PRODUCT}"),
                       text=text, html=html, kind="invite")


# --- Thư thông báo (auth/notify.py): báo cho người bị tác động, không có token trong link ---

def _role(role: str) -> str:
    return _ROLE_LABEL.get(role, role)


def _who(actor: str) -> str:
    return actor or "Một quản trị viên"


_NOT_YOU = ("Nếu bạn cho rằng đây là nhầm lẫn, hãy liên hệ owner hoặc admin của "
            "workspace.")


def role_changed(to: str, workspace: str, old_role: str, new_role: str, actor: str,
                 link: str) -> MailMessage:
    who = _who(actor)
    text = _plain(f"{who} đã đổi vai trò của bạn trong workspace \"{workspace}\" trên "
                  f"{PRODUCT} từ {_role(old_role)} sang {_role(new_role)}.",
                  f"Mở {PRODUCT}: {link}", _NOT_YOU)
    title = _subject(f"Vai trò của bạn trong {workspace} đã thay đổi")
    html = _render(title=title, kicker="Vai trò",
                   preheader=f"Từ {_role(old_role)} sang {_role(new_role)}.",
                   paragraphs=[(f"{_strong(who)} đã đổi vai trò của bạn trong workspace "
                                f"{_strong(workspace)}.")],
                   callout=f"{_role(old_role)}  →  {_role(new_role)}",
                   button_text=f"Mở {PRODUCT}", link=link, note=_NOT_YOU)
    return MailMessage(to=to, subject=title, text=text, html=html, kind="member_role_changed")


def member_deactivated(to: str, workspace: str, actor: str, link: str) -> MailMessage:
    who = _who(actor)
    text = _plain(f"{who} đã tạm khoá quyền truy cập của bạn vào workspace \"{workspace}\" "
                  f"trên {PRODUCT}. Tài khoản của bạn vẫn dùng được ở các workspace khác.",
                  f"Mở {PRODUCT}: {link}", _NOT_YOU)
    title = _subject(f"Bạn bị tạm khoá trong {workspace}")
    html = _render(title=title, kicker="Quyền truy cập",
                   preheader="Tài khoản vẫn dùng được ở workspace khác.",
                   paragraphs=[(f"{_strong(who)} đã tạm khoá quyền truy cập của bạn vào "
                                f"workspace {_strong(workspace)}.")],
                   callout="Tài khoản của bạn vẫn dùng được ở các workspace khác.",
                   button_text=f"Mở {PRODUCT}", link=link, tone="security", note=_NOT_YOU)
    return MailMessage(to=to, subject=title, text=text, html=html, kind="member_deactivated")


def member_removed(to: str, workspace: str, actor: str, link: str) -> MailMessage:
    who = _who(actor)
    text = _plain(f"{who} đã gỡ bạn khỏi workspace \"{workspace}\" trên {PRODUCT}. Bạn không "
                  "còn xem được repo của workspace này. Tài khoản của bạn vẫn còn; muốn quay "
                  "lại cần được mời lại.",
                  f"Mở {PRODUCT}: {link}", _NOT_YOU)
    title = _subject(f"Bạn đã bị gỡ khỏi {workspace}")
    html = _render(title=title, kicker="Quyền truy cập",
                   preheader="Muốn quay lại cần được mời lại.",
                   paragraphs=[(f"{_strong(who)} đã gỡ bạn khỏi workspace "
                                f"{_strong(workspace)}. Bạn không còn xem được repo của "
                                "workspace này.")],
                   callout="Tài khoản của bạn vẫn còn; muốn quay lại cần được mời lại.",
                   button_text=f"Mở {PRODUCT}", link=link, tone="danger", note=_NOT_YOU)
    return MailMessage(to=to, subject=title, text=text, html=html, kind="member_removed")


def password_changed(to: str, name: str, via_reset: bool, link: str) -> MailMessage:
    """`link` trỏ tới trang quên mật khẩu, để chủ tài khoản lấy lại nếu không phải họ đổi."""
    greeting = _greeting(name)
    how = "được đặt lại qua link gửi tới email" if via_reset else "vừa được đổi"
    text = _plain(greeting,
                  f"Mật khẩu tài khoản {PRODUCT} của bạn {how}. Các phiên đăng nhập khác đã "
                  "bị đăng xuất.",
                  f"Nếu không phải bạn, hãy đặt lại mật khẩu ngay: {link}")
    html = _render(title="Mật khẩu của bạn đã thay đổi", kicker="Bảo mật",
                   preheader="Nếu không phải bạn, hãy đặt lại mật khẩu ngay.",
                   paragraphs=[escape(greeting),
                               (f"Mật khẩu tài khoản {escape(PRODUCT)} của bạn {how}. Các "
                                "phiên đăng nhập khác đã bị đăng xuất.")],
                   callout="Nếu không phải bạn, hãy đặt lại mật khẩu ngay.",
                   button_text="Đặt lại mật khẩu", link=link, tone="security",
                   note="Nếu chính bạn đổi mật khẩu, không cần làm gì thêm.")
    return MailMessage(to=to, subject=_subject(f"Mật khẩu {PRODUCT} của bạn đã thay đổi"),
                       text=text, html=html, kind="password_changed")


def mfa_changed(to: str, name: str, enabled: bool, link: str) -> MailMessage:
    """Báo bật hoặc tắt xác thực 2 lớp. `link` trỏ tới trang bảo mật của tài khoản."""
    greeting = _greeting(name)
    what = "đã được bật" if enabled else "đã bị tắt"
    detail = ("Từ nay mỗi lần đăng nhập cần thêm mã 6 số từ ứng dụng Authenticator. Các phiên "
              "đăng nhập khác đã bị đăng xuất." if enabled
              else "Từ nay đăng nhập chỉ cần mật khẩu hoặc GitHub/Google.")
    text = _plain(greeting,
                  f"Xác thực 2 lớp của tài khoản {PRODUCT} {what}. {detail}",
                  f"Nếu không phải bạn, hãy đổi mật khẩu và kiểm tra tài khoản ngay: {link}")
    title = f"Xác thực 2 lớp {what}"
    html = _render(title=title, kicker="Bảo mật",
                   preheader="Nếu không phải bạn, hãy kiểm tra tài khoản ngay.",
                   paragraphs=[escape(greeting),
                               (f"Xác thực 2 lớp của tài khoản {escape(PRODUCT)} {what}. "
                                f"{escape(detail)}")],
                   callout="Nếu không phải bạn, hãy đổi mật khẩu và kiểm tra tài khoản ngay.",
                   button_text="Mở trang bảo mật", link=link,
                   tone="security" if enabled else "danger",
                   note="Nếu chính bạn thực hiện, không cần làm gì thêm.")
    return MailMessage(to=to, subject=_subject(f"{title} cho tài khoản {PRODUCT}"),
                       text=text, html=html,
                       kind="mfa_enabled" if enabled else "mfa_disabled")


def mfa_recovery_used(to: str, name: str, left: int, link: str) -> MailMessage:
    """Báo vừa đăng nhập hoặc thao tác bằng một mã khôi phục; `left` là số mã còn lại."""
    greeting = _greeting(name)
    remain = f"Bạn còn {left} mã khôi phục chưa dùng."
    text = _plain(greeting,
                  f"Một mã khôi phục của tài khoản {PRODUCT} vừa được dùng. {remain}",
                  "Nếu bạn mất ứng dụng Authenticator, hãy tắt rồi bật lại xác thực 2 lớp trên "
                  f"thiết bị mới và tạo bộ mã khôi phục mới: {link}",
                  "Nếu không phải bạn, hãy đổi mật khẩu ngay.")
    html = _render(title="Mã khôi phục vừa được dùng", kicker="Bảo mật",
                   preheader=remain,
                   paragraphs=[escape(greeting),
                               (f"Một mã khôi phục của tài khoản {escape(PRODUCT)} vừa được "
                                f"dùng. {escape(remain)}"),
                               ("Nếu bạn mất ứng dụng Authenticator, hãy tắt rồi bật lại xác "
                                "thực 2 lớp trên thiết bị mới và tạo bộ mã khôi phục mới.")],
                   callout="Nếu không phải bạn, hãy đổi mật khẩu ngay.",
                   button_text="Mở trang bảo mật", link=link, tone="danger",
                   note="Mỗi mã khôi phục chỉ dùng được một lần.")
    return MailMessage(to=to, subject=_subject(f"Mã khôi phục {PRODUCT} vừa được dùng"),
                       text=text, html=html, kind="mfa_recovery_used")


def contract_expiring(to: str, company: str, stage: str, ends_at: str, locks_at: str,
                      link: str) -> MailMessage:
    """Nhắc owner công ty Enterprise về hợp đồng. `stage`: "30" và "7" (còn ngần ấy ngày),
    "expired" (đã hết hạn, còn ân hạn tới `locks_at`)."""
    if stage == "expired":
        title = _subject(f"Hợp đồng của {company} đã hết hạn")
        body = (f"Hợp đồng Enterprise của \"{company}\" trên {PRODUCT} đã hết hạn vào {ends_at}. "
                f"Công ty vẫn dùng bình thường tới {locks_at}; sau đó truy cập bị khoá chờ gia "
                "hạn (dữ liệu được giữ nguyên). Hãy liên hệ để gia hạn.")
        kicker, tone, callout = "Hợp đồng đã hết hạn", "danger", f"Khoá chờ gia hạn từ {locks_at}."
    else:
        title = _subject(f"Hợp đồng của {company} còn {stage} ngày")
        body = (f"Hợp đồng Enterprise của \"{company}\" trên {PRODUCT} hết hạn vào {ends_at}. "
                "Hãy liên hệ để gia hạn trước ngày đó, tránh gián đoạn truy cập của nhân viên.")
        kicker, tone, callout = "Sắp hết hạn", "security", f"Còn {stage} ngày tới {ends_at}."
    text = _plain(body, f"Mở {PRODUCT}: {link}")
    html = _render(title=title, kicker=kicker, preheader=callout,
                   paragraphs=[escape(body)], callout=callout, button_text=f"Mở {PRODUCT}",
                   link=link, tone=tone,
                   note="Thư này gửi tới owner của công ty. Liên hệ đội ngũ hỗ trợ để gia hạn.")
    return MailMessage(to=to, subject=title, text=text, html=html, kind="contract_expiring")

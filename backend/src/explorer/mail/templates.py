"""Nội dung các email giao dịch (tiếng Việt), bản chữ thường và bản HTML đơn giản.

Mọi giá trị do người dùng nhập (tên, tên workspace) đều được escape trong bản HTML để không
chèn được mã HTML vào thư. Thư không chứa dữ liệu nào ngoài những gì cần cho hành động.
"""

from __future__ import annotations

from html import escape

from .sender import MailMessage

_ROLE_LABEL = {"owner": "Owner", "admin": "Admin", "developer": "Developer",
               "read_only": "Read-only"}
_PRODUCT = "Codebase Explorer"


def _html(title: str, paragraphs: list[str], button_text: str, link: str, footer: str) -> str:
    body = "".join(f'<p style="margin:0 0 14px">{p}</p>' for p in paragraphs)
    return (
        '<div style="font-family:Segoe UI,Arial,sans-serif;max-width:520px;margin:0 auto;'
        'color:#16171d;line-height:1.55">'
        f'<h2 style="font-size:20px;margin:0 0 16px">{escape(title)}</h2>{body}'
        f'<p style="margin:22px 0"><a href="{escape(link, quote=True)}" '
        'style="background:#7e5de0;color:#fff;padding:11px 18px;border-radius:8px;'
        f'text-decoration:none;display:inline-block">{escape(button_text)}</a></p>'
        '<p style="margin:0 0 14px;font-size:13px;color:#5c6070">Nếu nút không bấm được, mở '
        f'link sau: <br><span style="word-break:break-all">{escape(link)}</span></p>'
        f'<p style="margin:18px 0 0;font-size:12px;color:#8a8e9c">{escape(footer)}</p></div>'
    )


def verify_email(to: str, name: str, link: str, ttl_hours: int) -> MailMessage:
    greeting = f"Chào {name}," if name else "Chào bạn,"
    text = (f"{greeting}\n\nXác nhận địa chỉ email này cho tài khoản {_PRODUCT} bằng cách mở "
            f"link sau (hết hạn sau {ttl_hours} giờ):\n{link}\n\n"
            "Nếu bạn không tạo tài khoản, hãy bỏ qua thư này.")
    html = _html("Xác minh email của bạn",
                 [escape(greeting),
                  (f"Xác nhận địa chỉ email này cho tài khoản {_PRODUCT}. Link hết hạn sau "
                   f"{ttl_hours} giờ.")],
                 "Xác minh email", link,
                 "Nếu bạn không tạo tài khoản, hãy bỏ qua thư này.")
    return MailMessage(to=to, subject=f"Xác minh email cho {_PRODUCT}", text=text, html=html,
                       kind="verify_email")


def reset_password(to: str, name: str, link: str, ttl_minutes: int) -> MailMessage:
    greeting = f"Chào {name}," if name else "Chào bạn,"
    text = (f"{greeting}\n\nCó yêu cầu đặt lại mật khẩu cho tài khoản {_PRODUCT} của bạn. Mở "
            f"link sau để đặt mật khẩu mới (hết hạn sau {ttl_minutes} phút, dùng một lần):\n"
            f"{link}\n\nNếu bạn không yêu cầu, hãy bỏ qua thư này; mật khẩu hiện tại không "
            "đổi.")
    html = _html("Đặt lại mật khẩu",
                 [escape(greeting),
                  (f"Có yêu cầu đặt lại mật khẩu cho tài khoản {_PRODUCT} của bạn. Link hết "
                   f"hạn sau {ttl_minutes} phút và chỉ dùng được một lần.")],
                 "Đặt mật khẩu mới", link,
                 "Nếu bạn không yêu cầu, hãy bỏ qua thư này; mật khẩu hiện tại không đổi.")
    return MailMessage(to=to, subject=f"Đặt lại mật khẩu {_PRODUCT}", text=text, html=html,
                       kind="reset_password")


def invite(to: str, inviter: str, workspace: str, role: str, link: str,
           ttl_days: int) -> MailMessage:
    role_label = _ROLE_LABEL.get(role, role)
    who = inviter or "Một thành viên"
    text = (f"{who} mời bạn vào workspace \"{workspace}\" trên {_PRODUCT} với vai trò "
            f"{role_label}.\n\nMở link sau để tham gia (hết hạn sau {ttl_days} ngày):\n{link}\n\n"
            "Lời mời gắn với địa chỉ email này. Nếu bạn không quen người mời, hãy bỏ qua thư.")
    html = _html(f"Lời mời vào {workspace}",
                 [(f"<strong>{escape(who)}</strong> mời bạn vào workspace "
                   f"<strong>{escape(workspace)}</strong> trên {_PRODUCT} với vai trò "
                   f"{escape(role_label)}."),
                  f"Link hết hạn sau {ttl_days} ngày."],
                 "Xem lời mời", link,
                 "Lời mời gắn với địa chỉ email này. Nếu bạn không quen người mời, hãy bỏ qua "
                 "thư.")
    subject = " ".join(f"{who} mời bạn vào {workspace} trên {_PRODUCT}".split())[:200]
    return MailMessage(to=to, subject=subject, text=text, html=html, kind="invite")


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
    text = (f"{who} đã đổi vai trò của bạn trong workspace \"{workspace}\" trên {_PRODUCT} "
            f"từ {_role(old_role)} sang {_role(new_role)}.\n\nMở {_PRODUCT}: {link}\n\n"
            f"{_NOT_YOU}")
    html = _html(f"Vai trò của bạn trong {workspace} đã thay đổi",
                 [(f"<strong>{escape(who)}</strong> đã đổi vai trò của bạn trong workspace "
                   f"<strong>{escape(workspace)}</strong> từ {escape(_role(old_role))} sang "
                   f"<strong>{escape(_role(new_role))}</strong>.")],
                 f"Mở {_PRODUCT}", link, _NOT_YOU)
    return MailMessage(to=to, subject=f"Vai trò của bạn trong {workspace} đã thay đổi"[:200],
                       text=text, html=html, kind="member_role_changed")


def member_deactivated(to: str, workspace: str, actor: str, link: str) -> MailMessage:
    who = _who(actor)
    text = (f"{who} đã tạm khoá quyền truy cập của bạn vào workspace \"{workspace}\" trên "
            f"{_PRODUCT}. Tài khoản của bạn vẫn dùng được ở các workspace khác.\n\n"
            f"Mở {_PRODUCT}: {link}\n\n{_NOT_YOU}")
    html = _html(f"Bạn bị tạm khoá trong {workspace}",
                 [(f"<strong>{escape(who)}</strong> đã tạm khoá quyền truy cập của bạn vào "
                   f"workspace <strong>{escape(workspace)}</strong>."),
                  "Tài khoản của bạn vẫn dùng được ở các workspace khác."],
                 f"Mở {_PRODUCT}", link, _NOT_YOU)
    return MailMessage(to=to, subject=f"Bạn bị tạm khoá trong {workspace}"[:200], text=text,
                       html=html, kind="member_deactivated")


def member_removed(to: str, workspace: str, actor: str, link: str) -> MailMessage:
    who = _who(actor)
    text = (f"{who} đã gỡ bạn khỏi workspace \"{workspace}\" trên {_PRODUCT}. Bạn không còn "
            "xem được repo của workspace này. Tài khoản của bạn vẫn còn; muốn quay lại cần "
            f"được mời lại.\n\nMở {_PRODUCT}: {link}\n\n{_NOT_YOU}")
    html = _html(f"Bạn đã bị gỡ khỏi {workspace}",
                 [(f"<strong>{escape(who)}</strong> đã gỡ bạn khỏi workspace "
                   f"<strong>{escape(workspace)}</strong>. Bạn không còn xem được repo của "
                   "workspace này."),
                  "Tài khoản của bạn vẫn còn; muốn quay lại cần được mời lại."],
                 f"Mở {_PRODUCT}", link, _NOT_YOU)
    return MailMessage(to=to, subject=f"Bạn đã bị gỡ khỏi {workspace}"[:200], text=text,
                       html=html, kind="member_removed")


def password_changed(to: str, name: str, via_reset: bool, link: str) -> MailMessage:
    """`link` trỏ tới trang quên mật khẩu, để chủ tài khoản lấy lại nếu không phải họ đổi."""
    greeting = f"Chào {name}," if name else "Chào bạn,"
    how = "được đặt lại qua link gửi tới email" if via_reset else "vừa được đổi"
    text = (f"{greeting}\n\nMật khẩu tài khoản {_PRODUCT} của bạn {how}. Các phiên đăng nhập "
            "khác đã bị đăng xuất.\n\nNếu không phải bạn, hãy đặt lại mật khẩu ngay: "
            f"{link}")
    html = _html("Mật khẩu của bạn đã thay đổi",
                 [escape(greeting),
                  (f"Mật khẩu tài khoản {_PRODUCT} của bạn {how}. Các phiên đăng nhập khác "
                   "đã bị đăng xuất.")],
                 "Đặt lại mật khẩu", link,
                 "Nếu chính bạn đổi mật khẩu, không cần làm gì thêm.")
    return MailMessage(to=to, subject=f"Mật khẩu {_PRODUCT} của bạn đã thay đổi", text=text,
                       html=html, kind="password_changed")

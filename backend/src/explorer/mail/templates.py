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

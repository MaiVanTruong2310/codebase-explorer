"""Giao diện (theme) chung của mọi email giao dịch, bám theo giao diện web của dự án.

Nguồn màu: `frontend/src/styles/tokens.css`. Web mặc định là giao diện TỐI (nền `#0d0e12`, màu
nhấn tím lavender `#b8a8ff`, nút chữ tối `#0e0f11`, viền mảnh, nhãn mono viết hoa), nên thư
cũng lấy tối làm bản gốc; máy báo `prefers-color-scheme: light` thì chuyển sang bộ màu sáng
của web (nền `#f7f8fb`, nhấn `#7e5de0`). Logo là bông tuyết nút của favicon. Nhóm: ZeroSalary.

Ràng buộc của email, khác với trang web:

- Bố cục dùng `<table>` và style nội tuyến: Outlook và nhiều ứng dụng thư bỏ qua flexbox, CSS
  biến và phần lớn thẻ `<style>`. Thẻ `<style>` chỉ dùng cho bản sáng và màn hình hẹp; ứng
  dụng nào không hiểu thì vẫn thấy bản tối gốc, đọc được.
- Không có font Geist trong hộp thư, nên dùng font hệ thống (Segoe UI, Roboto...) và font
  đơn cách (Consolas...) cho nhãn. Chữ gradient (`background-clip:text`) không chạy trên Gmail,
  nên gradient thương hiệu chỉ dùng cho dải mỏng trên đầu thẻ.
- Logo là PNG (`frontend/public/email/logo.png`) tải từ `APP_BASE_URL` qua https. Không dùng
  SVG (Gmail và Outlook không hiển thị), không dùng ảnh nhúng `cid:` hay `data:` (Gmail không
  nhận ổn định). Ô logo có sẵn nền màu của logo và `alt` rỗng: ảnh bị chặn hay chưa tải thì
  chỉ thấy ô màu, không hiện biểu tượng ảnh hỏng.
- Mọi chuỗi vào hàm `render` phải được escape trước bởi người gọi (xem `templates.py`), trừ
  `title`, `preheader`, `kicker`, `button_text`, `link`, `note`, `callout` được escape ở đây.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape

from ..core.config import get_settings

TEAM = "ZeroSalary"
PRODUCT = "Codebase Explorer"
LOGO_PATH = "/email/logo.png"
LOGO_VERSION = "1"  # tăng khi đổi ảnh, để ứng dụng thư không giữ bản cũ

_FONT = "'Segoe UI',Roboto,'Helvetica Neue',Helvetica,Arial,sans-serif"
_MONO = "'Geist Mono',ui-monospace,'Cascadia Code',Consolas,Menlo,monospace"

# Bộ màu tối của web (tokens.css, data-theme="dark").
BG = "#0d0e12"
SURFACE = "#111316"
BORDER = "#1e1f22"
BORDER_STRONG = "#313337"
TEXT = "#f7f8fb"
MUTED = "#a9abaf"
ON_ACCENT = "#0e0f11"
BRAND = ("#b8a8ff", "#6cb6ff", "#5ee6c4")  # --brand-1..3

# Bộ màu sáng của web (data-theme="light").
L_BG = "#f7f8fb"
L_SURFACE = "#ffffff"
L_BORDER = "#dee1e7"
L_TEXT = "#01020a"
L_MUTED = "#66696f"


@dataclass(frozen=True, slots=True)
class Tone:
    """Sắc thái của thư: màu nhấn, nền khung ghi chú (tối và sáng). Nút dùng chữ tối trên nền
    nhấn ở bản tối, chữ trắng ở bản sáng, đúng như nút chính của web."""

    accent: str
    soft: str
    l_accent: str
    l_soft: str
    l_ink: str  # màu chữ trên nền sáng `l_soft`


TONES: dict[str, Tone] = {
    "brand": Tone("#b8a8ff", "#2e2849", "#7e5de0", "#ebe8ff", "#4b34a8"),
    "success": Tone("#5fd37f", "#15291a", "#05893e", "#dcf7e1", "#04622d"),
    "security": Tone("#eba941", "#291d0b", "#b45f00", "#feedc9", "#7a4100"),
    "danger": Tone("#f17074", "#3f191a", "#c92f33", "#ffe7e4", "#8f1f22"),
}


def logo_url() -> str:
    base = get_settings().app_base_url.rstrip("/")
    return f"{base}{LOGO_PATH}?v={LOGO_VERSION}"


def _style(t: Tone) -> str:
    """CSS cho bản sáng và màn hình hẹp. `!important` vì style nội tuyến (bản tối) có độ ưu
    tiên cao hơn."""
    return (
        "<style>body{margin:0;padding:0}a{color:inherit}"
        "@media (max-width:620px){.wrap{padding:12px 8px !important}"
        ".pad{padding:24px 20px !important}}"
        "@media (prefers-color-scheme: light){"
        f"body,.bg{{background:{L_BG} !important}}"
        f".card{{background:{L_SURFACE} !important;border-color:{L_BORDER} !important}}"
        f".tx{{color:{L_TEXT} !important}}.mut{{color:{L_MUTED} !important}}"
        f".rule{{border-color:{L_BORDER} !important}}"
        f".kicker,.lnk{{color:{t.l_accent} !important}}"
        f".callout{{background:{t.l_soft} !important;border-color:{t.l_accent} !important;"
        f"color:{t.l_ink} !important}}"
        f".btn{{background:{t.l_accent} !important;color:#ffffff !important}}"
        f".btn-cell{{background:{t.l_accent} !important}}}}</style>"
    )


def _button(text: str, link: str, t: Tone) -> str:
    # Nút dạng bảng để Outlook vẫn có nền màu và bo góc.
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td class="btn-cell" bgcolor="{t.accent}" '
        f'style="background:{t.accent};border-radius:8px">'
        f'<a class="btn" href="{escape(link, quote=True)}" target="_blank" '
        f'style="display:inline-block;padding:13px 26px;font-family:{_FONT};font-size:15px;'
        f'font-weight:600;line-height:1;color:{ON_ACCENT};text-decoration:none;'
        f'border-radius:8px">{escape(text)}</a></td></tr></table>'
    )


def _callout(label: str, t: Tone) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="margin:0 0 24px"><tr>'
        f'<td class="callout" bgcolor="{t.soft}" style="background:{t.soft};'
        f'border-left:3px solid {t.accent};border-radius:6px;padding:12px 14px;'
        f'font-family:{_FONT};font-size:14px;line-height:1.5;color:{TEXT}">'
        f'{escape(label)}</td></tr></table>'
    )


def _logo_cell() -> str:
    """Ô logo 40x40. Nền ô là màu đầu của gradient logo: ảnh chưa tải thì thấy ô màu."""
    return (
        '<td valign="middle" width="40" style="width:40px;padding-right:12px">'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td width="40" height="40" bgcolor="{BRAND[0]}" '
        f'style="width:40px;height:40px;background:{BRAND[0]};border-radius:10px;'
        f'font-size:20px;line-height:40px;text-align:center;color:{ON_ACCENT}">'
        f'<img src="{escape(logo_url(), quote=True)}" width="40" height="40" alt="" '
        'style="display:block;width:40px;height:40px;border:0;border-radius:10px;'
        f'font-family:{_FONT};font-size:20px;line-height:40px;color:{ON_ACCENT}">'
        '</td></tr></table></td>'
    )


def render(*, title: str, preheader: str, paragraphs: Sequence[str], button_text: str,
           link: str, note: str, tone: str = "brand", callout: str | None = None,
           kicker: str = "") -> str:
    """Trang HTML hoàn chỉnh của một thư. `paragraphs` là HTML đã escape."""
    t = TONES[tone]
    body = "".join(
        f'<p class="tx" style="margin:0 0 16px;font-family:{_FONT};font-size:15px;'
        f'line-height:1.65;color:{TEXT}">{p}</p>' for p in paragraphs)
    year = datetime.now(UTC).year
    kick = (
        f'<p class="kicker" style="margin:0 0 12px;font-family:{_MONO};font-size:11.5px;'
        f'font-weight:600;letter-spacing:1.6px;line-height:1.4;color:{t.accent}">'
        f'&#9679;&nbsp;&nbsp;{escape(kicker.upper())}</p>') if kicker else ""
    gradient = (f"linear-gradient(90deg,{BRAND[0]} 0%,{BRAND[1]} 55%,{BRAND[2]} 100%)")
    return (
        '<!doctype html><html lang="vi"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="dark light">'
        '<meta name="supported-color-schemes" content="dark light">'
        f'<title>{escape(title)}</title>{_style(t)}</head>'
        f'<body class="bg" style="margin:0;padding:0;background:{BG}">'
        # Dòng xem trước hiện cạnh tiêu đề trong hộp thư; ẩn trong nội dung thư.
        '<div style="display:none;max-height:0;overflow:hidden;opacity:0;font-size:1px;'
        f'line-height:1px;color:{BG}">{escape(preheader)}&#847;&zwnj;&nbsp;</div>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'class="bg" bgcolor="{BG}" style="background:{BG}"><tr>'
        '<td align="center" class="wrap" style="padding:32px 16px">'
        '<table role="presentation" width="560" cellpadding="0" cellspacing="0" border="0" '
        'style="width:100%;max-width:560px">'
        # --- Dải gradient thương hiệu trên đầu thẻ ---
        f'<tr><td height="3" bgcolor="{BRAND[0]}" style="height:3px;line-height:3px;'
        f'font-size:3px;background:{BRAND[0]};background-image:{gradient};'
        'border-radius:14px 14px 0 0">&nbsp;</td></tr>'
        # --- Đầu thẻ: logo và tên sản phẩm, như thanh điều hướng của web ---
        f'<tr><td class="card pad" bgcolor="{SURFACE}" style="background:{SURFACE};'
        f'border:1px solid {BORDER_STRONG};border-top:0;border-radius:0 0 14px 14px;'
        'padding:0">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td class="rule" style="padding:20px 32px;border-bottom:1px solid {BORDER}">'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'{_logo_cell()}'
        f'<td valign="middle" style="font-family:{_FONT}">'
        f'<div class="tx" style="font-size:16px;font-weight:700;line-height:1.25;color:{TEXT}">'
        f'{escape(PRODUCT)}</div>'
        f'<div class="mut" style="font-family:{_MONO};font-size:11px;letter-spacing:1.2px;'
        f'line-height:1.5;color:{MUTED};text-transform:uppercase">by {escape(TEAM)}</div></td>'
        '</tr></table></td></tr>'
        # --- Thân thư ---
        '<tr><td class="pad" style="padding:32px">'
        f'{kick}'
        f'<h1 class="tx" style="margin:0 0 18px;font-family:{_FONT};font-size:24px;'
        f'line-height:1.3;font-weight:700;letter-spacing:-0.3px;color:{TEXT}">'
        f'{escape(title)}</h1>'
        f'{body}'
        + (_callout(callout, t) if callout else "")
        + f'<div style="margin:0 0 26px">{_button(button_text, link, t)}</div>'
        f'<p class="mut" style="margin:0 0 6px;font-family:{_FONT};font-size:13px;'
        f'line-height:1.5;color:{MUTED}">Nếu nút không bấm được, hãy sao chép link sau vào '
        'trình duyệt:</p>'
        f'<p style="margin:0 0 24px;font-family:{_MONO};font-size:12px;line-height:1.55;'
        'word-break:break-all">'
        f'<a class="lnk" href="{escape(link, quote=True)}" target="_blank" '
        f'style="color:{t.accent};text-decoration:underline">{escape(link)}</a></p>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td class="rule" style="border-top:1px solid {BORDER};padding-top:16px;'
        f'font-family:{_FONT};font-size:12.5px;line-height:1.6;color:{MUTED}">'
        f'<span class="mut">{escape(note)}</span></td></tr></table>'
        '</td></tr></table></td></tr>'
        # --- Chân thư ---
        '<tr><td align="center" style="padding:20px 8px 0">'
        f'<p class="mut" style="margin:0 0 4px;font-family:{_FONT};font-size:12px;'
        f'line-height:1.5;color:{MUTED}">Thư tự động từ {escape(PRODUCT)}, vui lòng không '
        'trả lời thư này.</p>'
        f'<p class="mut" style="margin:0;font-family:{_MONO};font-size:11px;'
        f'letter-spacing:0.8px;line-height:1.5;color:{MUTED};text-transform:uppercase">'
        f'&copy; {year} {escape(TEAM)} &middot; Beta</p>'
        '</td></tr></table></td></tr></table></body></html>'
    )

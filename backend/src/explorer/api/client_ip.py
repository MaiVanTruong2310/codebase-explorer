"""IP client và scheme khi chạy sau proxy, không tin header client tự gửi được.

Trước đây uvicorn chạy với `--proxy-headers --forwarded-allow-ips='*'`: uvicorn lấy IP ngoài
cùng bên trái của `X-Forwarded-For`, mà phần đó do client tự gửi. Người ngoài đổi header là
vượt mọi giới hạn theo IP (đăng nhập, gửi thư, trợ lý AI, DCR của MCP) và ghi IP giả vào
nhật ký. Middleware này thay thế cách đó:

- Chỉ đọc một header do proxy phía trước GHI ĐÈ (`Settings.client_ip_header`, ví dụ
  `x-real-ip` của edge Railway, edge này thay mọi bản client gửi lên). Giá trị phải là một
  địa chỉ IP hợp lệ, nếu không thì giữ địa chỉ kết nối TCP.
- Không bao giờ đọc `X-Forwarded-For`.
- `X-Forwarded-Proto` chỉ được tin khi bật `trust_forwarded_proto` và chỉ nhận http/https.

Giới hạn: request đi qua rewrite của Vercel tới Railway thì edge Railway thấy IP của Vercel,
không phải IP người dùng (gói thường của Vercel không chuyển IP gốc một cách tin được). Giới
hạn theo IP khi đó tính theo IP của Vercel; vẫn không giả mạo được.
"""

from __future__ import annotations

import ipaddress

from starlette.types import ASGIApp, Receive, Scope, Send


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


class ClientIpMiddleware:
    def __init__(self, app: ASGIApp, header: str = "", trust_proto: bool = False) -> None:
        self.app = app
        self._header = header.strip().lower().encode("latin-1")
        self._trust_proto = trust_proto

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or not (self._header or self._trust_proto):
            await self.app(scope, receive, send)
            return
        headers: list[tuple[bytes, bytes]] = scope.get("headers", [])
        values: dict[bytes, list[bytes]] = {}
        for key, value in headers:
            values.setdefault(key.lower(), []).append(value)
        scope = dict(scope)
        if self._header:
            found = values.get(self._header, [])
            # Nhiều bản cùng header: không rõ bản nào do proxy ghi, giữ địa chỉ TCP.
            ip = _valid_ip(found[0].decode("latin-1")) if len(found) == 1 else None
            if ip is not None:
                port = scope["client"][1] if scope.get("client") else 0
                scope["client"] = (ip, port)
        if self._trust_proto:
            proto = values.get(b"x-forwarded-proto", [])
            if len(proto) == 1 and proto[0].strip().lower() in (b"http", b"https"):
                scheme = proto[0].strip().lower().decode()
                if scope["type"] == "websocket":
                    scheme = "wss" if scheme == "https" else "ws"
                scope["scheme"] = scheme
        await self.app(scope, receive, send)

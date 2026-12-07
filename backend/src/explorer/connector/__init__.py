"""MCP connector cho Claude: OAuth 2.0 (authorization server của chính dự án) và MCP server chỉ
đọc trên đồ thị code. Thiết kế và các ràng buộc của directory: docs/design/mcp-server.md.

- `oauth_store.py`: đăng ký client, mã uỷ quyền, cấp, xoay vòng và thu hồi token (chỉ lưu
  SHA-256).
- `oauth_routes.py`: endpoint metadata, đăng ký, uỷ quyền (trang đồng ý), token, thu hồi.
- `principal.py`: từ access token ra người gọi trong một workspace, kiểm lại quyền mỗi request.
- `tools.py`: các tool chỉ đọc, không phụ thuộc SDK MCP.
- `server.py`: ghép tool vào SDK `mcp` và endpoint `/api/mcp`.
"""

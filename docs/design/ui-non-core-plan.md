# Kế hoạch Thiết kế và Phát triển Giao diện (UI) — Các Phần Ngoài Luồng Core

**Dự án:** Codebase Explorer (`d:\DEV\codebase-explorer`)  
**Phiên bản tài liệu:** 1.0 (Production UI Architecture Blueprint)  
**Ngôn ngữ:** Tiếng Việt kèm thuật ngữ kỹ thuật tiếng Anh chuẩn (`CLAUDE.md`)  
**Phạm vi:** Tài liệu đặc tả thiết kế (R1) làm chuẩn đối chiếu 1:1 cho mã nguồn React 18 + Vite 5 + TypeScript (R2)

---

## Mục lục

1. [Mục tiêu, Phạm vi & Bối cảnh Sản phẩm](#chương-1-mục-tiêu-phạm-vi--bối-cảnh-sản-phẩm)
2. [Nghiên cứu Tham khảo & Bài học Thiết kế UI (`graphify` & `codebase-memory-mcp`)](#chương-2-nghiên-cứu-tham-khảo--bài-học-thiết-kế-ui)
3. [Kiến trúc Thông tin & Sitemap Tổng thể](#chương-3-kiến-trúc-thông-tin--sitemap-tổng-thể)
4. [Đặc tả Chi tiết Từng Màn hình (14 Nhóm / 15 URL Patterns)](#chương-4-đặc-tả-chi-tiết-từng-màn-hình)
5. [Hệ thống Thiết kế Trực quan ("Technical Cartography")](#chương-5-hệ-thống-thiết-kế-trực-quan-technical-cartography)
6. [Kiến trúc Luồng Chuyển tiếp Non-Core <-> Core](#chương-6-kiến-trúc-luồng-chuyển-tiếp-non-core---core)
7. [Hợp đồng Trạng thái Client & Kiểm tra Hợp lệ](#chương-7-hợp-đồng-trạng-thái-client--kiểm-tra-hợp-lệ)
8. [Tiêu chuẩn Responsive, Khả năng Tiếp cận (Accessibility) & Hiệu năng Production](#chương-8-tiêu-chuẩn-responsive-khả-năng-tiếp-cận-accessibility--hiệu-năng-production)
9. [Kế hoạch Triển khai (M1 -> M2 -> M3) & Ma trận Kiểm chứng](#chương-9-kế-hoạch-triển-khai--ma-trận-kiểm-chứng)

---

## Chương 1: Mục tiêu, Phạm vi & Bối cảnh Sản phẩm

### 1.1 Mục tiêu tài liệu

Tài liệu này thiết lập bản thiết kế sản phẩm và kỹ thuật giao diện chuẩn **production** cho toàn bộ các màn hình **ngoài luồng core (Non-Core Flows)** của ứng dụng web **Codebase Explorer**. Tài liệu giải quyết 4 mục tiêu cốt lõi:

1. **Chuyển hóa bài học thiết kế có chọn lọc** từ hai hệ thống đồ thị mã nguồn tiêu biểu (`graphify` và `DeusData/codebase-memory-mcp`) sang mô hình B2B Multi-tenant SaaS chuyên biệt cho mã nguồn Python.
2. **Định nghĩa cấu trúc thông tin (Sitemap) & đặc tả chi tiết 14 nhóm / 15 URL patterns**, bảo đảm mỗi màn hình có vai trò, bố cục, tương tác, luật kiểm tra hợp lệ (client-side validation) và trạng thái hồi phục lỗi rõ ràng.
3. **Thống nhất hệ thống thiết kế trực quan ("Technical Cartography")** kế thừa 100% bảng token màu và ngữ nghĩa đồ thị từ Core Explorer (`frontend/src/styles/app.css`), không gây đứt gãy thị giác khi chuyển từ website công cộng vào công cụ IDE phân tích đồ thị.
4. **Đảm bảo vận hành độc lập 100% phía client** ở giai đoạn R2 (không phụ thuộc backend đang chạy), không phát sinh console/network error, đồng thời thiết kế sẵn cầu nối chuyển tiếp mượt mà sang Core Flow và REST API trong `backend/README.md`.

### 1.2 Bối cảnh sản phẩm thực tế

Theo kiến trúc hiện hành trong `README.md`, `CLAUDE.md` và `backend/README.md`, **Codebase Explorer** là dịch vụ web B2B đa công ty (**multi-tenant SaaS**) giúp kỹ sư phần mềm đọc hiểu nhanh các hệ thống Python cũ (legacy codebases) thông qua:

- **Phân tích tĩnh Tree-sitter AST (`explorer.analysis`)**: Đường ống `discover -> parsing/python -> resolve -> graph -> graph_buffer/writer.py`, trích xuất cấu trúc `directory`, `file`, `class`, `function`, `method` và **node trung gian MCP (`mcp:tool:...`, `mcp:resource:...`, `mcp:prompt:...`)** qua cạnh `TOOL_CALLS` / `DISPATCHES`.
- **Truy vấn đồ thị & Phân tích tác động (`store/queries`)**: Recursive CTE có giới hạn độ sâu (`depth <= 10` ở `graph`, `depth <= 5` ở `impact`, `tests-for`, `trace`), kèm bảng `refs` cho các lời gọi mơ hồ trên 5 ứng viên (`> 5` candidates).
- **Cách ly đa tenant vật lý**: Mọi bảng PostgreSQL dùng khóa ghép `(tenant_id, repo_id, ...)`. Truy cập repo không tồn tại hoặc thuộc tenant khác đều trả `404` đồng nhất để chống dò tìm cross-tenant (`CLAUDE.md`).
- **Không lưu mã nguồn trong cơ sở dữ liệu (Zero-Source-in-DB)**: Chỉ lưu con trỏ (đường dẫn tương đối, số dòng, Git commit SHA). Khi người dùng xem code (`GET /code`), `code_reader.py` đọc trực tiếp từ nguồn với sandbox chặn `..`, symlink và giới hạn tối đa **2.000 dòng/lần đọc**.
- **Thiết kế đích doanh nghiệp**: Đồng bộ gia tăng theo `(repo, branch)` qua **GitHub App** (webhook HMAC-SHA256 + hàng đợi SQS coalesce + SSE realtime), xác thực `argon2id` + RBAC (`admin` / `developer`) + MFA, và **mã hóa phong bì AWS KMS BYOK** cho tên biến (`GenerateDataKey`/`Decrypt`, hỗ trợ thu hồi khóa `key_revoked`).

### 1.3 Ranh giới Core Flow và Non-Core Flow

| Tiêu chí | Core Flow (Đã có trong `ReposPage` & `ExplorerPage`) | Non-Core Flow (Phạm vi thiết kế R1 & R2) |
|---|---|---|
| **Màn hình đại diện** | Danh sách repo (`/app` -> `ReposPage`) và IDE 3 cột (`/app#/repo/<id>` -> `ExplorerPage`: Cây thư mục, Cytoscape Call Graph/Impact, CodeMirror 6) | Trang chủ (`/`), Bảng giá (`/pricing`), Tài liệu (`/docs`, `/docs/:slug`), Bảo mật (`/security`), Cập nhật (`/changelog`), Liên hệ (`/contact`), Pháp lý (`/legal`), Auth (`/login`, `/register`, `/forgot-password`), Tài khoản (`/profile`), Lỗi (`/403`, `/404`, `/500`), Cầu nối (`/app`) |
| **Bố cục & Cuộn trang** | Khóa toàn màn hình `100dvh` (`overflow: hidden` trên `.app`), cuộn độc lập trong từng pane | Cuộn tài liệu tự nhiên (`min-height: 100dvh`), header dính (`position: sticky`), footer 4 cột, container `1200px` / `1320px` |
| **Nguồn dữ liệu** | Live API `/api/*` qua TanStack Query (khi backend chạy) hoặc Core Interactive Sandbox (`/app?demo=1`) | 100% client-side state (`Zustand` + `localStorage`: `ce.theme`, `ce.auth.*`) + dữ liệu mô phỏng có cấu trúc |
| **Ràng buộc an toàn** | Giữ nguyên `state/explorer.ts` (`syncWithHash()`), `GraphView.tsx`, `CodeView.tsx` | **Cấm** tự động gọi `fetch("/api/me")` trên mọi trang Non-Core để đảm bảo **0 console error** khi backend tắt |

---

## Chương 2: Nghiên cứu Tham khảo & Bài học Thiết kế UI

Để giao diện Codebase Explorer mang đúng tinh thần công cụ kỹ thuật chuyên sâu (developer-first technical cartography) thay vì template SaaS chung chung, tài liệu phân tích chuyên sâu cả hai dự án tham khảo và áp dụng nguyên tắc **học ý tưởng, tự thiết kế lại cho đúng kiến trúc** trong `CLAUDE.md` và `docs/reference-codebase-memory-mcp.md`.

### 2.1 Phân tích `graphify` (`graphify.com`, `graph.html`, `GRAPH_REPORT.md`, Hosted MCP)

1. **Đồ thị tương tác & Làm nổi bật Điểm nóng (`graph.html` & `GRAPH_REPORT.md`)**:
   - `graphify` biến cấu trúc mã nguồn thành bản đồ tương tác trên nền tối có độ tương phản cao, kết hợp thuật toán phân cụm **Leiden community clustering** để tách các module liên kết chặt thành từng nhóm màu rõ rệt.
   - Khái niệm **God Nodes** (những nút trung tâm có bậc kết nối / fan-in cao nhất) trong `GRAPH_REPORT.md` giúp lập trình viên nhận diện ngay điểm nghẽn hoặc API cốt lõi trước khi đọc từng dòng code.
2. **Minh bạch độ tin cậy cạnh — Provenance Tags**:
   - Mọi cạnh trong đồ thị `graphify` đều gắn nhãn nguồn gốc tường minh: `EXTRACTED` (trích xuất trực tiếp từ AST), `INFERRED` (suy luận kèm điểm tin cậy), và `AMBIGUOUS` (mơ hồ cần con người kiểm chứng).
   - Triết lý "Honest Audit Trails" này khớp trực tiếp với `resolve/confidence.py` của Codebase Explorer: `high` (từ `scope`, `import`, `self`, `super`, `star_import`), `medium` (suy kiểu nhẹ hoặc 1 ứng viên), `low` (2–5 ứng viên) và bảng **`refs`** (`> 5` ứng viên).
3. **Tài liệu tịnh tiến (Progressive Docs) & Hosted MCP Onboarding**:
   - Cấu trúc tài liệu đi từ *Quickstart 3 bước* -> *Core Concepts (AST, Leiden, God Nodes, Provenance)* -> *Hosted MCP (`Streamable HTTP` + OAuth cho Claude Code, Cursor, VS Code, JetBrains)* -> *Tool Reference* (`query_graph`, `get_neighbors`, `shortest_path`, `god_nodes`, `graph_stats`, `graphify_impact` với `include_risk=true`).
   - Có sự tách bạch rõ ràng giữa chế độ `--code-only` (chỉ AST, 0 token LLM) và pass semantic (kèm cảnh báo chi phí) cùng thông điệp định lượng **71.5x fewer tokens per query**.
4. **Mô hình Bảng giá 4 tầng Hybrid**:
   - `Free` ($0, không cần thẻ, giới hạn ~3 repos; lưu ý theo `CLAUDE.md` gói Free chỉ index `README.md`), `Pro` (cá nhân theo tháng/năm), `Teams` (tính theo seat chia sẻ đồ thị workspace), `Enterprise` (báo giá riêng, self-host, SAML SSO, audit logs).

### 2.2 Phân tích `DeusData/codebase-memory-mcp` (CBM Lens `--ui`, Trust Artifacts & Benchmarks)

1. **Thẩm mỹ CBM Lens (`--ui`, `localhost:9749`)**:
   - Nền tối vũ trụ sâu (**dark cosmic canvas**: charcoal / midnight slate), tổ chức không gian theo khối thư mục -> file -> symbol, áp dụng **Louvain community color families** và **hotspot gravity** (nút có nhiều caller nổi bật về kích thước và độ sáng).
   - Các vector luồng gọi có độ tương phản cao, kết hợp vùng nhấn **blast-radius** màu hổ phách (`--warn`) và xanh lam/cyan (`--accent`/`--kind-method`), đi kèm **Source Reader**, **Architecture Maps**, và **Coverage Diagnostics**.
2. **Định lượng giá trị & Tính trung thực kỹ thuật (`check_index_coverage`)**:
   - Hero của `codebase-memory-mcp` dẫn dắt bằng các con số cụ thể (tuyên bố giảm tới **99% token**, truy vấn cấu trúc **`<1ms`**, không cần runtime phụ thuộc ngoài).
   - Đặc biệt, công cụ nhấn mạnh thông điệp khoa học *"clean result means no recorded gap, not proof of completeness"*, tương đồng với trường `limitations` của `tests_for` và quy tắc đánh giá trung thực trong `CLAUDE.md` của Codebase Explorer.
   - **Nguyên tắc trung thực số liệu cho Codebase Explorer (`CLAUDE.md`)**: Vì `spike/week1-treesitter/results/summary-public.md` chưa công bố benchmark đầy đủ cho 4 repo lớn, giao diện Landing Page và Docs của Codebase Explorer phải gắn nhãn rành mạch:
     - **Số đo thực nghiệm nội bộ**: `explorer.analysis` phân tích 25 file `.py` (~97 nodes, ~181 cạnh gọi) trong **~0.06 giây**, 0 lỗi parse (`CLAUDE_MEMORY_AND_ARCHITECTURE.md`).
     - **Mục tiêu SLA thiết kế**: Khoảng **<= 60 giây** cho repo cỡ Django (~2.900 file / ~530k dòng, `spike/week1-treesitter/README.md`).
     - **Giới hạn vận hành (`ScanLimits`)**: `<= 5 MB/file`, `<= 20.000 file .py`, `<= 2.000 dòng/lần đọc`, độ sâu CTE `1..10`. Tuyệt đối không bịa đặt benchmark giả.
3. **Snippet sao chép 1-click & Bộ tài liệu Tin cậy (`SECURITY.md`, `INDEX_RESOURCE_LIMITS.md`)**:
   - Đưa lệnh cài đặt/kết nối MCP copy-1-click kèm khuyến nghị kiểm tra trước khi thực thi.
   - Tách bạch `SECURITY.md` và `INDEX_RESOURCE_LIMITS.md` thành tài liệu niềm tin độc lập ngay từ tầng giới thiệu sản phẩm — đây là hình mẫu trực tiếp để Codebase Explorer xây dựng trang `/security` chuyên biệt.

### 2.3 Bảng So sánh, Chuyển hóa (Adaptation) và Loại trừ (Exclusion)

| Khía cạnh thiết kế | Học từ `graphify` | Học từ `codebase-memory-mcp` | Quyết định Chuyển hóa cho Codebase Explorer | Quyết định Loại trừ (`CLAUDE.md`) |
|---|---|---|---|---|
| **Canvas & Màu sắc** | Canvas tối, cụm **Leiden**, làm nổi bật **God Nodes** | **CBM Lens** dark cosmic canvas, cụm **Louvain**, **hotspot gravity**, blast-radius | Hệ thiết kế **"Technical Cartography"** trên nền tối `#111318`/`#1a1d24` (kèm Light Mode `#f3f4f7`/`#ffffff` từ `app.css`), nền dot-grid `18px`, 6 màu `--kind-*` (`directory`..`mcp`). Preview trên `/` minh họa God Node & Blast Radius. | Không copy nguyên bộ màu neon WebGL/Three.js gây chói khi đọc code dài giờ; giữ chuẩn tương phản Cytoscape/CodeMirror của `app.css`. |
| **Độ tin cậy & Provenance** | Gắn thẻ `EXTRACTED`, `INFERRED`, `AMBIGUOUS` minh bạch | Phân biệt AST/LSP và cảnh báo phạm vi coverage (`check_index_coverage`) | Ánh xạ 1:1 sang 3 huy hiệu `.conf-dot` + text: **Cao** (`high`), **Vừa** (`medium`), **Thấp** (`low`) và bảng **`refs`** (`> 5` ứng viên), kèm ghi chú giới hạn phân tích tĩnh. | Không dùng pass semantic đọc PDF/Audio/ảnh multimodal như `graphify`. |
| **Số liệu & Giá trị** | Nhấn mạnh tiết kiệm token (`71.5x`) và bảng Before/After | Dẫn benchmark `<1ms`, giảm token, lệnh copy 1-click | Thẻ Before/After trên `/`, số đo thực nghiệm `0.06s / 25 file`, SLA mục tiêu Django `<= 60s`, và chỉ số giới hạn an toàn `<= 5 MB/file`, `<= 2.000 dòng/read`. | Không sao chép con số `99%` hay `<1ms` của binary C làm số đo của Python/PostgreSQL SaaS. |
| **Tài liệu & MCP** | Progressive Docs + Hosted MCP (`Streamable HTTP` + OAuth) | CLI-to-MCP parity (`search_graph`, `trace_call_path`, `detect_changes`) | `/docs` 3 cột gồm 7 chương + **Trình tạo cấu hình MCP tương tác** (Claude Code, Cursor, cURL) dùng token scope `read:graph`, `read:impact`, `read:all`. | Không hỗ trợ 45 local agent wrappers hay daemon C cục bộ. |
| **Bảo mật & Niềm tin** | Tách `--code-only` không gửi code ra LLM ngoài | `SECURITY.md` + `INDEX_RESOURCE_LIMITS.md` | Trang `/security` riêng biệt trình bày 4 cam kết: Zero-Source-in-DB, AWS KMS BYOK (`key_revoked`), Composite FK + 404 cross-tenant, và `ScanLimits`. | Không nói về local SQLite file; nhấn mạnh kiến trúc PostgreSQL multi-tenant + KMS BYOK. |
| **Bảng giá & Chuyển đổi** | 4 tầng `Free` / `Pro` / `Teams` / `Enterprise` | Mở nhanh giao diện `--ui` xem ngay không rào cản | Bảng giá 4 tầng B2B (`Starter Free`, `Pro`, `Teams` theo seat tối thiểu 2, `Enterprise BYOK`) + nút **"Thử Demo Sandbox"** vào thẳng `/app?demo=1`. | Không áp dụng quy tắc "Free chỉ index README.md" gây hụt hẫng — Free cho phép 1 repo Python `<= 500` file. |
| **Ngôn ngữ phân tích** | ~40 ngôn ngữ + multimodal | 162 grammar Tree-sitter | Ghi rõ phạm vi **Python codebase web SaaS (MVP)** + MCP virtual nodes (`tool`, `resource`, `prompt`). | Loại trừ hoàn toàn 160+ ngôn ngữ khác khỏi thông điệp MVP. |

---

## Chương 3: Kiến trúc Thông tin & Sitemap Tổng thể

### 3.1 Sơ đồ Sitemap Tổng thể (14 Nhóm / 15 URL Patterns)

```
Codebase Explorer Web Application
│
├── [A] Khám phá & Giới thiệu (Public — SiteLayout đầy đủ)
│   ├── /                      HomePage            (Trang chủ, Hero, Interactive Preview, Bento, Quickstart)
│   ├── /pricing               PricingPage         (Bảng giá 4 tầng, Toggle Tháng/Năm, Seat Estimator, FAQ)
│   ├── /docs                  DocsPage            (Tài liệu kỹ thuật 3 cột — mặc định chương quickstart)
│   │   └── /docs/:slug        DocsPage            (7 chương tài liệu + Trình tạo cấu hình MCP)
│   ├── /security              SecurityPage        (Kiến trúc Zero-Source-in-DB, KMS BYOK, ScanLimits)
│   ├── /changelog             ChangelogPage       (Nhật ký phát hành & Trạng thái 4 dịch vụ cốt lõi)
│   ├── /contact               ContactPage         (Form tư vấn Enterprise BYOK, Teams & Hỗ trợ kỹ thuật)
│   └── /legal                 LegalPage           (Điều khoản dịch vụ, Chính sách bảo mật, Xử lý mã nguồn)
│
├── [B] Xác thực & Onboarding (Public/Guest — SiteLayout)
│   ├── /login                 LoginPage           (Đăng nhập, ẩn/hiện MK, MFA 6 số, Demo Quick Login)
│   ├── /register              RegisterPage        (Đăng ký Workspace Tenant, Live Slug, Strength Meter)
│   └── /forgot-password       ForgotPasswordPage  (Khôi phục mật khẩu 3 bước + OTP + Cooldown 30s)
│
├── [C] Trung tâm Tài khoản & Cầu nối Core
│   ├── /profile               ProfilePage         (ProtectedRoute: Hồ sơ, MFA, MCP Tokens, Gói & KMS)
│   └── /app                   CoreBridgePage      (Cầu nối sang ReposPage / ExplorerPage hoặc Sandbox ?demo=1)
│       ├── /app/*             CoreBridgePage      (Sub-route dự phòng cho Core IDE)
│       └── /#/repo/:id...     Legacy Hash         (Tự động chuẩn hóa sang /app#/repo/:id...)
│
└── [D] Trang Lỗi & Hồi phục (SiteLayout)
    ├── /403                   ErrorPage(403)      (Từ chối quyền RBAC / thiếu quyền repo)
    ├── /404 & *               ErrorPage(404)      (Không tìm thấy — chuẩn 404 không phân biệt tenant)
    └── /500                   ErrorPage(500)      (Lỗi hệ thống / Mất kết nối & ErrorBoundary fallback)
```

### 3.2 Quy tắc Global Navigation (`SiteHeader` & `SiteFooter`)

#### Quy tắc `SiteHeader` (Sticky `64px`)
- **Bên trái**: Logo `BrandMark` + chữ `Codebase Explorer` dẫn về `/`.
- **Giữa (`<nav aria-label="Điều hướng chính">`)**: 5 liên kết cốt lõi dùng `<NavLink>` (có `aria-current="page"` khi khớp route):
  1. `Trang chủ` (`/`)
  2. `Bảng giá` (`/pricing`)
  3. `Tài liệu` (`/docs`, active cho cả `/docs` và `/docs/:slug`)
  4. `Bảo mật` (`/security`)
  5. `Cập nhật` (`/changelog`)
- **Bên phải (`.site-header-actions`)**:
  - **Nút chuyển giao diện Sáng/Tối** (`toggleTheme()`, lưu `ce.theme`, cập nhật `data-theme` trên `<html>`, có `aria-label` rõ ràng).
  - **Khi `session === null` (Guest)**: Nút `Đăng nhập` (`/login`, `ghost`) + nút `Bắt đầu miễn phí` (`/register`, `primary`).
  - **Khi `session !== null` (Authenticated)**: Nút `Mở Explorer` (`/app`, `soft`) + Menu tài khoản dropdown (`aria-haspopup="menu"`, `aria-expanded`) hiển thị avatar viết tắt + `session.name`, bên trong gồm `Hồ sơ & Workspace` (`/profile`), `Mở Core Explorer` (`/app`), và `Đăng xuất`.
- **Responsive `< 900px`**: Ẩn thanh nav ngang và action bar; hiển thị nút hamburger `MenuIcon` mở **Mobile Drawer** (`role="dialog"`, `aria-modal="true"`) có focus trap (`Tab`/`Shift+Tab`), đóng bằng `Esc`, click backdrop, hoặc tự đóng khi chuyển route.

#### Quy tắc `SiteFooter` (Thương hiệu + 4 Cột, Không Dead Link)
1. **Cột thương hiệu**: `BrandMark` + mô tả ngắn + thông tin phiên bản `MVP Python SaaS`.
2. **Cột 1 — Sản phẩm**: `Trang chủ` (`/`), `Bảng giá` (`/pricing`), `Core Explorer` (`/app`), `Liên hệ tư vấn` (`/contact`).
3. **Cột 2 — Tài liệu & Kiến trúc**: `Tổng quan tài liệu` (`/docs`), `Bắt đầu nhanh` (`/docs/quickstart`), `MCP & API Reference` (`/docs/mcp-api`), `Bảo mật KMS BYOK` (`/security`).
4. **Cột 3 — Tài khoản**: `Đăng nhập` (`/login`), `Đăng ký Workspace` (`/register`), `Quên mật khẩu` (`/forgot-password`), `Hồ sơ & MCP Tokens` (`/profile`).
5. **Cột 4 — Hệ thống & Pháp lý**: `Cập nhật & Trạng thái` (`/changelog`), `Điều khoản & Bảo mật` (`/legal`), `Lỗi 403` (`/403`), `Lỗi 404` (`/404`), `Lỗi 500` (`/500`).

### 3.3 Phân quyền hiển thị theo Trạng thái Phiên

| Thành phần / Route | Guest (`session == null`) | Developer (`role === "developer"`) | Admin (`role === "admin"`) |
|---|---|---|---|
| Public pages (`/`, `/pricing`, `/docs*`, `/security`, `/changelog`, `/contact`, `/legal`) | Xem đầy đủ; hiển thị CTA Đăng ký / Demo | Xem đầy đủ; `/pricing` đánh dấu `"Gói đang dùng"` | Xem đầy đủ; `/pricing` đánh dấu `"Gói đang dùng"` |
| `/login`, `/register`, `/forgot-password` | Truy cập bình thường | Truy cập bình thường (có banner gợi ý đang đăng nhập hoặc chuyển tiếp) | Truy cập bình thường |
| `/profile` | `ProtectedRoute` chuyển hướng `/login?returnTo=%2Fprofile` | Truy cập đầy đủ Tab 1–3; Tab 4 xem thông tin gói & trạng thái KMS dạng **chỉ đọc** kèm ghi chú quyền Admin | Toàn quyền cả 4 tab, bao gồm cấu hình mô phỏng KMS BYOK ARN & trạng thái GitHub App |
| `/app` (`CoreBridgePage`) | Mở thẳng Core Sandbox (`?demo=1`) hoặc xem kho mẫu | Truy cập Sandbox / Live API theo quyền repo | Truy cập Sandbox / Live API + liên kết nhanh sang cấu hình KMS |

### 3.4 Ma trận Ánh xạ 1:1 giữa Sitemap R1 và Mã nguồn R2 (`frontend/src/`)

| # | URL Pattern | Route Guard | Component Page (`frontend/src/pages/...`) | Module Hỗ trợ (`features/...`) |
|---|---|---|---|---|
| 1 | `/` | Public | `pages/home/HomePage.tsx` | `features/home/` (M2) |
| 2 | `/login` | Public | `pages/login/LoginPage.tsx` | `features/auth/{validation,authStore,DemoQuickLogin}` |
| 3 | `/register` | Public | `pages/register/RegisterPage.tsx` | `features/auth/{validation,authStore}` |
| 4 | `/forgot-password` | Public | `pages/forgot-password/ForgotPasswordPage.tsx` | `features/auth/{validation,authStore}` |
| 5 | `/profile` | `ProtectedRoute` | `pages/profile/ProfilePage.tsx` | `features/auth/{validation,authStore,themeStore}` |
| 6 | `/pricing` | Public | `pages/pricing/PricingPage.tsx` | `features/pricing/`, `features/auth/authStore` |
| 7 | `/docs` | Public | `pages/docs/DocsPage.tsx` | `features/docs/` (M2) |
| 8 | `/docs/:slug` | Public | `pages/docs/DocsPage.tsx` | `features/docs/` (M2) |
| 9 | `/security` | Public | `pages/security/SecurityPage.tsx` | `components/ui/{Tabs,CodeBlock,Card}` |
| 10 | `/changelog` | Public | `pages/changelog/ChangelogPage.tsx` | `components/ui/{Badge,Card}` |
| 11 | `/contact` | Public | `pages/contact/ContactPage.tsx` | `features/auth/validation` |
| 12 | `/legal` | Public | `pages/legal/LegalPage.tsx` | `components/ui/Tabs` |
| 13 | `/app`, `/app/*` | Public/Bridge | `pages/app-bridge/CoreBridgePage.tsx` | `pages/{repos,explorer}/`, `state/explorer.ts` |
| 14 | `/403` | Public | `pages/errors/ErrorPage.tsx` (`code={403}`) | `components/layout/SiteLayout` |
| 15 | `/404`, `*` | Public | `pages/errors/ErrorPage.tsx` (`code={404}`) | `components/layout/SiteLayout` |
| 16 | `/500` | Public / `ErrorBoundary` | `pages/errors/ErrorPage.tsx` (`code={500}`) | `app/router.tsx` (`ErrorBoundary`) |

---

## Chương 4: Đặc tả Chi tiết Từng Màn hình

Mọi màn hình dưới đây đều tuân thủ 7 mục chuẩn: **Vai trò & User Story**, **Cấu trúc Bố cục**, **Thành phần Tương tác**, **Luật Validation Phía Client**, **Trạng thái Empty / Error / Loading**, **Responsive (`1440px` vs `375px`)**, và **Mock State Contract**.

### 4.1 Trang chủ — `/` (`HomePage`)

- **Vai trò & User Story**: Cổng tiếp thị & trình diễn kỹ thuật đầu tiên. Là một Tech Lead / Kỹ sư Python đang tiếp nhận hệ thống cũ, tôi muốn hiểu ngay cách Codebase Explorer giải bài toán đọc hiểu code, thử bấm xem Call Graph & Blast Radius ngay trên trang chủ trước khi vào `/app?demo=1` hoặc đăng ký.
- **Cấu trúc Bố cục (Layout Anatomy)**:
  1. **Hero 2 cột (`1.1fr 1fr`)** trên nền chấm dot-grid + vầng sáng radial `--accent-soft`: Trái (Eyebrow badge `"Python AST + MCP Graph"`, H1 giá trị cốt lõi, đoạn mô tả ngắn, 2 nút CTA `"Thử Demo Sandbox"` -> `/app?demo=1` và `"Bắt đầu miễn phí"` -> `/register`, thanh 3 chỉ số định lượng trung thực: `0.06s / 25 file .py (đo thực tế)`, `<= 60s SLA Django (~2.900 file)`, `0 dòng code lưu trong DB`); Phải (**`InteractiveGraphPreview`** khung đồ thị tương tác).
  2. **Before / After Comparison**: 2 cột so sánh *"Đọc tay & Grep mù"* vs *"Tree-sitter AST + Impact + MCP"*.
  3. **Bento 4 trụ cột**: Call Graph & 3 mức độ tin cậy (`high`/`medium`/`low`), Impact Analysis & `refs`, Virtual MCP Nodes (`TOOL_CALLS`/`DISPATCHES`), và Bảo mật Zero-Code KMS BYOK.
  4. **Pipeline 3 bước (`WorkflowTabs`)**: (1) Kết nối GitHub App -> (2) Phân tích Tree-sitter AST -> (3) Khám phá & Auto-sync.
  5. **Quickstart Snippet**: `CodeBlock` 4 tab (CLI `explorer.analysis`, MCP JSON, Docker Compose, Webhook).
  6. **Security & Trust Strip**: 4 cam kết tóm tắt + liên kết `/security`.
  7. **Final CTA Banner**: Kêu gọi hành động cuối trang -> `/register` & `/pricing`.
- **Thành phần Tương tác**: Click chọn từng node mẫu trong `InteractiveGraphPreview` (làm nổi bật callers/callees, God Node, confidence dot, vùng blast-radius), chuyển tab `Call Graph` / `Impact` / `MCP Flow`, chuyển tab `WorkflowTabs`, sao chép mã ở `CodeBlock` (phản hồi `"Đã sao chép"`).
- **Luật Validation Phía Client**: Không có form nhập liệu; mọi tương tác dùng fixture tĩnh nội bộ.
- **Trạng thái Empty / Error / Loading**: Không gọi API mạng nên không có trạng thái loading mạng; nếu `navigator.clipboard` bị chặn khi copy, fallback `document.execCommand("copy")` hoặc hiển thị thông báo `"Không thể sao chép"`.
- **Responsive (`1440px` vs `375px`)**: Desktop `1440px` hiển thị Hero 2 cột, Bento 2×2. Mobile `375px` xếp 1 cột dọc; khung SVG/node preview co giãn `width: 100%` trong `min-width: 0`; thanh tab và khối code có `overflow-x: auto` cục bộ, không làm tràn `documentElement`.
- **Mock State Contract**: Dùng dữ liệu tĩnh mô phỏng kiến trúc Python + MCP (`app/api.py::handle_checkout`, `mcp:tool:charge`, `services/ledger.py::record_tx`); không đọc/ghi `ce.auth.*` trừ nút điều hướng.

### 4.2 Trang Đăng nhập — `/login` (`LoginPage`)

- **Vai trò & User Story**: Cổng xác thực cho thành viên doanh nghiệp hoặc khách dùng thử. Là người dùng đã có tài khoản (hoặc QA/Reviewer đánh giá prototype), tôi muốn đăng nhập bằng email/mật khẩu, xác thực MFA nếu bật, hoặc đăng nhập 1-click bằng tài khoản demo.
- **Cấu trúc Bố cục**: Card trung tâm `max-width: 440px` (`padding: 32px` desktop) đặt trên nền dot-grid nhẹ, gồm: Header badge `"Chế độ Client-Side Demo"`, Banner thông báo nếu có `?reset=success`, Form đăng nhập, dải SSO mô phỏng (`GitHub` / `Enterprise SSO`), và khối `DemoQuickLogin`.
- **Thành phần Tương tác**:
  - Ô nhập `Email công việc` (`type="email"`).
  - Ô nhập `Mật khẩu` (`type="password"`) có nút ẩn/hiện mật khẩu (`aria-pressed`).
  - Checkbox `"Ghi nhớ phiên đăng nhập"`.
  - Nút `"Đăng nhập"` (submit), liên kết `/forgot-password` và `/register`.
  - Bước 2 **MFA OTP 6 chữ số** (tự hiển thị nếu tài khoản tương ứng có `mfaEnabled === true`, kèm gợi ý mã mô phỏng `246810`).
  - 2 nút **`DemoQuickLogin`**: `"Admin (admin@acme.vn)"` và `"Developer (dev@acme.vn)"`.
- **Luật Validation Phía Client**:
  - Email: `validateEmail(email)` (`"Vui lòng nhập email."` / `"Email không đúng định dạng..."`).
  - Mật khẩu: không rỗng và tối thiểu 8 ký tự (`validateRequiredText` / kiểm tra độ dài `>= 8` khi đăng nhập).
  - MFA OTP (khi bước MFA kích hoạt): `validateOtp(code)` (đúng 6 chữ số `^\d{6}$`).
  - Đối chiếu tài khoản trong `ce.auth.users`.
- **Trạng thái Empty / Error / Loading**:
  - `?reset=success`: Hiển thị callout xanh `"Đặt lại mật khẩu thành công. Vui lòng đăng nhập bằng mật khẩu mới."`.
  - Lỗi từng trường hiển thị ngay dưới input (`aria-invalid="true"`, `aria-describedby`, `role="alert"`). Sai thông tin đăng nhập hiện banner lỗi tổng quát.
  - Loading nhẹ (~250ms mô phỏng) khóa nút submit (`"Đang xác thực..."`, `aria-busy="true"`) chống nhấn đúp.
- **Responsive (`1440px` vs `375px`)**: Desktop card `440px` căn giữa; Mobile `375px` card full-width `padding: 20px 16px`, 2 nút `DemoQuickLogin` xếp gọn full-width, vùng chạm input `>= 42px`.
- **Mock State Contract**: Gọi `useAuthStore.login(email, password, remember)` và `useAuthStore.loginDemo("admin" | "developer")`; sau khi thành công chuyển về `?returnTo=` (đã sanitize) hoặc `/profile` / `/app`.

### 4.3 Trang Đăng ký Workspace — `/register` (`RegisterPage`)

- **Vai trò & User Story**: Onboarding tạo mới tài khoản Admin đầu tiên và Tenant Workspace. Là Tech Lead mới, tôi muốn chọn gói dịch vụ từ `/pricing?plan=...`, nhập thông tin công ty để xem trước `tenantSlug` và bắt đầu sử dụng ngay.
- **Cấu trúc Bố cục**: Grid 2 cột (`max-width: 920px`, `1.3fr 0.9fr`):
  - **Cột trái**: Form đăng ký gồm Họ và tên, Email công việc, Tên công ty + **Live Tenant Slug Preview** (`slugifyTenant`), Chọn gói (`starter`, `pro`, `teams`), Mật khẩu + **4-segment Password Strength Meter** + checklist 4 tiêu chí, Xác nhận mật khẩu, Checkbox đồng ý `/legal`, Nút `"Tạo Workspace & Đăng nhập"`.
  - **Cột phải**: Card tóm tắt gói đã chọn (tên gói, giá theo `monthly`/`annual`, hạn mức repo/file, 4 cam kết bảo mật Zero-Code & KMS BYOK).
- **Thành phần Tương tác**: Nhập tên công ty tự cập nhật `slug` thời gian thực; gõ mật khẩu cập nhật thanh đo 4 mức (`Yếu`, `Trung bình`, `Khá`, `Mạnh`) và 4 dấu check (`>= 8 ký tự`, `Chữ hoa & chữ thường`, `Chữ số`, `Ký tự đặc biệt`); đổi gói ngay trên form.
- **Luật Validation Phía Client**:
  - Họ tên: `validateRequiredText(name, "Họ và tên", 2)`.
  - Email: `validateEmail(email)` + kiểm tra chưa trùng trong `ce.auth.users`.
  - Tên công ty: `validateRequiredText(companyName, "Tên công ty", 2)` và `slugifyTenant(companyName).length >= 2`.
  - Mật khẩu: `validatePassword(password)` (bắt buộc đủ `>= 8` ký tự, có chữ hoa, chữ thường, chữ số và ký tự đặc biệt).
  - Xác nhận mật khẩu: `validateConfirmPassword(password, confirm)`.
  - Checkbox điều khoản: bắt buộc tích chọn.
- **Trạng thái Empty / Error / Loading**: Khi submit lỗi, hiện thông báo dưới từng field sai (`role="alert"`) và đưa focus về field lỗi đầu tiên; khi hợp lệ hiển thị trạng thái `"Đang khởi tạo workspace..."` rồi đăng nhập thẳng vào session mới và điều hướng `/app` (hoặc `?returnTo=`).
- **Responsive (`1440px` vs `375px`)**: Desktop 2 cột; Mobile `375px` xếp 1 cột dọc, badge slug preview bọc gọn không tràn ngang.
- **Mock State Contract**: Đọc query `?plan=` & `?cycle=`; gọi `useAuthStore.register({ name, email, companyName, password, plan })` tạo user role `"admin"`, lưu `ce.auth.users` và `ce.auth.session`.

### 4.4 Trang Quên mật khẩu — `/forgot-password` (`ForgotPasswordPage`)

- **Vai trò & User Story**: Luồng khôi phục mật khẩu 3 bước độc lập phía client. Là người dùng quên mật khẩu, tôi muốn nhận mã OTP mô phỏng, xác thực và đặt lại mật khẩu mới cho tài khoản trong `ce.auth.users`.
- **Cấu trúc Bố cục**: Card trung tâm `max-width: 460px` với **Stepper 3 bước** (`1. Email` -> `2. Xác thực OTP` -> `3. Mật khẩu mới`) + callout lưu ý mô hình tài khoản doanh nghiệp do Admin quản lý (`backend/README.md`).
- **Thành phần Tương tác**:
  - **Bước 1**: Input Email + nút `"Gửi mã xác nhận"`.
  - **Bước 2**: Input OTP 6 chữ số + hộp hướng dẫn `"Mã xác nhận demo: 246810"` + nút `"Gửi lại mã"` kèm **bộ đếm ngược 30 giây** (`disabled` trong khi đếm).
  - **Bước 3**: Input Mật khẩu mới + Strength Meter + Xác nhận mật khẩu + nút `"Cập nhật mật khẩu"`.
  - Liên kết `"Quay lại đăng nhập"` (`/login`).
- **Luật Validation Phía Client**:
  - Bước 1: `validateEmail(email)` + kiểm tra email tồn tại trong `ce.auth.users`.
  - Bước 2: `validateOtp(otp)` (6 chữ số, khớp mã mô phỏng `246810`).
  - Bước 3: `validatePassword(newPassword)` + `validateConfirmPassword(newPassword, confirm)`.
- **Trạng thái Empty / Error / Loading**: OTP sai hoặc cooldown chưa hết hiển thị feedback rõ ràng (`role="alert"` / trạng thái nút `Gửi lại sau 24s`); hoàn tất bước 3 tự chuyển sang `/login?reset=success`.
- **Responsive (`1440px` vs `375px`)**: Stepper rút gọn nhãn trên mobile, nút bấm full-width.
- **Mock State Contract**: Gọi `useAuthStore.resetPassword(email, newPassword)` cập nhật trực tiếp mật khẩu của user trong `ce.auth.users` (`localStorage`).

### 4.5 Trung tâm Tài khoản & Workspace — `/profile` (`ProfilePage`)

- **Vai trò & User Story**: Màn hình quản trị cá nhân & cấu hình MCP (bảo vệ bởi `ProtectedRoute`). Là Developer hoặc Admin đã đăng nhập, tôi muốn sửa hồ sơ, bật MFA 2 lớp, tạo/thu hồi MCP API Token để cấu hình IDE, và kiểm tra gói dịch vụ / KMS BYOK.
- **Cấu trúc Bố cục**:
  - **Banner đầu trang**: Avatar chữ cái đầu, Họ tên, Email, Badge vai trò (`Admin` / `Developer`), `tenantSlug`, nút `"Mở Workspace Core ->"` (`/app`) và nút `"Đăng xuất"`.
  - **Bố cục 2 cột (`240px` Tab Sidebar + `minmax(0, 1fr)` Content)** gồm 4 Tab:
    1. **Hồ sơ & Workspace**: Sửa `name`, `jobTitle`, chọn giao diện (`dark` / `light` / `system`).
    2. **Bảo mật & MFA**: Form đổi mật khẩu (`current`, `next`, `confirm`); Công tắc bật/tắt MFA kèm 4 mã dự phòng (`ABCD-1234`) có nút copy; Danh sách phiên thiết bị hoạt động + nút `"Thu hồi phiên"`.
    3. **API Keys & MCP Tokens**: Form tạo token mới (Tên token + Scope: `read:graph`, `read:impact`, `read:all`), Khung **Reveal-Once** hiển thị secret 1 lần kèm nút Copy, Bảng/Danh sách token đã cấp (chỉ lưu `prefix`, không lưu secret plaintext) + nút `"Thu hồi"`, kèm `CodeBlock` cấu hình MCP cá nhân hóa.
    4. **Gói dịch vụ & KMS BYOK**: Hiển thị `selectedPlan`, `billingCycle`, nút đổi gói (`/pricing`), trạng thái GitHub App & cấu hình mô phỏng AWS KMS Key ARN (chỉ Admin được phép chỉnh; Developer thấy banner chỉ đọc).
- **Thành phần Tương tác**: Tab bàn phím WAI-ARIA (`Tabs.tsx`), Form lưu hồ sơ, Form đổi mật khẩu, Toggle MFA, Tạo & Thu hồi Token, Thu hồi Session, Đổi Plan.
- **Luật Validation Phía Client**:
  - Tab 1: `validateRequiredText(name, "Họ và tên", 2)`.
  - Tab 2: mật khẩu hiện tại không rỗng; mật khẩu mới dùng `validatePassword`; xác nhận dùng `validateConfirmPassword`.
  - Tab 3: tên token dùng `validateRequiredText(tokenName, "Tên token", 3)`; scope bắt buộc thuộc `"read:graph" | "read:impact" | "read:all"`.
- **Trạng thái Empty / Error / Loading**: Khi danh sách token hoặc session rỗng -> hiện Empty State kèm nút hành động; khi vừa tạo token -> cảnh báo vàng `"Chỉ hiển thị khóa bí mật một lần duy nhất"`; khi `Developer` mở tab KMS -> hiện banner RBAC chỉ đọc.
- **Responsive (`1440px` vs `375px`)**: Desktop 2 cột; Mobile `375px` thanh tab xếp ngang cuộn mượt (`overflow-x: auto`), bảng token/session chuyển sang dạng thẻ dọc (`stack`) để tránh tràn ngang.
- **Mock State Contract**: Dùng toàn bộ state/action của `useAuthStore` (`session`, `tokens`, `sessions`, `selectedPlan`, `billingCycle`, `updateProfile`, `changePassword`, `toggleMfa`, `createToken`, `revokeToken`, `revokeSession`, `setPlan`, `logout`).

### 4.6 Trang Bảng giá — `/pricing` (`PricingPage`)

- **Vai trò & User Story**: Trang định giá SaaS 4 tầng giúp khách hàng cá nhân và doanh nghiệp chọn gói phù hợp và ước tính chi phí theo số thành viên.
- **Cấu trúc Bố cục**:
  1. **Header & Billing Toggle**: Tiêu đề + công tắc `Thanh toán theo tháng` / `Thanh toán theo năm (-20%)`.
  2. **4 Pricing Cards (`grid-4`)**:
     - **Starter (Free — 0đ)**: 1 repo Python công khai/cục bộ, tối đa 500 file `.py`, 1 người dùng, Call Graph cơ bản.
     - **Pro (390.000đ/tháng, hoặc 312.000đ/tháng theo năm — badge "Phổ biến")**: 10 repo, Call Graph + Impact + `tests-for` + `trace`, đồng bộ Webhook.
     - **Teams (690.000đ/seat/tháng, hoặc 552.000đ/seat/tháng theo năm — có bộ đếm Seat)**: Không giới hạn repo, RBAC `Admin`/`Developer` theo `repo_access`, GitHub App & SSE realtime, MCP token nhóm.
     - **Enterprise BYOK (Liên hệ)**: AWS KMS BYOK mã hóa tên biến, VPC/Self-host, Audit Log, SLA 99.9%.
  3. **Bảng ma trận so sánh chi tiết**: 4 nhóm tiêu chí (*Phân tích & Đồ thị*, *Đồng bộ & MCP*, *Bảo mật & Đa tenant*, *Hỗ trợ*).
  4. **FAQ Accordion (6 câu hỏi)**: Giải đáp về Free tier, cách tính seat Teams, Zero-Source-in-DB, KMS BYOK (`key_revoked`) và Demo Sandbox.
- **Thành phần Tương tác**: Toggle `monthly` <-> `annual` (`tabular-nums`), bộ đếm Seat của Teams (`-`, input số, `+`, kẹp giá trị `2..500`), nút CTA từng gói lưu `setPlan(plan, cycle)` và chuyển `/register?plan=<id>&cycle=<cycle>` (riêng Enterprise -> `/contact?topic=enterprise`), nút `"Dùng thử Demo Sandbox"` -> `/app?demo=1`, `Accordion` FAQ.
- **Luật Validation Phía Client**: Bộ đếm Seat của Teams tự kẹp giá trị hợp lệ `min = 2`, `max = 500`, loại bỏ ký tự không phải số.
- **Trạng thái Empty / Error / Loading**: Nếu người dùng đã đăng nhập, thẻ gói tương ứng `session` / `selectedPlan` gắn badge `"Gói đang dùng"`.
- **Responsive (`1440px` vs `375px`)**: Desktop 4 thẻ ngang; Mobile `375px` xếp 1 cột dọc, bảng ma trận so sánh bọc trong `.ce-table-scroll` (`overflow-x: auto`).
- **Mock State Contract**: Đọc/ghi `selectedPlan` & `billingCycle` trong `useAuthStore` (`ce.auth.plan`).

### 4.7 Trang Tài liệu Kỹ thuật — `/docs` & `/docs/:slug` (`DocsPage`)

- **Vai trò & User Story**: Trung tâm tài liệu kỹ thuật 3 cột dành cho lập trình viên, giải thích kiến trúc AST, độ tin cậy, GitHub App, KMS BYOK và cung cấp trình sinh cấu hình MCP trực tiếp.
- **Cấu trúc Bố cục (3 cột, `max-width: 1320px`)**:
  - **Cột trái (`260px`)**: Ô tìm kiếm từ khóa + Danh mục 7 chương:
    1. `quickstart` — Bắt đầu nhanh & Demo Sandbox
    2. `ast-pipeline` — Pipeline Tree-sitter AST & Discover
    3. `call-graph` — Call Graph & 3 Mức độ Tin cậy
    4. `impact-analysis` — Impact Analysis, `trace` & `refs`
    5. `github-sync` — GitHub App & Đồng bộ theo `(repo, branch)`
    6. `kms-byok` — Bảo mật Zero-Code & AWS KMS BYOK
    7. `mcp-api` — MCP Virtual Nodes & API Reference
  - **Cột giữa (`minmax(0, 68ch)`)**: Breadcrumb, H1 chương, Callouts (`info`/`warn`), bảng tham số (`API Reference`), `CodeBlock` copy được, khối **Trình tạo cấu hình MCP tương tác** (chọn client `Claude Code` / `Cursor` / `cURL`, nhập `repoId` & `token` mẫu -> xuất JSON/Lệnh copy ngay), điều hướng Chương trước / Chương sau.
  - **Cột phải (`220px`)**: Mục lục `"Trên trang này"` (TOC anchor links).
- **Thành phần Tương tác**: Tìm kiếm substring theo tiêu đề/tóm tắt chương, chuyển chương qua URL `/docs/:slug`, mở/đóng drawer danh mục trên mobile, chuyển tab client trong MCP Config Generator, copy snippet.
- **Luật Validation Phía Client**: Ô tìm kiếm dùng `String.prototype.toLowerCase().includes()` thuần túy (không biên dịch `RegExp` từ input người dùng để tránh lỗi ký tự đặc biệt như `[` hay `(`).
- **Trạng thái Empty / Error / Loading**: Không có bài khớp tìm kiếm -> hiện Empty State `"Không tìm thấy tài liệu phù hợp"` + nút `"Xóa tìm kiếm"`. Slug lạ không thuộc 7 chương -> hiển thị thông báo chương không tồn tại + nút quay về `/docs/quickstart`.
- **Responsive (`1440px` vs `375px`)**: Desktop 3 cột; Mobile `375px` ẩn TOC phải, gộp sidebar trái thành nút toggle `"Danh mục tài liệu"` ở đầu trang, mọi `<pre>` và `<table>` cuộn ngang nội bộ không phá khung.
- **Mock State Contract**: Nội dung tĩnh Typed TypeScript fixtures; nếu user đang đăng nhập và có token prefix trong `authStore`, có thể gợi ý điền `repoId`/token mẫu vào MCP Generator.

### 4.8 Trang Bảo mật & Tin cậy — `/security` (`SecurityPage`)

- **Vai trò & User Story**: Tài liệu tin cậy tương đương `SECURITY.md` & `INDEX_RESOURCE_LIMITS.md` của `codebase-memory-mcp`, dành cho CISO / Tech Lead thẩm định trước khi cấp quyền GitHub App và KMS.
- **Cấu trúc Bố cục**:
  1. **Hero Bảo mật**: 4 thẻ KPI (`0 dòng code trong DB`, `Composite FK 3 lớp`, `AWS KMS 256-bit DEK`, `2.000 dòng max/read`).
  2. **Tab Kiến trúc 3 góc nhìn (`Tabs.tsx`)**: *Mã hóa KMS BYOK (Envelope Encryption & `key_revoked`)*, *Cách ly Tenant SQL & 404 Privacy*, *Sandbox Đọc Code (`code_reader.py`)*.
  3. **Trình xem `key-policy.template.json`**: `CodeBlock` mẫu IAM Key Policy (cho phép `kms:GenerateDataKey`, `kms:Decrypt`, kèm `kms:ViaService`) + nút Copy.
  4. **Bảng Giới hạn Tài nguyên Quét (`ScanLimits`)**: Chặn `..`, không theo symlink, giới hạn `5 MB/file`, `20.000 file .py`, lọc nhạy cảm trong log (`logging_redaction`).
  5. **CTA cuối trang**: Chuyển tới `/docs/kms-byok`, `/contact?topic=enterprise`, hoặc `/legal`.
- **Thành phần Tương tác**: Chuyển tab kiến trúc, sao chép IAM Key Policy JSON, điều hướng tài liệu liên quan.
- **Luật Validation Phía Client**: Không có form.
- **Trạng thái Empty / Error / Loading**: Fallback thông báo nếu clipboard bị chặn.
- **Responsive (`1440px` vs `375px`)**: Desktop 2 cột sơ đồ & bảng; Mobile `375px` xếp 1 cột, JSON policy cuộn ngang trong `CodeBlock`.
- **Mock State Contract**: Thuần tĩnh, đối chiếu 1:1 với `infra/customer-kms/README.md` và `CLAUDE.md`.

### 4.9 Trang Nhật ký Phát hành & Trạng thái — `/changelog` (`ChangelogPage`)

- **Vai trò & User Story**: Theo dõi lịch sử tiến hóa từ Core AST Engine đến các module đang hoàn thiện và tình trạng dịch vụ.
- **Cấu trúc Bố cục**:
  1. **Thanh Trạng thái Hệ thống (Service Health Strip)**: 4 thành phần (`Core AST Engine`, `Graph Query API`, `GitHub Webhook Sync`, `KMS Envelope Service`) kèm badge trạng thái trung thực (`Hoạt động` / `Đang phát triển`).
  2. **Bộ lọc Tag**: `Tất cả`, `Core Engine`, `Graph & MCP`, `Bảo mật`, `Giao diện`.
  3. **Timeline Phát hành**: Danh sách thẻ theo mốc phiên bản (cột trái ngày/version monospace, cột phải tiêu đề + chi tiết kỹ thuật).
- **Thành phần Tương tác**: Lọc timeline theo tag, mở rộng/thu gọn ghi chú kỹ thuật chi tiết.
- **Luật Validation Phía Client**: Không có form.
- **Trạng thái Empty / Error / Loading**: Nếu bộ lọc hiện không có mục nào khớp -> hiển thị trạng thái rỗng kèm nút `"Xem tất cả"`.
- **Responsive (`1440px` vs `375px`)**: Desktop 2 cột timeline `max-width: 860px`; Mobile `375px` đẩy cột ngày/version lên phía trên nội dung thẻ.
- **Mock State Contract**: Dữ liệu changelog tĩnh phản ánh trung thực trạng thái trong `CLAUDE.md` và `backend/README.md`.

### 4.10 Trang Liên hệ & Tư vấn Enterprise — `/contact` (`ContactPage`)

- **Vai trò & User Story**: Kênh tiếp nhận yêu cầu tư vấn gói Enterprise KMS BYOK, báo giá Teams số lượng lớn, hỗ trợ kỹ thuật hoặc báo cáo lỗ hổng bảo mật.
- **Cấu trúc Bố cục**: Grid 2 cột (`max-width: 980px`, `0.9fr 1.1fr`):
  - **Cột trái**: Thông tin liên hệ kỹ thuật, SLA phản hồi dự kiến, 3 giá trị nổi bật của triển khai Enterprise VPC/BYOK.
  - **Cột phải**: Form liên hệ gồm Chủ đề (`enterprise`, `teams`, `support`, `security` — tự chọn theo `?topic=`), Họ tên, Email công việc, Tên công ty, Quy mô codebase (`< 5 repo`, `5 - 20 repo`, `> 20 repo`), Nội dung chi tiết, nút `"Gửi yêu cầu"`.
- **Thành phần Tương tác**: Chọn chủ đề, điền form, gửi yêu cầu mô phỏng phía client.
- **Luật Validation Phía Client**:
  - Họ tên & Tên công ty: `validateRequiredText(..., 2)`.
  - Email: `validateEmail(email)`.
  - Nội dung: `validateRequiredText(message, "Nội dung yêu cầu", 15)`.
- **Trạng thái Empty / Error / Loading**: Lỗi hiển thị inline dưới từng ô (`role="alert"`); khi gửi thành công thay thế form bằng màn hình xác nhận kèm mã tham chiếu mẫu `CE-2026-XXXX` và nút `"Gửi yêu cầu khác"`.
- **Responsive (`1440px` vs `375px`)**: Desktop 2 cột; Mobile `375px` xếp 1 cột dọc, form full-width.
- **Mock State Contract**: Đọc `?topic=`; có thể tự điền trước Họ tên / Email / Tên công ty nếu `useAuthStore.session` đang đăng nhập.

### 4.11 Trang Pháp lý — `/legal` (`LegalPage`)

- **Vai trò & User Story**: Cung cấp Điều khoản Dịch vụ, Chính sách Quyền riêng tư và Phụ lục Xử lý Mã nguồn (liên kết trực tiếp từ `/register`, `/security` và `SiteFooter`).
- **Cấu trúc Bố cục**: `Tabs` chọn 3 văn bản (`Điều khoản sử dụng`, `Chính sách bảo mật`, `Phụ lục xử lý mã nguồn`) + Mục lục neo bên trái `220px` + Nội dung prose chuẩn `max-width: 72ch`.
- **Thành phần Tương tác**: Chuyển tab (hỗ trợ query `?tab=terms|privacy|dpa`), bấm anchor cuộn tới điều khoản tương ứng.
- **Luật Validation Phía Client**: Không có form.
- **Trạng thái Empty / Error / Loading**: Tĩnh, luôn có nội dung đầy đủ.
- **Responsive (`1440px` vs `375px`)**: Desktop TOC trái + prose phải; Mobile `375px` TOC gom lên trên dạng danh sách gọn, prose 1 cột.
- **Mock State Contract**: Không phụ thuộc store.

### 4.12 Cầu nối Ứng dụng Core — `/app` & `/app/*` (`CoreBridgePage`)

- **Vai trò & User Story**: Điểm kết nối trung tâm giữa các trang Non-Core và Core IDE (`ReposPage` + `ExplorerPage`). Bảo đảm người dùng thử nghiệm được ngay giao diện đồ thị 3-pane khi backend tắt (**Demo Sandbox**) và chuyển sang **Live API** khi backend chạy, không gây bất kỳ console error nào.
- **Cấu trúc Bố cục**:
  - **Chế độ Mặc định / Offline Sandbox (`?demo=1` hoặc chưa bật Live API)**: Thanh banner gọn phía trên thông báo `"Chế độ Demo Sandbox (chưa kết nối backend)"` + nút `"Thử kết nối Live API"` + liên kết nhanh quay về `/`, `/docs`, `/profile`; bên dưới là giao diện Core 3-pane tương tác mô phỏng (chọn repo mẫu `fastapi-payments-demo` / `legacy-erp-python`, cây thư mục, đồ thị node/cạnh có filter độ tin cậy, tab `Impact` và `Code Viewer`).
  - **Chế độ Live API (khi người dùng chủ động bật và `/api/health` hoặc `/api/me` sẵn sàng)**: Render trực tiếp `ReposPage` / `ExplorerPage` của Core với `syncWithHash()` hoạt động và `TopBar` có link quay về Non-Core.
- **Thành phần Tương tác**: Chọn repo mẫu, click node trên đồ thị, chuyển chế độ xem `Graph` / `Impact`, bấm `"Thử kết nối Live API"`, quay lại `/`, `/docs`, `/profile`.
- **Luật Validation Phía Client**: Kiểm tra repo ID hợp lệ; nếu deep-link `#/repo/<unknown>` không tồn tại trong Sandbox/API -> hiển thị trạng thái 404 theo quy tắc không rò rỉ tenant.
- **Trạng thái Empty / Error / Loading**:
  - Backend offline ở chế độ Sandbox: **0 request tự động tới `/api/me`** -> **0 console/network error**.
  - Nếu user tự bấm `"Thử kết nối Live API"` khi cổng `8000` tắt: bắt lỗi an toàn, hiện toast/banner `"Backend cục bộ chưa sẵn sàng. Tiếp tục sử dụng Demo Sandbox."` và không làm sập ứng dụng.
- **Responsive (`1440px` vs `375px`)**: Desktop full `100dvh` 3 cột; Mobile `375px` xếp dọc từng pane theo quy chuẩn `@media (max-width: 960px)` của `app.css`, 0 tràn ngang.
- **Mock State Contract**: Tương thích `useAuthStore.session` (hiển thị tên tenant/user trên banner) và `useExplorer` (`syncWithHash()` chỉ kích hoạt trong phạm vi `/app` khi dùng Live Core).

### 4.13 Trang Từ chối Quyền — `/403` (`ErrorPage code={403}`)

- **Vai trò & User Story**: Thông báo khi người dùng vai trò `Developer` cố truy cập chức năng `Admin` (ví dụ cấu hình KMS BYOK) hoặc không có `repo_access`.
- **Cấu trúc Bố cục**: Card trung tâm `max-width: 560px` trong `SiteLayout` trên nền dot-grid: Badge `HTTP 403` màu `--warn`/`--danger`, H1 `"Không có quyền truy cập"`, mô tả nguyên nhân RBAC, 2 nút hành động (`"Về Workspace"` -> `/app`, `"Về Trang chủ"` -> `/`), và dải link kiểm tra nhanh (`403` / `404` / `500`).
- **Thành phần Tương tác**: Các nút điều hướng SPA; link liên hệ Admin (`/contact`).
- **Luật Validation / Trạng thái / Responsive**: Không form; không tiết lộ thông tin nhạy cảm; card co giãn `width: 100%` trên `375px`, nút xếp dọc trên mobile.

### 4.14 Trang Không tìm thấy — `/404` & `*` (`ErrorPage code={404}`)

- **Vai trò & User Story**: Bắt mọi đường dẫn không tồn tại (`*`) và phản ánh quy tắc bảo mật `CLAUDE.md` dòng 81: **404 đồng nhất cho repo/tài nguyên không tồn tại hoặc thuộc tenant khác**.
- **Cấu trúc Bố cục**: Card trung tâm `max-width: 560px`: Badge `HTTP 404`, H1 `"Không tìm thấy trang hoặc tài nguyên"`, hiển thị đường dẫn hiện tại (text thuần an toàn, chống XSS, `word-break: break-all`), gợi ý 4 liên kết phổ biến (`/`, `/docs`, `/pricing`, `/app`).
- **Thành phần Tương tác**: Nút `"Về Trang chủ"`, `"Quay lại"`, và liên kết nhanh.
- **Responsive (`1440px` vs `375px`)**: Đường dẫn dài tự ngắt dòng `overflow-wrap: anywhere` / `word-break: break-all`, không làm tràn `375px`.

### 4.15 Trang Lỗi Hệ thống & Khôi phục — `/500` (`ErrorPage code={500}` + `ErrorBoundary`)

- **Vai trò & User Story**: Màn hình khôi phục an toàn khi có lỗi runtime React (`ErrorBoundary`) hoặc sự cố máy chủ (`/500`).
- **Cấu trúc Bố cục**: Card trung tâm `max-width: 560px`: Badge `HTTP 500`, H1 `"Đã xảy ra sự cố tạm thời"`, mô tả trung tính (không lộ stack trace nhạy cảm ra giao diện người dùng), nút `"Tải lại / Thử lại"`, `"Mở Demo Sandbox"` (`/app?demo=1`), và `"Báo sự cố"` (`/contact`).
- **Thành phần Tương tác**: Nút reset `ErrorBoundary` hoặc điều hướng an toàn sang trang hoạt động.
- **Responsive (`1440px` vs `375px`)**: Căn giữa sạch sẽ, nút bấm tự wrap/stack trên mobile `375px`.

---

## Chương 5: Hệ thống Thiết kế Trực quan ("Technical Cartography")

Ngôn ngữ thiết kế **"Technical Cartography"** (Bản đồ học Kỹ thuật) kết hợp cảm hứng bản đồ thiên văn/mạng lưới của **CBM Lens** và sự minh bạch nguồn gốc của **graphify**, đồng thời kế thừa **100% bộ biến CSS** từ `frontend/src/styles/app.css` để bảo đảm tính đồng bộ tuyệt đối giữa Non-Core và Core IDE.

### 5.1 Bảng Màu Dual-Theme (`tokens.css` <-> `app.css`)

Chuyển đổi qua thuộc tính `data-theme="dark" | "light"` trên `<html>` (cùng fallback `@media (prefers-color-scheme: dark)` khi chọn `"system"`). Mặc định ưu tiên `"dark"` khi chưa có lựa chọn trong `localStorage("ce.theme")` để đồng bộ với trải nghiệm đồ thị tối tương phản cao.

| Token CSS | Dark Mode (`[data-theme="dark"]`) | Light Mode (`[data-theme="light"]`) | Mục đích sử dụng |
|---|---|---|---|
| `--bg` | `#111318` | `#f3f4f7` | Nền trang tổng thể (Midnight Slate / Technical Paper) |
| `--surface` | `#1a1d24` | `#ffffff` | Nền Card, Header, Footer, Form |
| `--surface-2` | `#20242c` | `#f8f9fb` | Nền phụ, bảng so sánh, tab container |
| `--surface-elevated` | `#222630` | `#ffffff` | Nền Dropdown, Popover, Modal, Mobile Drawer |
| `--hover` | `#262b34` | `#f0f2f6` | Trạng thái hover của nút ghost, mục menu, dòng bảng |
| `--border` | `#2c313b` | `#e3e6ec` | Viền mảnh `1px` cho mọi bề mặt kỹ thuật |
| `--border-strong` | `#3d4450` | `#c9cfd9` | Viền Input, Button phụ, phím tắt `kbd` |
| `--text` | `#e4e7ec` | `#1a1f2c` | Văn bản chính (tương phản đạt chuẩn WCAG AAA/AA) |
| `--muted` | `#98a1b2` | `#667085` | Văn bản phụ, nhãn mô tả, metadata |
| `--accent` | `#7097ff` | `#3a6ee8` | Màu nhấn chính, nút Primary, liên kết đang chọn |
| `--accent-hover` | `#89aaff` | `#2d5fd3` | Trạng thái hover của `--accent` |
| `--accent-soft` | `#23304d` | `#eaf0ff` | Nền Badge, nút Soft, vòng focus, tab active |
| `--on-accent` | `#0d1220` | `#ffffff` | Màu chữ trên nền `--accent` |
| `--highlight` | `#4a4020` | `#fff3bf` | Tô sáng kết quả tìm kiếm / dòng code |
| `--success` / `--success-soft` | `#5fd09a` / `#18302a` | `#1b8656` / `#e6f6ee` | Trạng thái thành công, tin cậy cao |
| `--warn` / `--warn-soft` | `#f0b04a` / `#3a2c14` | `#a8610a` / `#fff4e0` | Cảnh báo, tin cậy vừa, RBAC notice |
| `--danger` / `--danger-soft` | `#ff7d70` / `#3a1e1c` | `#c4372c` / `#fdecea` | Lỗi validation, 403/500, thu hồi token |
| `--code-bg` / `--code-text` / `--code-border` | `#0c0e13` / `#e4e7ec` / `#2c313b` | `#151821` / `#e4e7ec` / `#2c313b` | Khối `CodeBlock` giữ nền tối chuyên dụng ở cả 2 theme |
| `--backdrop` | `rgb(0 0 0 / 64%)` | `rgb(16 24 40 / 48%)` | Lớp phủ nền sau Mobile Drawer / Modal |

### 5.2 Huy hiệu Ngữ nghĩa Đồ thị (`--kind-*` & `--conf-*`)

Kế thừa nguyên vẹn từ `app.css`:

- **Loại thực thể AST & MCP (`Badge` variants `kind-*`)**:
  - `directory`: `#d6ad5c` / `#2e2716` (Light: `#a0761f` / `#fbf3e2`)
  - `file`: `#a3acbb` / `#252a33` (Light: `#5f6b7e` / `#eef1f5`)
  - `class`: `#c89af0` / `#2c2238` (Light: `#8746c2` / `#f4ecfc`)
  - `function`: `#5fd09a` / `#18302a` (Light: `#1b8656` / `#e6f6ee`)
  - `method`: `#5cc6d6` / `#152d33` (Light: `#137b8d` / `#e2f4f7`)
  - `mcp`: `#f08cb4` / `#351c27` (Light: `#b4406f` / `#fcebf2`)
- **Độ tin cậy cạnh (`conf-*` & `.ce-conf-dot`)**:
  - `conf-high` (`#5fd09a` / `#1b8656`): Chấm tròn đặc — xác định chắc chắn qua `scope`, `import`, `self`, `super`, `star_import`.
  - `conf-medium` (`#f0b04a` / `#c27c0e`): Vòng tròn rỗng viền `2px solid` — suy kiểu nhẹ hoặc 1 ứng viên.
  - `conf-low` (`#ff7d70` / `#c4372c`): Vòng tròn nét đứt `2px dotted` — mơ hồ `2..5` ứng viên (trên `5` ứng viên chuyển vào `refs`).

### 5.3 Typography, Spacing, Radius, Elevation & Motifs

- **Hệ font chữ (Zero-external-CDN, hỗ trợ dấu tiếng Việt chuẩn xác & offline-safe)**:
  - `--font`: `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", sans-serif`
  - `--mono`: `ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace` (dùng cho ID symbol `app/core.py::Engine.run`, mã HTTP, token prefix, CLI/MCP snippet, và số liệu `font-variant-numeric: tabular-nums` trên bảng giá & KPI).
- **Thang kích thước chữ**: Hero H1 `clamp(1.85rem, 3.6vw, 2.75rem)` (`line-height: 1.15`, `letter-spacing: -0.025em`), Section H2 `1.75rem`, Card H3 `1.125rem`, Body Marketing `15.5px/1.65`, Docs Prose `15px/1.7` (`max-width: 68ch`), Core IDE `13.5px/1.5`.
- **Spacing & Container**: Bội số **4px** (`4, 8, 12, 16, 24, 32, 48, 64`). Container chuẩn `--container-max: 1200px`, Docs 3 cột `1320px`, hẹp `--container-narrow: 760px`, Auth card `440–460px`.
- **Bo góc & Elevation**: `--radius-sm: 6px` (button/input), `--radius-md: 8px`, `--radius-lg: 12px` (card), `--radius-xl: 16px`, `--radius-pill: 9999px`; dùng `1px solid var(--border)` phẳng kết hợp `--shadow` / `--shadow-lg` cho thành phần nổi và `--shadow-focus: 0 0 0 3px var(--accent-soft)` cho focus bàn phím.
- **Họa tiết Technical Cartography**:
  - Nền dot-grid `18px` (`radial-gradient(circle, var(--grid-dot) 1px, transparent 1px) 0 0 / 18px 18px`) đồng bộ với `.graph-frame` của Core Explorer.
  - Bộ icon SVG nét mảnh `1.5px` (`frontend/src/components/ui/Icons.tsx`) đồng bộ với `KindIcon` trong `common.tsx`.
  - Khối `CodeBlock` chuẩn có header hiển thị tên file/ngôn ngữ, nút Sao chép 1-click kèm `aria-live="polite"` và cơ chế fallback `execCommand("copy")`.

---

## Chương 6: Kiến trúc Luồng Chuyển tiếp Non-Core <-> Core

### 6.1 Sơ đồ Luồng Chuyển tiếp (Mermaid & ASCII)

```mermaid
flowchart LR
    Home["/ (HomePage)"] -->|"Thử Demo Sandbox"| AppDemo["/app?demo=1 (CoreBridgePage Sandbox)"]
    Home -->|"Bắt đầu miễn phí"| Reg["/register"]
    Pricing["/pricing"] -->|"Chọn gói (?plan=&cycle=)"| Reg
    Pricing -->|"Enterprise BYOK"| Contact["/contact?topic=enterprise"]
    Profile["/profile (ProtectedRoute)"] -->|"Chưa đăng nhập"| Login["/login?returnTo=%2Fprofile"]
    Login -->|"Quên mật khẩu"| Forgot["/forgot-password"]
    Forgot -->|"Hoàn tất bước 3"| LoginSuccess["/login?reset=success"]
    Login -->|"Đăng nhập / Demo Quick Login"| Profile
    Reg -->|"Tạo workspace thành công"| AppLive["/app (CoreBridgePage)"]
    Legacy["/#/repo/<id>?node=...&view=impact"] -->|"Router chuẩn hóa URL"| AppHash["/app#/repo/<id>?node=...&view=impact"]
    AppDemo -->|"TopBar / Banner links"| Home
    AppDemo -->|"Tài liệu / Hồ sơ"| Docs["/docs"]
```

```text
[1] Zero-Friction Demo Flow
    /(Home) ──[Click "Thử Demo Sandbox"]──► /app?demo=1 (Core Sandbox: 0 console errors)

[2] Auth Guard & Safe ?returnTo= Flow
    Guest -> /profile ──► Guard thấy session == null ──► /login?returnTo=%2Fprofile
                                                             │
                                     (Login / Demo Quick Login / MFA nếu bật)
                                                             │
                             [Sanitize: phải bắt đầu "/", không "//", không scheme]
                                                             ▼
                                                         /profile ──► /app

[3] Legacy Deep-Link Preservation
    /#/repo/acme-api?node=app%2Fcore.py%3A%3AEngine.run&view=impact
      └── RouterProvider kiểm tra pathname === "/" && hash.startsWith("#/repo/")
          ──► replaceState("/app" + search + hash) ──► CoreBridgePage + syncWithHash()
```

### 6.2 Quy tắc Bảo vệ `?returnTo=`, Sandbox & `TopBar`

1. **Sanitize `?returnTo=` chống Open Redirect**:
   - Từ chối ký tự backslash (`\`) và ký tự điều khiển ASCII (`[\u0000-\u001f\u007f]`), yêu cầu bắt đầu bằng `/` (nhưng không phải `//`), phân tích bằng `new URL(trimmed, "https://ce.local")` và kiểm chứng `origin === "https://ce.local"` (cũng như `pathname` không bắt đầu bằng `//`), trả về `${pathname}${search}${hash}`. Nếu không hợp lệ hoặc rỗng -> dùng `fallback` (mặc định `/app`, riêng `/login` truyền `/profile`).
2. **Chế độ `/app?demo=1` (Core Interactive Sandbox)**:
   - Mặc định khi chưa có backend thực (hoặc có `?demo=1`), `CoreBridgePage` khởi chạy giao diện 3-pane mô phỏng hoàn chỉnh phía client mà **không bắn request mạng `fetch("/api/me")`** khi mount.
   - Chỉ khi người dùng chủ động nhấn `"Thử kết nối Live API"`, giao diện mới kiểm tra `GET /api/health` / `GET /api/me` trong khối `try/catch` an toàn; nếu backend tắt, giữ nguyên chế độ Sandbox và báo trạng thái nhẹ nhàng bằng Toast/Banner.
3. **Nâng cấp `TopBar.tsx` trong Core**:
   - Khi chuyển sang chế độ Live Core (M3), `TopBar.tsx` bổ sung các liên kết gọn bên phải dẫn về `/` (`Trang chủ`), `/docs` (`Tài liệu`), `/pricing` (`Bảng giá`) và `/profile` (`Hồ sơ`), tự thu gọn nhãn ở `< 960px` để không chèn ép thanh tìm kiếm `SearchBox` và nút `Rescan`.
4. **Quy tắc 0 Console Error**:
   - `App.tsx` **không** gọi `syncWithHash()` toàn cục (tránh ghi đè `history.state` và làm mất `?plan=`/`?returnTo=` trên các trang Non-Core). `syncWithHash()` chỉ tồn tại bên trong phạm vi `/app`.
   - Không trang Non-Core nào được mount `TopBar` cũ hay gọi `api.me()`.

---

## Chương 7: Hợp đồng Trạng thái Client & Kiểm tra Hợp lệ

### 7.1 Lưu trữ `localStorage` (`ce.theme` & `ce.auth.*`)

Mọi thao tác đọc/ghi `localStorage` được bọc `try/catch` an toàn để không sập ở chế độ trình duyệt hạn chế storage.

| Key | Kiểu dữ liệu | Giá trị mặc định / Seeded |
|---|---|---|
| `ce.theme` | `"dark" \| "light" \| "system"` | `"dark"` (ghi sớm qua inline `<script>` trong `index.html` để tránh FOUC) |
| `ce.auth.session` | `AuthSession \| null` | `null` |
| `ce.auth.users` | `MockUser[]` | 2 tài khoản seed: `admin@acme.vn` (role `"admin"`, pass `"Demo@1234"`) & `dev@acme.vn` (role `"developer"`, pass `"Demo@1234"`) |
| `ce.auth.tokens` | `MockMcpToken[]` | 1 token mẫu ban đầu (`prefix: "ce_mcp_live_8a3f92c1••••"`, scope `"read:graph"`) |
| `ce.auth.plan` | `{ plan: PlanId; cycle: BillingCycle }` | `{ plan: "pro", cycle: "monthly" }` |
| `ce.auth.sessions` | `MockDeviceSession[]` | 2 phiên thiết bị mẫu (trong đó 1 phiên `current: true`) |

### 7.2 Hợp đồng `features/auth/validation.ts` (Pure & Zero-Import)

```ts
export interface PasswordChecks {
  minLength: boolean;
  upper: boolean;
  lower: boolean;
  digit: boolean;
  symbol: boolean;
}

export interface PasswordStrength {
  score: 0 | 1 | 2 | 3 | 4;
  label: string;
  checks: PasswordChecks;
}

export function validateEmail(email: string): string | null;
export function evaluatePasswordStrength(password: string): PasswordStrength;
export function validatePassword(password: string): string | null;
export function validateConfirmPassword(password: string, confirm: string): string | null;
export function validateRequiredText(value: string, label: string, minLen?: number): string | null;
export function slugifyTenant(companyName: string): string;
export function validateOtp(code: string): string | null;
```

- **Quy tắc khớp 1:1**:
  - `validateEmail`: trim, không rỗng, khớp `^[^\s@]+@[^\s@]+\.[^\s@]{2,}$`, không chứa `..` và không bắt đầu/kết thúc bằng `.` ở phần local hay domain.
  - `evaluatePasswordStrength`: chấm điểm `0..4` (`Chưa nhập`, `Yếu`, `Trung bình`, `Khá`, `Mạnh`); nếu chưa đủ 8 ký tự (`!minLength`), điểm bị trần tối đa `2` (`Trung bình`).
  - `validatePassword`: yêu cầu đủ cả 5 điều kiện (`>= 8` ký tự, chữ hoa `A-Z`, chữ thường `a-z`, chữ số `0-9`, ký tự đặc biệt).
  - `validateConfirmPassword`: không rỗng và khớp chính xác `password`.
  - `validateRequiredText`: trim và đạt tối thiểu `minLen` (mặc định `2`).
  - `slugifyTenant`: bỏ dấu tiếng Việt (NFD + `đ`/`Đ` -> `d`), lowercase, thay ký tự ngoài `[a-z0-9]` thành `-`, cắt `-` hai đầu, giới hạn tối đa 48 ký tự và cắt `-` dư ở cuối sau khi cắt độ dài.
  - `validateOtp`: trim, khớp chính xác 6 chữ số `^\d{6}$`.

### 7.3 Hợp đồng `features/auth/authStore.ts` & Scope MCP Tokens

- **Kiểu Scope MCP Token chuẩn (khớp 1:1 với R2)**: `McpTokenScope = "read:graph" | "read:impact" | "read:all"`.
- **Actions bắt buộc của `useAuthStore`**:
  - `login(email, password, remember?)` -> `AuthResult` (`{ ok: true, session, mfaRequired? } | { ok: false, error }`)
  - `loginDemo(role: "admin" | "developer")` -> `AuthSession`
  - `register(payload: RegisterPayload)` -> `AuthResult`
  - `resetPassword(email, newPassword)` -> `{ ok: true } | { ok: false, error: string }`
  - `updateProfile(patch: Partial<Pick<AuthSession, "name" | "jobTitle" | "tenantName">>)` -> `void`
  - `changePassword(current, next)` -> `{ ok: true } | { ok: false, error: string }`
  - `toggleMfa(enabled)` -> `string[]` (trả về danh sách recovery codes)
  - `createToken(name, scope: McpTokenScope)` -> `{ token: MockMcpToken; secret: string }` (chỉ trả `secret` 1 lần, không lưu `secret` vào `localStorage`)
  - `revokeToken(id)` -> `void`
  - `revokeSession(id)` -> `void`
  - `setPlan(plan: PlanId, cycle?: BillingCycle)` -> `void`
  - `logout()` -> `void`

### 7.4 Bảng Ánh xạ Chuyển tiếp sang Backend API (`backend/README.md`)

| Thao tác Client (`authStore` / Page) | Endpoint Backend Dự kiến (`backend/README.md`) | Ghi chú tích hợp tương lai |
|---|---|---|
| `login(email, password)` | `POST /auth/login` + `GET /me` | Thay đối chiếu `ce.auth.users` bằng HTTP-only session cookie / Bearer token và MFA challenge |
| `logout()` | `POST /auth/logout` | Xóa session trên bảng `sessions` PostgreSQL |
| `changePassword(current, next)` | `POST /auth/change-password` | Xác thực hash `argon2id` hiện tại trước khi cập nhật |
| `Tab 4 Profile` (Admin xem/cập nhật KMS) | `PUT /admin/key`, `GET /admin/key/status` | Hiển thị trạng thái thực (`active` / `key_revoked`) của `tenant_keys` |
| `Admin quản lý thành viên & repo_access` | `GET/POST/PATCH /admin/users`, `PUT /admin/users/{id}/repos` | Đồng bộ RBAC `Admin` / `Developer` theo `memberships` & `repo_access` |
| `CoreBridgePage` (`/app`) | `GET /repos`, `GET /repos/{id}/tree\|graph\|impact\|code`, `GET /repos/{id}/events` | Bật đồng bộ SSE realtime & cây đồ thị PostgreSQL |

---

## Chương 8: Tiêu chuẩn Responsive, Khả năng Tiếp cận (Accessibility) & Hiệu năng Production

### 8.1 Tiêu chuẩn Responsive & Ngăn tràn ngang

- **Hệ thống Breakpoint chuẩn**:
  - `>= 1200px` (`Desktop 1440px`): Container `1200px` (`1320px` cho `/docs`), hiển thị đầy đủ thanh điều hướng ngang, Hero 2 cột, Pricing 4 cột, Docs 3 cột.
  - `< 900px` (`max-width: 899px`): `SiteHeader` thu gọn thành **Mobile Drawer** kích hoạt qua nút hamburger; ẩn thanh nav ngang để không chèn ép thương hiệu và nút Theme.
  - `<= 960px`: Khớp với breakpoint Core Explorer trong `app.css` khi nhúng `/app`.
  - `< 768px` (`Mobile 375px`): Mọi lưới `.site-grid--2/3/4` và `.site-footer-grid` chuyển về 1 cột (`minmax(0, 1fr)`); padding ngang thu gọn còn `16px`.
- **Kỷ luật chống tràn ngang (`scrollWidth <= innerWidth`)**:
  - Sử dụng `overflow-x: clip` trên `html, body` (bảo toàn `position: sticky` của `SiteHeader` mà `overflow-x: hidden` hay phá vỡ).
  - Mọi phần tử con trực tiếp của Grid/Flex đều áp dụng `min-width: 0`.
  - Mọi `<pre>` (`CodeBlock`) và `<table>` (Pricing matrix, Profile tokens) nằm trong wrapper `overflow-x: auto; max-width: 100%`.
  - Đường dẫn dài (trong `/404`, token prefix, KMS ARN) dùng `overflow-wrap: anywhere` / `word-break: break-all`.

### 8.2 Khả năng Tiếp cận (Accessibility — WCAG 2.1 AA)

- **Skip-to-Content Link**: Liên kết `.skip-link` ẩn ngoài màn hình, hiện rõ khi nhấn `Tab` đầu tiên để nhảy thẳng vào `<main id="main-content" tabIndex={-1}>`.
- **Mobile Drawer Focus Management**: Khi mở drawer `< 900px`, focus tự động chuyển vào nút Đóng; bẫy phím `Tab` / `Shift+Tab` trong dialog; phím `Escape` hoặc click `.site-drawer-backdrop` đóng drawer và trả focus về nút mở menu.
- **Form & Validation**: Mọi input liên kết `<label htmlFor>`, trạng thái lỗi gắn `aria-invalid="true"`, `aria-describedby` trỏ tới thông báo `role="alert"`. Ô mật khẩu có nút toggle `aria-pressed` và `aria-label` tiếng Việt rõ ràng.
- **WAI-ARIA Widgets**:
  - `Tabs.tsx`: Đầy đủ `role="tablist"`, `role="tab"`, `aria-selected`, `aria-controls`, `role="tabpanel"`, điều hướng bàn phím `ArrowLeft`, `ArrowRight`, `Home`, `End`.
  - `Accordion.tsx`: `<button aria-expanded aria-controls>` lồng trong heading + `<div role="region" aria-labelledby>`.
  - `ToastViewport`: `role="region" aria-live="polite"`.
- **Tương phản màu**: Cả Dark Mode (`#e4e7ec` trên `#111318`/`#1a1d24`) và Light Mode (`#1a1f2c` trên `#f3f4f7`/`#ffffff`) đều đạt tỷ lệ tương phản chữ chính > 11:1, vượt xa mức 4.5:1 của WCAG AA.

### 8.3 Hiệu năng Production & Đóng gói Vite

- **Zero External Font / Icon Runtime Dependency**: Dùng system font stack tiếng Việt chuẩn và bộ icon inline SVG `1.5px` (`Icons.tsx`), giúp loại bỏ hoàn toàn độ trễ tải font/icon CDN ngoài và hoạt động 100% trong môi trường offline/sandbox.
- **Zero CSS Selector Collision**: Toàn bộ style Non-Core dùng tiền tố `.site-*` / `.ce-*` trong `site.css` và `tokens.css`, tuyệt đối không đè lên `.page`, `.card`, `.tabs`, `.field`, `.topbar`, `.app` của Core Explorer.
- **Document Title & Focus Reset**: Khi điều hướng SPA qua `RouterProvider`, cập nhật `document.title` tương ứng từng trang và cuộn lên đầu trang (hoặc anchor `#id`) tức thì.

---

## Chương 9: Kế hoạch Triển khai & Ma trận Kiểm chứng

### 9.1 Lộ trình Triển khai theo Milestone (M1 -> M2 -> M3)

| Giai đoạn | Phạm vi Giao nộp | Tiêu chí Hoàn thành |
|---|---|---|
| **M1 — Kế hoạch R1 & Hạ tầng Nền tảng R2** | `docs/design/ui-non-core-plan.md`, `index.html`, `main.tsx`, `styles/{tokens,app,site}.css`, `components/ui/*`, `components/layout/*`, `features/auth/{validation,themeStore,authStore,DemoQuickLogin}`, `app/{router,routes,App}.tsx`, và typed page stubs cho toàn bộ 14+ route | `npm.cmd run typecheck` và `npm.cmd run build` exit `0`; `validation.ts` pass Node v24 unit check; mọi route mount sạch không lỗi |
| **M2 — Các trang Public, Bảng giá, Tài liệu & Hỗ trợ** | Hoàn thiện đầy đủ nội dung & widget tương tác cho `HomePage` (`InteractiveGraphPreview`, `WorkflowTabs`), `PricingPage` (Seat Estimator, Matrix, FAQ), `DocsPage` (7 chương + Live Substring Search + MCP Config Generator), `SecurityPage`, `ChangelogPage`, `ContactPage`, `LegalPage` | Khớp 100% đặc tả Chương 4; pass toàn bộ kiểm thử render, copy, search, responsive `1440px` & `375px` |
| **M3 — Auth, Profile, Error Pages & Core Bridge** | Hoàn thiện `LoginPage` (+ MFA + Demo Quick Login), `RegisterPage` (+ Slug + Strength Meter), `ForgotPasswordPage` (+ 3 bước + 30s Cooldown), `ProfilePage` (4 tab + MCP Token reveal-once), `ErrorPage` (`403`/`404`/`500`), `CoreBridgePage` (`/app` Sandbox + Live mode) và cập nhật link quay về trên `TopBar.tsx` | Toàn bộ luồng auth client-side hoạt động độc lập, `?returnTo=` và `#/repo/<id>` hoạt động chuẩn, 0 console error |

### 9.2 Ma trận Kiểm chứng Độc lập (R1 <-> R2 Parity & E2E Checklist)

| # | Tiêu chí Kiểm chứng (Acceptance Criteria) | Phương pháp Kiểm tra | Kết quả Kỳ vọng |
|---|---|---|---|
| **K1** | Đối chiếu R1 đủ 2 nguồn tham khảo (`graphify` & `codebase-memory-mcp`) | Kiểm tra Chương 2 & bảng so sánh | Nêu rõ Leiden/Louvain, God Nodes/Hotspot, `EXTRACTED/INFERRED/AMBIGUOUS` -> `high/medium/low`, CBM Lens, benchmarks trung thực, `SECURITY.md`, và mục loại trừ theo `CLAUDE.md` |
| **K2** | Đối chiếu 1:1 Sitemap R1 <-> Routes R2 | So sánh Chương 3 & `app/routes.tsx` | Đủ 100% 15 URL patterns (`/`, `/login`, `/register`, `/forgot-password`, `/profile`, `/pricing`, `/docs`, `/docs/:slug`, `/security`, `/changelog`, `/contact`, `/legal`, `/app`, `/403`, `/404`+`*`, `/500`) |
| **K3** | Production Build & Strict TypeScript | `npm.cmd run typecheck` & `npm.cmd run build` | Exit code `0`, không lỗi TS (`strict: true`, `isolatedModules: true`) hay Vite bundler |
| **K4** | Render sạch không Console/Runtime Error (Backend Offline) | Headless Chrome CDP (`vite preview`) duyệt mọi route | `0` console error, `0` uncaught exception, không có request `/api/me` thất bại trên Non-Core |
| **K5** | Form Validation & Client-Side Flows Độc lập | Unit test Node v24 (`validation.ts`) + E2E tương tác Login/Register/Forgot/Profile/Contact | Chặn input rỗng/sai định dạng bằng thông báo tiếng Việt chuẩn, tạo session/token/đổi mật khẩu hoạt động hoàn chỉnh ở `localStorage` |
| **K6** | Responsive Desktop (`1440×900`) & Mobile (`375×812`) | Kiểm tra `documentElement.scrollWidth <= window.innerWidth` & đóng/mở Mobile Drawer | Không tràn ngang, không che khuất điều hướng hay nút CTA ở mọi màn hình |

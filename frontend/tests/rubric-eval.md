# Independent R1-vs-R2 Evaluation Rubric (`Codebase Explorer`)

Rubric đánh giá độc lập đối chiếu tài liệu thiết kế UI ngoài luồng core (**R1**: `docs/design/ui-non-core-plan.md`) và ứng dụng React + Vite (**R2**: `frontend/src/`), căn cứ theo toàn bộ Tiêu chí Nghiệm thu trong `ORIGINAL_REQUEST.md` và `PROJECT.md`.

---

## Hướng dẫn chấm điểm độc lập
- Agent đánh giá độc lập (**không** dùng kết quả tự chấm) phải mở trực tiếp từng file nguồn và chạy các lệnh kiểm chứng ở Gate D.
- Mỗi tiêu chí chấm theo thang nhị phân **PASS / FAIL** kèm bằng chứng đường dẫn file + dòng hoặc kết quả lệnh thực tế.
- Chỉ kết luận **ĐẠT (ACCEPTED)** khi **100% tiêu chí tại Gates A, B, C, D đều PASS**.

---

## Gate A — R1 UI Design & Development Plan (`docs/design/ui-non-core-plan.md`)

| ID | Tiêu chí kiểm tra | Yêu cầu nghiệm thu (`ORIGINAL_REQUEST.md` R1) | Bằng chứng cần xác minh | Kết quả |
|---|---|---|---|---|
| **A1** | Phân tích thiết kế học hỏi từ `graphify` | Phân tích cụ thể >= 3 mẫu giao diện/tương tác từ `graphify` (nền tối kỹ thuật, inspector tương tác node/cạnh, trực quan hóa độ tin cậy, tối giản hướng developer) và lý do áp dụng vào Codebase Explorer. | Mục phân tích `graphify` trong `docs/design/ui-non-core-plan.md` | `[ ] PASS / [ ] FAIL` |
| **A2** | Phân tích thiết kế học hỏi từ `codebase-memory-mcp` | Phân tích kiến trúc UI từ `codebase-memory-mcp` (`graph-ui` chia theo feature, Call Graph + Impact, đọc code, node giao thức trung gian) và điểm khác biệt của Codebase Explorer (SaaS multi-tenant, MCP, KMS BYOK) theo `CLAUDE.md`. | Mục phân tích `codebase-memory-mcp` + tham chiếu `docs/reference-codebase-memory-mcp.md` | `[ ] PASS / [ ] FAIL` |
| **A3** | Sitemap tổng thể & danh sách màn hình | Bảng sitemap đầy đủ cho toàn bộ trang ngoài luồng core (`/`, `/login`, `/register`, `/forgot-password`, `/profile`, `/pricing`, `/docs`, `/docs/:slug`, `/403`, `/404`, `/500`, `*`), trang hỗ trợ (`/security`, `/changelog`, `/contact`, `/legal`) và cầu nối core (`/app`, `#/repo/<id>`). | Bảng Sitemap có URL, vai trò, điều kiện auth, liên kết vào/ra | `[ ] PASS / [ ] FAIL` |
| **A4** | Đặc tả chi tiết từng màn hình | Mỗi màn hình trong sitemap có đặc tả bố cục, thành phần UI chính, các trạng thái tương tác (trống, lỗi validation, thành công, offline) và hành vi responsive mobile (`< 900px` / `375px`). | 100% màn hình có mục đặc tả riêng, không có `TODO`/`TBD`/`Lorem ipsum` | `[ ] PASS / [ ] FAIL` |
| **A5** | Hệ thống thiết kế trực quan (Visual Design System) | Định nghĩa đầy đủ token Dark-first & Light-parity (`--bg`, `--surface`, `--text`, `--accent`, `--kind-*`, `--conf-*`), typography (`--font`, `--mono`), spacing/radius, icon 1.5px, tương phản WCAG AA & quy tắc tách biệt tenant 404 (`CLAUDE.md:81`). | Đối chiếu khớp với `frontend/src/styles/tokens.css` & `app.css` | `[ ] PASS / [ ] FAIL` |
| **A6** | Luồng chuyển tiếp Non-Core <-> Core | Sơ đồ/bước chuyển tiếp rõ ràng từ `/`, `/login`, `/register`, `/docs`, legacy `#/repo/<id>` sang `/app` (`ReposPage`/`ExplorerPage`), cùng lối quay về từ Core `TopBar` và xử lý khi backend offline. | Mục Transition Flows trong `docs/design/ui-non-core-plan.md` | `[ ] PASS / [ ] FAIL` |

---

## Gate B — Đối chiếu 1:1 giữa R1 và R2 (R1-to-R2 Parity Audit)

| ID | Tiêu chí kiểm tra | Yêu cầu nghiệm thu (`ORIGINAL_REQUEST.md` AC2) | Bằng chứng cần xác minh | Kết quả |
|---|---|---|---|---|
| **B1** | Khớp 100% tuyến đường (Route Parity) | Mọi màn hình/route được nêu trong sitemap của R1 đều có route và component thực tế trong `frontend/src/app/routes.tsx` & `frontend/src/pages/` (không có trang placeholder `"Coming soon"` hay `"TODO"`). | Đối chiếu Sitemap R1 ↔ `routes.tsx` + `T3-16` | `[ ] PASS / [ ] FAIL` |
| **B2** | Tính nhất quán hệ thống thiết kế | Mọi trang ngoài luồng core dùng chung `tokens.css` / `site.css` / `app.css`, chip đơn âm, badge `--kind-*` / `--conf-*` và cơ chế chuyển đổi `data-theme="dark" | "light"` đồng bộ cả sang `/app`. | Kiểm tra trực quan + `T1-F02-*`, `T3-02` | `[ ] PASS / [ ] FAIL` |
| **B3** | Nhất quán ngôn ngữ & chuẩn production | Giao diện tiếng Việt nhất quán (`<html lang="vi">`) kết hợp thuật ngữ kỹ thuật chuẩn (AST, Call Graph, Impact, MCP, KMS BYOK); không lẫn text mẫu tiếng Anh chưa dịch hay tên nội bộ chưa hoàn thiện. | Rà soát mọi màn hình ở Tier 1 & Tier 4 (`T4-08`) | `[ ] PASS / [ ] FAIL` |
| **B4** | Responsive Desktop (`1440×900`) & Mobile (`375×812`) | Mọi trang hiển thị cân đối, không tràn ngang (`scrollWidth <= innerWidth`), menu drawer hoạt động tốt dưới `900px`, không có nút/input bị che khuất (`elementFromPoint`). | Toàn bộ kiểm tra hình học Tier 2 & `T4-05`, `T4-08` | `[ ] PASS / [ ] FAIL` |

---

## Gate C — Hoạt động độc lập chuẩn Production (Standalone & Hygiene Audit)

| ID | Tiêu chí kiểm tra | Yêu cầu nghiệm thu (`ORIGINAL_REQUEST.md` R2 & AC) | Bằng chứng cần xác minh | Kết quả |
|---|---|---|---|---|
| **C1** | Không liên kết chết (Zero Dead Links) | Mọi liên kết trong Header, Footer, Pricing, Docs, Login/Register và trang lỗi đều điều hướng tới route có thật hoặc anchor hợp lệ. | Kết quả `T1-F03-*`, `T4-08` | `[ ] PASS / [ ] FAIL` |
| **C2** | Tương tác client hoàn chỉnh không cần backend | `/login` (gồm Demo Quick Login), `/register` (kèm slug & strength meter), `/forgot-password` (3 bước OTP), `/profile` (4 tab + MCP token), `/pricing` (toggle năm & seat estimator), `/docs` (search & MCP Config Generator), `/contact`, `/app` Sandbox đều hoạt động qua `localStorage` + React state. | Kết quả Tier 1, Tier 3, Tier 4 | `[ ] PASS / [ ] FAIL` |
| **C3** | Vệ sinh lỗi runtime & mạng (Zero Error Hygiene) | Không phát sinh `console.error`, không có ngoại lệ JS/React chưa bắt (`pageerror`), và các trang ngoài luồng core **không bao giờ** tự gọi `fetch("/api/me")` khi mount (`PROJECT.md:68`). | Kết quả `assertCleanNonCore()` trên toàn bộ route | `[ ] PASS / [ ] FAIL` |
| **C4** | Bảo mật client cơ bản | Chống open-redirect ở `?returnTo=//evil.com`, escape an toàn input ở `/contact` & URL 404 (không thực thi XSS), bảo vệ route `/profile` khi chưa đăng nhập. | Kết quả `T2-F04-03`, `T2-F09-03`, `T2-F10-04`, `T1-F13-01` | `[ ] PASS / [ ] FAIL` |

---

## Gate D — Lệnh kiểm chứng tự động bắt buộc (CLI Verification Sign-Off)

| ID | Lệnh thực thi | Điều kiện đạt | Kết quả thực tế |
|---|---|---|---|
| **D0** | Kiểm tra `frontend/package.json` | Khai báo đầy đủ phụ thuộc `react` và `vite` theo ràng buộc công nghệ R2 | `[ ] PASS / [ ] FAIL` |
| **D1** | `npm.cmd --prefix frontend run typecheck` | Mã thoát `0`, 0 lỗi TypeScript | `[ ] PASS / [ ] FAIL` |
| **D2** | `npm.cmd --prefix frontend run build` | Mã thoát `0`, tạo `frontend/dist/` thành công | `[ ] PASS / [ ] FAIL` |
| **D3** | `node frontend/tests/unit/run-unit.mjs --strict` | Mã thoát `0`, 0 test skip, toàn bộ contract `validation.ts` & `authStore.ts` đạt | `[ ] PASS / [ ] FAIL` |
| **D4** | `node frontend/tests/e2e/smoke.mjs` | Mã thoát `0`, Chrome CDP harness tự kiểm tra đạt | `[ ] PASS / [ ] FAIL` |
| **D5** | `node frontend/tests/e2e/run-e2e.mjs --tier=all` | Mã thoát `0`, **174/174** test case (`75` T1 + `75` T2 + `16` T3 + `8` T4) đều PASS | `[ ] PASS / [ ] FAIL` |

# Tài liệu Tham chiếu Thiết kế: VEC Global (Trung tâm Triển lãm Việt Nam)

## 1. Nguồn Tham khảo & Cảm hứng Kiến trúc

- **Trang tham chiếu chính**: [VEC Global — Trung tâm Triển lãm Việt Nam (Vietnam Exposition / Exhibition Center)](https://vec.global/)
- **Đơn vị vận hành & Quy mô**: Công ty Cổ phần Trung tâm Hội chợ Triển lãm Việt Nam (VEFAC - Tập đoàn Vingroup), tọa lạc tại Đông Anh, Hà Nội (quần thể Vinhomes Global Gate / Cổ Loa), quy mô 90 ha — thuộc nhóm trung tâm triển lãm lớn nhất Đông Nam Á và hàng đầu thế giới.
- **Biểu tượng kiến trúc cốt lõi**:
  - **Nhà triển lãm Kim Quy & Hình tượng Hoa Sen**: Lấy cảm hứng từ truyền thuyết **Thần Kim Quy** bảo vệ thành Cổ Loa kết hợp nét thanh thoát của văn hóa Việt. Mái vòm thép khổng lồ (đường kính ~360m, cao >56m) với hệ giàn không gian và kèo xuyên tâm mô phỏng các nan mai rùa vững chãi, bao quanh bởi 1 đại sảnh trung tâm và 8 mái sảnh phụ đối xứng.
  - **Phối màu kiến trúc đặc trưng**: Sự giao thoa giữa **hai gam màu Xanh (Midnight / Royal Exhibition Blue) và Vàng Kim (Champagne Gold / Bronze)** tại mái sảnh chính (đầu Kim Quy) cùng bề mặt màng sợi thủy tinh xuyên sáng Trắng Ngọc Trai (Pearl Ivory).
- **Triết lý chuyển thể sang UI Codebase Explorer**:
  - Không gian trưng bày đồ thị AST & kiến trúc phần mềm được đối xử như một **đại sảnh triển lãm công nghệ (Exhibition Hall)**: nền sâu sang trọng, tương phản cao, kết cấu khung giàn đối xứng rõ ràng, ánh sáng dẫn hướng (radial spotlight) và chuyển động mượt mà có chiều sâu.

---

## 2. Bảng Token Màu Đề xuất (Dual-Theme: Dark & Light)

Hệ thống token được thiết kế cho `frontend/src/styles/tokens.css`, đảm bảo tuân thủ nghiêm ngặt các ngưỡng kiểm thử tự động E2E (`T1-F02-03`, `T1-F02-04`, `T2-F02-04`):
- **Light Mode**: Tổng `R + G + B` của `--bg` phải `> 600` (`#f4f6fa` đạt `244 + 246 + 250 = 740`).
- **Dark Mode**: Tổng `R + G + B` của `--bg` phải `< 120` (`#0b101b` đạt `11 + 16 + 27 = 54`).
- **Độ tương phản chữ/nền**: `|bgSum - fgSum| >= 300` ở cả hai chế độ (`Light: |740 - 81| = 659`; `Dark: |54 - 737| = 683`).

### 2.1. Bảng Token Nền, Bề mặt & Chữ

| Token CSS | Light Theme (Pearl Ivory & Royal Blue) | Dark Theme (Midnight Navy & Champagne Gold) | Ý nghĩa thị giác theo VEC Global |
| :--- | :--- | :--- | :--- |
| `--bg` | `#f4f6fa` *(RGB sum = 740)* | `#0b101b` *(RGB sum = 54)* | Nền sảnh triển lãm Trắng Ngọc Trai (Light) / Đêm Cổ Loa Midnight Navy (Dark) |
| `--surface` | `#ffffff` | `#121a2b` | Mặt phẳng trưng bày chính (Exhibition Hall Floor) |
| `--surface-2` | `#edf1f8` | `#172136` | Không gian sảnh phụ phân lớp |
| `--surface-elevated` | `#ffffff` | `#1c2841` | Khối nổi / Podium trưng bày |
| `--hover` | `#e6ebf5` | `#212f4b` | Bề mặt tương tác khi di chuột |
| `--border` | `#dce2ee` | `#263552` | Hệ giàn khung thép mảnh định hình bố cục |
| `--border-strong` | `#c2cce0` | `#374b70` | Đường viền kết cấu chịu lực chính |
| `--text` | `#0f172a` *(RGB sum = 81)* | `#f2f5fa` *(RGB sum = 737)* | Chữ chính sắc nét, độ tương phản cao |
| `--muted` | `#52607a` | `#9aa8c2` | Chữ phụ chú thích thông số kỹ thuật |
| `--accent` | `#1d4ed8` *(Royal Exhibition Blue)* | `#38bdf8` *(hoặc `#eab308` / `#f59e0b`)* | Điểm nhấn thương hiệu & điều hướng trọng tâm |
| `--accent-hover` | `#1e40af` | `#7dd3fc` | Trạng thái kích hoạt điểm nhấn |
| `--accent-soft` | `#dbeafe` | `#162a4a` | Nền đệm huy hiệu / tiêu điểm |

### 2.2. Nhóm Biến Hiệu ứng Đặc trưng VEC (`--vec-*`)

| Token CSS | Giá trị Light Theme | Giá trị Dark Theme | Ứng dụng |
| :--- | :--- | :--- | :--- |
| `--vec-gold` | `#b8860b` | `#d4a843` | Sắc Vàng Kim Quy / Champagne Gold cho viền nhấn, huy hiệu cao cấp |
| `--vec-gold-soft` | `rgba(184, 134, 11, 0.12)` | `rgba(212, 168, 67, 0.14)` | Quầng sáng vàng kim dịu trên thẻ nổi bật, banner và tóm tắt gói |
| `--vec-glow` | `rgba(29, 78, 216, 0.12)` | `rgba(56, 189, 248, 0.18)` | Ánh sáng vòm triển lãm đa tầng (Architectural Dome Glow) |
| `--vec-gradient-hero` | `radial-gradient(circle at 50% 0%, rgba(29, 78, 216, 0.12), rgba(184, 134, 11, 0.06) 45%, transparent 75%)` | `radial-gradient(circle at 50% 0%, rgba(56, 189, 248, 0.16), rgba(212, 168, 67, 0.09) 45%, transparent 75%)` | Quầng sáng vòm trung tâm cho Hero & Stage |
| `--vec-gradient-border` | `linear-gradient(135deg, var(--accent), var(--vec-gold))` | `linear-gradient(135deg, var(--accent), var(--vec-gold))` | Viền ánh kim giao thoa Xanh - Vàng |
| `--vec-card-sheen` | `linear-gradient(180deg, rgba(255, 255, 255, 0.7), rgba(255, 255, 255, 0))` | `linear-gradient(180deg, rgba(255, 255, 255, 0.05), rgba(255, 255, 255, 0))` | Lớp phản xạ ánh sáng màng vòm trên bề mặt thẻ |
| `--vec-transition` | `cubic-bezier(0.22, 1, 0.36, 1)` | `cubic-bezier(0.22, 1, 0.36, 1)` | Đường cong gia tốc mượt chuẩn triển lãm quốc tế |

> **Quy tắc bắt buộc cho các file CSS thành phần (`site.css`, `pages-marketing.css`, `pages-auth.css`, `app.css`)**:
> Tuyệt đối không dùng mã màu hex cứng (`#...`). Toàn bộ màu sắc phải tham chiếu qua `var(--...)` từ `tokens.css` hoặc phối hợp bằng `color-mix(in srgb, ...)`.

---

## 3. Danh mục Hiệu ứng CSS Học hỏi từ VEC Global

### 3.1. Thanh Điều hướng Kính mờ (Exhibition Glassmorphism Header)
- **Thành phần áp dụng**: `.site-header`, `.topbar`, header của `.ce-gp-shell`.
- **Kỹ thuật CSS**:
  - `backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);`
  - Nền bán trong suốt `color-mix(in srgb, var(--surface) 84%, transparent)`.
  - Viền dưới ánh kim nhẹ gợi liên tưởng kết cấu mái vòm: `border-bottom: 1px solid color-mix(in srgb, var(--vec-gold, var(--border-strong)) 28%, var(--border))`.
  - Liên kết điều hướng `.site-nav-link` chuyển trạng thái pill/gạch chân mượt với `transition: all 0.25s var(--vec-transition)`.

### 3.2. Quầng sáng Vòm Kiến trúc Đa tầng (Architectural Dome Radial Spotlight)
- **Thành phần áp dụng**: `.site-hero-glow`, `.ce-trust-strip`, `.ce-cta-banner`, `.ce-profile-banner`.
- **Kỹ thuật CSS**:
  - Kết hợp hai nguồn sáng hướng tâm (Royal/Sky Blue từ `--accent` và Champagne Gold từ `--vec-gold` / `--warn`) mô phỏng ánh sáng xuyên qua mái vòm Kim Quy:
    ```css
    background:
      radial-gradient(circle at 20% 0%, color-mix(in srgb, var(--accent) 16%, transparent), transparent 60%),
      radial-gradient(circle at 80% 100%, color-mix(in srgb, var(--vec-gold, var(--warn)) 12%, transparent), transparent 60%),
      var(--surface);
    ```

### 3.3. Thẻ Triển lãm Nổi khối & Viền Ánh kim (Elevated Exhibition Podium Cards)
- **Thành phần áp dụng**: `.ce-card--interactive`, `.ce-card--elevated`, `.ce-card--accent`, `.ce-home-metric`, `.ce-pricing-card`, `.repo-card`, `.core-card`, `.ce-register-summary`.
- **Kỹ thuật CSS**:
  - Chuyển động nâng khối nhẹ khi hover: `transform: translateY(-2px)` đến `translateY(-3px)` với `transition: transform 0.28s var(--vec-transition, cubic-bezier(0.22, 1, 0.36, 1)), box-shadow 0.28s ease, border-color 0.22s ease`.
  - Đổ bóng sâu đa lớp (`var(--shadow-lg)`) kết hợp viền phát sáng nhẹ `border-color: color-mix(in srgb, var(--vec-gold, var(--accent)) 45%, var(--border-strong))`.
  - Dải nhấn kiến trúc phía trên hoặc bên trái thẻ (`.ce-home-metric`, `.ce-register-summary`) tạo điểm tựa thị giác chắc chắn.

### 3.4. Sân khấu Đồ thị Tương tác & Chỉ số KPI (Interactive Graph Stage & Sandbox Canvas)
- **Thành phần áp dụng**: `.ce-gp-shell`, `.ce-gp-node`, `.ce-sandbox-canvas`, `.ce-sandbox-kpi`, `button.ce-sandbox-node-row`, `.stat`, `.stat-strong`.
- **Kỹ thuật CSS**:
  - Khung đồ thị `.ce-gp-shell` và `.ce-sandbox-canvas` đóng vai trò đại sảnh trung tâm với lưới chấm (`--grid-dot`), bóng đổ chiều sâu và viền sắc nét.
  - Các nút node `.ce-gp-node` và hàng `button.ce-sandbox-node-row` khi hover/active có hiệu ứng nổi khối, trượt nhẹ và xung sáng (halo ring) từ `var(--accent-soft)` / `var(--vec-glow)`.

### 3.5. Nút Hành động Chính & Chuyển động Tiếp cận (Primary CTA & Reduced Motion)
- **Thành phần áp dụng**: `:is(button, a).ce-btn--primary`, `@keyframes ce-vec-fade-up`, `.ce-stepper-item`, `.tabs`, `.segmented`.
- **Kỹ thuật CSS**:
  - Nút chính có bóng đổ chiều sâu, hiệu ứng ánh kim nhẹ và phản hồi xúc giác mượt mà khi hover/focus.
  - Hiệu ứng xuất hiện `@keyframes ce-vec-fade-up` tinh tế.
  - **Hỗ trợ tiếp cận (Accessibility) & Chống tràn ngang (Responsive Guardrails)**:
    - Bắt buộc có `@media (prefers-reduced-motion: reduce)` để vô hiệu hóa `transform` và `animation` khi người dùng yêu cầu giảm chuyển động.
    - Bảo toàn quy tắc `max-width: 100%`, `min-width: 0` và bố cục responsive ở mọi khung nhìn (`360px`, `375px`, `768px`, `1280px`, `1440px`) để không phát sinh cuộn ngang hay che khuất phần tử.

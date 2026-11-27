# Tài liệu tham khảo thiết kế Landing Page Dev Tools

Tài liệu này ghi nhận các ý tưởng bố cục và hiệu ứng UI được học hỏi (không sao chép mã nguồn) để nâng cấp Trang chủ (`HomePage`) của Codebase Explorer theo phong cách Developer Tools.

## Nguồn tham khảo

1. **Magic UI** (`https://magicui.design`)
   - **Ý tưởng học hỏi:** Nền lưới tọa độ có mặt nạ mờ (Grid Pattern mask), bố cục **Bento Grid bất đối xứng** (Asymmetric Bento Grid), hiệu ứng **Border Beam** chạy viền khung Showcase, **Animated Beam** nối luồng MCP và **Shiny Pill Badge** ở phần Hero.
2. **Aceternity UI** (`https://ui.aceternity.com`)
   - **Ý tưởng học hỏi:** Hiệu ứng **Spotlight** chiếu chéo vùng Hero và **Mouse-Tracking Spotlight Card** (quầng sáng dịu bám theo vị trí con trỏ chuột trên thẻ Bento và thẻ so sánh).
3. **Cruip Open React Template** (`https://github.com/cruip/open-react-template`)
   - **Ý tưởng học hỏi:** Cấu trúc Landing Page Dark/Light chuẩn SaaS Dev Tools với tiêu đề chuyển sắc độ tương phản cao, thanh tóm tắt công nghệ cốt lõi (Tech Stack Strip) và CTA Banner có chiều sâu ánh sáng.
4. **Landingfolio** (`https://www.landingfolio.com`)
   - **Ý tưởng học hỏi:** Cách phân tách mô-đun từng khối (Hero, Comparison, Bento Features, Pipeline Tabs, Quickstart Terminal, Security Strip, Bottom CTA) với khoảng trắng thoáng và phân cấp thông tin rõ ràng.
5. **Lapa Ninja** (`https://www.lapa.ninja`)
   - **Ý tưởng học hỏi:** Nhịp điệu dẫn dắt câu chuyện sản phẩm kỹ thuật từ vấn đề (Grep mù) -> giải pháp trực quan (AST Preview) -> chiều sâu kiến trúc (4 trụ cột) -> trải nghiệm lệnh thật (CLI/MCP) -> niềm tin doanh nghiệp (Security & KMS BYOK).

## Nguyên tắc triển khai trong Codebase Explorer

- Dùng hoàn toàn CSS design tokens trong `frontend/src/styles/tokens.css` (hỗ trợ cả Light Mode và Dark Mode, giữ chuẩn tương phản và độ sáng nền).
- Không sao chép nguyên mã nguồn từ bất kỳ nguồn nào; tự triển khai gọn nhẹ bằng React + CSS thuần (`SpotlightCard`, `RevealSection`, CSS custom properties `--spot-x`, `--spot-y`).
- Tôn trọng tuyệt đối `@media (prefers-reduced-motion: reduce)` để tắt toàn bộ animation chuyển động khi người dùng yêu cầu.
- Đảm bảo 0 lỗi cuộn ngang ở 360px, 375px, 768px, 1280px, 1440px và giữ 0 request `/api/*` khi backend tắt.

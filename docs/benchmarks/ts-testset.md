# Tập kiểm tra TypeScript/JavaScript (**đã đóng băng**)

Đề cử ngày 30/11/2026 (plan `docs/design/typescript-javascript-plan.md`, giai đoạn 0). Người
dùng chốt cả 4 repo và commit dưới đây ngày 30/11/2026, không thay repo nào. Từ đây không đổi
repo hay commit; nếu buộc phải đổi thì ghi lý do và ngày ở cuối file.

**Ai đề cử và dựa vào đâu:** Claude đề cử, dựa trên metadata từ GitHub API công khai (ngôn ngữ
chính, trạng thái archived, commit HEAD, danh sách cây Git để đếm file). Chưa mở mã nguồn của
repo nào. Tuy vậy Claude đã biết các dự án này từ dữ liệu huấn luyện (ví dụ express dùng
CommonJS, date-fns có nhiều file index re-export), nên đây không phải lựa chọn mù hoàn toàn.
Nếu cần độc lập hơn, người dùng hoặc một nguồn khác có thể thay repo trước khi chốt.

## Repo và commit

| Nhóm | Repo | Commit (HEAD lúc đề cử) | File TS/JS | Ghi chú metadata |
|---|---|---|---|---|
| Thư viện TS thuần, nhiều re-export | [date-fns/date-fns](https://github.com/date-fns/date-fns) | `a9739fb3e5384a810e90d7376446f6d84ecc5029` | 1.795 (`.ts` 1.746) | Có file cấu hình workspace ở gốc |
| Ứng dụng React (Vite và Next.js) | [alan2207/bulletproof-react](https://github.com/alan2207/bulletproof-react) | `9506629ed003a561c6627735480cce4994244bb4` | 440 (`.tsx` 244, `.ts` 171) | Nhiều app trong một repo, mỗi app có thể có tsconfig riêng |
| Backend NestJS (decorator, class, DI) | [brocoders/nestjs-boilerplate](https://github.com/brocoders/nestjs-boilerplate) | `9620f159eefe38f47747d02ab162852367c5472c` | 190 (`.ts` 184) | Một package |
| Thư viện JS CommonJS | [expressjs/express](https://github.com/expressjs/express) | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 142 (`.js`) | Test viết bằng Mocha |

Số file lấy từ cây Git tại commit trên, không tính `node_modules/` và file `.d.ts` (date-fns
có 7 file, bulletproof-react có 7 file `.d.ts`). Đây không phải số do tool quét.

Ứng viên đã xem metadata nhưng không chọn: `vercel/commerce` (đã archived, chỉ 66 file) và
`nextjs/saas-starter` (41 file, quá nhỏ).

## Tập tinh chỉnh

`frontend/` của repo này (124 file: `.tsx` 89, `.ts` 22, `.mjs` 13), và một repo JS/TS cá nhân
do người dùng chọn (chưa có).

## Quy tắc

- Không mở code hay chạy tool trên 4 repo này để sửa extractor hoặc resolver TS/JS. Lỗi tìm ra
  khi chấm thì ghi lại, sửa trên tập tinh chỉnh hoặc fixture, rồi chấm lại và ghi rõ là lần
  thứ hai.
- Phiên bản tool được chấm phải ghi commit và `pipeline_version` trước khi gán nhãn.
- Monorepo/workspace (quyết định T7) chưa hỗ trợ ở giai đoạn 1–2, nên import giữa các package
  trong date-fns và bulletproof-react (nếu có) sẽ là external. Báo số này riêng, không coi là
  lỗi resolver.

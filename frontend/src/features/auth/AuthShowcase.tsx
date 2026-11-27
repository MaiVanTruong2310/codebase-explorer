import type { ReactNode } from "react";
import { InfoIcon } from "../../components/ui/Icons";
import { SnowflakeGrow } from "../../components/ui/SnowflakeGrow";
import demo from "../home/django-demo.json";

/**
 * Cột giới thiệu bên cạnh form đăng nhập / đăng ký: bông tuyết mọc, lời mời ngắn và
 * nội dung theo trang (số liệu thật khi đăng nhập, ba bước khi đăng ký). Luôn kèm ghi chú
 * Beta: tài khoản hiện chỉ lưu trên trình duyệt (authStore dùng localStorage), chưa có
 * máy chủ đăng nhập.
 */

const reverse = demo.functions.find((f) => f.label === "reverse") ?? demo.functions[0];
const fmt = new Intl.NumberFormat("vi-VN");

const LOGIN_FACTS = [
  {
    value: fmt.format(reverse.affectedTotal),
    label: `hàm bị ảnh hưởng khi sửa ${reverse.label}() trong Django`,
  },
  { value: "28 giây", label: "để quét toàn bộ Django (2.937 file)" },
  { value: "0 dòng", label: "mã nguồn được lưu trong database" },
];

const REGISTER_STEPS = [
  { title: "Tạo workspace", body: "Một workspace cho đội của bạn, dữ liệu tách riêng khỏi workspace khác." },
  { title: "Quét một repo", body: "Trỏ tới thư mục mã nguồn; repo cỡ Django quét xong trong khoảng nửa phút." },
  { title: "Xem phạm vi ảnh hưởng", body: "Chọn một hàm để thấy ai gọi nó và test nào cần chạy lại." },
];

export function AuthShowcase({
  variant,
  children,
}: {
  variant: "login" | "register";
  children?: ReactNode;
}) {
  return (
    <aside className="ce-auth-showcase" aria-label="Giới thiệu Codebase Explorer">
      <SnowflakeGrow className="ce-auth-showcase-flake" />

      <div className="ce-auth-showcase-head">
        <h2 className="ce-auth-showcase-title">
          {variant === "login" ? (
            <>
              Mở lại <span className="ce-dev-gradient-text">bản đồ codebase</span> của bạn
            </>
          ) : (
            <>
              Từ thư mục mã nguồn tới <span className="ce-dev-gradient-text">bản đồ ảnh hưởng</span>
            </>
          )}
        </h2>
        <p className="ce-auth-showcase-lead">
          {variant === "login"
            ? "Xem ai gọi hàm nào, và sửa một hàm thì chạm tới đâu."
            : "Ba bước để biết sửa một hàm sẽ làm vỡ những gì."}
        </p>
      </div>

      {variant === "login" ? (
        <ul className="ce-auth-facts">
          {LOGIN_FACTS.map((fact) => (
            <li key={fact.label}>
              <span className="ce-auth-fact-value">{fact.value}</span>
              <span className="ce-auth-fact-label">{fact.label}</span>
            </li>
          ))}
        </ul>
      ) : (
        <ol className="ce-auth-steps">
          {REGISTER_STEPS.map((step, i) => (
            <li key={step.title}>
              <span className="ce-auth-step-num site-mono">{String(i + 1).padStart(2, "0")}</span>
              <span className="ce-auth-step-text">
                <strong>{step.title}</strong>
                <span>{step.body}</span>
              </span>
            </li>
          ))}
        </ol>
      )}

      {children}

      <p className="ce-auth-beta">
        <InfoIcon size={15} />
        <span>
          Bản Beta: tài khoản hiện chỉ được lưu trên trình duyệt của bạn để dùng thử, chưa lưu lên
          máy chủ. Không dùng mật khẩu thật.
        </span>
      </p>
    </aside>
  );
}

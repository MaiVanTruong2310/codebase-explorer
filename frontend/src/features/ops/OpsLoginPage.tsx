import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useRouter } from "../../app/router";
import { Button } from "../../components/ui/Button";
import {
  AlertCircleIcon,
  BrandMark,
  LockIcon,
  MailIcon,
  ShieldCheckIcon,
} from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import "../../styles/ops.css";
import { OPS_PATHS } from "./OpsLayout";
import { useOpsAuth } from "./opsAuth";

/**
 * Đăng nhập Operator: tên đăng nhập, mật khẩu và mã 6 số từ ứng dụng Authenticator (MFA bắt
 * buộc), kiểm tra ở backend. Không có liên kết từ trang giới thiệu, không có "quên mật khẩu"
 * hay đăng ký: chỉ một tài khoản, cấp lại bằng `python -m explorer.cli ops-account` rồi đổi
 * biến môi trường trên máy chủ.
 */
export function OpsLoginPage() {
  const { navigate } = useRouter();
  const session = useOpsAuth((s) => s.session);
  const status = useOpsAuth((s) => s.status);
  const check = useOpsAuth((s) => s.check);
  const login = useOpsAuth((s) => s.login);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  // Chỉ lấy chữ số lúc gửi, không lọc khi đang gõ: bộ gõ tiếng Việt (Unikey, EVKey kiểu VNI)
  // gửi chuỗi xoá rồi gõ lại, ô lọc từng ký tự sẽ nuốt mất phím; mã dán dạng "123 456" cũng
  // không bị cắt.
  const digits = code.replace(/\D/g, "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (status === "unknown") void check();
  }, [status, check]);

  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
    return () => meta.remove();
  }, []);

  if (session) return <Navigate to={OPS_PATHS.home} />;

  const unconfigured = status === "unconfigured";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    const result = await login(email, password, digits);
    setSubmitting(false);
    setCode("");
    if (result.ok) {
      setPassword("");
      navigate(OPS_PATHS.home, { replace: true });
      return;
    }
    setError(result.error);
  }

  return (
    <main className="ce-ops-login">
      <form className="ce-ops-login-card" onSubmit={handleSubmit} noValidate>
        <div className="ce-ops-login-head">
          <BrandMark size={30} />
          <div>
            <h1>Operator</h1>
            <p className="muted">Khu vực quản trị nền tảng Codebase Explorer</p>
          </div>
        </div>

        {unconfigured ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            Máy chủ chưa cấu hình tài khoản Operator (thiếu OPS_LOGIN, OPS_PASSWORD_HASH,
            OPS_TOTP_SECRET).
          </p>
        ) : null}
        {status === "offline" ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            Không kết nối được máy chủ.
          </p>
        ) : null}
        {error ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            {error}
          </p>
        ) : null}

        <InputField
          label="Tên đăng nhập"
          type="email"
          autoComplete="username"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          leftIcon={<MailIcon size={16} />}
          required
        />
        <InputField
          label="Mật khẩu"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          leftIcon={<LockIcon size={16} />}
          showPasswordToggle
          required
        />
        <InputField
          label="Mã xác thực"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={20}
          placeholder="6 chữ số từ ứng dụng Authenticator"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          leftIcon={<ShieldCheckIcon size={16} />}
          required
        />
        <Button
          type="submit"
          fullWidth
          loading={submitting}
          disabled={unconfigured || !email || !password || digits.length !== 6}
        >
          Đăng nhập
        </Button>
        <p className="ce-ops-login-note muted">
          Mã lấy từ Microsoft Authenticator hoặc Google Authenticator, mỗi mã chỉ dùng một lần.
          Phiên kết thúc khi đóng trình duyệt, sau 15 phút không thao tác hoặc tối đa 8 giờ. Sai
          nhiều lần sẽ bị tạm khoá. Mọi lần đăng nhập đều được ghi nhật ký ở máy chủ.
        </p>
      </form>
    </main>
  );
}

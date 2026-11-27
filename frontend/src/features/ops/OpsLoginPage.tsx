import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useRouter } from "../../app/router";
import { Button } from "../../components/ui/Button";
import { AlertCircleIcon, BrandMark, LockIcon, MailIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import "../../styles/ops.css";
import { OPS_PATHS } from "./OpsLayout";
import { OPS_CONFIGURED, useOpsAuth } from "./opsAuth";

/**
 * Đăng nhập Operator. Không có liên kết từ trang giới thiệu, không có "quên mật khẩu" hay
 * đăng ký: chỉ một tài khoản, cấp lại bằng script tạo bản băm mới trong .env.local.
 */
export function OpsLoginPage() {
  const { navigate } = useRouter();
  const session = useOpsAuth((s) => s.session);
  const login = useOpsAuth((s) => s.login);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [lockedUntil, setLockedUntil] = useState<number | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
    return () => meta.remove();
  }, []);

  useEffect(() => {
    if (!lockedUntil) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [lockedUntil]);

  if (session) return <Navigate to={OPS_PATHS.home} />;

  const remaining = lockedUntil ? Math.max(0, Math.ceil((lockedUntil - now) / 1000)) : 0;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting || remaining > 0) return;
    setSubmitting(true);
    setError(null);
    const result = await login(email, password);
    setSubmitting(false);
    setPassword("");
    if (result.ok) {
      navigate(OPS_PATHS.home, { replace: true });
      return;
    }
    setError(result.error);
    setLockedUntil(result.lockedUntil ?? null);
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

        {!OPS_CONFIGURED ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            Chưa cấu hình tài khoản Operator (thiếu VITE_OPS_* trong frontend/.env.local).
          </p>
        ) : null}
        {error ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            {error}
            {remaining > 0 ? ` Thử lại sau ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}.` : ""}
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
        <Button
          type="submit"
          fullWidth
          loading={submitting}
          disabled={!OPS_CONFIGURED || remaining > 0 || !email || !password}
        >
          Đăng nhập
        </Button>
        <p className="ce-ops-login-note muted">
          Phiên kết thúc khi đóng tab, sau 15 phút không thao tác hoặc tối đa 8 giờ. Sai 5 lần sẽ
          khoá 5 phút. Mọi lần đăng nhập đều được ghi nhật ký.
        </p>
      </form>
    </main>
  );
}

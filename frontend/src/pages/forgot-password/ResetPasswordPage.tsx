import { type FormEvent, useState } from "react";
import { ApiError } from "../../api/client";
import { Link, useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { AlertCircleIcon, CheckIcon, LockIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { useAuthStore } from "../../features/auth/authStore";
import { authApi } from "../../features/auth/remoteAuth";
import { validateConfirmPassword, validatePassword } from "../../features/auth/validation";
import "../../styles/pages-auth.css";
import { PasswordStrengthMeter } from "../register/PasswordStrengthMeter";

/**
 * Đặt mật khẩu mới từ link trong thư (/reset-password?token=...), gọi
 * POST /api/auth/password/reset. Thành công thì mọi phiên cũ bị thu hồi ở backend, nên trang
 * xoá phiên trên trình duyệt và mời đăng nhập lại.
 */
export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const clearRemoteSession = useAuthStore((s) => s.clearRemoteSession);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<{ password?: string | null; confirm?: string | null }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = {
      password: validatePassword(password),
      confirm: validateConfirmPassword(password, confirm),
    };
    setErrors(next);
    if (next.password || next.confirm || submitting) return;
    setSubmitting(true);
    setFormError(null);
    authApi
      .resetPassword(token, password)
      .then(() => {
        clearRemoteSession();
        setDone(true);
      })
      .catch((e: unknown) =>
        setFormError(
          e instanceof ApiError ? e.message : "Không kết nối được máy chủ. Thử lại sau.",
        ),
      )
      .finally(() => setSubmitting(false));
  }

  return (
    <SiteLayout>
      <section className="site-section site-dot-grid ce-auth-shell">
        <div className="site-container">
          <Card variant="elevated" padding="lg" className="ce-auth-card ce-auth-card--narrow">
            <CardHeader>
              <Badge variant="accent" size="sm" dot>
                Khôi phục mật khẩu
              </Badge>
              <CardTitle as="h1">Đặt mật khẩu mới</CardTitle>
              <CardDescription>
                Đặt mật khẩu mới xong, mọi thiết bị đang đăng nhập sẽ bị đăng xuất.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!token ? (
                <div className="ce-callout ce-callout--danger" role="alert">
                  <AlertCircleIcon size={17} />
                  <div>
                    Link thiếu mã. Mở lại link trong thư, hoặc{" "}
                    <Link to="/forgot-password">yêu cầu link mới</Link>.
                  </div>
                </div>
              ) : done ? (
                <div className="site-stack">
                  <div className="ce-callout ce-callout--info" role="status">
                    <CheckIcon size={17} />
                    <div>Đã đặt mật khẩu mới. Đăng nhập lại bằng mật khẩu này.</div>
                  </div>
                  <Link to="/login" className="ce-link-accent">
                    Đăng nhập &rarr;
                  </Link>
                </div>
              ) : (
                <form className="ce-auth-form" onSubmit={handleSubmit} noValidate>
                  {formError ? (
                    <div className="ce-callout ce-callout--danger" role="alert">
                      <AlertCircleIcon size={17} />
                      <div>
                        {formError}{" "}
                        <Link to="/forgot-password">Yêu cầu link mới</Link>.
                      </div>
                    </div>
                  ) : null}
                  <div className="site-stack site-stack--sm">
                    <InputField
                      id="rp-password"
                      label="Mật khẩu mới"
                      type="password"
                      autoComplete="new-password"
                      leftIcon={<LockIcon size={16} />}
                      value={password}
                      error={errors.password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                    <PasswordStrengthMeter password={password} />
                  </div>
                  <InputField
                    id="rp-confirm"
                    label="Nhập lại mật khẩu mới"
                    type="password"
                    autoComplete="new-password"
                    leftIcon={<LockIcon size={16} />}
                    value={confirm}
                    error={errors.confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                  />
                  <Button type="submit" variant="primary" size="lg" disabled={submitting}>
                    {submitting ? "Đang lưu..." : "Đặt mật khẩu mới"}
                  </Button>
                </form>
              )}
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default ResetPasswordPage;

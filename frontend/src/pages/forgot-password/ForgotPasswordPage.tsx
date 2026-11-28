import { type FormEvent, useState } from "react";
import { ApiError } from "../../api/client";
import { Link } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { AlertCircleIcon, ArrowLeftIcon, CheckIcon, MailIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { authApi } from "../../features/auth/remoteAuth";
import { validateEmail } from "../../features/auth/validation";
import "../../styles/pages-auth.css";

/**
 * Quên mật khẩu (/forgot-password): nhập email, backend gửi link đặt lại mật khẩu
 * (POST /api/auth/password/forgot). Trang luôn báo cùng một kết quả dù email có tài khoản
 * hay không, để không lộ ai đã đăng ký. Link trong thư mở /reset-password.
 */
export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const err = validateEmail(email);
    setError(err);
    if (err || submitting) return;
    setSubmitting(true);
    setFormError(null);
    authApi
      .forgotPassword(email.trim())
      .then(() => setSentTo(email.trim()))
      .catch((e: unknown) => {
        setFormError(
          e instanceof ApiError && e.status === 429
            ? "Đã gửi nhiều thư tới email này. Thử lại sau ít phút."
            : "Không gửi được yêu cầu. Kiểm tra kết nối rồi thử lại.",
        );
      })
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
              <CardTitle as="h1">Quên mật khẩu</CardTitle>
              <CardDescription>
                Nhập email tài khoản. Chúng tôi gửi link đặt mật khẩu mới, hết hạn sau 60 phút
                và chỉ dùng được một lần.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {sentTo ? (
                <div className="site-stack">
                  <div className="ce-callout ce-callout--info" role="status">
                    <CheckIcon size={17} />
                    <div>
                      Nếu <strong>{sentTo}</strong> có tài khoản, thư đặt lại mật khẩu đã được
                      gửi. Kiểm tra cả hộp thư Spam. Không thấy thư sau vài phút thì gửi lại.
                    </div>
                  </div>
                  <Button type="button" variant="secondary" onClick={() => setSentTo(null)}>
                    Gửi lại hoặc dùng email khác
                  </Button>
                </div>
              ) : (
                <form className="ce-auth-form" onSubmit={handleSubmit} noValidate>
                  {formError ? (
                    <div className="ce-callout ce-callout--danger" role="alert">
                      <AlertCircleIcon size={17} />
                      <div>{formError}</div>
                    </div>
                  ) : null}
                  <InputField
                    id="fp-email"
                    label="Email"
                    type="email"
                    autoComplete="email"
                    placeholder="ten@congty.com"
                    leftIcon={<MailIcon size={16} />}
                    value={email}
                    error={error}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      if (error) setError(null);
                    }}
                  />
                  <Button type="submit" variant="primary" size="lg" disabled={submitting}>
                    {submitting ? "Đang gửi..." : "Gửi link đặt lại mật khẩu"}
                  </Button>
                </form>
              )}
              <p className="ce-text-muted-sm" style={{ marginTop: 16 }}>
                <Link to="/login" className="ce-link-accent-sm">
                  <ArrowLeftIcon size={13} /> Quay lại đăng nhập
                </Link>
              </p>
              <p className="ce-text-muted-sm">
                Tài khoản chỉ đăng nhập bằng GitHub hoặc Google không có mật khẩu; hãy đăng nhập
                bằng nhà cung cấp đó.
              </p>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default ForgotPasswordPage;

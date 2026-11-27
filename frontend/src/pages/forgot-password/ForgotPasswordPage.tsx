import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useRouter } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  CheckIcon,
  ClockIcon,
  InfoIcon,
  KeyIcon,
  LockIcon,
  MailIcon,
  RefreshIcon,
} from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../../features/auth/authStore";
import {
  validateConfirmPassword,
  validateEmail,
  validateOtp,
  validatePassword,
} from "../../features/auth/validation";
import "../../styles/pages-auth.css";
import { PasswordStrengthMeter } from "../register/PasswordStrengthMeter";

const MOCK_OTP_CODE = "246810";

interface ForgotErrors {
  email?: string | null;
  otp?: string | null;
  newPassword?: string | null;
  confirmPassword?: string | null;
}

/** Trang khôi phục mật khẩu 3 bước độc lập phía client: Email -> OTP -> Mật khẩu mới. */
export function ForgotPasswordPage() {
  const { navigate } = useRouter();
  const session = useAuthStore((s) => s.session);
  const users = useAuthStore((s) => s.users);
  const resetPassword = useAuthStore((s) => s.resetPassword);

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [errors, setErrors] = useState<ForgotErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const submitTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (cooldown <= 0) return undefined;
    const intervalId = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(intervalId);
  }, [cooldown > 0]);

  useEffect(() => {
    return () => {
      if (submitTimerRef.current !== null) {
        window.clearTimeout(submitTimerRef.current);
      }
    };
  }, []);

  function focusField(id: string) {
    window.requestAnimationFrame(() => {
      document.getElementById(id)?.focus();
    });
  }

  function handleStep1Submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const emailErr = validateEmail(email);
    if (emailErr) {
      setErrors({ email: emailErr });
      setFormError(null);
      focusField("fp-email");
      return;
    }

    const normalized = email.trim().toLowerCase();
    const matched = users.find((u) => u.email.toLowerCase() === normalized);
    if (!matched) {
      setErrors({ email: "Không tìm thấy tài khoản tương ứng với email này." });
      setFormError(null);
      focusField("fp-email");
      return;
    }

    setErrors({});
    setFormError(null);
    setOtp("");
    setStep(2);
    setCooldown(30);
    toast.info("Đã gửi mã xác nhận mô phỏng", `Nhập mã OTP ${MOCK_OTP_CODE} để tiếp tục.`);
    focusField("fp-otp");
  }

  function handleResendOtp() {
    if (cooldown > 0) return;
    setCooldown(30);
    setErrors((prev) => ({ ...prev, otp: null }));
    toast.info("Đã gửi lại mã OTP", `Mã xác nhận demo: ${MOCK_OTP_CODE}`);
    focusField("fp-otp");
  }

  function handleStep2Submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    let otpErr = validateOtp(otp);
    if (!otpErr && otp.trim() !== MOCK_OTP_CODE) {
      otpErr = `Mã OTP không chính xác. Vui lòng nhập mã demo ${MOCK_OTP_CODE}.`;
    }

    if (otpErr) {
      setErrors({ otp: otpErr });
      setFormError(null);
      focusField("fp-otp");
      return;
    }

    setErrors({});
    setFormError(null);
    setStep(3);
    focusField("fp-password");
  }

  function handleStep3Submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const pwErr = validatePassword(newPassword);
    const cfErr = validateConfirmPassword(newPassword, confirmPassword);
    if (pwErr || cfErr) {
      setErrors({ newPassword: pwErr, confirmPassword: cfErr });
      setFormError(null);
      focusField(pwErr ? "fp-password" : "fp-confirm");
      return;
    }

    setErrors({});
    setFormError(null);
    setSubmitting(true);

    submitTimerRef.current = window.setTimeout(() => {
      setSubmitting(false);
      const res = resetPassword(email, newPassword);
      if (!res.ok) {
        setFormError(res.error);
        return;
      }
      toast.success("Cập nhật mật khẩu thành công", "Đang chuyển về trang đăng nhập.");
      navigate("/login?reset=success", { replace: true });
    }, 40);
  }

  const steps = [
    { num: 1 as const, label: "Email" },
    { num: 2 as const, label: "Xác thực OTP" },
    { num: 3 as const, label: "Mật khẩu mới" },
  ];

  return (
    <SiteLayout>
      <section className="site-section site-dot-grid ce-auth-shell">
        <div className="site-container">
          <Card variant="elevated" padding="none" className="ce-auth-card ce-auth-card--stepper">
            <CardHeader>
              <Badge variant="warn" size="sm">
                Khôi phục mật khẩu 3 bước (Demo)
              </Badge>
              <CardTitle as="h1">Đặt lại mật khẩu tài khoản</CardTitle>
              <CardDescription>
                Xác thực email công việc và mã OTP 6 chữ số để cập nhật mật khẩu mới phía client.
              </CardDescription>
            </CardHeader>

            <CardContent>
              <div className="site-stack">
                {session ? (
                  <div className="ce-callout ce-callout--info" role="status">
                    <InfoIcon size={17} />
                    <div>
                      Bạn đang đăng nhập với <strong>{session.email}</strong> (
                      {session.tenantName}). <Link to="/console">Vào console</Link> hoặc{" "}
                      <Link to="/console/settings">mở cài đặt tài khoản</Link>.
                    </div>
                  </div>
                ) : null}

                <ol className="ce-stepper" aria-label="Tiến trình khôi phục mật khẩu">
                  {steps.map((item) => {
                    const state = step === item.num ? "active" : step > item.num ? "done" : "pending";
                    return (
                      <li
                        key={item.num}
                        className="ce-stepper-item"
                        data-state={state}
                        aria-current={step === item.num ? "step" : undefined}
                      >
                        <span className="ce-stepper-num" aria-hidden="true">
                          {step > item.num ? <CheckIcon size={12} /> : item.num}
                        </span>
                        <span className="ce-stepper-label">
                          {item.num}. {item.label}
                        </span>
                      </li>
                    );
                  })}
                </ol>

                <div className="ce-callout ce-callout--info">
                  <InfoIcon size={17} />
                  <span>
                    Trong môi trường doanh nghiệp, tài khoản thành viên do <strong>Admin Workspace</strong>{" "}
                    cấp quyền. Tài khoản demo có sẵn: <code className="site-mono">admin@acme.vn</code>,{" "}
                    <code className="site-mono">dev@acme.vn</code>.
                  </span>
                </div>

                {formError ? (
                  <div className="ce-callout ce-callout--danger" role="alert">
                    <AlertCircleIcon size={17} />
                    <span>{formError}</span>
                  </div>
                ) : null}

                {step === 1 ? (
                  <form className="ce-auth-form" onSubmit={handleStep1Submit} noValidate>
                    <InputField
                      id="fp-email"
                      label="Email công việc đã đăng ký"
                      type="email"
                      autoComplete="email"
                      placeholder="admin@acme.vn"
                      required
                      leftIcon={<MailIcon size={16} />}
                      value={email}
                      error={errors.email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (errors.email) setErrors((prev) => ({ ...prev, email: null }));
                      }}
                    />

                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      fullWidth
                      loading={submitting}
                    >
                      Gửi mã xác nhận
                    </Button>
                  </form>
                ) : null}

                {step === 2 ? (
                  <form className="ce-auth-form" onSubmit={handleStep2Submit} noValidate>
                    <div className="ce-auth-otp-hint" role="status">
                      <KeyIcon size={17} />
                      <span>
                        Mã xác nhận demo: <strong className="site-mono">{MOCK_OTP_CODE}</strong> (áp
                        dụng cho <span className="site-mono site-break">{email.trim()}</span>).
                      </span>
                    </div>

                    <InputField
                      id="fp-otp"
                      label="Mã OTP 6 chữ số"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      maxLength={6}
                      placeholder="246810"
                      required
                      leftIcon={<KeyIcon size={16} />}
                      value={otp}
                      error={errors.otp}
                      onChange={(e) => {
                        setOtp(e.target.value.replace(/\D/g, "").slice(0, 6));
                        if (errors.otp) setErrors((prev) => ({ ...prev, otp: null }));
                      }}
                    />

                    <div className="ce-auth-row-between">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={cooldown > 0}
                        leftIcon={cooldown > 0 ? <ClockIcon size={14} /> : <RefreshIcon size={14} />}
                        onClick={handleResendOtp}
                      >
                        {cooldown > 0 ? `Gửi lại sau ${cooldown}s` : "Gửi lại mã"}
                      </Button>

                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        leftIcon={<ArrowLeftIcon size={14} />}
                        onClick={() => {
                          setStep(1);
                          setErrors({});
                          focusField("fp-email");
                        }}
                      >
                        Đổi email
                      </Button>
                    </div>

                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      fullWidth
                      loading={submitting}
                    >
                      Xác nhận mã OTP
                    </Button>
                  </form>
                ) : null}

                {step === 3 ? (
                  <form className="ce-auth-form" onSubmit={handleStep3Submit} noValidate>
                    <div className="site-stack site-stack--sm">
                      <InputField
                        id="fp-password"
                        label="Mật khẩu mới"
                        type="password"
                        autoComplete="new-password"
                        placeholder="Nhập mật khẩu mới"
                        required
                        leftIcon={<LockIcon size={16} />}
                        value={newPassword}
                        error={errors.newPassword}
                        onChange={(e) => {
                          setNewPassword(e.target.value);
                          if (errors.newPassword) {
                            setErrors((prev) => ({ ...prev, newPassword: null }));
                          }
                        }}
                      />

                      <PasswordStrengthMeter password={newPassword} id="fp-password-strength" />
                    </div>

                    <InputField
                      id="fp-confirm"
                      label="Xác nhận mật khẩu mới"
                      type="password"
                      autoComplete="new-password"
                      placeholder="Nhập lại mật khẩu mới"
                      required
                      leftIcon={<LockIcon size={16} />}
                      value={confirmPassword}
                      error={errors.confirmPassword}
                      onChange={(e) => {
                        setConfirmPassword(e.target.value);
                        if (errors.confirmPassword) {
                          setErrors((prev) => ({ ...prev, confirmPassword: null }));
                        }
                      }}
                    />

                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      fullWidth
                      loading={submitting}
                    >
                      {submitting ? "Đang cập nhật..." : "Cập nhật mật khẩu"}
                    </Button>
                  </form>
                ) : null}

                <div className="ce-auth-links">
                  <Link to="/login">Quay lại đăng nhập</Link>
                  <Link to="/contact">Liên hệ quản trị viên</Link>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default ForgotPasswordPage;

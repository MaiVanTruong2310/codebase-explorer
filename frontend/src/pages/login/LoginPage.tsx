import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useRouter, useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  CheckCircleIcon,
  GitBranchIcon,
  InfoIcon,
  LockIcon,
  LogInIcon,
  MailIcon,
  ShieldCheckIcon,
} from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { toast } from "../../components/ui/Toast";
import {
  AuthBackdrop,
  BACKDROP_COMPLETE_MS,
  prefersReducedMotion,
} from "../../features/auth/AuthBackdrop";
import { AuthShowcase } from "../../features/auth/AuthShowcase";
import { FormCardDecor } from "../../features/auth/FormCardDecor";
import { DemoQuickLogin } from "../../features/auth/DemoQuickLogin";
import { CONSOLE_PATHS, resolvePostAuthTarget } from "../../features/console/consolePaths";
import { useAuthStore } from "../../features/auth/authStore";
import {
  type OAuthProvider,
  authApi,
  authErrorMessage,
  oauthErrorMessage,
  oauthStartUrl,
  useAuthProviders,
} from "../../features/auth/remoteAuth";
import { validateEmail, validateOtp } from "../../features/auth/validation";
import "../../styles/pages-auth.css";

interface LoginFieldErrors {
  email?: string | null;
  password?: string | null;
  otp?: string | null;
}

const MOCK_MFA_CODE = "246810";

/** Đích sau khi xác thực: quy tắc chung của console (chống open redirect). */
function resolveSafeReturnTo(raw: string | null): string {
  return resolvePostAuthTarget(raw);
}

/**
 * Trang đăng nhập. Email + mật khẩu và GitHub / Google đi qua backend thật (cookie phiên
 * HttpOnly). Bước MFA chỉ còn cho tài khoản demo trên trình duyệt (backend chưa có MFA).
 */
export function LoginPage() {
  const { navigate } = useRouter();
  const [searchParams] = useSearchParams();
  const safeReturnTo = resolveSafeReturnTo(searchParams.get("returnTo"));
  const resetSuccess = searchParams.get("reset") === "success";
  const oauthError = searchParams.get("error");

  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const completeMfaLogin = useAuthStore((s) => s.completeMfaLogin);
  const providers = useAuthProviders();

  const [step, setStep] = useState<"credentials" | "mfa">("credentials");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Ô chỉ đọc tới khi người dùng bấm vào: trình duyệt không tự điền tài khoản đã lưu lúc mở
  // trang (Chromium bỏ qua autocomplete="off" ở form đăng nhập), ô trống và hiện placeholder.
  const [autofillGuard, setAutofillGuard] = useState(true);
  const [remember, setRemember] = useState(true);
  const [otp, setOtp] = useState("");
  const [fieldErrors, setFieldErrors] = useState<LoginFieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [ssoNotice, setSsoNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // Đăng nhập thành công: nền sáng bừng trước khi chuyển trang.
  const [completed, setCompleted] = useState(false);

  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  function focusField(id: string) {
    window.requestAnimationFrame(() => {
      document.getElementById(id)?.focus();
    });
  }

  /** Chuyển trang sau khi thành công, chờ hiệu ứng nền sáng bừng (trừ khi giảm chuyển động). */
  function finishLogin() {
    setCompleted(true);
    const go = () => navigate(safeReturnTo, { replace: true });
    if (prefersReducedMotion()) go();
    else timerRef.current = window.setTimeout(go, BACKDROP_COMPLETE_MS);
  }

  function handleOAuthClick(provider: OAuthProvider) {
    const label = provider === "github" ? "GitHub" : "Google";
    if (!providers?.[provider]) {
      const envName = provider === "github" ? "GITHUB_CLIENT_ID/SECRET" : "GOOGLE_CLIENT_ID/SECRET";
      setSsoNotice(
        providers === null
          ? `Không kết nối được backend nên chưa đăng nhập bằng ${label} được.`
          : `Đăng nhập bằng ${label} chưa được cấu hình trên máy chủ (thiếu ${envName} trong .env).`,
      );
      return;
    }
    // Chuyển hẳn sang trang đồng ý của nhà cung cấp; backend đưa về /app khi xong.
    window.location.assign(oauthStartUrl(provider));
  }

  function handleCredentialsSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const emailErr = validateEmail(email);
    const passwordErr = !password
      ? "Vui lòng nhập mật khẩu."
      : password.length < 8
        ? "Mật khẩu cần tối thiểu 8 ký tự."
        : null;

    if (emailErr || passwordErr) {
      setFieldErrors({ email: emailErr, password: passwordErr });
      setFormError(null);
      focusField(emailErr ? "login-email" : "login-password");
      return;
    }

    setFieldErrors({});
    setFormError(null);
    setSubmitting(true);

    authApi
      .login(email.trim(), password, remember)
      .then((me) => {
        const s = applyRemoteSession(me, remember);
        toast.success("Đăng nhập thành công", `Chào mừng ${s.name}`);
        finishLogin();
      })
      .catch((err: unknown) => {
        setFormError(authErrorMessage(err));
        focusField("login-email");
      })
      .finally(() => setSubmitting(false));
  }

  function handleMfaSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const otpErr = validateOtp(otp);

    if (otpErr) {
      setFieldErrors({ otp: otpErr });
      setFormError(null);
      focusField("login-otp");
      return;
    }

    setFieldErrors({});
    setFormError(null);
    setSubmitting(true);

    timerRef.current = window.setTimeout(() => {
      setSubmitting(false);
      const res = completeMfaLogin(email, otp.trim(), remember);
      if (!res.ok) {
        setFormError(res.error);
        focusField("login-otp");
        return;
      }
      toast.success("Xác thực MFA thành công", `Chào mừng ${res.session.name}`);
      finishLogin();
    }, 40);
  }

  // Tiến độ cho nền: email + mật khẩu hợp lệ sáng tới 75%; bước MFA sáng nốt theo số OTP.
  const credentialsDone =
    Number(email.trim() !== "" && validateEmail(email) === null) + Number(password.length >= 8);
  const backdropProgress =
    step === "mfa" ? 0.75 + (Math.min(otp.length, 6) / 6) * 0.25 : (credentialsDone / 2) * 0.75;

  return (
    <SiteLayout>
      <section className="site-section ce-auth-shell">
        <AuthBackdrop progress={backdropProgress} complete={completed} />
        <div className="site-container ce-auth-split">
          <AuthShowcase variant="login" />
          <Card
            variant="elevated"
            padding="none"
            className="ce-auth-card ce-auth-card--narrow ce-form-decor-host"
          >
            <FormCardDecor progress={backdropProgress} complete={completed} />
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <Badge variant="accent" size="sm" dot>
                  Beta
                </Badge>
                {step === "mfa" ? (
                  <Badge variant="warn" size="sm">
                    Bước 2/2: MFA
                  </Badge>
                ) : null}
              </div>
              <CardTitle as="h1">
                {step === "mfa" ? "Xác thực 2 lớp (MFA)" : "Đăng nhập"}
              </CardTitle>
              <CardDescription>
                {step === "mfa"
                  ? "Tài khoản này đang bật MFA. Nhập mã OTP 6 chữ số để hoàn tất đăng nhập."
                  : "Vào workspace để mở các repo đã quét và Explorer."}
              </CardDescription>
            </CardHeader>

            <CardContent>
              <div className="site-stack">
                {oauthError && step === "credentials" ? (
                  <div className="ce-callout ce-callout--danger" role="alert">
                    <AlertCircleIcon size={17} />
                    <span>{oauthErrorMessage(oauthError)}</span>
                  </div>
                ) : null}

                {resetSuccess && step === "credentials" ? (
                  <div className="ce-callout ce-callout--success" role="status">
                    <CheckCircleIcon size={17} />
                    <span>Đặt lại mật khẩu thành công. Vui lòng đăng nhập bằng mật khẩu mới.</span>
                  </div>
                ) : null}

                {session && step === "credentials" ? (
                  <div className="ce-callout ce-callout--info" role="status">
                    <InfoIcon size={17} />
                    <div>
                      Bạn đang đăng nhập với <strong>{session.email}</strong> ({session.tenantName}).{" "}
                      <Link to={CONSOLE_PATHS.home}>Vào console</Link> hoặc{" "}
                      <Link to={CONSOLE_PATHS.settings}>mở cài đặt tài khoản</Link>.
                    </div>
                  </div>
                ) : null}

                {formError ? (
                  <div className="ce-callout ce-callout--danger" role="alert">
                    <AlertCircleIcon size={17} />
                    <span>{formError}</span>
                  </div>
                ) : null}

                {step === "credentials" ? (
                  <>
                    <form className="ce-auth-form" onSubmit={handleCredentialsSubmit} noValidate>
                      <InputField
                        id="login-email"
                        label="Email công việc"
                        type="email"
                        autoComplete="off"
                        placeholder="ten@congty.com"
                        readOnly={autofillGuard}
                        onFocus={() => setAutofillGuard(false)}
                        required
                        leftIcon={<MailIcon size={16} />}
                        value={email}
                        error={fieldErrors.email}
                        onBlur={() => {
                          if (email.trim().length > 0) {
                            setFieldErrors((prev) => ({ ...prev, email: validateEmail(email) }));
                          }
                        }}
                        onChange={(e) => {
                          setEmail(e.target.value);
                          if (fieldErrors.email) {
                            setFieldErrors((prev) => ({ ...prev, email: null }));
                          }
                        }}
                      />

                      <InputField
                        id="login-password"
                        label="Mật khẩu"
                        type="password"
                        autoComplete="off"
                        placeholder="Nhập mật khẩu"
                        readOnly={autofillGuard}
                        onFocus={() => setAutofillGuard(false)}
                        required
                        leftIcon={<LockIcon size={16} />}
                        value={password}
                        error={fieldErrors.password}
                        onBlur={() => {
                          if (password.length > 0 && password.length < 8) {
                            setFieldErrors((prev) => ({
                              ...prev,
                              password: "Mật khẩu cần tối thiểu 8 ký tự.",
                            }));
                          }
                        }}
                        onChange={(e) => {
                          setPassword(e.target.value);
                          if (fieldErrors.password) {
                            setFieldErrors((prev) => ({ ...prev, password: null }));
                          }
                        }}
                      />

                      <div className="ce-auth-row-between">
                        <label htmlFor="login-remember" className="ce-checkbox-label">
                          <input
                            id="login-remember"
                            type="checkbox"
                            checked={remember}
                            onChange={(e) => setRemember(e.target.checked)}
                          />
                          <span>Ghi nhớ phiên đăng nhập</span>
                        </label>
                        <Link to="/forgot-password" className="ce-link-accent">
                          Quên mật khẩu?
                        </Link>
                      </div>

                      <Button
                        type="submit"
                        variant="primary"
                        size="md"
                        fullWidth
                        loading={submitting}
                        leftIcon={<LogInIcon size={16} />}
                      >
                        {submitting ? "Đang xác thực..." : "Đăng nhập"}
                      </Button>
                    </form>

                    <div className="ce-auth-divider">hoặc tiếp tục với</div>

                    <div className="ce-sso-grid">
                      <Button
                        type="button"
                        variant="secondary"
                        size="md"
                        leftIcon={<GitBranchIcon size={15} />}
                        onClick={() => handleOAuthClick("github")}
                        title={providers?.github ? undefined : "Chưa cấu hình trên máy chủ"}
                      >
                        GitHub {providers?.github ? null : <PlannedTag />}
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="md"
                        leftIcon={<MailIcon size={15} />}
                        onClick={() => handleOAuthClick("google")}
                        title={providers?.google ? undefined : "Chưa cấu hình trên máy chủ"}
                      >
                        Google {providers?.google ? null : <PlannedTag />}
                      </Button>
                    </div>

                    {ssoNotice ? (
                      <div className="ce-callout ce-callout--info" role="status">
                        <InfoIcon size={17} />
                        <span>{ssoNotice}</span>
                      </div>
                    ) : null}

                    <DemoQuickLogin onSuccess={finishLogin} />
                  </>
                ) : (
                  <form className="ce-auth-form" onSubmit={handleMfaSubmit} noValidate>
                    <div className="ce-auth-otp-hint">
                      <ShieldCheckIcon size={17} />
                      <span>
                        Tài khoản <strong>{email.trim()}</strong> đang bật MFA. Nhập mã OTP 6 chữ số{" "}
                        <code className="site-mono">{MOCK_MFA_CODE}</code> để xác thực mô phỏng.
                      </span>
                    </div>

                    <InputField
                      id="login-otp"
                      label="Mã OTP 6 chữ số"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      maxLength={6}
                      placeholder="246810"
                      required
                      leftIcon={<ShieldCheckIcon size={16} />}
                      value={otp}
                      error={fieldErrors.otp}
                      onChange={(e) => {
                        setOtp(e.target.value.replace(/\D/g, "").slice(0, 6));
                        if (fieldErrors.otp) {
                          setFieldErrors((prev) => ({ ...prev, otp: null }));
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
                      {submitting ? "Đang xác thực MFA..." : "Xác nhận mã OTP"}
                    </Button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      leftIcon={<ArrowLeftIcon size={15} />}
                      onClick={() => {
                        setStep("credentials");
                        setFieldErrors({});
                        setFormError(null);
                        focusField("login-email");
                      }}
                    >
                      Quay lại nhập tài khoản khác
                    </Button>
                  </form>
                )}

                <div className="ce-auth-links">
                  <span>
                    Chưa có workspace? <Link to="/register">Tạo Workspace mới</Link>
                  </span>
                  <Link to="/">Về trang chủ</Link>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default LoginPage;

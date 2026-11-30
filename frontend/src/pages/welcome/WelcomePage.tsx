import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../../api/client";
import { Link, useRouter, useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { AlertCircleIcon, BuildingIcon, UserIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import {
  type OnboardingStep,
  type ProfileGap,
  type RemoteMe,
  useAuthStore,
} from "../../features/auth/authStore";
import { authApi, authErrorMessage } from "../../features/auth/remoteAuth";
import { slugifyTenant, validateRequiredText } from "../../features/auth/validation";
import { resolvePostAuthTarget, withGitHubConnectStep } from "../../features/console/consolePaths";

interface WelcomeErrors {
  name?: string | null;
  companyName?: string | null;
  agreed?: string | null;
}

const PROVIDER_LABEL: Record<string, string> = { github: "GitHub", google: "Google" };

/** Tên hiển thị của mục còn thiếu (backend auth/onboarding.py profile_gaps). */
const MISSING_LABEL: Record<ProfileGap, string> = {
  workspace: "workspace",
  name: "họ tên",
  terms: "đồng ý Điều khoản dịch vụ",
};

/**
 * Hoàn tất hồ sơ ở lần đầu đăng nhập bằng GitHub/Google (backend auth/onboarding.py).
 *
 * Chỉ hỏi những gì nhà cung cấp không cho biết: họ tên (điền sẵn), tên workspace (chỉ khi vừa
 * tạo workspace mới), chức danh (không bắt buộc) và đồng ý điều khoản. Email lấy từ tài khoản
 * đã xác minh nên không cho sửa ở đây.
 */
export function WelcomePage() {
  const { navigate } = useRouter();
  const [searchParams] = useSearchParams();
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const target = resolvePostAuthTarget(searchParams.get("returnTo"));

  const [me, setMe] = useState<RemoteMe | null>(null);
  const [step, setStep] = useState<OnboardingStep | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [errors, setErrors] = useState<WelcomeErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const termsRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let alive = true;
    authApi
      .me()
      .then((data) => {
        if (!alive) return;
        if (data.auth !== "session") {
          navigate("/login?returnTo=%2Fwelcome", { replace: true });
          return;
        }
        applyRemoteSession(data, useAuthStore.getState().session?.remember ?? true);
        if (!data.onboarding) {
          // Đã hoàn tất từ trước (hoặc tài khoản không cần bước này): vào thẳng console,
          // hoặc tới bước kết nối GitHub nếu workspace chưa kết nối.
          navigate(withGitHubConnectStep(data, target), { replace: true });
          return;
        }
        setMe(data);
        setStep(data.onboarding);
        setName(data.name === data.email ? "" : data.name);
        // Bước "workspace" tạo workspace mới (tài khoản chưa có workspace nào): để trống.
        setCompanyName("");
        setJobTitle(data.job_title ?? "");
      })
      .catch((err: unknown) => {
        if (!alive) return;
        if (err instanceof ApiError && err.status === 401) {
          useAuthStore.getState().clearRemoteSession();
          navigate("/login?returnTo=%2Fwelcome", { replace: true });
          return;
        }
        setLoadError(authErrorMessage(err));
      });
    return () => {
      alive = false;
    };
    // Chỉ nạp một lần khi mở trang.
  }, []);

  const isWorkspace = step === "workspace";
  const missingLabels = (me?.profile_missing ?? []).map((gap) => MISSING_LABEL[gap]);
  const tenantSlug = slugifyTenant(companyName);
  const provider = me?.github_login ? "github" : me?.google_email ? "google" : null;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting || !step) return;

    const nameErr = validateRequiredText(name, "Họ và tên", 2);
    const companyErr = isWorkspace
      ? (validateRequiredText(companyName, "Tên workspace", 2) ??
        (tenantSlug.length < 2 ? "Tên workspace cần tạo được slug tối thiểu 2 ký tự." : null))
      : null;
    const agreedErr = agreed ? null : "Vui lòng đồng ý với Điều khoản dịch vụ để tiếp tục.";
    if (nameErr || companyErr || agreedErr) {
      setErrors({ name: nameErr, companyName: companyErr, agreed: agreedErr });
      setFormError(null);
      const firstId = nameErr ? "wel-name" : companyErr ? "wel-company" : null;
      window.requestAnimationFrame(() => {
        if (firstId) document.getElementById(firstId)?.focus();
        else termsRef.current?.focus();
      });
      return;
    }

    setErrors({});
    setFormError(null);
    setSubmitting(true);
    authApi
      .completeOnboarding({
        name: name.trim(),
        jobTitle: jobTitle.trim(),
        companyName: isWorkspace ? companyName.trim() : null,
        acceptTerms: agreed,
      })
      .then((data) => {
        const s = applyRemoteSession(data, useAuthStore.getState().session?.remember ?? true);
        toast.success("Đã lưu hồ sơ", `${s.tenantName} (@${s.tenantSlug})`);
        navigate(withGitHubConnectStep(data, target), { replace: true });
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 409) {
          // Đã hoàn tất ở tab khác: nạp lại hồ sơ rồi vào console.
          void authApi.me().then((data) => {
            applyRemoteSession(data, true);
            navigate(withGitHubConnectStep(data, target), { replace: true });
          });
          return;
        }
        setFormError(authErrorMessage(err));
      })
      .finally(() => setSubmitting(false));
  }

  // Trang đích sau mọi lần đăng nhập GitHub/Google: khi chưa biết tài khoản có cần hoàn tất
  // hồ sơ không thì chỉ hiện trạng thái đang đăng nhập, không hiện form.
  if (!me && !loadError) {
    return (
      <SiteLayout>
        <section className="site-section ce-auth-shell">
          <div className="site-container">
            <p className="ce-text-muted-sm" role="status">
              Đang đăng nhập...
            </p>
          </div>
        </section>
      </SiteLayout>
    );
  }

  return (
    <SiteLayout>
      <section className="site-section ce-auth-shell">
        <div className="site-container">
          <Card variant="elevated" padding="lg" className="ce-auth-card ce-auth-card--narrow">
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <Badge variant="accent" size="sm" dot>
                  Bước cuối
                </Badge>
                {provider ? (
                  <Badge variant="success" size="sm">
                    Đã xác minh qua {PROVIDER_LABEL[provider]}
                  </Badge>
                ) : null}
              </div>
              <CardTitle as="h1">Hoàn tất hồ sơ</CardTitle>
              <CardDescription>
                {isWorkspace
                  ? "Tạo workspace đầu tiên cho đội của bạn (bạn là owner) và xác nhận thông tin. Nếu đang chờ được mời vào workspace có sẵn, hãy mở link mời thay vì tạo mới."
                  : "Xác nhận thông tin của bạn trước khi vào workspace."}
              </CardDescription>
            </CardHeader>

            <CardContent>
              {loadError ? (
                <div className="ce-callout ce-callout--danger" role="alert">
                  <AlertCircleIcon size={17} />
                  <div>{loadError}</div>
                </div>
              ) : !me ? (
                <p className="ce-text-muted-sm" role="status">
                  Đang tải hồ sơ...
                </p>
              ) : (
                <form className="ce-auth-form" onSubmit={handleSubmit} noValidate>
                  {missingLabels.length > 0 ? (
                    <div className="ce-callout ce-callout--info" role="status">
                      <AlertCircleIcon size={17} />
                      <div>
                        Hồ sơ còn thiếu: <strong>{missingLabels.join(", ")}</strong>. Bổ sung để
                        tiếp tục dùng Codebase Explorer.
                      </div>
                    </div>
                  ) : null}
                  {formError ? (
                    <div className="ce-callout ce-callout--danger" role="alert">
                      <AlertCircleIcon size={17} />
                      <div>{formError}</div>
                    </div>
                  ) : null}

                  <InputField
                    id="wel-email"
                    label="Email"
                    type="email"
                    value={me.email}
                    readOnly
                    disabled
                  />

                  <InputField
                    id="wel-name"
                    label="Họ và tên"
                    type="text"
                    autoComplete="name"
                    placeholder="Nguyễn Minh Anh"
                    required
                    leftIcon={<UserIcon size={16} />}
                    value={name}
                    error={errors.name}
                    onChange={(e) => {
                      setName(e.target.value);
                      if (errors.name) setErrors((prev) => ({ ...prev, name: null }));
                    }}
                  />

                  {isWorkspace ? (
                    <div className="site-stack site-stack--sm">
                      <InputField
                        id="wel-company"
                        label="Tên công ty / Workspace"
                        type="text"
                        autoComplete="organization"
                        placeholder="Ví dụ: Công ty Cổ phần Ánh Dương"
                        required
                        leftIcon={<BuildingIcon size={16} />}
                        value={companyName}
                        error={errors.companyName}
                        onChange={(e) => {
                          setCompanyName(e.target.value);
                          if (errors.companyName) {
                            setErrors((prev) => ({ ...prev, companyName: null }));
                          }
                        }}
                      />
                      <div className="ce-slug-preview" aria-live="polite">
                        <span>Địa chỉ workspace:</span>
                        <code>{tenantSlug || "acme-tech"}</code>
                      </div>
                    </div>
                  ) : (
                    <p className="ce-text-muted-sm">
                      Workspace: <strong>{me.tenant_name}</strong>
                    </p>
                  )}

                  <InputField
                    id="wel-job"
                    label="Chức danh (không bắt buộc)"
                    type="text"
                    autoComplete="organization-title"
                    placeholder="Ví dụ: Backend Lead"
                    value={jobTitle}
                    onChange={(e) => setJobTitle(e.target.value)}
                  />

                  <div className="ce-field">
                    <label htmlFor="wel-terms" className="ce-checkbox-label">
                      <input
                        ref={termsRef}
                        id="wel-terms"
                        type="checkbox"
                        checked={agreed}
                        aria-invalid={errors.agreed ? true : undefined}
                        aria-describedby={errors.agreed ? "wel-terms-error" : undefined}
                        onChange={(e) => {
                          setAgreed(e.target.checked);
                          if (errors.agreed) setErrors((prev) => ({ ...prev, agreed: null }));
                        }}
                      />
                      <span>
                        Tôi đồng ý với <Link to="/legal?tab=terms">Điều khoản dịch vụ</Link> và{" "}
                        <Link to="/legal?tab=privacy">Chính sách bảo mật</Link> của Codebase
                        Explorer.
                      </span>
                    </label>
                    {errors.agreed ? (
                      <p id="wel-terms-error" className="ce-field-error" role="alert">
                        {errors.agreed}
                      </p>
                    ) : null}
                  </div>

                  <Button type="submit" variant="primary" size="lg" disabled={submitting}>
                    {submitting ? "Đang lưu..." : "Vào workspace"}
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

export default WelcomePage;

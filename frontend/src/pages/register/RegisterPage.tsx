import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useRouter, useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import {
  AlertCircleIcon,
  BuildingIcon,
  CheckIcon,
  GitBranchIcon,
  InfoIcon,
  LockIcon,
  MailIcon,
  ShieldCheckIcon,
  UserIcon,
} from "../../components/ui/Icons";
import { InputField, SelectField } from "../../components/ui/InputField";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { toast } from "../../components/ui/Toast";
import {
  AuthBackdrop,
  BACKDROP_COMPLETE_MS,
  prefersReducedMotion,
} from "../../features/auth/AuthBackdrop";
import { AuthShowcase } from "../../features/auth/AuthShowcase";
import { FormCardDecor } from "../../features/auth/FormCardDecor";
import {
  CONSOLE_PATHS,
  billingPath,
  resolvePostAuthTarget,
  withGitHubConnectStep,
} from "../../features/console/consolePaths";
import { ApiError } from "../../api/client";
import {
  authApi,
  authErrorMessage,
  oauthStartUrl,
  useAuthProviders,
} from "../../features/auth/remoteAuth";
import { unitPriceOf, useLatestPriceState } from "../../features/pricing/priceBook";
import {
  PLAN_LIMITS_NOTE,
  PLAN_SUMMARY,
  PRICING_TIERS,
  formatVnd,
  type PlanFeature,
} from "../../features/pricing/pricingData";
import {
  type BillingCycle,
  type PlanId,
  useAuthStore,
} from "../../features/auth/authStore";
import {
  slugifyTenant,
  validateConfirmPassword,
  validateEmail,
  validatePassword,
  validateRequiredText,
} from "../../features/auth/validation";
import "../../styles/pages-auth.css";
import { PasswordStrengthMeter } from "./PasswordStrengthMeter";

type SelfServePlan = Exclude<PlanId, "enterprise">;

/** Tên, hạn mức và tính năng lấy từ pricingData; giá lấy từ phiên bản bảng giá mới nhất. */
interface PlanMeta {
  id: SelfServePlan;
  name: string;
  badge: string;
  quota: string;
  highlights: PlanFeature[];
}

function planMeta(id: SelfServePlan, badge: string): PlanMeta {
  const s = PLAN_SUMMARY[id];
  return {
    id,
    name: s.name,
    badge,
    quota: `${s.repoLimit}, ${s.fileLimit}, ${s.seats}`,
    highlights: PRICING_TIERS.find((t) => t.id === id)?.features ?? [],
  };
}

const PLAN_CATALOG: Record<SelfServePlan, PlanMeta> = {
  starter: planMeta("starter", "Miễn phí"),
  pro: planMeta("pro", "Phổ biến"),
  teams: planMeta("teams", "Cho nhóm"),
};

const PLAN_ORDER: SelfServePlan[] = ["starter", "pro", "teams"];

/** Ví dụ "390.000đ/tháng", "552.000đ/seat/tháng". */
function priceLabel(id: SelfServePlan, amount: number | null, ready = true): string {
  // Chưa có giá từ server thì không hiện giá mặc định để tránh nhảy số.
  const money = !ready && id !== "starter" ? "…" : formatVnd(amount ?? 0);
  return `${money}${id === "teams" ? "/seat" : ""}/tháng`;
}

const SECURITY_COMMITMENTS: PlanFeature[] = [
  { text: "Không lưu mã nguồn trong database, chỉ lưu đường dẫn và số dòng." },
  { text: "Mỗi workspace tách riêng; repo của workspace khác luôn trả 404." },
  { text: "Đọc code chặn '..' và symlink, tối đa 2.000 dòng mỗi lần." },
  { text: "Mã hóa tên định danh bằng khóa AWS KMS của bạn (BYOK).", planned: true },
];

interface RegisterErrors {
  name?: string | null;
  email?: string | null;
  companyName?: string | null;
  password?: string | null;
  confirmPassword?: string | null;
  agreed?: string | null;
}

function normalizeSelfServePlan(raw: string | null, storePlan: PlanId): SelfServePlan {
  if (raw === "starter" || raw === "pro" || raw === "teams") return raw;
  if (raw === "enterprise") return "pro";
  return storePlan === "enterprise" ? "pro" : storePlan;
}

/** Đích sau khi xác thực: quy tắc chung của console (chống open redirect). */
function resolveSafeReturnTo(raw: string | null): string {
  return resolvePostAuthTarget(raw);
}

/** Trang đăng ký tài khoản Admin & khởi tạo Workspace Tenant đa công ty. */
export function RegisterPage() {
  const { navigate } = useRouter();
  const [searchParams] = useSearchParams();

  const session = useAuthStore((s) => s.session);
  const storePlan = useAuthStore((s) => s.selectedPlan);
  const storeCycle = useAuthStore((s) => s.billingCycle);
  const setPlanInStore = useAuthStore((s) => s.setPlan);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const providers = useAuthProviders();

  const rawPlan = searchParams.get("plan");
  const rawCycle = searchParams.get("cycle");
  const isEnterpriseRequested = rawPlan === "enterprise";
  const initialPlan = normalizeSelfServePlan(rawPlan, storePlan);
  const initialCycle: BillingCycle =
    rawCycle === "annual" ? "annual" : rawCycle === "monthly" ? "monthly" : storeCycle;
  // Số seat chọn ở /pricing (Teams); trang thanh toán tự kẹp về khoảng hợp lệ.
  const requestedSeats = Number(searchParams.get("seats")) || undefined;

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [plan, setPlan] = useState<SelfServePlan>(initialPlan);
  const [cycle, setCycle] = useState<BillingCycle>(initialCycle);
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [errors, setErrors] = useState<RegisterErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // Đăng ký thành công: nền sáng bừng trước khi chuyển trang.
  const [completed, setCompleted] = useState(false);

  const termsRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (
      rawPlan === "starter" ||
      rawPlan === "pro" ||
      rawPlan === "teams" ||
      rawCycle === "monthly" ||
      rawCycle === "annual"
    ) {
      setPlanInStore(initialPlan, initialCycle);
    }
  }, [rawPlan, rawCycle, initialPlan, initialCycle, setPlanInStore]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const tenantSlug = slugifyTenant(companyName);
  const { version: prices, ready: pricesReady } = useLatestPriceState();
  const activePlan = PLAN_CATALOG[plan];
  const displayPrice = priceLabel(plan, unitPriceOf(prices, plan, cycle), pricesReady);
  // Mức giảm khi trả năm lấy theo bảng giá Operator đang phát hành, không ghi cứng.
  const annualCut =
    plan === "starter"
      ? 0
      : Math.round((1 - prices.prices[plan].annual / Math.max(1, prices.prices[plan].monthly)) * 100);
  const annualNote = pricesReady && annualCut > 0 ? ` (-${annualCut}%)` : "";

  function focusField(id: string) {
    window.requestAnimationFrame(() => {
      if (id === "reg-terms") {
        termsRef.current?.focus();
      } else {
        document.getElementById(id)?.focus();
      }
    });
  }

  function handlePlanChange(nextPlan: SelfServePlan) {
    setPlan(nextPlan);
    setPlanInStore(nextPlan, cycle);
  }

  function handleCycleChange(nextCycle: BillingCycle) {
    setCycle(nextCycle);
    setPlanInStore(plan, nextCycle);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const nameErr = validateRequiredText(name, "Họ và tên", 2);
    const emailErr = validateEmail(email);
    const companyErr =
      validateRequiredText(companyName, "Tên công ty", 2) ??
      (tenantSlug.length < 2 ? "Tên công ty cần tạo được định danh slug tối thiểu 2 ký tự." : null);
    const passwordErr = validatePassword(password);
    const confirmErr = validateConfirmPassword(password, confirmPassword);
    const agreedErr = agreed ? null : "Vui lòng đồng ý với Điều khoản dịch vụ để tiếp tục.";

    if (nameErr || emailErr || companyErr || passwordErr || confirmErr || agreedErr) {
      setErrors({
        name: nameErr,
        email: emailErr,
        companyName: companyErr,
        password: passwordErr,
        confirmPassword: confirmErr,
        agreed: agreedErr,
      });
      setFormError(null);

      const firstInvalidId = nameErr
        ? "reg-name"
        : emailErr
          ? "reg-email"
          : companyErr
            ? "reg-company"
            : passwordErr
              ? "reg-password"
              : confirmErr
                ? "reg-confirm"
                : "reg-terms";
      focusField(firstInvalidId);
      return;
    }

    setErrors({});
    setFormError(null);
    setSubmitting(true);
    setPlanInStore(plan, cycle);

    authApi
      .register({
        companyName: companyName.trim(),
        name: name.trim(),
        email: email.trim(),
        password,
        acceptTerms: agreed,
      })
      .then((me) => {
        const s = applyRemoteSession(me);
        toast.success("Khởi tạo Workspace thành công", `${s.tenantName} (@${s.tenantSlug})`);
        // Workspace mới bắt đầu ở Starter. Gói trả phí phải chuyển khoản và chờ Operator duyệt,
        // nên đưa người đăng ký tới trang nâng gói với gói vừa chọn.
        const target = plan !== "starter"
          ? billingPath(plan, cycle, plan === "teams" ? requestedSeats : undefined)
          : withGitHubConnectStep(me, resolveSafeReturnTo(searchParams.get("returnTo")));
        setCompleted(true);
        const go = () => navigate(target, { replace: true });
        if (prefersReducedMotion()) go();
        else timerRef.current = window.setTimeout(go, BACKDROP_COMPLETE_MS);
      })
      .catch((err: unknown) => {
        const message = authErrorMessage(err);
        if (err instanceof ApiError && err.status === 409) {
          setErrors((prev) => ({ ...prev, email: message }));
          focusField("reg-email");
        } else {
          setFormError(message);
        }
      })
      .finally(() => setSubmitting(false));
  }

  // Tiến độ cho nền: mỗi điều kiện đạt sáng thêm khoảng 1/6 đồ thị.
  const backdropChecks = [
    name.trim().length >= 2,
    email.trim() !== "" && validateEmail(email) === null,
    companyName.trim().length >= 2,
    password !== "" && validatePassword(password) === null,
    confirmPassword !== "" && validateConfirmPassword(password, confirmPassword) === null,
    agreed,
  ];
  const backdropProgress = backdropChecks.filter(Boolean).length / backdropChecks.length;

  return (
    <SiteLayout>
      <section className="site-section ce-auth-shell">
        <AuthBackdrop progress={backdropProgress} complete={completed} />
        <div className="site-container">
          <div className="ce-register-grid">
            <Card variant="elevated" padding="lg" className="ce-register-card ce-form-decor-host">
              <FormCardDecor progress={backdropProgress} complete={completed} />
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <Badge variant="success" size="sm">
                    Starter miễn phí, không cần thẻ
                  </Badge>
                </div>
                <CardTitle as="h1">Tạo workspace</CardTitle>
                <CardDescription>
                  Một workspace cho đội của bạn. Bạn sẽ là admin và có thể mời thêm thành viên sau.
                </CardDescription>
              </CardHeader>

              <CardContent>
                <div className="site-stack">
                  {session ? (
                    <div className="ce-callout ce-callout--info" role="status">
                      <InfoIcon size={17} />
                      <div>
                        Bạn đang đăng nhập với <strong>{session.email}</strong> (
                        {session.tenantName}). <Link to={CONSOLE_PATHS.home}>Vào console</Link> hoặc{" "}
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

                  <form className="ce-auth-form" onSubmit={handleSubmit} noValidate>
                    <InputField
                      id="reg-name"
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

                    <InputField
                      id="reg-email"
                      label="Email công việc"
                      type="email"
                      autoComplete="email"
                      placeholder="lead@congty.vn"
                      required
                      leftIcon={<MailIcon size={16} />}
                      value={email}
                      error={errors.email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (errors.email) setErrors((prev) => ({ ...prev, email: null }));
                      }}
                    />

                    <div className="site-stack site-stack--sm">
                      <InputField
                        id="reg-company"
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

                    <SelectField
                      id="reg-plan"
                      label="Gói dịch vụ"
                      value={plan}
                      onChange={(e) => handlePlanChange(e.target.value as SelfServePlan)}
                      options={PLAN_ORDER.map((id) => ({
                        value: id,
                        label:
                          `${PLAN_CATALOG[id].name} — ` +
                          priceLabel(id, unitPriceOf(prices, id, cycle), pricesReady) +
                          (cycle === "annual" && id !== "starter" ? " (trả theo năm)" : ""),
                      }))}
                      hint={`Workspace mới bắt đầu ở Starter; gói trả phí kích hoạt sau khi chuyển khoản. ${PLAN_LIMITS_NOTE} Cần tự giữ khóa mã hóa hoặc VPC riêng? Liên hệ gói Enterprise.`}
                    />

                    <div className="site-stack site-stack--sm">
                      <InputField
                        id="reg-password"
                        label="Mật khẩu"
                        type="password"
                        autoComplete="new-password"
                        placeholder="Ít nhất 8 ký tự, gồm hoa, thường, số và ký tự đặc biệt"
                        required
                        leftIcon={<LockIcon size={16} />}
                        value={password}
                        error={errors.password}
                        onBlur={() => {
                          if (password.length > 0) {
                            setErrors((prev) => ({
                              ...prev,
                              password: validatePassword(password),
                            }));
                          }
                        }}
                        onChange={(e) => {
                          const nextVal = e.target.value;
                          setPassword(nextVal);
                          if (errors.password) {
                            setErrors((prev) => ({
                              ...prev,
                              password: validatePassword(nextVal),
                            }));
                          }
                        }}
                      />

                      <PasswordStrengthMeter password={password} id="reg-password-strength" />
                    </div>

                    <InputField
                      id="reg-confirm"
                      label="Xác nhận mật khẩu"
                      type="password"
                      autoComplete="new-password"
                      placeholder="Nhập lại mật khẩu"
                      required
                      leftIcon={<LockIcon size={16} />}
                      value={confirmPassword}
                      error={errors.confirmPassword}
                      onBlur={() => {
                        if (confirmPassword.length > 0) {
                          setErrors((prev) => ({
                            ...prev,
                            confirmPassword: validateConfirmPassword(password, confirmPassword),
                          }));
                        }
                      }}
                      onChange={(e) => {
                        setConfirmPassword(e.target.value);
                        if (errors.confirmPassword) {
                          setErrors((prev) => ({ ...prev, confirmPassword: null }));
                        }
                      }}
                    />

                    <div className="ce-field">
                      <label htmlFor="reg-terms" className="ce-checkbox-label">
                        <input
                          ref={termsRef}
                          id="reg-terms"
                          type="checkbox"
                          checked={agreed}
                          aria-invalid={errors.agreed ? true : undefined}
                          aria-describedby={errors.agreed ? "reg-terms-error" : undefined}
                          onChange={(e) => {
                            setAgreed(e.target.checked);
                            if (e.target.checked && errors.agreed) {
                              setErrors((prev) => ({ ...prev, agreed: null }));
                            }
                          }}
                        />
                        <span>
                          Tôi đồng ý với <Link to="/legal?tab=terms">Điều khoản dịch vụ</Link> và{" "}
                          <Link to="/legal?tab=privacy">Chính sách bảo mật</Link> của Codebase
                          Explorer.
                        </span>
                      </label>
                      {errors.agreed ? (
                        <p id="reg-terms-error" className="ce-field-error" role="alert">
                          {errors.agreed}
                        </p>
                      ) : null}
                    </div>

                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      fullWidth
                      loading={submitting}
                    >
                      {submitting ? "Đang tạo workspace..." : "Đăng ký & tạo workspace"}
                    </Button>
                  </form>

                  {providers?.github || providers?.google ? (
                    <>
                      <div className="ce-auth-divider">hoặc đăng ký bằng</div>
                      <div className="ce-sso-grid">
                        {providers.github ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="md"
                            leftIcon={<GitBranchIcon size={15} />}
                            onClick={() => window.location.assign(oauthStartUrl("github"))}
                          >
                            GitHub
                          </Button>
                        ) : null}
                        {providers.google ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="md"
                            leftIcon={<MailIcon size={15} />}
                            onClick={() => window.location.assign(oauthStartUrl("google"))}
                          >
                            Google
                          </Button>
                        ) : null}
                      </div>
                      <p className="ce-text-muted-sm">
                        Tạo workspace mới ở gói Starter bằng email đã xác minh của tài khoản đó;
                        đổi gói sau trong Explorer hoặc trang Bảng giá.
                      </p>
                    </>
                  ) : null}

                  <div className="ce-auth-links">
                    <span>
                      Đã có tài khoản? <Link to="/login">Đăng nhập ngay</Link>
                    </span>
                    <Link to="/pricing">So sánh bảng giá</Link>
                  </div>
                </div>
              </CardContent>
            </Card>

            <div className="ce-register-side">
            <AuthShowcase variant="register" />
            <Card variant="muted" padding="lg" className="ce-register-summary">
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <Badge variant="accent" size="sm">
                    {activePlan.name}
                  </Badge>
                  <Badge variant="neutral" size="sm">
                    {activePlan.badge}
                  </Badge>
                </div>
                <div className="ce-register-price">
                  <span className="ce-register-price-value">{displayPrice}</span>
                  <span className="ce-text-muted-sm">
                    {cycle === "annual" ? `Thanh toán theo năm${annualNote}` : "Thanh toán theo tháng"}
                  </span>
                </div>
                <CardDescription>{activePlan.quota}</CardDescription>
              </CardHeader>

              <CardContent>
                <div className="site-stack">
                  <div className="ce-register-cycle-switch" role="group" aria-label="Chu kỳ thanh toán">
                    <button
                      type="button"
                      className="ce-register-cycle-btn"
                      aria-pressed={cycle === "monthly"}
                      onClick={() => handleCycleChange("monthly")}
                    >
                      Theo tháng
                    </button>
                    <button
                      type="button"
                      className="ce-register-cycle-btn"
                      aria-pressed={cycle === "annual"}
                      onClick={() => handleCycleChange("annual")}
                    >
                      Theo năm{annualNote}
                    </button>
                  </div>

                  {isEnterpriseRequested ? (
                    <div className="ce-callout ce-callout--info" role="status">
                      <InfoIcon size={17} />
                      <div className="site-stack site-stack--sm">
                        <span>
                          Gói <strong>Enterprise BYOK</strong> được tư vấn triển khai riêng (KMS
                          BYOK và VPC đang phát triển). Bạn có thể tạo workspace Pro để dùng thử
                          hoặc liên hệ đội kỹ thuật.
                        </span>
                        <ButtonLink to="/contact?topic=enterprise" variant="soft" size="sm">
                          Liên hệ Enterprise BYOK
                        </ButtonLink>
                      </div>
                    </div>
                  ) : null}

                  <div className="site-stack site-stack--sm">
                    <strong className="ce-text-sm">Quyền lợi gói {activePlan.name}</strong>
                    <ul className="ce-auth-summary-list">
                      {activePlan.highlights.map((item) => (
                        <li key={item.text} data-planned={item.planned ? "true" : undefined}>
                          <CheckIcon size={15} className="ce-auth-summary-icon" />
                          <span>
                            {item.text}
                            {item.planned ? (
                              <>
                                {" "}
                                <PlannedTag />
                              </>
                            ) : null}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="site-stack site-stack--sm ce-section-divider-top">
                    <div className="site-cluster site-cluster--sm">
                      <ShieldCheckIcon size={16} />
                      <strong className="ce-text-sm">Cam kết bảo mật</strong>
                    </div>
                    <ul className="ce-auth-summary-list">
                      {SECURITY_COMMITMENTS.map((item) => (
                        <li key={item.text} data-planned={item.planned ? "true" : undefined}>
                          <CheckIcon size={15} className="ce-auth-summary-icon" />
                          <span>
                            {item.text}
                            {item.planned ? (
                              <>
                                {" "}
                                <PlannedTag />
                              </>
                            ) : null}
                          </span>
                        </li>
                      ))}
                    </ul>
                    <Link to="/security" className="ce-link-accent-sm">
                      Xem chi tiết kiến trúc bảo mật &rarr;
                    </Link>
                  </div>
                </div>
              </CardContent>
            </Card>
            </div>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default RegisterPage;

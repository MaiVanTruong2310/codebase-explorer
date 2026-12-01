import { type FormEvent, useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { Link, useParams, useRouter } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { AlertCircleIcon, GitBranchIcon, LockIcon, MailIcon, UserIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { type RemoteMe, WORKSPACE_ROLE_LABEL, useAuthStore } from "../../features/auth/authStore";
import {
  type InvitePreview,
  apiErrorMessage,
  authApi,
  authErrorMessage,
  oauthStartUrl,
  useAuthProviders,
} from "../../features/auth/remoteAuth";
import {
  validateConfirmPassword,
  validatePassword,
  validateRequiredText,
} from "../../features/auth/validation";
import { CONSOLE_PATHS } from "../../features/console/consolePaths";

/**
 * Trang nhận lời mời (/invite/:token), giống luồng "Join organization" của Supabase:
 *
 * - Đang đăng nhập đúng email được mời: bấm "Tham gia" (POST /invites/{token}/join).
 * - Đang đăng nhập email khác: báo rõ và cho đăng xuất; link mời gắn với một email.
 * - Chưa đăng nhập, email đã có tài khoản: đăng nhập rồi quay lại trang này.
 * - Chưa có tài khoản: đặt mật khẩu, hoặc dùng GitHub/Google (email đã xác minh phải trùng).
 */
export function InvitePage() {
  const { token = "" } = useParams<{ token: string }>();
  const { navigate } = useRouter();
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const logout = useAuthStore((s) => s.logout);
  const providers = useAuthProviders();

  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [invalid, setInvalid] = useState(false);
  // Hồ sơ đang đăng nhập (đã kiểm tra với backend); null: chưa đăng nhập.
  const [me, setMe] = useState<RemoteMe | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  // Tài khoản đúng email nhưng email chưa xác minh: phải xác minh rồi mới tham gia được.
  const [needVerify, setNeedVerify] = useState(false);
  const [verifySent, setVerifySent] = useState(false);

  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [errors, setErrors] = useState<Record<string, string | null>>({});

  useEffect(() => {
    let alive = true;
    authApi
      .previewInvite(token)
      .then((p) => {
        if (!alive) return;
        setPreview(p);
        setName(p.name);
      })
      .catch(() => alive && setInvalid(true));
    authApi
      .me()
      .then((m) => alive && setMe(m.auth === "session" ? m : null))
      .catch(() => alive && setMe(null));
    return () => {
      alive = false;
    };
  }, [token]);

  function enter(next: RemoteMe, message: string) {
    const s = applyRemoteSession(next, true);
    toast.success(message, s.tenantName);
    navigate(next.onboarding ? "/welcome" : CONSOLE_PATHS.home, { replace: true });
  }

  function join() {
    setBusy(true);
    setFormError(null);
    authApi
      .joinInvite(token)
      .then((next) => enter(next, "Đã tham gia workspace"))
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.message === "email_unverified") {
          setNeedVerify(true);
          return;
        }
        setFormError(apiErrorMessage(e));
      })
      .finally(() => setBusy(false));
  }

  function resendVerification() {
    setBusy(true);
    authApi
      .resendVerification()
      .then(() => setVerifySent(true))
      .catch((e: unknown) => setFormError(apiErrorMessage(e)))
      .finally(() => setBusy(false));
  }

  function createAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = {
      name: validateRequiredText(name, "Họ và tên", 2),
      password: validatePassword(password),
      confirm: validateConfirmPassword(password, confirm),
      agreed: agreed ? null : "Vui lòng đồng ý với Điều khoản dịch vụ để tiếp tục.",
    };
    setErrors(next);
    if (Object.values(next).some(Boolean)) return;
    setBusy(true);
    setFormError(null);
    authApi
      .acceptInvite(token, { name: name.trim(), password, acceptTerms: agreed })
      .then((m) => enter(m, "Đã tạo tài khoản và tham gia workspace"))
      .catch((e: unknown) => {
        setFormError(
          e instanceof ApiError && e.status === 409
            ? "Email này đã có tài khoản. Đăng nhập rồi quay lại link mời."
            : authErrorMessage(e),
        );
      })
      .finally(() => setBusy(false));
  }

  const returnTo = encodeURIComponent(`/invite/${token}`);
  const emailMatches =
    me && preview ? me.email.toLowerCase() === preview.email.toLowerCase() : false;

  let body: JSX.Element;
  if (invalid) {
    body = (
      <div className="ce-callout ce-callout--danger" role="alert">
        <AlertCircleIcon size={17} />
        <div>
          Lời mời không còn hiệu lực (đã dùng, đã bị thu hồi hoặc hết hạn). Nhờ người mời tạo
          link mới.
        </div>
      </div>
    );
  } else if (!preview || me === undefined) {
    body = (
      <p className="ce-text-muted-sm" role="status">
        Đang tải lời mời...
      </p>
    );
  } else if (me) {
    body = emailMatches && needVerify ? (
      <div className="site-stack">
        <div className="ce-callout ce-callout--info" role="status">
          <AlertCircleIcon size={17} />
          <div>
            Cần xác minh <strong>{me.email}</strong> trước khi tham gia, để chắc chắn bạn là chủ
            email được mời. Mở link trong thư xác minh rồi quay lại trang này.
          </div>
        </div>
        {verifySent ? (
          <p className="ce-text-muted-sm">Đã gửi thư xác minh. Kiểm tra hộp thư (cả mục Spam).</p>
        ) : (
          <Button type="button" variant="secondary" disabled={busy} onClick={resendVerification}>
            {busy ? "Đang gửi..." : "Gửi thư xác minh"}
          </Button>
        )}
        <Button type="button" variant="primary" disabled={busy} onClick={join}>
          Tôi đã xác minh, tham gia
        </Button>
      </div>
    ) : emailMatches ? (
      <div className="site-stack">
        <p>
          Bạn đang đăng nhập bằng <strong>{me.email}</strong>.
        </p>
        <Button type="button" variant="primary" size="lg" disabled={busy} onClick={join}>
          {busy ? "Đang tham gia..." : `Tham gia ${preview.tenant_name}`}
        </Button>
      </div>
    ) : (
      <div className="site-stack">
        <div className="ce-callout ce-callout--info" role="status">
          <AlertCircleIcon size={17} />
          <div>
            Bạn đang đăng nhập bằng <strong>{me.email}</strong>, nhưng lời mời gửi tới{" "}
            <strong>{preview.email}</strong>. Đăng xuất rồi đăng nhập đúng tài khoản.
          </div>
        </div>
        <Button
          type="button"
          variant="secondary"
          onClick={() => {
            logout();
            setMe(null);
          }}
        >
          Đăng xuất
        </Button>
      </div>
    );
  } else if (preview.has_account) {
    body = (
      <div className="site-stack">
        <p>
          <strong>{preview.email}</strong> đã có tài khoản. Đăng nhập để tham gia workspace.
        </p>
        <Link to={`/login?returnTo=${returnTo}`} className="ce-link-accent">
          Đăng nhập để tham gia &rarr;
        </Link>
        <OAuthButtons token={token} providers={providers} />
      </div>
    );
  } else {
    body = (
      <form className="ce-auth-form" onSubmit={createAccount} noValidate>
        <InputField
          id="inv-email-ro"
          label="Email"
          type="email"
          value={preview.email}
          leftIcon={<MailIcon size={16} />}
          readOnly
          disabled
        />
        <InputField
          id="inv-name"
          label="Họ và tên"
          type="text"
          autoComplete="name"
          leftIcon={<UserIcon size={16} />}
          value={name}
          error={errors.name}
          onChange={(e) => setName(e.target.value)}
        />
        <InputField
          id="inv-password"
          label="Mật khẩu"
          type="password"
          autoComplete="new-password"
          leftIcon={<LockIcon size={16} />}
          value={password}
          error={errors.password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <InputField
          id="inv-confirm"
          label="Xác nhận mật khẩu"
          type="password"
          autoComplete="new-password"
          leftIcon={<LockIcon size={16} />}
          value={confirm}
          error={errors.confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <div className="ce-field">
          <label htmlFor="inv-terms" className="ce-checkbox-label">
            <input
              id="inv-terms"
              type="checkbox"
              checked={agreed}
              onChange={(e) => setAgreed(e.target.checked)}
            />
            <span>
              Tôi đồng ý với <Link to="/legal?tab=terms">Điều khoản dịch vụ</Link> và{" "}
              <Link to="/legal?tab=privacy">Chính sách bảo mật</Link> của Codebase Explorer.
            </span>
          </label>
          {errors.agreed ? (
            <p className="ce-field-error" role="alert">
              {errors.agreed}
            </p>
          ) : null}
        </div>
        <Button type="submit" variant="primary" size="lg" disabled={busy}>
          {busy ? "Đang tạo..." : "Tạo tài khoản và tham gia"}
        </Button>
        <OAuthButtons token={token} providers={providers} />
      </form>
    );
  }

  return (
    <SiteLayout>
      <section className="site-section ce-auth-shell">
        <div className="site-container">
          <Card variant="elevated" padding="lg" className="ce-auth-card ce-auth-card--narrow">
            <CardHeader>
              {preview ? (
                <div className="site-cluster site-cluster--sm">
                  <Badge variant="accent" size="sm" dot>
                    Lời mời
                  </Badge>
                  <Badge variant="neutral" size="sm">
                    {WORKSPACE_ROLE_LABEL[preview.role]}
                  </Badge>
                </div>
              ) : null}
              <CardTitle as="h1">
                {preview ? `Tham gia ${preview.tenant_name}` : "Lời mời vào workspace"}
              </CardTitle>
              {preview ? (
                <CardDescription>
                  Bạn được mời vào workspace <strong>{preview.tenant_name}</strong> với vai trò{" "}
                  {WORKSPACE_ROLE_LABEL[preview.role]}. Lời mời gửi tới {preview.email}.
                </CardDescription>
              ) : null}
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                {preview?.plan === "teams" ? (
                  <div className="ce-callout ce-callout--info" role="note">
                    <AlertCircleIcon size={17} />
                    <div>
                      Đây là workspace hợp tác: bạn vẫn giữ tài khoản cá nhân và các workspace
                      khác của mình. Chủ nhà thấy tên, email và các thay đổi quản trị trong
                      workspace (mời, gỡ, đổi quyền), không thấy IP, thiết bị hay hoạt động của
                      bạn ở nơi khác. Bạn rời workspace được bất cứ lúc nào.
                    </div>
                  </div>
                ) : null}
                {formError ? (
                  <div className="ce-callout ce-callout--danger" role="alert">
                    <AlertCircleIcon size={17} />
                    <div>{formError}</div>
                  </div>
                ) : null}
                {body}
              </div>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

function OAuthButtons({
  token,
  providers,
}: {
  token: string;
  providers: { github: boolean; google: boolean } | null;
}) {
  if (!providers?.github && !providers?.google) return null;
  return (
    <>
      <div className="ce-auth-divider">hoặc tiếp tục bằng</div>
      <div className="ce-sso-grid">
        {providers.github ? (
          <Button
            type="button"
            variant="secondary"
            leftIcon={<GitBranchIcon size={15} />}
            onClick={() => window.location.assign(oauthStartUrl("github", "login", token))}
          >
            GitHub
          </Button>
        ) : null}
        {providers.google ? (
          <Button
            type="button"
            variant="secondary"
            leftIcon={<MailIcon size={15} />}
            onClick={() => window.location.assign(oauthStartUrl("google", "login", token))}
          >
            Google
          </Button>
        ) : null}
      </div>
      <p className="ce-text-muted-sm">Email đã xác minh ở GitHub/Google phải trùng email được mời.</p>
    </>
  );
}

export default InvitePage;

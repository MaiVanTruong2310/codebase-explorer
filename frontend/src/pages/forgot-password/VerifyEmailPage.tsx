import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { AlertCircleIcon, CheckIcon } from "../../components/ui/Icons";
import { useAuthStore } from "../../features/auth/authStore";
import { apiErrorMessage, authApi } from "../../features/auth/remoteAuth";
import { CONSOLE_PATHS } from "../../features/console/consolePaths";
import "../../styles/pages-auth.css";

/**
 * Xác minh email từ link trong thư (/verify-email?token=...), gọi POST /api/auth/email/verify.
 * Không cần đăng nhập. Nếu đang đăng nhập thì nạp lại hồ sơ để console bỏ thông báo
 * "chưa xác minh".
 */
export function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const [state, setState] = useState<"working" | "done" | "error">(token ? "working" : "error");
  const [message, setMessage] = useState<string>(token ? "" : "Link thiếu mã xác minh.");
  const started = useRef(false);

  useEffect(() => {
    // Token dùng một lần: tránh gọi hai lần khi React chạy effect hai lần (StrictMode).
    if (!token || started.current) return;
    started.current = true;
    authApi
      .verifyEmail(token)
      .then((res) => {
        setMessage(res.email);
        setState("done");
        if (useAuthStore.getState().session?.source === "api") {
          void authApi
            .me()
            .then((me) => applyRemoteSession(me, useAuthStore.getState().session?.remember))
            .catch(() => undefined);
        }
      })
      .catch((e: unknown) => {
        setMessage(apiErrorMessage(e));
        setState("error");
      });
  }, [token, applyRemoteSession]);

  return (
    <SiteLayout>
      <section className="site-section site-dot-grid ce-auth-shell">
        <div className="site-container">
          <Card variant="elevated" padding="lg" className="ce-auth-card ce-auth-card--narrow">
            <CardHeader>
              <CardTitle as="h1">Xác minh email</CardTitle>
            </CardHeader>
            <CardContent>
              {state === "working" ? (
                <p className="ce-text-muted-sm" role="status">
                  Đang xác minh...
                </p>
              ) : state === "done" ? (
                <div className="site-stack">
                  <div className="ce-callout ce-callout--info" role="status">
                    <CheckIcon size={17} />
                    <div>
                      Đã xác minh <strong>{message}</strong>. Giờ bạn nhận được lời mời vào
                      workspace gửi tới email này.
                    </div>
                  </div>
                  <Link
                    to={session ? CONSOLE_PATHS.home : "/login"}
                    className="ce-link-accent"
                  >
                    {session ? "Vào console" : "Đăng nhập"} &rarr;
                  </Link>
                </div>
              ) : (
                <div className="site-stack">
                  <div className="ce-callout ce-callout--danger" role="alert">
                    <AlertCircleIcon size={17} />
                    <div>{message}</div>
                  </div>
                  <p className="ce-text-muted-sm">
                    Đăng nhập rồi bấm "Gửi lại thư xác minh" trong console để nhận link mới.
                  </p>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default VerifyEmailPage;

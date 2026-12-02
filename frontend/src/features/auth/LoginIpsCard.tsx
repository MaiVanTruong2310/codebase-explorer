import { useEffect, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { EyeIcon, EyeOffIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { type LoginIps, apiErrorMessage, authApi } from "./remoteAuth";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";

/**
 * Thẻ "Phiên đăng nhập và IP" cho phiên thật (session.source = "api"), dữ liệu từ
 * GET /api/me/login-ips. Chính sách nằm ở backend (auth/login_ips.py), giao diện chỉ hiện
 * đúng thứ backend trả:
 * - Tài khoản cá nhân: tự chọn hiện hoặc ẩn IP (mặc định ẩn); khi ẩn backend không gửi IP.
 * - Tài khoản thuộc workspace công ty: chỉ thấy phần đuôi IP; IP đầy đủ do owner/admin của
 *   công ty xem ở console.
 */

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

/** Tên trình duyệt / hệ điều hành gần đúng từ User-Agent, chỉ để người dùng nhận ra máy. */
export function deviceLabel(agent: string | null): string {
  if (!agent) return "Không rõ thiết bị";
  const browser =
    /Edg\//.test(agent) ? "Edge"
    : /OPR\//.test(agent) ? "Opera"
    : /Firefox\//.test(agent) ? "Firefox"
    : /Chrome\//.test(agent) ? "Chrome"
    : /Safari\//.test(agent) ? "Safari"
    : "Trình duyệt khác";
  const os =
    /Windows/.test(agent) ? "Windows"
    : /Android/.test(agent) ? "Android"
    : /iPhone|iPad/.test(agent) ? "iOS"
    : /Mac OS X/.test(agent) ? "macOS"
    : /Linux/.test(agent) ? "Linux"
    : "";
  return os ? `${browser} · ${os}` : browser;
}

export function LoginIpsCard() {
  const [data, setData] = useState<LoginIps | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    authApi
      .loginIps()
      .then((d) => alive && setData(d))
      .catch((e: unknown) => alive && setError(apiErrorMessage(e)));
    return () => {
      alive = false;
    };
  }, []);

  async function toggle(): Promise<void> {
    if (!data) return;
    setBusy(true);
    try {
      setData(await authApi.setLoginIpsVisible(data.view !== "full"));
    } catch (e) {
      toast.error("Không đổi được cài đặt", apiErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: string): Promise<void> {
    setBusy(true);
    try {
      await authApi.revokeSession(id);
      setData((d) => (d ? { ...d, sessions: d.sessions.filter((s) => s.id !== id) } : d));
      toast.success("Đã đăng xuất phiên đó");
    } catch (e) {
      toast.error("Không đăng xuất được phiên", apiErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const view = data?.view;
  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <div className="site-cluster site-cluster--sm">
          <CardTitle>Phiên đăng nhập và IP</CardTitle>
          {view === "masked" ? (
            <Badge variant="neutral" size="sm">
              Do công ty quản lý
            </Badge>
          ) : null}
        </div>
        <CardDescription>
          {view === "masked"
            ? "Tài khoản của bạn thuộc workspace của công ty: bạn chỉ thấy phần đuôi IP. IP đầy đủ chỉ owner/admin của công ty xem được, và chỉ những IP lúc bạn làm việc trong workspace đó."
            : "IP mà máy chủ ghi nhận cho từng phiên. Chỉ bạn xem được; bạn có thể ẩn hoặc hiện."}
          {data ? ` IP được giữ ${data.retention_days} ngày kể từ lần cuối thấy.` : null}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? (
          <p role="alert" className="ce-text-sm">
            Không tải được danh sách phiên: {error}
          </p>
        ) : !data ? (
          <p className="ce-text-muted-sm"><SnowflakeLoader size={16} /> Đang tải...</p>
        ) : (
          <div className="site-stack site-stack--sm">
            {data.can_toggle ? (
              <div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={busy}
                  onClick={() => void toggle()}
                >
                  {view === "full" ? <EyeOffIcon size={14} /> : <EyeIcon size={14} />}
                  {view === "full" ? " Ẩn IP" : " Hiện IP"}
                </Button>
              </div>
            ) : null}
            <ul className="site-stack site-stack--sm" aria-label="Phiên đăng nhập">
              {data.sessions.map((s) => (
                <li key={s.id} className="site-cluster site-cluster--sm">
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div>
                      {deviceLabel(s.user_agent)}
                      {s.current ? (
                        <Badge variant="success" size="sm">
                          Phiên này
                        </Badge>
                      ) : null}
                    </div>
                    <div className="ce-text-muted-sm">
                      IP: <span className="site-mono">{s.ip ?? "đã ẩn"}</span>
                      {s.login_ip && s.login_ip !== s.ip ? (
                        <>
                          {" "}
                          (lúc đăng nhập <span className="site-mono">{s.login_ip}</span>)
                        </>
                      ) : null}
                      {" · "}đăng nhập {TIME_FMT.format(new Date(s.created_at))}
                      {" · "}hoạt động {TIME_FMT.format(new Date(s.last_seen_at))}
                    </div>
                  </div>
                  {!s.current ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={busy}
                      onClick={() => void revoke(s.id)}
                    >
                      Đăng xuất
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

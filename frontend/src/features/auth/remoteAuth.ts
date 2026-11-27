import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { type RemoteMe, useAuthStore } from "./authStore";

/**
 * Đăng nhập thật qua backend (docs/design/auth-and-access.md): phiên nằm trong cookie HttpOnly
 * do API đặt; trình duyệt chỉ giữ bản sao hồ sơ trong authStore (session.source = "api").
 */

export type OAuthProvider = "github" | "google";

export interface AuthProviders {
  password: boolean;
  github: boolean;
  google: boolean;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { ...init, headers, credentials: "same-origin" });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) {
        detail = body.detail.map((x: { msg?: string }) => x.msg ?? "").join("; ");
      }
    } catch {
      // body không phải JSON: giữ statusText
    }
    throw new ApiError(res.status, detail);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const authApi = {
  me: () => call<RemoteMe>("/me"),
  providers: () => call<AuthProviders>("/auth/providers"),
  login: (email: string, password: string, remember: boolean) =>
    call<RemoteMe>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, remember }),
    }),
  register: (input: { companyName: string; name: string; email: string; password: string }) =>
    call<RemoteMe>("/auth/register", {
      method: "POST",
      body: JSON.stringify({
        company_name: input.companyName,
        name: input.name,
        email: input.email,
        password: input.password,
      }),
    }),
};

/** Đường dẫn bắt đầu đăng nhập OAuth; trình duyệt chuyển hẳn sang trang của nhà cung cấp. */
export function oauthStartUrl(provider: OAuthProvider, mode: "login" | "link" = "login"): string {
  return `/api/auth/${provider}/start?mode=${mode}`;
}

const OAUTH_ERRORS: Record<string, string> = {
  email_exists:
    "Email này đã có tài khoản. Đăng nhập bằng mật khẩu, rồi liên kết trong phần cài đặt tài khoản.",
  account_disabled: "Tài khoản đã bị vô hiệu hoá. Liên hệ admin của workspace.",
  invite_invalid: "Lời mời không còn hiệu lực.",
  invite_email_mismatch: "Email của tài khoản này không trùng email được mời.",
  login_required: "Cần đăng nhập trước khi liên kết tài khoản.",
  already_linked: "Tài khoản đã liên kết một danh tính khác của nhà cung cấp này.",
};

const PROVIDER_LABEL: Record<OAuthProvider, string> = { github: "GitHub", google: "Google" };

/** Thông điệp cho mã lỗi mà backend gắn vào `?error=` khi chuyển hướng về sau OAuth. */
export function oauthErrorMessage(code: string): string {
  if (OAUTH_ERRORS[code]) return OAUTH_ERRORS[code];
  for (const provider of ["github", "google"] as const) {
    const name = PROVIDER_LABEL[provider];
    if (code === `${provider}_state`) return `Phiên đăng nhập ${name} hết hạn. Thử lại.`;
    if (code === `${provider}_denied`) return `Bạn đã huỷ đăng nhập bằng ${name}.`;
    if (code === `${provider}_failed`) return `Không kết nối được ${name}. Thử lại sau.`;
    if (code === `${provider}_no_verified_email`) {
      return `Tài khoản ${name} chưa có email đã xác minh.`;
    }
    if (code === `${provider}_linked_elsewhere`) {
      return `Tài khoản ${name} này đã liên kết với người dùng khác.`;
    }
  }
  return "Đăng nhập không thành công. Thử lại.";
}

/** Thông điệp cho lỗi khi gọi API đăng nhập / đăng ký. */
export function authErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Email hoặc mật khẩu không chính xác.";
    if (error.status === 429) return "Đăng nhập sai quá nhiều lần. Thử lại sau ít phút.";
    if (error.status === 409) return "Email này đã có tài khoản. Vui lòng đăng nhập.";
    if (error.status >= 500) return "Máy chủ đang lỗi. Thử lại sau.";
    return error.message;
  }
  return "Không kết nối được máy chủ. Kiểm tra backend đang chạy.";
}

/** Cách đăng nhập đang bật ở backend; null khi chưa tải xong hoặc backend không trả lời. */
export function useAuthProviders(): AuthProviders | null {
  const [providers, setProviders] = useState<AuthProviders | null>(null);
  useEffect(() => {
    let alive = true;
    authApi
      .providers()
      .then((p) => alive && setProviders(p))
      .catch(() => alive && setProviders(null));
    return () => {
      alive = false;
    };
  }, []);
  return providers;
}

/**
 * Khi mở app: hỏi backend phiên hiện tại. Có cookie hợp lệ thì nạp hồ sơ (kể cả sau khi quay
 * về từ GitHub/Google); cookie mất hoặc hết hạn thì xoá phiên "api" trên trình duyệt.
 *
 * Chỉ gọi khi trình duyệt đang giữ phiên "api" hoặc vừa quay về từ OAuth (`?login=`), để
 * khách xem trang công khai hay Demo Sandbox không phát sinh request /api nào.
 */
export function useRemoteSessionSync(): void {
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const fromOAuth = params.has("login");
    if (useAuthStore.getState().session?.source !== "api" && !fromOAuth) return;
    if (fromOAuth) {
      params.delete("login");
      const query = params.toString();
      const url = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
      window.history.replaceState(window.history.state, "", url);
    }
    authApi
      .me()
      .then((me) => {
        const store = useAuthStore.getState();
        if (me.auth === "session") store.applyRemoteSession(me, store.session?.remember ?? true);
        else store.clearRemoteSession();
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 401) {
          useAuthStore.getState().clearRemoteSession();
        }
      });
  }, []);
}

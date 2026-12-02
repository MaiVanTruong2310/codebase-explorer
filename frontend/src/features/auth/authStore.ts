import { create } from "zustand";

/**
 * Trạng thái đăng nhập phía trình duyệt.
 *
 * Phiên đăng nhập là phiên thật của backend: cookie `cbx_session` (HttpOnly, Secure,
 * SameSite=Lax), hạn tối đa 3 ngày tính từ lúc đăng nhập (backend auth/sessions.py). Mật khẩu
 * và token phiên không bao giờ nằm trong JavaScript hay localStorage.
 *
 * Hồ sơ người dùng (`session`) chỉ giữ trong bộ nhớ, lấy từ GET /api/me mỗi lần mở trang
 * (remoteAuth.ts::useRemoteSessionSync). localStorage chỉ giữ:
 * - `ce.auth.hint` = "1": trình duyệt có thể còn cookie phiên, nên hỏi máy chủ khi mở trang
 *   công khai (không chứa thông tin cá nhân; trang cần đăng nhập luôn hỏi máy chủ);
 * - `ce.auth.plan`: gói và chu kỳ thanh toán chọn ở trang Bảng giá, mang sang trang đăng ký.
 *
 * Trước đây có chế độ demo lưu tài khoản giả lập (kèm mật khẩu), token MCP và phiên thiết bị
 * trong localStorage; đã gỡ, các khoá cũ bị xoá khi mở trang (LEGACY_KEYS).
 */

export type PlanId = "starter" | "pro" | "teams" | "enterprise";
export type BillingCycle = "monthly" | "annual";
export type UserRole = "admin" | "developer";
export type McpTokenScope = "read:graph" | "read:impact" | "read:all";

export interface AuthSession {
  userId: string;
  email: string;
  name: string;
  /** Bản rút gọn của `workspaceRole`: owner/admin thành "admin", còn lại "developer". */
  role: UserRole;
  tenantId: string;
  tenantName: string;
  tenantSlug: string;
  jobTitle: string;
  loggedInAt: string;
  /** Luôn "api": phiên do backend cấp (cookie HttpOnly). */
  source: "api";
  /** Bước hoàn tất hồ sơ còn thiếu (trang /welcome); thiếu khi không cần làm gì. */
  onboarding?: OnboardingStep;
  /** Vai trò thật trong workspace đang chọn; thiếu khi tài khoản chưa có workspace. */
  workspaceRole?: WorkspaceRole;
  /** Email đã xác minh chưa. false thì console hiện nhắc xác minh. */
  emailVerified?: boolean;
  /** Đã bật xác thực 2 lớp chưa (theo /api/me lần gần nhất). */
  mfaEnabled: boolean;
  /** Đường dẫn ảnh đại diện; thiếu khi chưa đặt (hiện chữ cái đầu tên). */
  avatarUrl?: string;
}

export type OnboardingStep = "workspace" | "profile";
/** Vai trò trong workspace (backend store.models.ROLES), theo mô hình tổ chức của Supabase. */
export type WorkspaceRole = "owner" | "admin" | "developer" | "read_only";

export const WORKSPACE_ROLE_LABEL: Record<WorkspaceRole, string> = {
  owner: "Owner",
  admin: "Admin",
  developer: "Developer",
  read_only: "Read-only",
};

/** Owner hoặc admin: quản lý thành viên, repo và cài đặt workspace. */
export function isWorkspaceManager(role: WorkspaceRole | undefined | null): boolean {
  return role === "owner" || role === "admin";
}

/** GET /api/me khi đã đăng nhập thật (khớp `MeOut` ở backend/api/auth_schemas.py). */
export interface RemoteMe {
  id: string;
  email: string;
  name: string;
  job_title: string | null;
  /** Vai trò trong workspace đang chọn; null khi tài khoản chưa thuộc workspace nào. */
  role: WorkspaceRole | null;
  tenant_id: string | null;
  tenant_name: string | null;
  tenant_slug: string | null;
  plan: string | null;
  has_password: boolean;
  github_login: string | null;
  google_email: string | null;
  auth: "session" | "test-account";
  onboarding?: OnboardingStep | null;
  /** Mục bắt buộc còn thiếu (backend auth/onboarding.py profile_gaps). */
  profile_missing?: ProfileGap[];
  /** Email đã xác minh chưa (backend auth/email_flow.py). */
  email_verified?: boolean;
  /** Đã bật xác thực 2 lớp bằng ứng dụng Authenticator chưa (backend auth/mfa.py). */
  mfa_enabled?: boolean;
  /** Owner/admin phải kết nối GitHub cho workspace đang chọn (backend MeOut). */
  github_connect_required?: boolean;
  /** Đường dẫn ảnh đại diện kèm số phiên bản; null: chưa đặt. */
  avatar_url?: string | null;
}

export type ProfileGap = "workspace" | "name" | "terms";

const KEY_HINT = "ce.auth.hint";
const KEY_PLAN = "ce.auth.plan";
/** Khoá của chế độ demo và bản sao hồ sơ cũ; xoá khi mở trang. */
const LEGACY_KEYS = [
  "ce.auth.session",
  "ce.auth.users",
  "ce.auth.tokens",
  "ce.auth.sessions",
  "ce.auth.repoAccess",
  "ce.auth.tenantPlans",
] as const;

const CONTROL_CHAR_PATTERN = /[\u0000-\u001f\u007f]/;

function storageGet(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function storageSet(key: string, value: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // localStorage đầy hoặc bị chặn: bỏ qua, phiên vẫn nằm ở cookie.
  }
}

function storageRemove(key: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Bỏ qua lỗi storage bị chặn.
  }
}

LEGACY_KEYS.forEach(storageRemove);

/** Trình duyệt có thể còn cookie phiên (đã đăng nhập và chưa đăng xuất ở trình duyệt này). */
export function hasSessionHint(): boolean {
  return storageGet(KEY_HINT) === "1";
}

interface PlanPreference {
  plan: PlanId;
  cycle: BillingCycle;
}

function readPlanPreference(): PlanPreference {
  const fallback: PlanPreference = { plan: "pro", cycle: "monthly" };
  try {
    const parsed: unknown = JSON.parse(storageGet(KEY_PLAN) ?? "null");
    if (typeof parsed !== "object" || parsed === null) return fallback;
    const { plan, cycle } = parsed as Record<string, unknown>;
    const okPlan = plan === "starter" || plan === "pro" || plan === "teams" || plan === "enterprise";
    const okCycle = cycle === "monthly" || cycle === "annual";
    return okPlan && okCycle ? { plan, cycle } : fallback;
  } catch {
    return fallback;
  }
}

/** Chuẩn hóa đường dẫn ?returnTo= chống lỗi open-redirect. */
export function sanitizeReturnTo(
  returnTo: string | null | undefined,
  fallback = "/console",
): string {
  if (!returnTo || CONTROL_CHAR_PATTERN.test(returnTo)) return fallback;
  const trimmed = returnTo.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) {
    return fallback;
  }
  try {
    const parsed = new URL(trimmed, "https://ce.local");
    if (parsed.origin !== "https://ce.local" || parsed.pathname.startsWith("//")) {
      return fallback;
    }
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return fallback;
  }
}

interface AuthState {
  /** Phiên thật hiện tại; null khi chưa đăng nhập hoặc chưa hỏi xong máy chủ. */
  session: AuthSession | null;
  /** Gói chọn ở trang Bảng giá (mang sang trang đăng ký). */
  selectedPlan: PlanId;
  billingCycle: BillingCycle;
  setPlan: (plan: PlanId, cycle?: BillingCycle) => void;
  /** Nhận phiên thật từ backend (sau đăng nhập, đăng ký, OAuth, hoặc khi mở lại trang). */
  applyRemoteSession: (me: RemoteMe) => AuthSession;
  /** Bỏ ảnh đại diện khỏi phiên sau khi người dùng xoá ảnh. */
  clearAvatarUrl: () => void;
  /** Backend báo không còn phiên (401): xoá phiên trên trình duyệt, không gọi máy chủ. */
  clearRemoteSession: () => void;
  /** Đăng xuất: thu hồi phiên ở backend rồi xoá phiên trên trình duyệt. */
  logout: () => void;
}

const initialPlan = readPlanPreference();

export const useAuthStore = create<AuthState>((set, get) => ({
  session: null,
  selectedPlan: initialPlan.plan,
  billingCycle: initialPlan.cycle,

  setPlan: (plan, cycle) => {
    const nextCycle = cycle ?? get().billingCycle;
    storageSet(KEY_PLAN, JSON.stringify({ plan, cycle: nextCycle }));
    set({ selectedPlan: plan, billingCycle: nextCycle });
  },

  applyRemoteSession: (me) => {
    const session: AuthSession = {
      userId: me.id,
      email: me.email,
      name: me.name,
      role: isWorkspaceManager(me.role) ? "admin" : "developer",
      // Chưa có workspace: chuỗi rỗng; ProtectedRoute đưa người dùng tới /welcome để tạo.
      tenantId: me.tenant_id ?? "",
      tenantName: me.tenant_name ?? "",
      tenantSlug: me.tenant_slug ?? "",
      jobTitle: me.job_title ?? "",
      loggedInAt: get().session?.loggedInAt ?? new Date().toISOString(),
      source: "api",
      mfaEnabled: me.mfa_enabled ?? false,
      ...(me.onboarding ? { onboarding: me.onboarding } : {}),
      ...(me.role ? { workspaceRole: me.role } : {}),
      ...(me.email_verified !== undefined ? { emailVerified: me.email_verified } : {}),
      ...(me.avatar_url ? { avatarUrl: me.avatar_url } : {}),
    };
    const plan = (["starter", "pro", "teams", "enterprise"] as const).find((p) => p === me.plan);
    storageSet(KEY_HINT, "1");
    set({ session, ...(plan ? { selectedPlan: plan } : {}) });
    return session;
  },

  clearAvatarUrl: () => {
    const current = get().session;
    if (!current?.avatarUrl) return;
    const { avatarUrl: _removed, ...rest } = current;
    set({ session: rest });
  },

  clearRemoteSession: () => {
    storageRemove(KEY_HINT);
    set({ session: null });
  },

  logout: () => {
    if (typeof window !== "undefined") {
      // Thu hồi phiên và xoá cookie ở backend; lỗi mạng không chặn việc đăng xuất ở giao diện.
      void window.fetch("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    }
    get().clearRemoteSession();
  },
}));

// Đăng xuất ở một tab (cờ bị xoá) thì các tab khác bỏ phiên ngay, không tiếp tục hiển thị dữ
// liệu của phiên cũ. Đăng nhập ở tab khác không cần đồng bộ: cookie dùng chung, tab này nhận
// phiên ở lần gọi API kế tiếp.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if ((event.key === KEY_HINT || event.key === null) && !hasSessionHint()) {
      useAuthStore.setState({ session: null });
    }
  });
}

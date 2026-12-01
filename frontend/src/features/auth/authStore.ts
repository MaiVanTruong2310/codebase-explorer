import { create } from "zustand";
import { latestPriceVersion } from "../pricing/priceBook";
import { slugifyTenant, validateOtp } from "./validation";

export type PlanId = "starter" | "pro" | "teams" | "enterprise";
export type BillingCycle = "monthly" | "annual";
export type UserRole = "admin" | "developer";
export type McpTokenScope = "read:graph" | "read:impact" | "read:all";

export interface AuthSession {
  userId: string;
  email: string;
  name: string;
  role: UserRole;
  tenantId: string;
  tenantName: string;
  tenantSlug: string;
  jobTitle: string;
  remember: boolean;
  loggedInAt: string;
  /** "api": phiên thật do backend cấp (cookie HttpOnly); thiếu: phiên demo trên trình duyệt. */
  source?: "api";
  /** Bước hoàn tất hồ sơ còn thiếu (trang /welcome); thiếu khi không cần làm gì. */
  onboarding?: OnboardingStep;
  /**
   * Vai trò thật trong workspace đang chọn (chỉ phiên "api"). `role` ở trên là bản rút gọn
   * cho phần demo: owner/admin thành "admin", developer/read_only thành "developer".
   */
  workspaceRole?: WorkspaceRole;
  /** Phiên "api": email đã xác minh chưa. false thì console hiện nhắc xác minh. */
  emailVerified?: boolean;
  /** Phiên "api": đường dẫn ảnh đại diện; thiếu khi chưa đặt (hiện chữ cái đầu tên). */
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

export interface MockUser {
  id: string;
  email: string;
  password: string;
  name: string;
  role: UserRole;
  tenantId: string;
  tenantName: string;
  tenantSlug: string;
  jobTitle: string;
  mfaEnabled: boolean;
  recoveryCodes: string[];
  createdAt: string;
  /** false: admin đã vô hiệu hoá, không đăng nhập được. Thiếu trường nghĩa là đang hoạt động. */
  isActive?: boolean;
  /** true: tài khoản do admin tạo với mật khẩu tạm, phải đổi ở lần đăng nhập đầu. */
  mustChangePassword?: boolean;
}

/** Kết quả của thao tác quản trị thành viên. */
export type AdminResult = { ok: true } | { ok: false; error: string };

export interface MockMcpToken {
  id: string;
  name: string;
  prefix: string;
  scope: McpTokenScope;
  createdAt: string;
  lastUsedAt: string | null;
  /** Người tạo token; token là của cá nhân, người khác trong workspace không thấy. */
  ownerId?: string;
  tenantId?: string;
}

export interface MockDeviceSession {
  id: string;
  device: string;
  location: string;
  ip: string;
  lastActive: string;
  current: boolean;
  /** Chủ phiên; mỗi người chỉ thấy và thu hồi phiên của mình. */
  userId?: string;
}

export interface RegisterPayload {
  name: string;
  email: string;
  companyName: string;
  password: string;
  plan?: PlanId;
}

/** Gói của một workspace (tenant). Giữ số phiên bản giá lúc đăng ký để áp giá cũ. */
export interface TenantPlan {
  plan: PlanId;
  cycle: BillingCycle;
  priceVersion: number;
  since: string;
}

export type AuthResult =
  | { ok: true; session: AuthSession; mfaRequired?: boolean }
  | { ok: false; error: string };

const KEY_SESSION = "ce.auth.session";
const KEY_USERS = "ce.auth.users";
const KEY_TOKENS = "ce.auth.tokens";
const KEY_PLAN = "ce.auth.plan";
const KEY_SESSIONS = "ce.auth.sessions";
/** Quyền xem repo: userId -> danh sách id repo (id thật từ API). Admin xem mọi repo. */
const KEY_REPO_ACCESS = "ce.auth.repoAccess";
/** tenantId -> gói đang dùng. Trước đây gói là một giá trị chung cho mọi workspace. */
const KEY_TENANT_PLANS = "ce.auth.tenantPlans";
const SEEDED_TENANT_PLANS: Record<string, TenantPlan> = {
  "tenant-acme": {
    plan: "pro",
    cycle: "monthly",
    priceVersion: 1,
    since: "2026-01-15T08:00:00.000Z",
  },
};

const SEEDED_USERS: MockUser[] = [
  {
    id: "usr-admin-acme",
    email: "admin@acme.vn",
    password: "Demo@1234",
    name: "Nguyễn Minh Quản",
    role: "admin",
    tenantId: "tenant-acme",
    tenantName: "Acme Tech Vietnam",
    tenantSlug: "acme-tech",
    jobTitle: "Platform Engineering Lead",
    mfaEnabled: false,
    recoveryCodes: ["ACME-4821", "ACME-9034", "ACME-1178", "ACME-6542"],
    createdAt: "2026-01-15T08:00:00.000Z",
  },
  {
    id: "usr-dev-acme",
    email: "dev@acme.vn",
    password: "Demo@1234",
    name: "Trần Hải Đăng",
    role: "developer",
    tenantId: "tenant-acme",
    tenantName: "Acme Tech Vietnam",
    tenantSlug: "acme-tech",
    jobTitle: "Senior Python Engineer",
    mfaEnabled: false,
    recoveryCodes: ["DEVX-3109", "DEVX-7422", "DEVX-5580", "DEVX-8913"],
    createdAt: "2026-02-01T08:00:00.000Z",
  },
];

const SEEDED_TOKENS: MockMcpToken[] = [
  {
    id: "tok-claude-local",
    name: "Claude Code Workstation",
    prefix: "ce_mcp_live_8a3f92c1••••",
    scope: "read:graph",
    createdAt: "2026-03-10T09:30:00.000Z",
    lastUsedAt: "2026-11-16T14:20:00.000Z",
    ownerId: "usr-admin-acme",
    tenantId: "tenant-acme",
  },
];

const SEEDED_SESSIONS: MockDeviceSession[] = [
  {
    id: "sess-current",
    device: "Chrome trên Windows 11",
    location: "Hà Nội, VN",
    ip: "103.21.148.12",
    lastActive: "Đang hoạt động",
    current: true,
    userId: "usr-admin-acme",
  },
  {
    id: "sess-cli",
    device: "Claude Code MCP Client",
    location: "TP. Hồ Chí Minh, VN",
    ip: "14.232.164.88",
    lastActive: "2 giờ trước",
    current: false,
    userId: "usr-admin-acme",
  },
  {
    id: "sess-dev-current",
    device: "Firefox trên Ubuntu 24.04",
    location: "Đà Nẵng, VN",
    ip: "113.161.72.40",
    lastActive: "Đang hoạt động",
    current: true,
    userId: "usr-dev-acme",
  },
  {
    id: "sess-dev-laptop",
    device: "Chrome trên macOS",
    location: "Đà Nẵng, VN",
    ip: "113.161.72.41",
    lastActive: "Hôm qua",
    current: false,
    userId: "usr-dev-acme",
  },
];

const CONTROL_CHAR_PATTERN = /[\u0000-\u001f\u007f]/;

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isMockUser(value: unknown): value is MockUser {
  return (
    isPlainObject(value) &&
    typeof value.id === "string" &&
    typeof value.email === "string" &&
    typeof value.password === "string" &&
    typeof value.name === "string" &&
    (value.role === "admin" || value.role === "developer") &&
    typeof value.tenantId === "string" &&
    typeof value.tenantName === "string" &&
    typeof value.tenantSlug === "string"
  );
}

function isMockUserArray(value: unknown): value is MockUser[] {
  return Array.isArray(value) && value.every(isMockUser);
}

function isMockMcpToken(value: unknown): value is MockMcpToken {
  return (
    isPlainObject(value) &&
    typeof value.id === "string" &&
    typeof value.name === "string" &&
    typeof value.prefix === "string" &&
    (value.scope === "read:graph" || value.scope === "read:impact" || value.scope === "read:all")
  );
}

function isMockMcpTokenArray(value: unknown): value is MockMcpToken[] {
  return Array.isArray(value) && value.every(isMockMcpToken);
}

function isMockDeviceSession(value: unknown): value is MockDeviceSession {
  return (
    isPlainObject(value) &&
    typeof value.id === "string" &&
    typeof value.device === "string" &&
    typeof value.location === "string" &&
    typeof value.ip === "string" &&
    typeof value.lastActive === "string" &&
    typeof value.current === "boolean"
  );
}

function isMockDeviceSessionArray(value: unknown): value is MockDeviceSession[] {
  return Array.isArray(value) && value.every(isMockDeviceSession);
}

function isPlanPreference(value: unknown): value is PlanPreference {
  return (
    isPlainObject(value) &&
    (value.plan === "starter" ||
      value.plan === "pro" ||
      value.plan === "teams" ||
      value.plan === "enterprise") &&
    (value.cycle === "monthly" || value.cycle === "annual")
  );
}

function isAuthSessionOrNull(value: unknown): value is AuthSession | null {
  if (value === null) return true;
  return (
    isPlainObject(value) &&
    typeof value.userId === "string" &&
    typeof value.email === "string" &&
    typeof value.name === "string" &&
    (value.role === "admin" || value.role === "developer") &&
    typeof value.tenantId === "string" &&
    typeof value.tenantName === "string" &&
    typeof value.tenantSlug === "string" &&
    (value.source === undefined || value.source === "api") &&
    (value.onboarding === undefined ||
      value.onboarding === "workspace" ||
      value.onboarding === "profile")
  );
}

function readJson<T>(
  key: string,
  fallback: T,
  guard?: (value: unknown) => value is T,
): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed: unknown = JSON.parse(raw);
    if (guard) {
      return guard(parsed) ? parsed : fallback;
    }
    return parsed as T;
  } catch {
    return fallback;
  }
}

function writeJson<T>(key: string, value: T): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Bỏ qua lỗi localStorage đầy hoặc bị chặn
  }
}

function removeStorage(key: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Bỏ qua lỗi xóa storage
  }
}

function toSession(user: MockUser, remember: boolean): AuthSession {
  return {
    userId: user.id,
    email: user.email,
    name: user.name,
    role: user.role,
    tenantId: user.tenantId,
    tenantName: user.tenantName,
    tenantSlug: user.tenantSlug,
    jobTitle: user.jobTitle,
    remember,
    loggedInAt: new Date().toISOString(),
  };
}

function generateRandomHex(length: number): string {
  const chars = "0123456789abcdef";
  let result = "";
  for (let i = 0; i < length; i += 1) {
    result += chars[Math.floor(Math.random() * chars.length)];
  }
  return result;
}

function generateRecoveryCodes(): string[] {
  const blocks = ["CE26", "BYOK", "ASTX", "MCPV"];
  return blocks.map((prefix) => `${prefix}-${Math.floor(1000 + Math.random() * 9000)}`);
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

interface PlanPreference {
  plan: PlanId;
  cycle: BillingCycle;
}

interface AuthState {
  session: AuthSession | null;
  users: MockUser[];
  tokens: MockMcpToken[];
  selectedPlan: PlanId;
  billingCycle: BillingCycle;
  sessions: MockDeviceSession[];
  tenantPlans: Record<string, TenantPlan>;
  login: (email: string, password: string, remember?: boolean) => AuthResult;
  completeMfaLogin: (email: string, otp: string, remember?: boolean) => AuthResult;
  loginDemo: (role: UserRole) => AuthSession;
  register: (payload: RegisterPayload) => AuthResult;
  resetPassword: (email: string, newPassword: string) => { ok: true } | { ok: false; error: string };
  updateProfile: (
    patch: Partial<Pick<AuthSession, "name" | "jobTitle" | "tenantName">>,
  ) => void;
  changePassword: (
    current: string,
    next: string,
  ) => { ok: true } | { ok: false; error: string };
  toggleMfa: (enabled: boolean) => string[];
  /** true nếu `password` đúng với mật khẩu của người đang đăng nhập. */
  verifyPassword: (password: string) => boolean;
  createToken: (name: string, scope: McpTokenScope) => { token: MockMcpToken; secret: string };
  revokeToken: (id: string) => void;
  revokeSession: (id: string) => void;
  setPlan: (plan: PlanId, cycle?: BillingCycle) => void;
  logout: () => void;
  /** Nhận phiên thật từ backend (sau đăng nhập, đăng ký, OAuth, hoặc khi mở lại trang). */
  applyRemoteSession: (me: RemoteMe, remember?: boolean) => AuthSession;
  /** Bỏ ảnh đại diện khỏi phiên "api" sau khi người dùng xoá ảnh. */
  clearAvatarUrl: () => void;
  /** Backend báo không còn phiên thật: xoá phiên "api" trên trình duyệt (phiên demo giữ nguyên). */
  clearRemoteSession: () => void;
  /** userId -> id repo được xem (chỉ áp dụng cho developer). */
  repoAccess: Record<string, string[]>;
  /** Admin tạo tài khoản trong workspace của mình; trả mật khẩu tạm (hiện một lần). */
  inviteMember: (input: {
    name: string;
    email: string;
    role: UserRole;
    jobTitle?: string;
  }) => { ok: true; tempPassword: string } | { ok: false; error: string };
  setMemberRole: (userId: string, role: UserRole) => AdminResult;
  setMemberActive: (userId: string, active: boolean) => AdminResult;
  setRepoAccess: (userId: string, repoIds: string[]) => AdminResult;
  /** Đồng bộ phiên với hồ sơ người dùng (vai trò có thể vừa bị admin đổi). */
  refreshSession: () => void;
}

/** Người dùng đang đăng nhập, lấy từ danh sách (nguồn sự thật cho vai trò và trạng thái). */
export function currentUserOf(state: Pick<AuthState, "session" | "users">): MockUser | null {
  const id = state.session?.userId;
  return id ? (state.users.find((u) => u.id === id) ?? null) : null;
}

/** Người đang đăng nhập có xem được repo này không: admin xem mọi repo, developer cần được cấp. */
export function canViewRepo(
  state: Pick<AuthState, "session" | "users" | "repoAccess">,
  repoId: string,
): boolean {
  const user = currentUserOf(state);
  if (!user || user.isActive === false) return false;
  if (user.role === "admin") return true;
  return (state.repoAccess[user.id] ?? []).includes(repoId);
}

/**
 * Kiểm tra chung cho thao tác quản trị: người gọi là admin đang hoạt động và người bị tác
 * động thuộc cùng workspace. Trả kèm số admin đang hoạt động để áp quy tắc "còn ít nhất một".
 */
function adminGuard(
  state: Pick<AuthState, "session" | "users">,
  targetId: string,
): { ok: true; target: MockUser; activeAdmins: number } | { ok: false; error: string } {
  const admin = currentUserOf(state);
  if (!admin || admin.role !== "admin" || admin.isActive === false) {
    return { ok: false, error: "Chỉ admin mới thực hiện được thao tác này." };
  }
  const target = state.users.find((u) => u.id === targetId);
  if (!target || target.tenantId !== admin.tenantId) {
    return { ok: false, error: "Không tìm thấy thành viên trong workspace." };
  }
  const activeAdmins = state.users.filter(
    (u) => u.tenantId === admin.tenantId && u.role === "admin" && u.isActive !== false,
  ).length;
  return { ok: true, target, activeAdmins };
}

/** Mật khẩu tạm đạt đủ 4 điều kiện độ mạnh (hoa, thường, số, ký tự đặc biệt). */
function generateTempPassword(): string {
  return `Ce-${generateRandomHex(8)}A7!`;
}

const initialUsers = readJson<MockUser[]>(KEY_USERS, SEEDED_USERS, isMockUserArray);
if (typeof window !== "undefined" && !window.localStorage.getItem(KEY_USERS)) {
  writeJson(KEY_USERS, initialUsers);
}

// Dữ liệu lưu từ bản cũ chưa có chủ: token cũ coi là của admin mẫu; danh sách phiên cũ
// (dùng chung cho mọi người) được thay bằng phiên mẫu theo từng người.
const initialTokens = readJson<MockMcpToken[]>(
  KEY_TOKENS,
  SEEDED_TOKENS,
  isMockMcpTokenArray,
).map((t) => (t.ownerId ? t : { ...t, ownerId: "usr-admin-acme", tenantId: "tenant-acme" }));
const storedSessions = readJson<MockDeviceSession[]>(
  KEY_SESSIONS,
  SEEDED_SESSIONS,
  isMockDeviceSessionArray,
);
const initialSessions = storedSessions.some((s) => !s.userId) ? SEEDED_SESSIONS : storedSessions;
const initialRepoAccess = readJson<Record<string, string[]>>(
  KEY_REPO_ACCESS,
  {},
  (v): v is Record<string, string[]> =>
    isPlainObject(v) &&
    Object.values(v).every((ids) => Array.isArray(ids) && ids.every((x) => typeof x === "string")),
);
const initialPlanPref = readJson<PlanPreference>(
  KEY_PLAN,
  { plan: "pro", cycle: "monthly" },
  isPlanPreference,
);
const initialSession = readJson<AuthSession | null>(KEY_SESSION, null, isAuthSessionOrNull);
const initialTenantPlans = readJson<Record<string, TenantPlan>>(
  KEY_TENANT_PLANS,
  SEEDED_TENANT_PLANS,
  (v): v is Record<string, TenantPlan> =>
    isPlainObject(v) &&
    Object.values(v).every((t) => isPlainObject(t) && isPlanPreference(t)),
);

/** Gói của workspace trong phiên; workspace chưa có bản ghi thì dùng lựa chọn đã lưu. */
function planFieldsFor(
  plans: Record<string, TenantPlan>,
  tenantId: string,
): Partial<Pick<AuthState, "selectedPlan" | "billingCycle">> {
  const tp = plans[tenantId];
  return tp ? { selectedPlan: tp.plan, billingCycle: tp.cycle } : {};
}

/** Kho xác thực & không gian làm việc mô phỏng phía client (Zustand + localStorage). */
export const useAuthStore = create<AuthState>((set, get) => ({
  session: initialSession,
  users: initialUsers.length > 0 ? initialUsers : SEEDED_USERS,
  tokens: initialTokens,
  selectedPlan: initialPlanPref.plan,
  billingCycle: initialPlanPref.cycle,
  sessions: initialSessions,
  repoAccess: initialRepoAccess,
  tenantPlans: initialTenantPlans,
  ...(initialSession ? planFieldsFor(initialTenantPlans, initialSession.tenantId) : {}),

  login: (email, password, remember = true) => {
    const normalized = email.trim().toLowerCase();
    const user = get().users.find((u) => u.email.toLowerCase() === normalized);
    if (!user || user.password !== password) {
      return { ok: false, error: "Email hoặc mật khẩu không chính xác." };
    }
    if (user.isActive === false) {
      return { ok: false, error: "Tài khoản đã bị vô hiệu hoá. Liên hệ admin của workspace." };
    }

    const session = toSession(user, remember);
    if (user.mfaEnabled) {
      return { ok: true, session, mfaRequired: true };
    }

    writeJson(KEY_SESSION, session);
    set({ session, ...planFieldsFor(get().tenantPlans, session.tenantId) });
    return { ok: true, session, mfaRequired: false };
  },

  completeMfaLogin: (email, otp, remember = true) => {
    const otpErr = validateOtp(otp);
    if (otpErr) {
      return { ok: false, error: otpErr };
    }
    const normalized = email.trim().toLowerCase();
    const user = get().users.find((u) => u.email.toLowerCase() === normalized);
    if (!user) {
      return { ok: false, error: "Không tìm thấy phiên đăng nhập tương ứng." };
    }
    if (user.isActive === false) {
      return { ok: false, error: "Tài khoản đã bị vô hiệu hoá. Liên hệ admin của workspace." };
    }
    const session = toSession(user, remember);
    writeJson(KEY_SESSION, session);
    set({ session, ...planFieldsFor(get().tenantPlans, session.tenantId) });
    return { ok: true, session, mfaRequired: false };
  },

  loginDemo: (role) => {
    const targetEmail = role === "admin" ? "admin@acme.vn" : "dev@acme.vn";
    const users = get().users;
    let user = users.find((u) => u.email.toLowerCase() === targetEmail);
    if (!user) {
      const seed = SEEDED_USERS.find((u) => u.role === role) ?? SEEDED_USERS[0];
      user = seed;
      const nextUsers = [...users, seed];
      writeJson(KEY_USERS, nextUsers);
      set({ users: nextUsers });
    }
    const session = toSession(user, true);
    writeJson(KEY_SESSION, session);
    set({ session, ...planFieldsFor(get().tenantPlans, session.tenantId) });
    return session;
  },

  register: (payload) => {
    const normalizedEmail = payload.email.trim().toLowerCase();
    const exists = get().users.some((u) => u.email.toLowerCase() === normalizedEmail);
    if (exists) {
      return {
        ok: false,
        error: "Email này đã được đăng ký trong hệ thống. Vui lòng đăng nhập.",
      };
    }

    // Hai công ty trùng tên không được dùng chung tenant: slug thêm hậu tố, tenantId duy nhất.
    const baseSlug = slugifyTenant(payload.companyName) || "workspace";
    const takenSlugs = new Set(get().users.map((u) => u.tenantSlug));
    let slug = baseSlug;
    for (let n = 2; takenSlugs.has(slug); n += 1) slug = `${baseSlug}-${n}`;
    const newUser: MockUser = {
      id: `usr-${Date.now()}`,
      email: normalizedEmail,
      password: payload.password,
      name: payload.name.trim(),
      role: "admin",
      tenantId: `tenant-${slug}-${Date.now().toString(36)}`,
      tenantName: payload.companyName.trim(),
      tenantSlug: slug,
      jobTitle: "Workspace Admin",
      mfaEnabled: false,
      recoveryCodes: generateRecoveryCodes(),
      createdAt: new Date().toISOString(),
    };

    const nextUsers = [...get().users, newUser];
    const session = toSession(newUser, true);
    const nextPlan = payload.plan ?? get().selectedPlan;

    writeJson(KEY_USERS, nextUsers);
    writeJson(KEY_SESSION, session);
    const tenantPlans = {
      ...get().tenantPlans,
      [newUser.tenantId]: {
        plan: nextPlan,
        cycle: get().billingCycle,
        priceVersion: latestPriceVersion().version,
        since: newUser.createdAt,
      },
    };
    writeJson(KEY_PLAN, { plan: nextPlan, cycle: get().billingCycle });
    writeJson(KEY_TENANT_PLANS, tenantPlans);

    set({
      users: nextUsers,
      session,
      selectedPlan: nextPlan,
      tenantPlans,
    });

    return { ok: true, session };
  },

  resetPassword: (email, newPassword) => {
    const normalized = email.trim().toLowerCase();
    const users = get().users;
    const idx = users.findIndex((u) => u.email.toLowerCase() === normalized);
    if (idx < 0) {
      return { ok: false, error: "Không tìm thấy tài khoản tương ứng với email này." };
    }

    const nextUsers = users.map((u, i) =>
      i === idx ? { ...u, password: newPassword } : u,
    );
    writeJson(KEY_USERS, nextUsers);
    set({ users: nextUsers });
    return { ok: true };
  },

  updateProfile: (patch) => {
    const current = get().session;
    if (!current) return;

    const cleanPatch = {
      name: patch.name !== undefined ? patch.name.trim() : current.name,
      jobTitle: patch.jobTitle !== undefined ? patch.jobTitle.trim() : current.jobTitle,
      tenantName: patch.tenantName !== undefined ? patch.tenantName.trim() : current.tenantName,
    };

    const nextSession: AuthSession = { ...current, ...cleanPatch };
    // Tên và chức danh là của cá nhân; tên workspace thuộc tenant nên đổi cho mọi thành viên.
    const nextUsers = get().users.map((u) => {
      if (u.id === current.userId) return { ...u, ...cleanPatch };
      if (u.tenantId === current.tenantId) return { ...u, tenantName: cleanPatch.tenantName };
      return u;
    });

    writeJson(KEY_SESSION, nextSession);
    writeJson(KEY_USERS, nextUsers);
    set({ session: nextSession, users: nextUsers });
  },

  changePassword: (currentPassword, nextPassword) => {
    const current = get().session;
    if (!current) {
      return { ok: false, error: "Phiên đăng nhập đã hết hạn." };
    }

    const user = get().users.find((u) => u.id === current.userId);
    if (!user) {
      return { ok: false, error: "Không tìm thấy hồ sơ người dùng." };
    }
    if (user.password !== currentPassword) {
      return { ok: false, error: "Mật khẩu hiện tại không đúng." };
    }

    const nextUsers = get().users.map((u) =>
      u.id === current.userId ? { ...u, password: nextPassword, mustChangePassword: false } : u,
    );
    writeJson(KEY_USERS, nextUsers);
    set({ users: nextUsers });
    return { ok: true };
  },

  verifyPassword: (password) => {
    const current = get().session;
    if (!current) return false;
    return get().users.some((u) => u.id === current.userId && u.password === password);
  },

  toggleMfa: (enabled) => {
    const current = get().session;
    if (!current) return [];

    const codes = enabled ? generateRecoveryCodes() : [];
    const nextUsers = get().users.map((u) =>
      u.id === current.userId ? { ...u, mfaEnabled: enabled, recoveryCodes: codes } : u,
    );
    writeJson(KEY_USERS, nextUsers);
    set({ users: nextUsers });
    return codes;
  },

  createToken: (name, scope) => {
    const secret = `ce_mcp_live_${generateRandomHex(24)}`;
    const token: MockMcpToken = {
      id: `tok-${Date.now()}`,
      name: name.trim(),
      prefix: `${secret.slice(0, 18)}••••`,
      scope,
      createdAt: new Date().toISOString(),
      lastUsedAt: null,
      ownerId: get().session?.userId,
      tenantId: get().session?.tenantId,
    };
    const nextTokens = [token, ...get().tokens];
    writeJson(KEY_TOKENS, nextTokens);
    set({ tokens: nextTokens });
    return { token, secret };
  },

  revokeToken: (id) => {
    const nextTokens = get().tokens.filter((t) => t.id !== id);
    writeJson(KEY_TOKENS, nextTokens);
    set({ tokens: nextTokens });
  },

  revokeSession: (id) => {
    const target = get().sessions.find((s) => s.id === id);
    const nextSessions = get().sessions.filter((s) => s.id !== id);
    writeJson(KEY_SESSIONS, nextSessions);
    set({ sessions: nextSessions });
    if (target?.current) {
      get().logout();
    }
  },

  setPlan: (plan, cycle) => {
    const current = get().session;
    if (current && current.role !== "admin") return;
    const nextCycle = cycle ?? get().billingCycle;
    writeJson(KEY_PLAN, { plan, cycle: nextCycle });
    if (!current) {
      set({ selectedPlan: plan, billingCycle: nextCycle });
      return;
    }
    // Giữ phiên bản giá cũ nếu gói và chu kỳ không đổi; đổi gói thì áp giá mới nhất.
    const prev = get().tenantPlans[current.tenantId];
    const unchanged = prev && prev.plan === plan && prev.cycle === nextCycle;
    const tenantPlans = {
      ...get().tenantPlans,
      [current.tenantId]: unchanged
        ? prev
        : {
            plan,
            cycle: nextCycle,
            priceVersion: latestPriceVersion().version,
            since: new Date().toISOString(),
          },
    };
    writeJson(KEY_TENANT_PLANS, tenantPlans);
    set({ selectedPlan: plan, billingCycle: nextCycle, tenantPlans });
  },

  logout: () => {
    if (get().session?.source === "api" && typeof window !== "undefined") {
      // Thu hồi phiên và xoá cookie ở backend; lỗi mạng không chặn việc đăng xuất ở giao diện.
      void window.fetch("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    }
    removeStorage(KEY_SESSION);
    set({ session: null });
  },

  clearAvatarUrl: () => {
    const current = get().session;
    if (!current?.avatarUrl) return;
    const { avatarUrl: _removed, ...rest } = current;
    writeJson(KEY_SESSION, rest);
    set({ session: rest });
  },

  applyRemoteSession: (me, remember = true) => {
    const role: UserRole = isWorkspaceManager(me.role) ? "admin" : "developer";
    const existing = get().users.find((u) => u.id === me.id);
    const user: MockUser = {
      ...(existing ?? { mfaEnabled: false, recoveryCodes: [], createdAt: new Date().toISOString() }),
      id: me.id,
      email: me.email,
      // Mật khẩu thật chỉ nằm ở backend (băm argon2id); bản ghi trên trình duyệt không giữ.
      password: "",
      name: me.name,
      role,
      // Chưa có workspace: chuỗi rỗng; ProtectedRoute đưa người dùng tới /welcome để tạo.
      tenantId: me.tenant_id ?? "",
      tenantName: me.tenant_name ?? "",
      tenantSlug: me.tenant_slug ?? "",
      jobTitle: me.job_title ?? "",
      isActive: true,
      // Trạng thái MFA thật từ backend; mã khôi phục không bao giờ lưu trên trình duyệt.
      mfaEnabled: me.mfa_enabled ?? false,
      recoveryCodes: [],
    };
    const users = existing
      ? get().users.map((u) => (u.id === me.id ? user : u))
      : [...get().users, user];
    const session: AuthSession = {
      ...toSession(user, remember),
      source: "api",
      ...(me.onboarding ? { onboarding: me.onboarding } : {}),
      ...(me.role ? { workspaceRole: me.role } : {}),
      ...(me.email_verified !== undefined ? { emailVerified: me.email_verified } : {}),
      ...(me.avatar_url ? { avatarUrl: me.avatar_url } : {}),
    };
    const plan = (["starter", "pro", "teams", "enterprise"] as const).find((p) => p === me.plan);
    writeJson(KEY_USERS, users);
    writeJson(KEY_SESSION, session);
    set({ users, session, ...(plan ? { selectedPlan: plan } : {}) });
    return session;
  },

  clearRemoteSession: () => {
    if (get().session?.source !== "api") return;
    removeStorage(KEY_SESSION);
    set({ session: null });
  },

  inviteMember: ({ name, email, role, jobTitle }) => {
    const admin = currentUserOf(get());
    if (!admin || admin.role !== "admin" || admin.isActive === false) {
      return { ok: false, error: "Chỉ admin mới tạo được tài khoản." };
    }
    const normalized = email.trim().toLowerCase();
    if (get().users.some((u) => u.email.toLowerCase() === normalized)) {
      return { ok: false, error: "Email này đã có tài khoản." };
    }
    const tempPassword = generateTempPassword();
    const member: MockUser = {
      id: `usr-${Date.now()}-${generateRandomHex(4)}`,
      email: normalized,
      password: tempPassword,
      name: name.trim(),
      role,
      tenantId: admin.tenantId,
      tenantName: admin.tenantName,
      tenantSlug: admin.tenantSlug,
      jobTitle: jobTitle?.trim() || (role === "admin" ? "Workspace Admin" : "Developer"),
      mfaEnabled: false,
      recoveryCodes: [],
      createdAt: new Date().toISOString(),
      isActive: true,
      mustChangePassword: true,
    };
    const nextUsers = [...get().users, member];
    writeJson(KEY_USERS, nextUsers);
    set({ users: nextUsers });
    return { ok: true, tempPassword };
  },

  setMemberRole: (userId, role) => {
    const guard = adminGuard(get(), userId);
    if (!guard.ok) return guard;
    const { target, activeAdmins } = guard;
    if (target.role === role) return { ok: true };
    // Luôn còn ít nhất một admin đang hoạt động.
    if (target.role === "admin" && target.isActive !== false && activeAdmins <= 1) {
      return {
        ok: false,
        error: "Workspace cần ít nhất một admin. Hãy nâng quyền người khác trước.",
      };
    }
    const nextUsers = get().users.map((u) => (u.id === userId ? { ...u, role } : u));
    writeJson(KEY_USERS, nextUsers);
    set({ users: nextUsers });
    get().refreshSession();
    return { ok: true };
  },

  setMemberActive: (userId, active) => {
    const guard = adminGuard(get(), userId);
    if (!guard.ok) return guard;
    const { target, activeAdmins } = guard;
    if (!active && target.id === get().session?.userId) {
      return { ok: false, error: "Không thể tự vô hiệu hoá tài khoản của mình." };
    }
    if (!active && target.role === "admin" && target.isActive !== false && activeAdmins <= 1) {
      return { ok: false, error: "Workspace cần ít nhất một admin đang hoạt động." };
    }
    const nextUsers = get().users.map((u) => (u.id === userId ? { ...u, isActive: active } : u));
    writeJson(KEY_USERS, nextUsers);
    if (!active) {
      // Vô hiệu hoá có hiệu lực ngay: thu hồi mọi phiên và token của người đó.
      const nextTokens = get().tokens.filter((t) => t.ownerId !== userId);
      const nextSessions = get().sessions.filter((x) => x.userId !== userId);
      writeJson(KEY_TOKENS, nextTokens);
      writeJson(KEY_SESSIONS, nextSessions);
      set({ users: nextUsers, tokens: nextTokens, sessions: nextSessions });
    } else {
      set({ users: nextUsers });
    }
    return { ok: true };
  },

  setRepoAccess: (userId, repoIds) => {
    const guard = adminGuard(get(), userId);
    if (!guard.ok) return guard;
    const unique = Array.from(new Set(repoIds));
    const nextAccess = { ...get().repoAccess, [userId]: unique };
    writeJson(KEY_REPO_ACCESS, nextAccess);
    set({ repoAccess: nextAccess });
    return { ok: true };
  },

  refreshSession: () => {
    const current = get().session;
    if (!current) return;
    const user = currentUserOf(get());
    if (!user || user.isActive === false) {
      get().logout();
      return;
    }
    if (user.role !== current.role || user.tenantName !== current.tenantName) {
      const next: AuthSession = { ...current, role: user.role, tenantName: user.tenantName };
      writeJson(KEY_SESSION, next);
      set({ session: next });
    }
  },
}));

// Đồng bộ phiên giữa các tab: đăng xuất (hoặc đăng nhập tài khoản khác) ở một tab thì các tab
// còn lại cập nhật ngay, để console đang mở không tiếp tục hiển thị dữ liệu của phiên cũ.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === KEY_USERS || event.key === KEY_REPO_ACCESS) {
      useAuthStore.setState({
        users: readJson<MockUser[]>(KEY_USERS, useAuthStore.getState().users, isMockUserArray),
        repoAccess: readJson<Record<string, string[]>>(KEY_REPO_ACCESS, {}),
      });
      useAuthStore.getState().refreshSession();
      return;
    }
    if (event.key !== KEY_SESSION && event.key !== null) return;
    const next = readJson<AuthSession | null>(KEY_SESSION, null, isAuthSessionOrNull);
    useAuthStore.setState({ session: next });
  });
}

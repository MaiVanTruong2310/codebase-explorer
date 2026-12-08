import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { redirectIfMaintenance } from "../maintenance/maintenance";
import { type RemoteMe, type WorkspaceRole, hasSessionHint, useAuthStore } from "./authStore";

/** Lời mời không trao được owner (backend store.models.INVITE_ROLES). */
export type InviteRole = Exclude<WorkspaceRole, "owner">;

/** GET /api/workspaces (khớp `WorkspaceOut`). */
export interface RemoteWorkspace {
  id: string;
  name: string;
  slug: string;
  plan: string;
  role: WorkspaceRole;
  current: boolean;
}

/** Thành viên của workspace (khớp `UserOut`): role/is_active là của workspace này. */
export interface RemoteMember {
  id: string;
  email: string;
  name: string;
  job_title: string | null;
  role: WorkspaceRole;
  is_active: boolean;
  has_password: boolean;
  github_login: string | null;
  created_at: string;
  last_login_at: string | null;
  joined_at: string | null;
  /** Email đã được chứng minh thuộc về người này (backend auth/email_flow.py). */
  email_verified: boolean;
  /** managed: tài khoản do công ty Enterprise cấp, khoá vào một công ty. */
  account_kind?: "personal" | "managed";
  /** Chưa đổi mật khẩu tạm (chờ kích hoạt); `temp_password_expires_at` là hạn của nó. */
  pending_activation?: boolean;
  temp_password_expires_at?: string | null;
}

export type RepoRole = "viewer" | "maintainer";

/** Một quyền xem repo cấp cho một người (khớp `RepoAccessOut`, GET /repos/{id}/access). */
export interface RepoAccessGrant {
  user_id: string;
  role: RepoRole;
  /** manual: owner/admin cấp tay; nguồn khác do hệ thống đồng bộ, không sửa ở giao diện. */
  source: string;
  created_at: string;
}

/** Chính sách bảo mật của công ty (khớp `PolicyOut`, backend api/routers/admin_access.py). */
export interface CompanyPolicy {
  require_mfa: boolean;
  /** null: theo mặc định hệ thống. */
  session_max_hours: number | null;
  members_without_mfa: number;
  contract_state: "active" | "expiring" | "grace" | "expired";
  contract_ends_at: string | null;
  contract_locks_at: string | null;
}

/** Domain email của công ty; bản ghi TXT chỉ có khi chưa xác minh. */
export interface CompanyDomain {
  domain: string;
  verified: boolean;
  verified_by: string | null;
  txt_name: string | null;
  txt_value: string | null;
  accounts: number;
}

/** Nhóm thành viên (Enterprise); khớp `GroupOut` của backend api/routers/admin_access.py. */
export interface AccessGroup {
  id: string;
  name: string;
  description: string;
  created_at: string;
  member_ids: string[];
  repos: { repo_id: string; role: RepoRole }[];
}

export interface AccessMatrix {
  repos: { id: string; name: string; access_mode: string }[];
  members: {
    id: string;
    email: string;
    name: string;
    role: string;
    is_active: boolean;
    groups: string[];
  }[];
  cells: { user_id: string; repo_id: string; access: RepoRole; via: string[] }[];
  note: string;
}

/** Tài khoản vừa cấp kèm mật khẩu tạm; mật khẩu chỉ trả đúng một lần. */
export interface MemberCredential {
  user: RemoteMember;
  temp_password: string;
  expires_at: string;
}

export interface MemberCreateInput {
  email: string;
  name?: string;
  job_title?: string;
  role: InviteRole;
  ttl_hours?: number;
}

export interface MemberBulkRow {
  email: string;
  ok: boolean;
  error: string | null;
  credential: MemberCredential | null;
}

/** Loại sự kiện của nhật ký hoạt động (khớp backend auth/audit.py::AuditAction). */
export type AuditAction =
  | "workspace.created"
  | "workspace.renamed"
  | "workspace.plan_changed"
  | "workspace.plan_expired"
  | "workspace.policy_changed"
  | "domain.added"
  | "domain.verified"
  | "domain.removed"
  | "domain.account_reclaimed"
  | "billing.plan_requested"
  | "billing.plan_request_cancelled"
  | "billing.plan_request_approved"
  | "billing.plan_request_rejected"
  | "member.role_changed"
  | "member.deactivated"
  | "member.reactivated"
  | "member.removed"
  | "member.left"
  | "member.login_ips_viewed"
  | "member.account_created"
  | "member.temp_password_issued"
  | "group.created"
  | "group.updated"
  | "group.deleted"
  | "group.member_added"
  | "group.member_removed"
  | "group.repo_granted"
  | "group.repo_revoked"
  | "audit.exported"
  | "platform.tenant_provisioned"
  | "platform.contract_updated"
  | "platform.owner_reissued"
  | "invite.created"
  | "invite.revoked"
  | "invite.accepted"
  | "repo.added"
  | "repo.rescanned"
  | "repo.deleted"
  | "repo.access_mode_changed"
  | "repo.access_granted"
  | "repo.access_revoked"
  | "github.connected"
  | "github.disconnected"
  | "account.password_changed"
  | "account.password_reset"
  | "account.reclaimed"
  | "account.mfa_enabled"
  | "account.mfa_disabled"
  | "account.mfa_recovery_used"
  | "account.mfa_recovery_regenerated"
  | "account.mfa_challenge_locked"
  | "account.mfa_device_changed"
  | "account.mcp_token_revoked"
  | "member.mfa_reset";

/**
 * Cách tài khoản thấy IP của chính mình (khớp `IpView`, backend auth/login_ips.py):
 * full / hidden là tài khoản cá nhân đang hiện / ẩn; masked là tài khoản thuộc workspace
 * công ty, chỉ thấy phần đuôi IP.
 */
export type IpView = "full" | "hidden" | "masked";

/** Một phiên của chính mình (khớp `SessionOut`); ip đã được backend che theo `IpView`. */
export interface RemoteSession {
  id: string;
  user_agent: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  current: boolean;
  ip: string | null;
  login_ip: string | null;
}

/** GET/PUT /api/me/login-ips (khớp `LoginIpsOut`). */
export interface LoginIps {
  view: IpView;
  can_toggle: boolean;
  retention_days: number;
  sessions: RemoteSession[];
}

/** IP một thành viên dùng trong workspace công ty (khớp `MemberIpOut`). */
export interface MemberIp {
  ip: string;
  first_seen_at: string;
  last_seen_at: string;
  user_agent: string | null;
  session_active: boolean;
}

/** GET /api/admin/login-ips (khớp `WorkspaceLoginIpsOut`). */
export interface WorkspaceLoginIps {
  retention_days: number;
  hidden_owners: number;
  members: {
    user: AuditUser;
    role: WorkspaceRole;
    is_active: boolean;
    items: MemberIp[];
  }[];
}

/** Người trong một sự kiện (khớp `AuditUserOut`); null khi tài khoản đã bị xoá. */
export interface AuditUser {
  id: string;
  email: string;
  name: string;
}

/** Một dòng nhật ký (khớp `AuditEventOut`). */
export interface AuditEvent {
  id: string;
  action: AuditAction;
  created_at: string;
  actor: AuditUser | null;
  target: AuditUser | null;
  details: Record<string, unknown>;
  ip: string | null;
}

/** GET /api/admin/audit (khớp `AuditPage`). */
export interface AuditPage {
  items: AuditEvent[];
  next_before: string | null;
}

/** Loại thông báo trong chuông (khớp backend notifications/service.py::NotificationKind). */
export type NotificationKind =
  | "member.role_changed"
  | "member.deactivated"
  | "member.reactivated"
  | "member.removed"
  | "repo.access_granted"
  | "invite.accepted"
  | "billing.plan_request_approved"
  | "billing.plan_request_rejected"
  | "workspace.plan_expired"
  | "account.password_changed"
  | "account.password_reset"
  | "account.mfa_enabled"
  | "account.mfa_disabled"
  | "account.mfa_recovery_used";

/** Một thông báo (khớp `NotificationOut`). `kind` có thể là loại mới mà bản frontend này chưa biết. */
export interface AppNotification {
  id: string;
  kind: NotificationKind | (string & {});
  created_at: string;
  read_at: string | null;
  tenant_id: string | null;
  tenant_name: string | null;
  params: Record<string, unknown>;
}

/** GET /api/me/notifications (khớp `NotificationPage`). */
export interface NotificationPage {
  items: AppNotification[];
  next_before: string | null;
  unread_count: number;
}

export interface RemoteInvite {
  id: string;
  email: string;
  name: string;
  role: InviteRole;
  status: "pending" | "accepted" | "revoked" | "expired";
  created_at: string;
  expires_at: string;
  invited_by: string | null;
}

export interface InvitePreview {
  email: string;
  name: string;
  role: InviteRole;
  tenant_name: string;
  /** Gói của workspace (starter, pro, teams, enterprise). */
  plan: string;
  expires_at: string;
  has_account: boolean;
}

/**
 * Đăng nhập thật qua backend (docs/design/auth-and-access.md): phiên nằm trong cookie HttpOnly
 * do API đặt; trình duyệt chỉ giữ bản sao hồ sơ trong authStore (session.source = "api").
 */

export type OAuthProvider = "github" | "google";

/** POST /api/auth/login khi tài khoản bật xác thực 2 lớp (khớp `MfaRequiredOut`). */
export interface MfaRequired {
  mfa_required: true;
  /** Số giây còn lại để nhập mã. */
  expires_in: number;
}

export function isMfaRequired(value: RemoteMe | MfaRequired): value is MfaRequired {
  return "mfa_required" in value && value.mfa_required === true;
}

/** GET /api/me/mfa (khớp `MfaStatusOut`). */
export interface MfaStatus {
  enabled: boolean;
  enabled_at: string | null;
  recovery_codes_left: number;
  /** Máy chủ đã cấu hình khoá mã hoá; false thì không bật được MFA. */
  available: boolean;
}

/** POST /api/me/mfa/setup (khớp `MfaSetupOut`): chỉ trả một lần. */
export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
  /** Ảnh QR dạng data:image/svg+xml. */
  qr_svg: string;
  expires_at: string;
}

/** Một kết nối MCP đang uỷ quyền (khớp `McpGrantOut`, backend api/auth_schemas.py). */
export interface McpGrant {
  family_id: string;
  client_name: string | null;
  workspace_id: string;
  workspace_name: string;
  scope: string;
  created_at: string;
  last_used_at: string | null;
  expires_at: string;
}

/** Mã bước 2: đúng một trong hai (khớp `MfaVerifyIn`). */
export type MfaProof = { code: string } | { recovery_code: string };

export interface AuthProviders {
  password: boolean;
  github: boolean;
  google: boolean;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body instanceof Blob) headers["Content-Type"] = init.body.type;
  else if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { ...init, headers, credentials: "same-origin" });
  if (!res.ok) {
    let detail = res.statusText;
    let code: string | undefined;
    try {
      const body = (await res.json()) as { detail?: unknown; code?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) {
        detail = body.detail.map((x: { msg?: string }) => x.msg ?? "").join("; ");
      }
      if (typeof body.code === "string") code = body.code;
    } catch {
      // body không phải JSON: giữ statusText
    }
    redirectIfMaintenance(res.status, code);
    throw new ApiError(res.status, detail, code);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

/** Khoá cache danh sách kết nối MCP. Đổi/đặt lại mật khẩu, bật hoặc đổi thiết bị MFA làm
 * backend thu hồi mọi kết nối, nên các chỗ đó phải invalidate khoá này. */
export const MCP_GRANTS_KEY = ["me", "mcp-tokens"] as const;

export const authApi = {
  me: () => call<RemoteMe>("/me"),
  providers: () => call<AuthProviders>("/auth/providers"),
  /** Tài khoản bật MFA thì trả `MfaRequired` thay vì hồ sơ: gọi tiếp `verifyMfa`. */
  login: (email: string, password: string, remember: boolean) =>
    call<RemoteMe | MfaRequired>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, remember }),
    }),

  // --- Xác thực 2 lớp (backend api/routers/mfa.py) ---
  verifyMfa: (proof: MfaProof) =>
    call<RemoteMe>("/auth/mfa/verify", { method: "POST", body: JSON.stringify(proof) }),
  mfaStatus: () => call<MfaStatus>("/me/mfa"),
  mfaSetup: (password: string | null) =>
    call<MfaSetup>("/me/mfa/setup", { method: "POST", body: JSON.stringify({ password }) }),
  mfaEnable: (code: string) =>
    call<{ codes: string[] }>("/me/mfa/enable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  mfaDisable: (proof: MfaProof, password: string | null) =>
    call<void>("/me/mfa/disable", {
      method: "POST",
      body: JSON.stringify({ ...proof, password }),
    }),
  mfaRegenerateCodes: (code: string) =>
    call<{ codes: string[] }>("/me/mfa/recovery-codes", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  /** Đổi thiết bị: MFA vẫn bật, secret cũ còn dùng được tới khi xác nhận mã mới. */
  mfaChangeStart: (proof: MfaProof, password: string | null) =>
    call<MfaSetup>("/me/mfa/change", {
      method: "POST",
      body: JSON.stringify({ ...proof, password }),
    }),
  mfaChangeConfirm: (code: string) =>
    call<{ codes: string[] }>("/me/mfa/change/confirm", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  // --- Kết nối MCP (Claude...) đang được uỷ quyền, backend api/routers/me.py ---
  mcpGrants: () => call<McpGrant[]>("/me/mcp-tokens"),
  revokeMcpGrant: (familyId: string) =>
    call<void>(`/me/mcp-tokens/${encodeURIComponent(familyId)}`, { method: "DELETE" }),
  register: (input: {
    companyName: string;
    name: string;
    email: string;
    password: string;
    acceptTerms: boolean;
  }) =>
    call<RemoteMe>("/auth/register", {
      method: "POST",
      body: JSON.stringify({
        company_name: input.companyName,
        name: input.name,
        email: input.email,
        password: input.password,
        accept_terms: input.acceptTerms,
      }),
    }),
  // --- Workspace (backend api/routers/workspaces.py) ---
  workspaces: () => call<RemoteWorkspace[]>("/workspaces"),
  createWorkspace: (name: string) =>
    call<RemoteMe>("/workspaces", { method: "POST", body: JSON.stringify({ name }) }),
  switchWorkspace: (id: string) =>
    call<RemoteMe>(`/workspaces/${encodeURIComponent(id)}/switch`, { method: "POST" }),
  renameWorkspace: (name: string) =>
    call<RemoteMe>("/workspace", { method: "PATCH", body: JSON.stringify({ name }) }),
  leaveWorkspace: () => call<RemoteMe>("/workspace/leave", { method: "POST" }),
  deleteWorkspace: (confirmName: string) =>
    call<void>("/workspace", {
      method: "DELETE",
      body: JSON.stringify({ confirm_name: confirmName }),
    }),

  // --- Thành viên và lời mời (owner/admin, backend api/routers/admin_users.py) ---
  members: () => call<RemoteMember[]>("/admin/users"),
  updateMember: (id: string, patch: { role?: WorkspaceRole; is_active?: boolean }) =>
    call<RemoteMember>(`/admin/users/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  removeMember: (id: string) =>
    call<void>(`/admin/users/${encodeURIComponent(id)}`, { method: "DELETE" }),
  /** Workspace Enterprise: cấp tài khoản cho nhân viên (thay cho lời mời). */
  createManagedMember: (input: MemberCreateInput) =>
    call<MemberCredential>("/admin/members", { method: "POST", body: JSON.stringify(input) }),
  createManagedMembers: (members: MemberCreateInput[]) =>
    call<{ results: MemberBulkRow[] }>("/admin/members/bulk", {
      method: "POST",
      body: JSON.stringify({ members }),
    }),
  // --- Nhóm và ma trận quyền repo (Enterprise) ---
  groups: () => call<AccessGroup[]>("/admin/groups"),
  createGroup: (input: { name: string; description?: string }) =>
    call<AccessGroup>("/admin/groups", { method: "POST", body: JSON.stringify(input) }),
  deleteGroup: (id: string) =>
    call<void>(`/admin/groups/${encodeURIComponent(id)}`, { method: "DELETE" }),
  addGroupMember: (groupId: string, userId: string) =>
    call<void>(`/admin/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(userId)}`, {
      method: "PUT",
    }),
  removeGroupMember: (groupId: string, userId: string) =>
    call<void>(`/admin/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(userId)}`, {
      method: "DELETE",
    }),
  grantGroupRepo: (groupId: string, repoId: string, role: RepoRole) =>
    call<AccessGroup>(`/admin/groups/${encodeURIComponent(groupId)}/repos/${encodeURIComponent(repoId)}`, {
      method: "PUT",
      body: JSON.stringify({ role }),
    }),
  revokeGroupRepo: (groupId: string, repoId: string) =>
    call<void>(`/admin/groups/${encodeURIComponent(groupId)}/repos/${encodeURIComponent(repoId)}`, {
      method: "DELETE",
    }),
  accessMatrix: () => call<AccessMatrix>("/admin/access-matrix"),
  lockdownRepos: () => call<{ changed: number }>("/admin/access/lockdown", { method: "POST" }),
  /** Gỡ MFA của nhân viên mất thiết bị (tài khoản do công ty cấp). */
  resetMemberMfa: (id: string) =>
    call<void>(`/admin/users/${encodeURIComponent(id)}/mfa/reset`, { method: "POST" }),
  reissueMemberPassword: (id: string) =>
    call<MemberCredential>(`/admin/users/${encodeURIComponent(id)}/temp-password`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  // --- Quyền xem từng repo (owner/admin, backend api/routers/repos.py) ---
  setRepoAccessMode: (repoId: string, mode: "tenant" | "manual") =>
    call<unknown>(`/repos/${encodeURIComponent(repoId)}`, {
      method: "PATCH",
      body: JSON.stringify({ access_mode: mode }),
    }),
  repoAccess: (repoId: string) =>
    call<RepoAccessGrant[]>(`/repos/${encodeURIComponent(repoId)}/access`),
  grantRepoAccess: (repoId: string, userId: string, role: RepoRole = "viewer") =>
    call<RepoAccessGrant>(
      `/repos/${encodeURIComponent(repoId)}/access/${encodeURIComponent(userId)}`,
      { method: "PUT", body: JSON.stringify({ role }) },
    ),
  revokeRepoAccess: (repoId: string, userId: string) =>
    call<void>(`/repos/${encodeURIComponent(repoId)}/access/${encodeURIComponent(userId)}`, {
      method: "DELETE",
    }),
  invites: () => call<RemoteInvite[]>("/admin/invites"),
  createInvite: (input: { email: string; role: InviteRole; name?: string }) =>
    call<RemoteInvite & { link: string; email_sent: boolean }>("/admin/invites", {
      method: "POST",
      body: JSON.stringify({ email: input.email, role: input.role, name: input.name ?? "" }),
    }),
  revokeInvite: (id: string) =>
    call<void>(`/admin/invites/${encodeURIComponent(id)}`, { method: "DELETE" }),
  /** IP thành viên trong workspace công ty; mỗi lần gọi được ghi vào nhật ký hoạt động. */
  memberLoginIps: () => call<WorkspaceLoginIps>("/admin/login-ips"),

  // --- IP đăng nhập của chính mình (backend api/routers/me.py) ---
  loginIps: () => call<LoginIps>("/me/login-ips"),
  setLoginIpsVisible: (show: boolean) =>
    call<LoginIps>("/me/login-ips", { method: "PUT", body: JSON.stringify({ show }) }),
  revokeSession: (id: string) =>
    call<void>(`/me/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }),
  audit: (input: { before?: string | null; action?: AuditAction | null; limit?: number } = {}) => {
    const q = new URLSearchParams();
    if (input.before) q.set("before", input.before);
    if (input.action) q.set("action", input.action);
    if (input.limit) q.set("limit", String(input.limit));
    const qs = q.toString();
    return call<AuditPage>(`/admin/audit${qs ? `?${qs}` : ""}`);
  },

  // --- Thông báo của chính mình (backend api/routers/notifications.py) ---
  notifications: (input: { before?: string | null; limit?: number } = {}) => {
    const q = new URLSearchParams();
    if (input.before) q.set("before", input.before);
    if (input.limit) q.set("limit", String(input.limit));
    const qs = q.toString();
    return call<NotificationPage>(`/me/notifications${qs ? `?${qs}` : ""}`);
  },
  unreadNotifications: () => call<{ unread_count: number }>("/me/notifications/unread-count"),
  readNotification: (id: string) =>
    call<void>(`/me/notifications/${encodeURIComponent(id)}/read`, { method: "POST" }),
  readAllNotifications: () =>
    call<{ unread_count: number }>("/me/notifications/read-all", { method: "POST" }),
  deleteNotification: (id: string) =>
    call<void>(`/me/notifications/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // --- Xác minh email, quên / đặt lại mật khẩu (backend auth/email_flow.py) ---
  verifyEmail: (token: string) =>
    call<{ email: string }>("/auth/email/verify", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  resendVerification: () =>
    call<{ sent: boolean }>("/me/email/verification", { method: "POST" }),
  forgotPassword: (email: string) =>
    call<{ accepted: boolean }>("/auth/password/forgot", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  /** Sửa họ tên và chức danh của chính mình (PATCH /me); trả hồ sơ mới. */
  updateProfile: (patch: { name?: string; job_title?: string | null }) =>
    call<RemoteMe>("/me", { method: "PATCH", body: JSON.stringify(patch) }),
  /** Đổi mật khẩu của chính mình (cũng là cách thoát trạng thái mật khẩu tạm). */
  changePassword: (currentPassword: string, newPassword: string) =>
    call<void>("/me/password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  /** Cờ do backend tính, ngoài hồ sơ lưu ở trình duyệt (xem ConsoleLayout). */
  meFlags: () =>
    call<{
      must_change_password?: boolean;
      account_kind?: "personal" | "managed";
      contract_state?: "active" | "expiring" | "grace" | "expired" | null;
      contract_ends_at?: string | null;
      mfa_setup_required?: boolean;
    }>("/me"),
  // --- Chính sách bảo mật và domain công ty (Enterprise) ---
  policy: () => call<CompanyPolicy>("/admin/policy"),
  setPolicy: (input: { require_mfa: boolean; session_max_hours: number | null }) =>
    call<CompanyPolicy>("/admin/policy", { method: "PUT", body: JSON.stringify(input) }),
  domains: () => call<CompanyDomain[]>("/admin/domains"),
  addDomain: (domain: string) =>
    call<CompanyDomain>("/admin/domains", { method: "POST", body: JSON.stringify({ domain }) }),
  verifyDomain: (domain: string) =>
    call<CompanyDomain>(`/admin/domains/${encodeURIComponent(domain)}/verify`, { method: "POST" }),
  removeDomain: (domain: string) =>
    call<void>(`/admin/domains/${encodeURIComponent(domain)}`, { method: "DELETE" }),
  resetPassword: (token: string, password: string) =>
    call<void>("/auth/password/reset", {
      method: "POST",
      body: JSON.stringify({ token, password }),
    }),

  // --- Nhận lời mời (trang /invite/:token) ---
  previewInvite: (token: string) =>
    call<InvitePreview>(`/invites/${encodeURIComponent(token)}`),
  acceptInvite: (
    token: string,
    input: { name?: string; password: string; acceptTerms: boolean },
  ) =>
    call<RemoteMe>(`/invites/${encodeURIComponent(token)}/accept`, {
      method: "POST",
      body: JSON.stringify({
        name: input.name || undefined,
        password: input.password,
        accept_terms: input.acceptTerms,
      }),
    }),
  joinInvite: (token: string) =>
    call<RemoteMe>(`/invites/${encodeURIComponent(token)}/join`, { method: "POST" }),

  /** Đặt ảnh đại diện: gửi bytes thô của ảnh (PNG/JPEG/WebP, tối đa 256 KB). */
  uploadAvatar: (image: Blob) => call<RemoteMe>("/me/avatar", { method: "PUT", body: image }),
  deleteAvatar: () => call<RemoteMe>("/me/avatar", { method: "DELETE" }),

  /** Hoàn tất hồ sơ sau lần đăng nhập đầu bằng GitHub/Google (backend auth/onboarding.py). */
  completeOnboarding: (input: {
    name: string;
    jobTitle: string;
    companyName: string | null;
    acceptTerms: boolean;
  }) =>
    call<RemoteMe>("/me/onboarding", {
      method: "POST",
      body: JSON.stringify({
        name: input.name,
        job_title: input.jobTitle || null,
        company_name: input.companyName,
        accept_terms: input.acceptTerms,
      }),
    }),
};

/** Đường dẫn bắt đầu đăng nhập OAuth; trình duyệt chuyển hẳn sang trang của nhà cung cấp. */
export function oauthStartUrl(
  provider: OAuthProvider,
  mode: "login" | "link" = "login",
  invite?: string,
): string {
  const query = new URLSearchParams({ mode });
  // Token lời mời đi qua cookie state của backend; email đã xác minh phải trùng lời mời.
  if (invite && mode === "login") query.set("invite", invite);
  return `/api/auth/${provider}/start?${query.toString()}`;
}

/** Thông điệp cho lỗi API thường gặp ở trang thành viên và workspace. */
export function apiErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Bạn không có quyền làm thao tác này.";
    if (error.status >= 500) return "Máy chủ đang lỗi. Thử lại sau.";
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

const OAUTH_ERRORS: Record<string, string> = {
  email_exists:
    "Email này đã có tài khoản. Đăng nhập bằng mật khẩu, rồi liên kết trong phần cài đặt tài khoản.",
  account_disabled: "Tài khoản đã bị vô hiệu hoá. Liên hệ admin của workspace.",
  company_domain:
    "Email này thuộc domain của một công ty dùng gói Enterprise. "
    + "Liên hệ quản trị công ty để được cấp tài khoản.",
  managed_no_link:
    "Tài khoản do công ty cấp chỉ đăng nhập bằng email và mật khẩu, không dùng GitHub hay Google cá nhân.",
  invite_invalid: "Lời mời không còn hiệu lực.",
  invite_email_mismatch: "Email của tài khoản này không trùng email được mời.",
  invite_seat_limit:
    "Workspace đã dùng hết số thành viên của gói hiện tại. Liên hệ owner của workspace.",
  login_required: "Cần đăng nhập trước khi liên kết tài khoản.",
  already_linked: "Tài khoản đã liên kết một danh tính khác của nhà cung cấp này.",
  mfa_unavailable: "Máy chủ chưa cấu hình xác thực 2 lớp. Liên hệ quản trị hệ thống.",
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

/** Trang cần biết đã đăng nhập chưa: luôn hỏi máy chủ, kể cả khi trình duyệt không có cờ. */
const SESSION_PATH = /^\/(console|welcome|login|register|invite|profile|verify-email)(\/|$)/;

/** Lần mở trang này có cần hỏi máy chủ về phiên không. */
function shouldProbeSession(): boolean {
  if (typeof window === "undefined") return false;
  const fromOAuth = new URLSearchParams(window.location.search).has("login");
  return fromOAuth || hasSessionHint() || SESSION_PATH.test(window.location.pathname);
}

/**
 * Khi mở app: hỏi backend phiên hiện tại (GET /api/me). Cookie phiên là nguồn sự thật duy
 * nhất: còn hạn thì nạp hồ sơ vào bộ nhớ (kể cả sau khi quay về từ GitHub/Google); hết hạn
 * hoặc không có thì xoá phiên trên trình duyệt và trang cần đăng nhập chuyển về /login.
 *
 * Trang công khai chỉ hỏi khi trình duyệt có cờ `ce.auth.hint` (đã đăng nhập ở đây), để khách
 * xem trang giới thiệu không phát sinh request /api. Trang cần đăng nhập luôn hỏi, nên xoá
 * localStorage cũng không làm mất phiên còn hạn.
 */
export function useRemoteSessionSync(): boolean {
  // true trong lúc đang hỏi máy chủ về phiên: để App hiện màn chờ thay vì chớp trang đăng nhập.
  const [syncing, setSyncing] = useState(shouldProbeSession);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const fromOAuth = params.has("login");
    if (!shouldProbeSession()) return;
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
        if (me.auth === "session") store.applyRemoteSession(me);
        else store.clearRemoteSession();
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 401) {
          useAuthStore.getState().clearRemoteSession();
        }
      })
      .finally(() => setSyncing(false));
    // Máy chủ không trả lời thì không giữ màn chờ mãi.
    const giveUp = window.setTimeout(() => setSyncing(false), 8000);
    return () => window.clearTimeout(giveUp);
  }, []);
  return syncing;
}

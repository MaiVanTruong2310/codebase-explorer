import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useRouter, useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import {
  AvatarContent,
  AvatarFileError,
  type CropRect,
  getInitials,
  loadAvatarImage,
  renderAvatar,
} from "../../components/ui/Avatar";
import { AvatarCropDialog } from "../../components/ui/AvatarCropDialog";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { CodeBlock } from "../../components/ui/CodeBlock";
import {
  AlertTriangleIcon,
  ArrowRightIcon,
  BuildingIcon,
  CheckIcon,
  CopyIcon,
  CreditCardIcon,
  GitBranchIcon,
  InfoIcon,
  KeyIcon,
  LockIcon,
  LogOutIcon,
  MonitorIcon,
  MoonIcon,
  ShieldCheckIcon,
  SmartphoneIcon,
  SunIcon,
  UserIcon,
  UsersIcon,
} from "../../components/ui/Icons";
import { InputField, SelectField } from "../../components/ui/InputField";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { type FlakeStage, SnowflakeStage } from "../../components/ui/SnowflakeStage";
import { Tabs, type TabItem } from "../../components/ui/Tabs";
import { toast } from "../../components/ui/Toast";
import {
  type PlanId,
  WORKSPACE_ROLE_LABEL,
  isWorkspaceManager,
  useAuthStore,
} from "../../features/auth/authStore";
import { apiErrorMessage, authApi, authErrorMessage } from "../../features/auth/remoteAuth";
import { type ThemePreference, useThemeStore } from "../../features/auth/themeStore";
import { api } from "../../api/client";
import { formatDate, periodInfo } from "../../features/billing/planPeriod";
import { CONSOLE_PATHS } from "../../features/console/consolePaths";
import { TENANT_PLAN_KEY } from "../../features/plan/plan";
import {
  PLAN_LIMITS_NOTE,
  PLAN_SUMMARY,
  TECH_LIMITS,
} from "../../features/pricing/pricingData";
import {
  validateConfirmPassword,
  validateOtp,
  validatePassword,
  validateRequiredText,
} from "../../features/auth/validation";
import "../../styles/pages-auth.css";
import { PasswordStrengthMeter } from "../register/PasswordStrengthMeter";
import { LoginIpsCard } from "../../features/auth/LoginIpsCard";
import { MfaSettingsCard } from "../../features/auth/MfaSettingsCard";

/**
 * Trung tâm tài khoản (/profile, ProtectedRoute). Bốn tab:
 *   1. Hồ sơ cá nhân (tên, chức danh, giao diện)
 *   2. Bảo mật & MFA (đổi mật khẩu, bật/tắt MFA có xác minh, phiên đăng nhập của chính mình)
 *   3. MCP token cá nhân (sắp có: MCP server chưa phát hành)
 *   4. Workspace & gói dịch vụ (tên workspace, thành viên, gói, tích hợp; chỉ admin được sửa)
 *
 * Quy tắc nghiệp vụ theo backend/README.md: tài khoản do admin công ty tạo; admin cấp quyền
 * xem theo repo; gói dịch vụ, GitHub App và khóa KMS thuộc workspace và chỉ admin quản lý.
 * Mọi dữ liệu và thao tác đi qua backend (phiên cookie); trình duyệt không lưu bản sao.
 */

type ProfileTabId = "profile" | "security" | "tokens" | "billing";
type McpClientKind = "claude" | "cursor" | "curl";

const VALID_TABS: readonly ProfileTabId[] = ["profile", "security", "tokens", "billing"];

/** Token MCP chưa phát hành: cấu hình xem trước dùng chỗ giữ chỗ, không phải token thật. */
const TOKEN_PLACEHOLDER = "ce_mcp_live_<YOUR_TOKEN>";

function copyTextFallback(text: string): boolean {
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

async function copyToClipboard(text: string, label: string) {
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
      toast.success(`Đã sao chép ${label}`);
      return;
    }
  } catch {
    // fallback below
  }
  if (copyTextFallback(text)) {
    toast.success(`Đã sao chép ${label}`);
  } else {
    toast.warn("Không thể tự động sao chép", "Vui lòng chọn và sao chép thủ công.");
  }
}

function buildMcpSnippet(client: McpClientKind, tenantSlug: string, tokenSample: string): string {
  const endpoint = `https://mcp.codebase-explorer.local/t/${tenantSlug}/mcp`;
  if (client === "claude") {
    return JSON.stringify(
      {
        mcpServers: {
          "codebase-explorer": {
            type: "http",
            url: endpoint,
            headers: { Authorization: `Bearer ${tokenSample}` },
          },
        },
      },
      null,
      2,
    );
  }
  if (client === "cursor") {
    return JSON.stringify(
      {
        mcpServers: {
          "codebase-explorer": {
            url: endpoint,
            headers: { "X-Tenant-Slug": tenantSlug, Authorization: `Bearer ${tokenSample}` },
          },
        },
      },
      null,
      2,
    );
  }
  return `curl -sS -X POST "${endpoint}" \\\n  -H "Authorization: Bearer ${tokenSample}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"tool":"impact","node_id":"app/api.py::handle_checkout","depth":2}'`;
}

/** `embedded`: hiển thị bên trong console (không header/footer của trang giới thiệu). */
export function ProfilePage({ embedded = false }: { embedded?: boolean } = {}) {
  const { navigate } = useRouter();
  const [searchParams, setSearchParams] = useSearchParams();
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [cropImage, setCropImage] = useState<HTMLImageElement | null>(null);
  const avatarInputRef = useRef<HTMLInputElement>(null);

  const session = useAuthStore((s) => s.session);
  const selectedPlan = useAuthStore((s) => s.selectedPlan);
  // Gói, chu kỳ và kỳ hạn lấy từ máy chủ (billing/period.py).
  const tenantPlan = useQuery({ queryKey: TENANT_PLAN_KEY, queryFn: api.tenantPlan,
    enabled: session !== null && session.tenantId !== "", staleTime: 30_000 }).data;
  // Phiên đang mở ở các thiết bị (cùng nguồn với thẻ "Phiên đăng nhập và IP").
  const myLoginIps = useQuery({ queryKey: ["me", "login-ips"], queryFn: authApi.loginIps,
    enabled: session !== null, staleTime: 30_000 }).data;
  const flags = useQuery({ queryKey: ["me", "flags", session?.userId], queryFn: authApi.meFlags,
    enabled: session !== null }).data;
  const logout = useAuthStore((s) => s.logout);

  const theme = useThemeStore((s) => s.theme);
  const setTheme = useThemeStore((s) => s.setTheme);

  const rawTab = searchParams.get("tab") as ProfileTabId | null;
  const activeTab: ProfileTabId = rawTab && VALID_TABS.includes(rawTab) ? rawTab : "profile";

  // Tab 1: hồ sơ cá nhân
  const [nameInput, setNameInput] = useState(session?.name ?? "");
  const [jobTitleInput, setJobTitleInput] = useState(session?.jobTitle ?? "");
  const [profileErrors, setProfileErrors] = useState<{
    name?: string | null;
    jobTitle?: string | null;
  }>({});

  // Tab 4: tên workspace (chỉ admin)
  const [tenantNameInput, setTenantNameInput] = useState(session?.tenantName ?? "");
  const [tenantNameError, setTenantNameError] = useState<string | null>(null);

  useEffect(() => {
    if (!session) return;
    setNameInput(session.name);
    setJobTitleInput(session.jobTitle);
    setTenantNameInput(session.tenantName);
  }, [session?.userId, session?.name, session?.jobTitle, session?.tenantName]);

  // Tab 2: đổi mật khẩu
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwErrors, setPwErrors] = useState<{
    current?: string | null;
    next?: string | null;
    confirm?: string | null;
  }>({});

  const [mcpClient, setMcpClient] = useState<McpClientKind>("claude");

  if (!session) {
    return null;
  }

  const mfaEnabled = session.mfaEnabled;
  const isAdmin = isWorkspaceManager(session.workspaceRole);
  const planInfo = PLAN_SUMMARY[tenantPlan?.plan ?? selectedPlan];
  const period = periodInfo(tenantPlan);
  const cycleLabel =
    tenantPlan?.plan_cycle === "annual" ? "Theo năm"
      : tenantPlan?.plan_cycle ? "Theo tháng" : null;
  // Trang thanh toán chỉ dành cho owner (backend OwnerDep).
  const canBill = session.workspaceRole === "owner";
  const otherSessions = (myLoginIps?.sessions ?? []).filter((s) => !s.current);

  // Mức bảo vệ tài khoản: bông tuyết mọc theo số việc đã làm (MFA, không còn phiên lạ).
  const protectionChecks = [
    { label: "Bật xác thực 2 lớp", done: mfaEnabled },
    { label: "Không còn phiên ở thiết bị khác", done: myLoginIps !== undefined && otherSessions.length === 0 },
  ];
  const protectionDone = protectionChecks.filter((c) => c.done).length;
  const protectionStage = (2 + protectionDone) as FlakeStage;

  function handleTabChange(nextId: string) {
    const nextParams = new URLSearchParams(searchParams);
    if (nextId === "profile") {
      nextParams.delete("tab");
    } else {
      nextParams.set("tab", nextId);
    }
    setSearchParams(nextParams, { replace: true });
  }

  function handleLogout() {
    logout();
    toast.info("Đã đăng xuất khỏi phiên làm việc.");
    navigate("/");
  }

  /** Chọn file xong thì mở hộp thoại cắt; ảnh chỉ được gửi lên khi bấm Lưu. */
  async function handleAvatarFile(file: File | undefined) {
    if (!file || avatarBusy) return;
    try {
      setCropImage(await loadAvatarImage(file));
    } catch (err) {
      toast.error(err instanceof AvatarFileError ? err.message : authErrorMessage(err));
    } finally {
      if (avatarInputRef.current) avatarInputRef.current.value = "";
    }
  }

  async function handleAvatarCrop(crop: CropRect) {
    if (!cropImage || avatarBusy) return;
    setAvatarBusy(true);
    try {
      const image = await renderAvatar(cropImage, crop);
      const me = await authApi.uploadAvatar(image);
      useAuthStore.getState().applyRemoteSession(me);
      setCropImage(null);
      toast.success("Đã đổi ảnh đại diện.");
    } catch (err) {
      toast.error(err instanceof AvatarFileError ? err.message : authErrorMessage(err));
    } finally {
      setAvatarBusy(false);
    }
  }

  async function handleAvatarRemove() {
    if (avatarBusy) return;
    setAvatarBusy(true);
    try {
      const me = await authApi.deleteAvatar();
      const store = useAuthStore.getState();
      store.applyRemoteSession(me);
      // applyRemoteSession chỉ thêm avatarUrl khi có; xoá hẳn khỏi phiên khi đã gỡ ảnh.
      store.clearAvatarUrl();
      toast.success("Đã xoá ảnh đại diện.");
    } catch (err) {
      toast.error(authErrorMessage(err));
    } finally {
      setAvatarBusy(false);
    }
  }

  function handleProfileSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nameErr = validateRequiredText(nameInput, "Họ và tên", 2);
    const jobErr = validateRequiredText(jobTitleInput, "Chức danh", 2);
    if (nameErr || jobErr) {
      setProfileErrors({ name: nameErr, jobTitle: jobErr });
      return;
    }
    setProfileErrors({});
    // Lưu lên máy chủ rồi lấy hồ sơ mới về.
    setSaving(true);
    authApi
      .updateProfile({ name: nameInput.trim(), job_title: jobTitleInput.trim() || null })
      .then((me) => {
        useAuthStore.getState().applyRemoteSession(me);
        toast.success("Đã cập nhật hồ sơ.");
      })
      .catch((e: unknown) => toast.error("Không lưu được hồ sơ", apiErrorMessage(e)))
      .finally(() => setSaving(false));
  }

  function handleWorkspaceSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isAdmin) return;
    const err = validateRequiredText(tenantNameInput, "Tên workspace", 2);
    if (err) {
      setTenantNameError(err);
      return;
    }
    setTenantNameError(null);
    setSaving(true);
    authApi
      .renameWorkspace(tenantNameInput.trim())
      .then((me) => {
        useAuthStore.getState().applyRemoteSession(me);
        toast.success("Đã đổi tên workspace", "Mọi thành viên sẽ thấy tên mới.");
      })
      .catch((e: unknown) => toast.error("Không đổi được tên workspace", apiErrorMessage(e)))
      .finally(() => setSaving(false));
  }

  function handlePasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const currentErr = currentPassword ? null : "Vui lòng nhập mật khẩu hiện tại.";
    const nextErr = validatePassword(newPassword);
    const confirmErr = validateConfirmPassword(newPassword, confirmPassword);

    if (currentErr || nextErr || confirmErr) {
      setPwErrors({ current: currentErr, next: nextErr, confirm: confirmErr });
      return;
    }

    // Máy chủ kiểm tra mật khẩu hiện tại, đổi và đăng xuất các phiên khác.
    setSaving(true);
    authApi
      .changePassword(currentPassword, newPassword)
      .then(() => {
        setPwErrors({});
        setCurrentPassword("");
        setNewPassword("");
        setConfirmPassword("");
        toast.success("Đã đổi mật khẩu thành công.", "Các thiết bị khác đã bị đăng xuất.");
      })
      .catch((e: unknown) => {
        const message = apiErrorMessage(e);
        // Lỗi về mật khẩu hiện tại hiện ở ô hiện tại, còn lại (quá yếu, trùng...) ở ô mới.
        if (message.includes("hiện tại")) setPwErrors({ current: message });
        else setPwErrors({ next: message });
      })
      .finally(() => setSaving(false));
  }

  const tokenSampleForSnippet = TOKEN_PLACEHOLDER;

  const tabItems: TabItem[] = [
    {
      id: "profile",
      label: "Hồ sơ",
      content: (
        <div className="site-stack">
          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Thông tin cá nhân</CardTitle>
              <CardDescription>
                Tên và chức danh hiển thị với các thành viên khác trong workspace.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="site-stack" onSubmit={handleProfileSubmit} noValidate>
                <div className="ce-profile-form-grid">
                  <InputField
                    id="profile-name"
                    label="Họ và tên"
                    leftIcon={<UserIcon size={16} />}
                    value={nameInput}
                    error={profileErrors.name}
                    required
                    onChange={(e) => {
                      setNameInput(e.target.value);
                      if (profileErrors.name) setProfileErrors((p) => ({ ...p, name: null }));
                    }}
                  />

                  <InputField
                    id="profile-job"
                    label="Chức danh"
                    value={jobTitleInput}
                    error={profileErrors.jobTitle}
                    required
                    onChange={(e) => {
                      setJobTitleInput(e.target.value);
                      if (profileErrors.jobTitle) setProfileErrors((p) => ({ ...p, jobTitle: null }));
                    }}
                  />

                  <div className="ce-field">
                    <span className="ce-label">Email đăng nhập</span>
                    <div className="ce-profile-readonly-box">{session.email}</div>
                    <p className="ce-field-hint">Email do admin workspace quản lý, bạn không tự đổi.</p>
                  </div>

                  <div className="ce-field">
                    <span className="ce-label">Vai trò</span>
                    <div className="ce-profile-readonly-box">
                      {session.workspaceRole
                        ? `${WORKSPACE_ROLE_LABEL[session.workspaceRole]} trong ${session.tenantName}`
                        : "Chưa thuộc workspace nào"}
                    </div>
                    <p className="ce-field-hint">Vai trò do admin workspace cấp.</p>
                  </div>
                </div>

                <div>
                  <Button type="submit" variant="primary" size="md" loading={saving}>
                    Lưu thay đổi hồ sơ
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Giao diện</CardTitle>
              <CardDescription>Áp dụng ngay cho mọi trang, kể cả đồ thị trong Explorer.</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="ce-profile-theme-group" role="group" aria-label="Chọn giao diện">
                {(
                  [
                    { id: "dark", label: "Tối", icon: <MoonIcon size={15} /> },
                    { id: "light", label: "Sáng", icon: <SunIcon size={15} /> },
                    { id: "system", label: "Theo hệ thống", icon: <MonitorIcon size={15} /> },
                  ] as { id: ThemePreference; label: string; icon: JSX.Element }[]
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="ce-profile-theme-btn"
                    aria-pressed={theme === item.id}
                    onClick={() => {
                      setTheme(item.id);
                      toast.info(`Đã chuyển giao diện: ${item.label}`);
                    }}
                  >
                    {item.icon}
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>
              <p className="ce-text-muted-sm">
                Thêm Dracula, Nord, Solarized và xem trước tại{" "}
                <Link to={CONSOLE_PATHS.appearance}>Giao diện</Link>.
              </p>
            </CardContent>
          </Card>
        </div>
      ),
    },
    {
      id: "security",
      label: "Bảo mật & MFA",
      badge: (
        <Badge variant={mfaEnabled ? "success" : "warn"} size="sm">
          {mfaEnabled ? "MFA bật" : "MFA tắt"}
        </Badge>
      ),
      content: (
        <div className="site-stack">
          {flags?.must_change_password ? (
            <div className="ce-callout ce-callout--warn" role="alert">
              <AlertTriangleIcon size={17} />
              <span>
                Bạn đang dùng mật khẩu tạm do admin cấp. Hãy đổi mật khẩu trước khi dùng các phần
                khác của console.
              </span>
            </div>
          ) : null}
          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Đổi mật khẩu</CardTitle>
              <CardDescription>
                Mật khẩu mới cần đủ 4 điều kiện. Sau khi đổi, các thiết bị khác sẽ bị đăng xuất.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="site-stack" onSubmit={handlePasswordSubmit} noValidate>
                <InputField
                  id="profile-pw-current"
                  label="Mật khẩu hiện tại"
                  type="password"
                  autoComplete="current-password"
                  leftIcon={<LockIcon size={16} />}
                  value={currentPassword}
                  error={pwErrors.current}
                  onChange={(e) => {
                    setCurrentPassword(e.target.value);
                    if (pwErrors.current) setPwErrors((p) => ({ ...p, current: null }));
                  }}
                />

                <div className="site-stack site-stack--sm">
                  <InputField
                    id="profile-pw-next"
                    label="Mật khẩu mới"
                    type="password"
                    autoComplete="new-password"
                    leftIcon={<LockIcon size={16} />}
                    value={newPassword}
                    error={pwErrors.next}
                    onChange={(e) => {
                      setNewPassword(e.target.value);
                      if (pwErrors.next) setPwErrors((p) => ({ ...p, next: null }));
                    }}
                  />
                  <PasswordStrengthMeter password={newPassword} id="profile-pw-strength" />
                </div>

                <InputField
                  id="profile-pw-confirm"
                  label="Xác nhận mật khẩu mới"
                  type="password"
                  autoComplete="new-password"
                  leftIcon={<LockIcon size={16} />}
                  value={confirmPassword}
                  error={pwErrors.confirm}
                  onChange={(e) => {
                    setConfirmPassword(e.target.value);
                    if (pwErrors.confirm) setPwErrors((p) => ({ ...p, confirm: null }));
                  }}
                />

                <div>
                  <Button type="submit" variant="primary" size="md" loading={saving}>
                    Cập nhật mật khẩu
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          <LoginIpsCard />

          <MfaSettingsCard />
        </div>
      ),
    },
    {
      id: "tokens",
      label: "MCP token",
      badge: <PlannedTag label="Sắp có" />,
      content: (
        <div className="site-stack">
          <div className="ce-callout ce-callout--warn">
            <InfoIcon size={17} />
            <span>
              <PlannedTag label="MCP server sắp có" />{" "}
              Chưa tạo được token vì máy chủ MCP chưa phát hành. Khi có, token cá nhân của bạn
              sẽ được tạo và lưu ở máy chủ tại đây.
            </span>
          </div>

          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Cấu hình kết nối (xem trước)</CardTitle>
              <CardDescription>
                Cấu hình gắn sẵn workspace <code className="site-mono">@{session.tenantSlug}</code>,
                dùng được khi MCP server phát hành.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                <div className="site-cluster site-cluster--sm" role="group" aria-label="Chọn MCP Client">
                  {(
                    [
                      { id: "claude", label: "Claude Code" },
                      { id: "cursor", label: "Cursor" },
                      { id: "curl", label: "cURL" },
                    ] as { id: McpClientKind; label: string }[]
                  ).map((client) => (
                    <Button
                      key={client.id}
                      type="button"
                      size="sm"
                      aria-pressed={mcpClient === client.id}
                      variant={mcpClient === client.id ? "primary" : "secondary"}
                      onClick={() => setMcpClient(client.id)}
                    >
                      {client.label}
                    </Button>
                  ))}
                </div>

                <CodeBlock
                  language={mcpClient === "curl" ? "bash" : "json"}
                  filename={
                    mcpClient === "claude"
                      ? ".mcp.json"
                      : mcpClient === "cursor"
                        ? ".cursor/mcp.json"
                        : "mcp-impact-call.sh"
                  }
                  code={buildMcpSnippet(mcpClient, session.tenantSlug, tokenSampleForSnippet)}
                />
              </div>
            </CardContent>
          </Card>
        </div>
      ),
    },
    {
      id: "billing",
      label: "Workspace & gói dịch vụ",
      content: (
        <div className="site-stack">
          {!isAdmin ? (
            <div className="ce-callout ce-callout--info" role="status">
              <InfoIcon size={17} />
              <span>
                Bạn là <strong>Developer</strong>: xem được thông tin workspace, nhưng chỉ admin
                được đổi tên workspace, gói dịch vụ, thành viên và tích hợp.
              </span>
            </div>
          ) : null}

          <Card variant="default" padding="md">
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <BuildingIcon size={18} />
                <CardTitle>Workspace</CardTitle>
              </div>
              <CardDescription>Tên workspace hiển thị cho mọi thành viên.</CardDescription>
            </CardHeader>
            <CardContent>
              <form className="site-stack" onSubmit={handleWorkspaceSubmit} noValidate>
                <div className="ce-profile-form-grid">
                  <InputField
                    id="profile-tenant-name"
                    label="Tên workspace"
                    leftIcon={<BuildingIcon size={16} />}
                    value={tenantNameInput}
                    disabled={!isAdmin}
                    error={tenantNameError}
                    onChange={(e) => {
                      setTenantNameInput(e.target.value);
                      if (tenantNameError) setTenantNameError(null);
                    }}
                  />
                  <div className="ce-field">
                    <span className="ce-label">Địa chỉ workspace</span>
                    <div className="ce-profile-readonly-box">@{session.tenantSlug}</div>
                    <p className="ce-field-hint">Cố định sau khi tạo, dùng trong URL và cấu hình MCP.</p>
                  </div>
                </div>
                {isAdmin ? (
                  <div>
                    <Button type="submit" variant="secondary" size="md" loading={saving}>
                      Đổi tên workspace
                    </Button>
                  </div>
                ) : null}
              </form>
            </CardContent>
          </Card>

          <Card variant="default" padding="md">
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <UsersIcon size={18} />
                <CardTitle>Thành viên</CardTitle>
              </div>
              <CardDescription>
                Tài khoản do admin tạo; nhân viên không tự đăng ký vào workspace.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                {isAdmin ? (
                  <div className="ce-profile-planned-row">
                    <div>
                      <strong className="ce-text-sm">Mời thành viên và cấp quyền xem repo</strong>
                      <p className="ce-text-muted-sm">
                        Tạo tài khoản, đổi vai trò, vô hiệu hoá và chọn repo từng developer được
                        xem.
                      </p>
                    </div>
                    <ButtonLink to={CONSOLE_PATHS.members} variant="secondary" size="sm">
                      Quản lý thành viên
                    </ButtonLink>
                  </div>
                ) : (
                  <p className="ce-text-muted-sm">
                    Bạn chỉ xem được repo admin đã cấp. Cần thêm quyền? Liên hệ admin của
                    workspace.
                  </p>
                )}
              </div>
            </CardContent>
          </Card>

          <Card variant="default" padding="md">
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <CreditCardIcon size={18} />
                <CardTitle>Gói dịch vụ: {planInfo.name}</CardTitle>
                {cycleLabel ? <Badge variant="accent" size="sm">{cycleLabel}</Badge> : null}
                {period.state === "grace" ? (
                  <Badge variant="danger" size="sm">Đã hết hạn</Badge>
                ) : period.state === "expiring" ? (
                  <Badge variant="warn" size="sm">Sắp hết hạn</Badge>
                ) : null}
              </div>
              <CardDescription>
                {planInfo.analysis} Hỗ trợ: {planInfo.support}. Gói áp dụng cho cả workspace.{" "}
                {PLAN_LIMITS_NOTE}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                <div className="ce-profile-kms-grid">
                  <div className="ce-field">
                    <span className="ce-label">Số repo</span>
                    <div className="ce-profile-readonly-box">{planInfo.repoLimit}</div>
                  </div>
                  <div className="ce-field">
                    <span className="ce-label">Giới hạn quét &amp; đọc</span>
                    <div className="ce-profile-readonly-box">
                      {planInfo.fileLimit} · đọc ≤ {TECH_LIMITS.maxCodeLines} dòng/lần
                    </div>
                  </div>
                  {tenantPlan?.plan_expires_at ? (
                    <>
                      <div className="ce-field">
                        <span className="ce-label">Ngày đăng ký gói</span>
                        <div className="ce-profile-readonly-box">
                          {formatDate(tenantPlan.plan_started_at)}
                        </div>
                      </div>
                      <div className="ce-field">
                        <span className="ce-label">Hết hạn</span>
                        <div className="ce-profile-readonly-box">
                          {formatDate(tenantPlan.plan_expires_at)}
                          {period.daysLeft !== null && period.daysLeft > 0
                            ? ` (còn ${period.daysLeft} ngày)`
                            : ` · gia hạn trước ${formatDate(tenantPlan.renew_by)}`}
                        </div>
                      </div>
                    </>
                  ) : null}
                </div>

                {canBill ? (
                  <div>
                    <ButtonLink
                      to={CONSOLE_PATHS.billing}
                      variant="primary"
                      size="md"
                      rightIcon={<ArrowRightIcon size={15} />}
                    >
                      {tenantPlan?.renewable ? "Gia hạn hoặc nâng gói" : "Nâng gói dịch vụ"}
                    </ButtonLink>
                  </div>
                ) : (
                  <p className="ce-text-muted-sm">
                    Muốn gia hạn hay đổi gói? Liên hệ owner của workspace.
                  </p>
                )}
              </div>
            </CardContent>
          </Card>

          <Card variant="default" padding="md">
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <CardTitle>Tích hợp</CardTitle>
                <PlannedTag />
              </div>
              <CardDescription>
                Thuộc workspace và chỉ admin cấu hình. Chưa có; mô tả dưới đây là
                thiết kế.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                <div className="ce-profile-planned-row">
                  <div>
                    <div className="ce-profile-item-title">
                      <GitBranchIcon size={16} />
                      <strong className="ce-text-sm">GitHub App</strong>
                    </div>
                    <p className="ce-text-muted-sm">
                      Cài GitHub App cho tổ chức, chọn repo và nhánh theo dõi; mỗi lần push sẽ quét
                      lại phần thay đổi. Hiện repo được quét thủ công.
                    </p>
                  </div>
                  <Button type="button" variant="secondary" size="sm" disabled>
                    Kết nối GitHub
                  </Button>
                </div>
                <div className="ce-profile-planned-row">
                  <div>
                    <div className="ce-profile-item-title">
                      <KeyIcon size={16} />
                      <strong className="ce-text-sm">AWS KMS BYOK</strong>
                    </div>
                    <p className="ce-text-muted-sm">
                      Admin nhập ARN khóa KMS của công ty, kèm điều kiện{" "}
                      <code className="site-mono">tenant_id={session.tenantId}</code>. Thu hồi khóa
                      làm ngay trên AWS của bạn; hệ thống phát hiện và chuyển sang{" "}
                      <code className="site-mono">key_revoked</code>.
                    </p>
                  </div>
                  <Link to="/docs/kms-byok" className="ce-link-accent">
                    Đọc thiết kế &rarr;
                  </Link>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      ),
    },
  ];

  const content = (
      <section className="site-section ce-profile-shell">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-profile-banner">
            <div className="ce-profile-identity">
              <div className="ce-profile-avatar-wrap">
                <div className="ce-profile-avatar" aria-hidden="true">
                  <AvatarContent name={session.name} src={session.avatarUrl} />
                </div>
                <div className="ce-profile-avatar-actions">
                    <input
                      ref={avatarInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      hidden
                      onChange={(e) => void handleAvatarFile(e.target.files?.[0])}
                    />
                    <button
                      type="button"
                      className="ce-link-accent-sm"
                      disabled={avatarBusy}
                      onClick={() => avatarInputRef.current?.click()}
                    >
                      Đổi ảnh
                    </button>
                    {session.avatarUrl ? (
                      <button
                        type="button"
                        className="ce-link-accent-sm"
                        disabled={avatarBusy}
                        onClick={() => void handleAvatarRemove()}
                      >
                        Xoá
                      </button>
                    ) : null}
                  </div>
                {cropImage ? (
                  <AvatarCropDialog
                    image={cropImage}
                    busy={avatarBusy}
                    onCancel={() => setCropImage(null)}
                    onConfirm={(crop) => void handleAvatarCrop(crop)}
                  />
                ) : null}
              </div>
              <div className="ce-profile-meta">
                <div className="site-cluster site-cluster--sm">
                  <Badge variant={isAdmin ? "accent" : "neutral"} size="sm">
                    {session.workspaceRole ? WORKSPACE_ROLE_LABEL[session.workspaceRole] : "—"}
                  </Badge>
                  <Badge variant="neutral" size="sm" mono>
                    @{session.tenantSlug}
                  </Badge>
                </div>
                <h1>{session.name}</h1>
                <p className="ce-profile-sub">
                  {session.email} &bull; {session.jobTitle} &bull; {session.tenantName}
                </p>
              </div>
            </div>

            <div className="ce-profile-protection" aria-label="Mức bảo vệ tài khoản">
              <SnowflakeStage stage={protectionStage} size={44} />
              <div className="ce-profile-protection-text">
                <strong>
                  Bảo vệ tài khoản {protectionDone}/{protectionChecks.length}
                </strong>
                <ul>
                  {protectionChecks.map((c) => (
                    <li key={c.label} data-done={c.done ? "true" : "false"}>
                      {c.done ? "✓" : "○"} {c.label}
                    </li>
                  ))}
                </ul>
                {protectionDone < protectionChecks.length ? (
                  <button
                    type="button"
                    className="ce-link-accent-sm ce-profile-protection-link"
                    onClick={() => handleTabChange("security")}
                  >
                    Hoàn thiện trong tab Bảo mật &rarr;
                  </button>
                ) : null}
              </div>
            </div>

            <div className="ce-profile-banner-actions">
              <ButtonLink
                to={CONSOLE_PATHS.repos}
                variant="primary"
                size="sm"
                rightIcon={<ArrowRightIcon size={15} />}
              >
                Mở Explorer
              </ButtonLink>
              <Button
                type="button"
                variant="danger"
                size="sm"
                leftIcon={<LogOutIcon size={15} />}
                onClick={handleLogout}
              >
                Đăng xuất
              </Button>
            </div>
          </div>

          <Tabs
            items={tabItems}
            value={activeTab}
            onValueChange={handleTabChange}
            ariaLabel="Danh mục quản lý tài khoản"
            variant="pill"
            className="ce-profile-tabs"
          />
        </div>
      </section>
  );

  return embedded ? content : <SiteLayout>{content}</SiteLayout>;
}

export default ProfilePage;

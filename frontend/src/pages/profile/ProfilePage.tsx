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
  type McpTokenScope,
  type MockDeviceSession,
  type MockMcpToken,
  type PlanId,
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
 * Toàn bộ dữ liệu ở đây là bản Beta lưu trên trình duyệt (authStore + localStorage).
 */

type ProfileTabId = "profile" | "security" | "tokens" | "billing";
type McpClientKind = "claude" | "cursor" | "curl";

const VALID_TABS: readonly ProfileTabId[] = ["profile", "security", "tokens", "billing"];

/** Mã OTP mô phỏng, chỉ cho tài khoản demo trên trình duyệt. Phiên thật dùng TOTP của backend
 * (MfaSettingsCard). */
const MOCK_MFA_CODE = "246810";


const ROLE_LABEL = { admin: "Admin", developer: "Developer" } as const;

function formatDateTime(iso: string): string {
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return iso;
  return new Date(parsed).toLocaleString("vi-VN");
}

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
  const users = useAuthStore((s) => s.users);
  const tokens = useAuthStore((s) => s.tokens);
  const sessions = useAuthStore((s) => s.sessions);
  const selectedPlan = useAuthStore((s) => s.selectedPlan);
  const billingCycle = useAuthStore((s) => s.billingCycle);
  // Phiên thật: gói, chu kỳ và kỳ hạn lấy từ máy chủ (billing/period.py), không lấy lựa chọn
  // lưu ở trình duyệt.
  const isRemote = session?.source === "api";
  const tenantPlan = useQuery({ queryKey: TENANT_PLAN_KEY, queryFn: api.tenantPlan,
    enabled: isRemote, staleTime: 30_000 }).data;
  const updateProfile = useAuthStore((s) => s.updateProfile);
  const changePassword = useAuthStore((s) => s.changePassword);
  const verifyPassword = useAuthStore((s) => s.verifyPassword);
  const toggleMfa = useAuthStore((s) => s.toggleMfa);
  const createToken = useAuthStore((s) => s.createToken);
  const revokeToken = useAuthStore((s) => s.revokeToken);
  const revokeSession = useAuthStore((s) => s.revokeSession);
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

  // Tab 2: MFA. Bật cần xác minh mã từ ứng dụng; tắt cần mật khẩu hiện tại.
  const [mfaStep, setMfaStep] = useState<"idle" | "setup" | "disable">("idle");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaPassword, setMfaPassword] = useState("");
  const [mfaError, setMfaError] = useState<string | null>(null);
  // Mã dự phòng chỉ hiện ngay sau khi tạo; không hiện lại mỗi lần mở trang.
  const [freshCodes, setFreshCodes] = useState<string[] | null>(null);

  // Tab 3: token (secret chỉ nằm trong state React, không lưu localStorage)
  const [tokenName, setTokenName] = useState("");
  const [tokenScope, setTokenScope] = useState<McpTokenScope>("read:graph");
  const [tokenNameError, setTokenNameError] = useState<string | null>(null);
  const [revealedSecret, setRevealedSecret] = useState<{
    token: MockMcpToken;
    secret: string;
  } | null>(null);
  const [mcpClient, setMcpClient] = useState<McpClientKind>("claude");

  if (!session) {
    return null;
  }

  const currentUser = users.find((u) => u.id === session.userId);
  const mfaEnabled = currentUser?.mfaEnabled ?? false;
  const isAdmin = session.role === "admin";
  const planInfo = PLAN_SUMMARY[tenantPlan?.plan ?? selectedPlan];
  const period = periodInfo(tenantPlan);
  const cycleLabel = isRemote
    ? tenantPlan?.plan_cycle === "annual" ? "Theo năm"
      : tenantPlan?.plan_cycle ? "Theo tháng" : null
    : billingCycle === "annual" ? "Theo năm (-20%)" : "Theo tháng";
  // Trang thanh toán chỉ dành cho owner (backend OwnerDep).
  const canBill = isRemote ? session.workspaceRole === "owner" : isAdmin;

  // Chỉ dữ liệu của chính người dùng / workspace hiện tại.
  const myTokens = tokens.filter((t) => t.ownerId === session.userId);
  const storedMySessions = sessions.filter((s) => s.userId === session.userId);
  const thisBrowser: MockDeviceSession = {
    id: "sess-this-browser",
    device: "Trình duyệt này",
    location: "—",
    ip: "—",
    lastActive: "Đang hoạt động",
    current: true,
    userId: session.userId,
  };
  const mySessions = storedMySessions.some((s) => s.current)
    ? storedMySessions
    : [thisBrowser, ...storedMySessions];
  const otherSessions = mySessions.filter((s) => !s.current);
  const members = users.filter((u) => u.tenantId === session.tenantId);

  // Mức bảo vệ tài khoản: bông tuyết mọc theo số việc đã làm (MFA, không còn phiên lạ).
  const protectionChecks = [
    { label: "Bật xác thực 2 lớp", done: mfaEnabled },
    { label: "Không còn phiên ở thiết bị khác", done: otherSessions.length === 0 },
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
      useAuthStore.getState().applyRemoteSession(me, session?.remember ?? true);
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
      store.applyRemoteSession(me, session?.remember ?? true);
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
    if (isRemote) {
      // Phiên thật: lưu lên máy chủ rồi lấy hồ sơ mới về, để tải lại trang không mất.
      setSaving(true);
      authApi
        .updateProfile({ name: nameInput.trim(), job_title: jobTitleInput.trim() || null })
        .then((me) => {
          useAuthStore.getState().applyRemoteSession(me, session?.remember ?? true);
          toast.success("Đã cập nhật hồ sơ.");
        })
        .catch((e: unknown) => toast.error("Không lưu được hồ sơ", apiErrorMessage(e)))
        .finally(() => setSaving(false));
      return;
    }
    updateProfile({ name: nameInput.trim(), jobTitle: jobTitleInput.trim() });
    toast.success("Đã cập nhật hồ sơ.");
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
    if (isRemote) {
      setSaving(true);
      authApi
        .renameWorkspace(tenantNameInput.trim())
        .then((me) => {
          useAuthStore.getState().applyRemoteSession(me, session?.remember ?? true);
          toast.success("Đã đổi tên workspace", "Mọi thành viên sẽ thấy tên mới.");
        })
        .catch((e: unknown) => toast.error("Không đổi được tên workspace", apiErrorMessage(e)))
        .finally(() => setSaving(false));
      return;
    }
    updateProfile({ tenantName: tenantNameInput.trim() });
    toast.success("Đã đổi tên workspace", "Mọi thành viên sẽ thấy tên mới.");
  }

  async function handlePasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const currentErr = currentPassword ? null : "Vui lòng nhập mật khẩu hiện tại.";
    const nextErr = validatePassword(newPassword);
    const confirmErr = validateConfirmPassword(newPassword, confirmPassword);

    if (currentErr || nextErr || confirmErr) {
      setPwErrors({ current: currentErr, next: nextErr, confirm: confirmErr });
      return;
    }

    if (isRemote) {
      // Phiên thật: máy chủ kiểm tra mật khẩu hiện tại, đổi và đăng xuất các phiên khác.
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
      return;
    }
    // Phiên demo: kho trên trình duyệt so và lưu bản băm (demoPassword.ts), không giữ mật khẩu rõ.
    setSaving(true);
    const res = await changePassword(currentPassword, newPassword).finally(() => setSaving(false));
    if (!res.ok) {
      setPwErrors({ current: res.error });
      return;
    }

    // Đổi mật khẩu thì đăng xuất mọi thiết bị khác, phòng khi mật khẩu cũ đã lộ.
    otherSessions.forEach((s) => revokeSession(s.id));
    setPwErrors({});
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    toast.success(
      "Đã đổi mật khẩu thành công.",
      otherSessions.length > 0
        ? `Đã đăng xuất ${otherSessions.length} thiết bị khác.`
        : undefined,
    );
  }

  function resetMfaForm() {
    setMfaStep("idle");
    setMfaCode("");
    setMfaPassword("");
    setMfaError(null);
  }

  function handleConfirmEnableMfa(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formatErr = validateOtp(mfaCode);
    if (formatErr) {
      setMfaError(formatErr);
      return;
    }
    if (mfaCode.trim() !== MOCK_MFA_CODE) {
      setMfaError("Mã không khớp với ứng dụng xác thực. Thử lại mã đang hiển thị.");
      return;
    }
    const codes = toggleMfa(true);
    setFreshCodes(codes);
    resetMfaForm();
    toast.success("Đã bật xác thực 2 lớp (MFA)", `Đã cấp ${codes.length} mã dự phòng.`);
  }

  async function handleConfirmDisableMfa(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!(await verifyPassword(mfaPassword))) {
      setMfaError("Mật khẩu hiện tại không đúng.");
      return;
    }
    toggleMfa(false);
    setFreshCodes(null);
    resetMfaForm();
    toast.info("Đã tắt xác thực 2 lớp (MFA)");
  }

  function handleRegenerateCodes() {
    const codes = toggleMfa(true);
    setFreshCodes(codes);
    toast.success("Đã tạo bộ mã dự phòng mới", "Các mã cũ không còn dùng được.");
  }

  function handleCreateToken(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const err = validateRequiredText(tokenName, "Tên token", 3);
    if (err) {
      setTokenNameError(err);
      document.getElementById("profile-token-name")?.focus();
      return;
    }
    setTokenNameError(null);
    const created = createToken(tokenName.trim(), tokenScope);
    setRevealedSecret(created);
    setTokenName("");
    toast.success("Đã tạo token mới", "Hãy sao chép ngay khóa bí mật, nó chỉ hiện một lần.");
  }

  const tokenSampleForSnippet =
    revealedSecret?.secret ?? myTokens[0]?.prefix ?? "ce_mcp_live_<YOUR_TOKEN>";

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
                      {ROLE_LABEL[session.role]} trong {session.tenantName}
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
          {currentUser?.mustChangePassword ? (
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

          {session.source === "api" ? <LoginIpsCard /> : null}

          {session.source === "api" ? (
            <MfaSettingsCard />
          ) : (
          <Card variant="default" padding="md">
            <CardHeader>
              <div className="site-cluster site-cluster--sm">
                <CardTitle>Xác thực 2 lớp (MFA)</CardTitle>
                <Badge variant={mfaEnabled ? "success" : "warn"} size="sm">
                  {mfaEnabled ? "Đang bật" : "Chưa bật"}
                </Badge>
              </div>
              <CardDescription>
                Khi bật, mỗi lần đăng nhập cần thêm mã 6 chữ số từ ứng dụng xác thực.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                {mfaStep === "idle" ? (
                  <div>
                    <Button
                      type="button"
                      variant={mfaEnabled ? "secondary" : "primary"}
                      size="md"
                      leftIcon={<ShieldCheckIcon size={16} />}
                      onClick={() => {
                        setMfaError(null);
                        setMfaStep(mfaEnabled ? "disable" : "setup");
                      }}
                    >
                      {mfaEnabled ? "Tắt xác thực MFA" : "Bật xác thực MFA"}
                    </Button>
                  </div>
                ) : null}

                {mfaStep === "setup" ? (
                  <form className="ce-profile-mfa-step" onSubmit={handleConfirmEnableMfa} noValidate>
                    <ol className="ce-profile-mfa-list">
                      <li>
                        Mở ứng dụng xác thực (Google Authenticator, 1Password…) và thêm tài khoản{" "}
                        <strong>{session.email}</strong>.
                      </li>
                      <li>
                        Nhập mã 6 chữ số ứng dụng đang hiện. Ứng dụng này được mô phỏng: mã là{" "}
                        <code className="site-mono">{MOCK_MFA_CODE}</code>.
                      </li>
                    </ol>
                    <InputField
                      id="profile-mfa-code"
                      label="Mã từ ứng dụng xác thực"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      maxLength={6}
                      placeholder="6 chữ số"
                      value={mfaCode}
                      error={mfaError}
                      onChange={(e) => {
                        setMfaCode(e.target.value.replace(/\D/g, "").slice(0, 6));
                        if (mfaError) setMfaError(null);
                      }}
                    />
                    <div className="site-cluster site-cluster--sm">
                      <Button type="submit" variant="primary" size="md">
                        Xác nhận và bật MFA
                      </Button>
                      <Button type="button" variant="ghost" size="md" onClick={resetMfaForm}>
                        Hủy
                      </Button>
                    </div>
                  </form>
                ) : null}

                {mfaStep === "disable" ? (
                  <form className="ce-profile-mfa-step" onSubmit={handleConfirmDisableMfa} noValidate>
                    <div className="ce-callout ce-callout--warn">
                      <AlertTriangleIcon size={17} />
                      <span>Tắt MFA làm tài khoản kém an toàn. Nhập mật khẩu để xác nhận.</span>
                    </div>
                    <InputField
                      id="profile-mfa-password"
                      label="Mật khẩu hiện tại"
                      type="password"
                      autoComplete="current-password"
                      leftIcon={<LockIcon size={16} />}
                      value={mfaPassword}
                      error={mfaError}
                      onChange={(e) => {
                        setMfaPassword(e.target.value);
                        if (mfaError) setMfaError(null);
                      }}
                    />
                    <div className="site-cluster site-cluster--sm">
                      <Button type="submit" variant="danger" size="md">
                        Xác nhận tắt MFA
                      </Button>
                      <Button type="button" variant="ghost" size="md" onClick={resetMfaForm}>
                        Hủy
                      </Button>
                    </div>
                  </form>
                ) : null}

                {mfaEnabled && freshCodes && freshCodes.length > 0 ? (
                  <div className="ce-profile-secret-box" role="status">
                    <div className="site-cluster site-cluster--sm">
                      <AlertTriangleIcon size={17} />
                      <strong>Mã dự phòng khôi phục: chỉ hiện một lần, hãy lưu lại ngay</strong>
                    </div>
                    <div className="ce-profile-recovery-grid">
                      {freshCodes.map((code) => (
                        <div key={code} className="ce-profile-code-chip">
                          {code}
                        </div>
                      ))}
                    </div>
                    <div className="site-cluster site-cluster--sm">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        leftIcon={<CopyIcon size={14} />}
                        onClick={() => void copyToClipboard(freshCodes.join("\n"), "mã dự phòng")}
                      >
                        Sao chép tất cả mã
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        leftIcon={<CheckIcon size={14} />}
                        onClick={() => setFreshCodes(null)}
                      >
                        Đã lưu — ẩn mã
                      </Button>
                    </div>
                  </div>
                ) : null}

                {mfaEnabled && !freshCodes && mfaStep === "idle" ? (
                  <div className="ce-auth-row-between">
                    <span className="ce-text-muted-sm">
                      Mã dự phòng khôi phục đã được cấp. Mất mã? Tạo bộ mới, bộ cũ sẽ hết hiệu lực.
                    </span>
                    <Button type="button" variant="ghost" size="sm" onClick={handleRegenerateCodes}>
                      Tạo bộ mã dự phòng mới
                    </Button>
                  </div>
                ) : null}
              </div>
            </CardContent>
          </Card>
          )}

          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Phiên đăng nhập của bạn</CardTitle>
              <CardDescription>
                Thu hồi phiên ở thiết bị bạn không nhận ra. Phiên hiện tại thì dùng nút Đăng xuất.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="ce-profile-list">
                {mySessions.map((sess) => (
                  <li key={sess.id} className="ce-profile-item">
                    <div className="ce-profile-item-main">
                      <div className="ce-profile-item-title">
                        <SmartphoneIcon size={15} />
                        <span>{sess.device}</span>
                        {sess.current ? (
                          <Badge variant="success" size="sm">
                            Phiên hiện tại
                          </Badge>
                        ) : null}
                      </div>
                      <div className="ce-profile-item-sub">
                        {sess.location} &bull; IP <span className="site-mono">{sess.ip}</span> &bull;{" "}
                        {formatDateTime(sess.lastActive)}
                      </div>
                    </div>

                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={sess.current}
                      onClick={() => {
                        if (sess.current) return;
                        revokeSession(sess.id);
                        toast.info(`Đã thu hồi phiên ${sess.device}.`);
                      }}
                    >
                      Thu hồi phiên
                    </Button>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>
      ),
    },
    {
      id: "tokens",
      label: "MCP token",
      badge: (
        <Badge variant="neutral" size="sm" mono>
          {myTokens.length}
        </Badge>
      ),
      content: (
        <div className="site-stack">
          <div className="ce-callout ce-callout--warn">
            <InfoIcon size={17} />
            <span>
              <PlannedTag label="MCP server sắp có" />{" "}
              {isRemote
                ? "Chưa tạo được token vì máy chủ MCP chưa phát hành. Khi có, token cá nhân của bạn sẽ được tạo và lưu ở máy chủ tại đây."
                : "Token tạo ở đây là token cá nhân của bạn, dùng để Claude Code hay Cursor đọc đồ thị khi MCP server phát hành. Hiện chưa có máy chủ nào nhận token này."}
            </span>
          </div>

          {isRemote ? null : (
          <>
          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Tạo token mới</CardTitle>
              <CardDescription>
                Chọn quyền nhỏ nhất đủ dùng. Token chỉ đọc, không sửa được gì trong workspace.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                <form className="ce-profile-token-form" onSubmit={handleCreateToken} noValidate>
                  <InputField
                    id="profile-token-name"
                    label="Tên token"
                    placeholder="Ví dụ: Cursor trên laptop công ty"
                    leftIcon={<KeyIcon size={16} />}
                    value={tokenName}
                    error={tokenNameError}
                    onChange={(e) => {
                      setTokenName(e.target.value);
                      if (tokenNameError) setTokenNameError(null);
                    }}
                  />

                  <SelectField
                    id="profile-token-scope"
                    label="Quyền (scope)"
                    value={tokenScope}
                    onChange={(e) => setTokenScope(e.target.value as McpTokenScope)}
                    options={[
                      { value: "read:graph", label: "read:graph — cây, tìm kiếm, đồ thị gọi" },
                      { value: "read:impact", label: "read:impact — thêm impact, trace, tests-for" },
                      { value: "read:all", label: "read:all — thêm đọc code và dead-code" },
                    ]}
                  />

                  <Button type="submit" variant="primary" size="md">
                    Tạo token mới
                  </Button>
                </form>

                {revealedSecret ? (
                  <div className="ce-profile-secret-box" role="status">
                    <div className="site-cluster site-cluster--sm">
                      <AlertTriangleIcon size={17} />
                      <strong>
                        Khóa bí mật của "{revealedSecret.token.name}" chỉ hiện một lần
                      </strong>
                    </div>
                    <div className="ce-profile-secret-value">{revealedSecret.secret}</div>
                    <div className="site-cluster site-cluster--sm">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        leftIcon={<CopyIcon size={14} />}
                        onClick={() => void copyToClipboard(revealedSecret.secret, "khóa bí mật")}
                      >
                        Sao chép khóa
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        leftIcon={<CheckIcon size={14} />}
                        onClick={() => setRevealedSecret(null)}
                      >
                        Đã lưu — ẩn khóa
                      </Button>
                    </div>
                  </div>
                ) : null}
              </div>
            </CardContent>
          </Card>

          <Card variant="default" padding="md">
            <CardHeader>
              <CardTitle>Token của bạn</CardTitle>
              <CardDescription>
                Chỉ lưu tiền tố của token; khóa đầy đủ không được lưu ở bất kỳ đâu.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {myTokens.length === 0 ? (
                <p className="muted small ce-empty-flake">
                  Bạn chưa có token nào. Tạo token ở biểu mẫu phía trên.
                </p>
              ) : (
                <ul className="ce-profile-list">
                  {myTokens.map((tok) => (
                    <li key={tok.id} className="ce-profile-item">
                      <div className="ce-profile-item-main">
                        <div className="ce-profile-item-title">
                          <span>{tok.name}</span>
                          <Badge variant="accent" size="sm" mono>
                            {tok.scope}
                          </Badge>
                        </div>
                        <div className="ce-profile-item-sub">
                          <span className="site-mono">{tok.prefix}</span> &bull; Tạo lúc{" "}
                          {formatDateTime(tok.createdAt)} &bull;{" "}
                          {tok.lastUsedAt
                            ? `Dùng gần nhất ${formatDateTime(tok.lastUsedAt)}`
                            : "Chưa sử dụng"}
                        </div>
                      </div>

                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        onClick={() => {
                          revokeToken(tok.id);
                          if (revealedSecret?.token.id === tok.id) {
                            setRevealedSecret(null);
                          }
                          toast.info("Đã thu hồi token.");
                        }}
                      >
                        Thu hồi
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
          </>
          )}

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
                <CardTitle>Thành viên ({members.length})</CardTitle>
              </div>
              <CardDescription>
                Tài khoản do admin tạo; nhân viên không tự đăng ký vào workspace.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                <ul className="ce-profile-list">
                  {members.map((m) => (
                    <li key={m.id} className="ce-profile-item">
                      <div className="ce-profile-item-main">
                        <div className="ce-profile-item-title">
                          <span className="ce-profile-member-avatar" aria-hidden="true">
                            {getInitials(m.name)}
                          </span>
                          <span>{m.name}</span>
                          {m.id === session.userId ? (
                            <Badge variant="neutral" size="sm">
                              Bạn
                            </Badge>
                          ) : null}
                        </div>
                        <div className="ce-profile-item-sub">
                          {m.email} &bull; {m.jobTitle}
                        </div>
                      </div>
                      <Badge variant={m.role === "admin" ? "accent" : "neutral"} size="sm">
                        {ROLE_LABEL[m.role]}
                      </Badge>
                    </li>
                  ))}
                </ul>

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
                {session.source === "api" ? (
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
                ) : null}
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
                    {ROLE_LABEL[session.role]}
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

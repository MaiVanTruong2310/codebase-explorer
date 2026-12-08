import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import {
  AlertTriangleIcon,
  CheckIcon,
  CopyIcon,
  InfoIcon,
  KeyIcon,
  LockIcon,
  ShieldCheckIcon,
} from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "./authStore";
import { useQueryClient } from "@tanstack/react-query";
import {
  MCP_GRANTS_KEY, type MfaProof, type MfaSetup, type MfaStatus, authApi,
} from "./remoteAuth";
import { validateOtp } from "./validation";

/**
 * Thẻ "Xác thực 2 lớp" cho phiên đăng nhập thật (session.source = "api"): bật bằng cách quét
 * QR với Microsoft Authenticator, Google Authenticator hoặc ứng dụng TOTP khác; tắt; tạo lại
 * mã khôi phục. Mọi thao tác gọi backend (api/routers/mfa.py). Secret và mã khôi phục chỉ nằm
 * trong state React lúc đang hiện, không lưu vào localStorage.
 */

type Mode = "idle" | "password" | "scan" | "codes" | "disable" | "regenerate" | "change";

const APP_NAMES = "Microsoft Authenticator, Google Authenticator, 1Password hoặc Authy";

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "mfa_unavailable") {
      return "Máy chủ chưa cấu hình xác thực 2 lớp. Liên hệ quản trị hệ thống.";
    }
    if (error.code === "mfa_setup_expired") {
      return "Phiên thiết lập đã hết hạn (10 phút). Bắt đầu lại để lấy mã QR mới.";
    }
    if (error.status === 403 && error.message === "reauth_required") {
      return "Vì lý do bảo mật, hãy đăng xuất rồi đăng nhập lại bằng GitHub/Google, sau đó bật MFA trong vòng 10 phút.";
    }
    if (error.status === 409 && error.message === "mfa_required_by_company") {
      return "Công ty bắt buộc xác thực 2 lớp nên không tắt được. "
        + "Đổi điện thoại thì dùng \"Đổi thiết bị\"; mất cả điện thoại lẫn mã khôi phục thì "
        + "nhờ admin công ty gỡ.";
    }
    if (error.status === 429) return "Nhập sai quá nhiều lần. Thử lại sau ít phút.";
    if (error.status >= 500) return "Máy chủ đang lỗi. Thử lại sau.";
    return error.message.charAt(0).toUpperCase() + error.message.slice(1) + ".";
  }
  return "Không kết nối được máy chủ.";
}

async function copyText(text: string, label: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(`Đã sao chép ${label}`);
  } catch {
    toast.warn("Không thể tự động sao chép", "Vui lòng chọn và sao chép thủ công.");
  }
}

function downloadCodes(codes: string[], email: string): void {
  const body = [
    "Codebase Explorer - mã khôi phục xác thực 2 lớp",
    `Tài khoản: ${email}`,
    `Tạo lúc: ${new Date().toLocaleString("vi-VN")}`,
    "",
    "Mỗi mã chỉ dùng được một lần. Cất ở nơi an toàn, tách khỏi điện thoại.",
    "",
    ...codes,
    "",
  ].join("\n");
  const url = URL.createObjectURL(new Blob([body], { type: "text/plain;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "codebase-explorer-recovery-codes.txt";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/**
 * `onEnabled`: gọi ngay khi vừa bật MFA (trước khi hiện mã khôi phục). `onDone`: gọi khi bấm
 * "Xong" ở bước mã khôi phục. Dùng ở màn bắt buộc MFA (console/EnterpriseGate.tsx).
 */
// Chi tiết lỗi của backend khi mật khẩu nhập lại sai (api/routers/mfa.py::_check_password).
const WRONG_PASSWORD = "mật khẩu không đúng";

export function MfaSettingsCard({ onEnabled, onDone }: {
  onEnabled?: () => void;
  onDone?: () => void;
} = {}) {
  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);

  const [status, setStatus] = useState<MfaStatus | null>(null);
  const [hasPassword, setHasPassword] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<Mode>("idle");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Lỗi của ô mật khẩu ở chế độ đổi thiết bị / tắt MFA (hai ô cùng form): hiện dưới ô mật
  // khẩu, không lẫn vào ô mã.
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Bước quét QR đang là đổi thiết bị (MFA vẫn bật) chứ không phải bật lần đầu.
  const [changing, setChanging] = useState(false);

  async function refresh() {
    // Bật/đổi thiết bị MFA thu hồi mọi kết nối MCP: danh sách cũ trong cache không còn đúng.
    void queryClient.invalidateQueries({ queryKey: MCP_GRANTS_KEY });
    try {
      const [st, me] = await Promise.all([authApi.mfaStatus(), authApi.me()]);
      setStatus(st);
      setHasPassword(me.has_password);
      setLoadError(null);
      if (me.auth === "session") applyRemoteSession(me);
    } catch (err) {
      setLoadError(errorText(err));
    }
  }

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function reset(next: Mode = "idle") {
    setMode(next);
    setPassword("");
    setCode("");
    setUseRecovery(false);
    setError(null);
    setPasswordError(null);
    if (next !== "scan") {
      setSetup(null);
      setChanging(false);
    }
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setPasswordError(null);
    try {
      await action();
    } catch (err) {
      const text = errorText(err);
      // Bước "password" chỉ có ô mật khẩu và đã hiện `error` dưới ô đó.
      if (mode !== "password" && text === WRONG_PASSWORD) setPasswordError(text);
      else setError(text);
    } finally {
      setBusy(false);
    }
  }

  function startSetup() {
    if (hasPassword) {
      reset("password");
      return;
    }
    void run(async () => {
      const info = await authApi.mfaSetup(null);
      reset("scan");
      setSetup(info);
    });
  }

  function handlePasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!password) {
      setError("Vui lòng nhập mật khẩu.");
      return;
    }
    void run(async () => {
      const info = await authApi.mfaSetup(password);
      reset("scan");
      setSetup(info);
    });
  }

  function handleEnable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formatErr = validateOtp(code);
    if (formatErr) {
      setError(formatErr);
      return;
    }
    void run(async () => {
      if (changing) {
        const res = await authApi.mfaChangeConfirm(code.trim());
        reset("codes");
        setCodes(res.codes);
        setSaved(false);
        toast.success("Đã chuyển sang thiết bị mới",
          "Thiết bị cũ và các mã khôi phục cũ không còn dùng được.");
        await refresh();
        return;
      }
      const res = await authApi.mfaEnable(code.trim());
      onEnabled?.();
      reset("codes");
      setCodes(res.codes);
      setSaved(false);
      toast.success("Đã bật xác thực 2 lớp", "Các thiết bị khác đã bị đăng xuất.");
      await refresh();
    });
  }

  function handleChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (hasPassword && !password) {
      setPasswordError("Vui lòng nhập mật khẩu.");
      return;
    }
    const p = proof();
    if (!p) return;
    void run(async () => {
      const info = await authApi.mfaChangeStart(p, hasPassword ? password : null);
      reset("scan");
      setSetup(info);
      setChanging(true);
    });
  }

  function proof(): MfaProof | null {
    if (useRecovery) {
      if (!code.trim()) {
        setError("Vui lòng nhập mã khôi phục.");
        return null;
      }
      return { recovery_code: code.trim() };
    }
    const formatErr = validateOtp(code);
    if (formatErr) {
      setError(formatErr);
      return null;
    }
    return { code: code.trim() };
  }

  function handleDisable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (hasPassword && !password) {
      setPasswordError("Vui lòng nhập mật khẩu.");
      return;
    }
    const p = proof();
    if (!p) return;
    void run(async () => {
      await authApi.mfaDisable(p, hasPassword ? password : null);
      reset();
      setCodes(null);
      toast.info("Đã tắt xác thực 2 lớp");
      await refresh();
    });
  }

  function handleRegenerate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formatErr = validateOtp(code);
    if (formatErr) {
      setError(formatErr);
      return;
    }
    void run(async () => {
      const res = await authApi.mfaRegenerateCodes(code.trim());
      reset("codes");
      setCodes(res.codes);
      setSaved(false);
      toast.success("Đã tạo bộ mã khôi phục mới", "Các mã cũ không còn dùng được.");
      await refresh();
    });
  }

  const enabled = status?.enabled ?? false;
  const codeInput = (label: string, allowRecovery: boolean) => (
    <InputField
      id="mfa-code"
      label={allowRecovery && useRecovery ? "Mã khôi phục" : label}
      inputMode={allowRecovery && useRecovery ? "text" : "numeric"}
      autoComplete="one-time-code"
      maxLength={allowRecovery && useRecovery ? 11 : 6}
      placeholder={allowRecovery && useRecovery ? "XXXXX-XXXXX" : "6 chữ số"}
      leftIcon={allowRecovery && useRecovery ? <KeyIcon size={16} /> : <ShieldCheckIcon size={16} />}
      value={code}
      error={error}
      onChange={(e) => {
        const v = e.target.value;
        setCode(allowRecovery && useRecovery ? v.toUpperCase() : v.replace(/\D/g, "").slice(0, 6));
        if (error) setError(null);
      }}
    />
  );
  const passwordInput = (
    <InputField
      id="mfa-password"
      label="Mật khẩu hiện tại"
      type="password"
      autoComplete="current-password"
      leftIcon={<LockIcon size={16} />}
      value={password}
      error={mode === "password" ? error : passwordError}
      onChange={(e) => {
        setPassword(e.target.value);
        if (mode === "password" && error) setError(null);
        if (passwordError) setPasswordError(null);
      }}
    />
  );
  const cancel = (
    <Button type="button" variant="ghost" size="md" onClick={() => reset()} disabled={busy}>
      Hủy
    </Button>
  );

  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <div className="site-cluster site-cluster--sm">
          <CardTitle>Xác thực 2 lớp (MFA)</CardTitle>
          {status ? (
            <Badge variant={enabled ? "success" : "warn"} size="sm">
              {enabled ? "Đang bật" : "Chưa bật"}
            </Badge>
          ) : null}
        </div>
        <CardDescription>
          Khi bật, mỗi lần đăng nhập (kể cả bằng GitHub/Google) cần thêm mã 6 chữ số từ ứng dụng
          xác thực như {APP_NAMES}.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="site-stack">
          {loadError ? (
            <div className="ce-callout ce-callout--danger" role="alert">
              <AlertTriangleIcon size={17} />
              <span>{loadError}</span>
            </div>
          ) : null}

          {status && !status.available && !enabled ? (
            <div className="ce-callout ce-callout--info" role="status">
              <InfoIcon size={17} />
              <span>Máy chủ chưa cấu hình xác thực 2 lớp nên chưa bật được.</span>
            </div>
          ) : null}

          {mode === "idle" && status ? (
            <div className="site-stack site-stack--sm">
              {enabled ? (
                <span className="ce-text-muted-sm">
                  Bật từ {status.enabled_at ? new Date(status.enabled_at).toLocaleString("vi-VN") : "—"}
                  {" · "}còn {status.recovery_codes_left} mã khôi phục chưa dùng.
                </span>
              ) : null}
              {enabled && status.recovery_codes_left <= 3 ? (
                <div className="ce-callout ce-callout--warn" role="status">
                  <AlertTriangleIcon size={17} />
                  <span>Sắp hết mã khôi phục. Hãy tạo bộ mã mới.</span>
                </div>
              ) : null}
              <div className="site-cluster site-cluster--sm">
                {enabled ? (
                  <>
                    <Button type="button" variant="secondary" size="md"
                      leftIcon={<ShieldCheckIcon size={16} />} onClick={() => reset("change")}>
                      Đổi thiết bị
                    </Button>
                    <Button type="button" variant="secondary" size="md"
                      leftIcon={<KeyIcon size={16} />} onClick={() => reset("regenerate")}>
                      Tạo bộ mã khôi phục mới
                    </Button>
                    <Button type="button" variant="ghost" size="md"
                      onClick={() => reset("disable")}>
                      Tắt xác thực 2 lớp
                    </Button>
                  </>
                ) : (
                  <Button type="button" variant="primary" size="md" loading={busy}
                    leftIcon={<ShieldCheckIcon size={16} />} onClick={startSetup}
                    disabled={!status.available}>
                    Bật xác thực 2 lớp
                  </Button>
                )}
              </div>
              {error ? (
                <div className="ce-callout ce-callout--danger" role="alert">
                  <AlertTriangleIcon size={17} />
                  <span>{error}</span>
                </div>
              ) : null}
            </div>
          ) : null}

          {mode === "password" ? (
            <form className="ce-profile-mfa-step" onSubmit={handlePasswordSubmit} noValidate>
              <span className="ce-text-muted-sm">Bước 1/3: nhập lại mật khẩu để tiếp tục.</span>
              {passwordInput}
              <div className="site-cluster site-cluster--sm">
                <Button type="submit" variant="primary" size="md" loading={busy}>
                  Tiếp tục
                </Button>
                {cancel}
              </div>
            </form>
          ) : null}

          {mode === "scan" && setup ? (
            <form className="ce-profile-mfa-step" onSubmit={handleEnable} noValidate>
              <ol className="ce-profile-mfa-list">
                <li>
                  Mở {APP_NAMES} trên điện thoại, chọn thêm tài khoản rồi quét mã QR dưới đây.
                </li>
                <li>
                  Không quét được? Chọn nhập khoá thủ công, loại "theo thời gian" (TOTP), và nhập
                  khoá bên dưới.
                </li>
                <li>Nhập mã 6 chữ số ứng dụng đang hiện để xác nhận.</li>
              </ol>
              <img
                src={setup.qr_svg}
                alt="Mã QR để thêm tài khoản vào ứng dụng xác thực"
                width={200}
                height={200}
                style={{ background: "#fff", borderRadius: 8, padding: 4, alignSelf: "flex-start" }}
              />
              <div className="site-cluster site-cluster--sm">
                <code className="site-mono" style={{ wordBreak: "break-all" }}>
                  {setup.secret.replace(/(.{4})/g, "$1 ").trim()}
                </code>
                <Button type="button" variant="ghost" size="sm" leftIcon={<CopyIcon size={14} />}
                  onClick={() => void copyText(setup.secret, "khoá thiết lập")}>
                  Sao chép khoá
                </Button>
              </div>
              {codeInput(changing ? "Mã từ thiết bị mới" : "Mã từ ứng dụng xác thực", false)}
              <div className="site-cluster site-cluster--sm">
                <Button type="submit" variant="primary" size="md" loading={busy}>
                  {changing ? "Xác nhận thiết bị mới" : "Xác nhận và bật"}
                </Button>
                {cancel}
              </div>
            </form>
          ) : null}

          {mode === "codes" && codes ? (
            <div className="ce-profile-secret-box" role="status">
              <div className="site-cluster site-cluster--sm">
                <AlertTriangleIcon size={17} />
                <strong>Mã khôi phục: chỉ hiện một lần, hãy lưu lại ngay</strong>
              </div>
              <span className="ce-text-muted-sm">
                Dùng khi mất điện thoại. Mỗi mã chỉ dùng được một lần. Cất tách khỏi điện thoại.
              </span>
              <div className="ce-profile-recovery-grid">
                {codes.map((c) => (
                  <div key={c} className="ce-profile-code-chip site-mono">
                    {c}
                  </div>
                ))}
              </div>
              <div className="site-cluster site-cluster--sm">
                <Button type="button" variant="secondary" size="sm" leftIcon={<CopyIcon size={14} />}
                  onClick={() => void copyText(codes.join("\n"), "mã khôi phục")}>
                  Sao chép
                </Button>
                <Button type="button" variant="secondary" size="sm"
                  onClick={() => downloadCodes(codes, session?.email ?? "")}>
                  Tải về (.txt)
                </Button>
              </div>
              <label htmlFor="mfa-codes-saved" className="ce-checkbox-label">
                <input id="mfa-codes-saved" type="checkbox" checked={saved}
                  onChange={(e) => setSaved(e.target.checked)} />
                <span>Tôi đã lưu các mã này ở nơi an toàn</span>
              </label>
              <div>
                <Button type="button" variant="primary" size="sm" leftIcon={<CheckIcon size={14} />}
                  disabled={!saved} onClick={() => {
                    setCodes(null);
                    reset();
                    onDone?.();
                  }}>
                  Xong
                </Button>
              </div>
            </div>
          ) : null}

          {mode === "disable" ? (
            <form className="ce-profile-mfa-step" onSubmit={handleDisable} noValidate>
              <div className="ce-callout ce-callout--warn">
                <AlertTriangleIcon size={17} />
                <span>
                  Tắt xác thực 2 lớp làm tài khoản kém an toàn.{" "}
                  {hasPassword ? "Nhập mật khẩu và mã để xác nhận." : "Nhập mã để xác nhận."}
                </span>
              </div>
              {hasPassword ? passwordInput : null}
              {codeInput("Mã từ ứng dụng xác thực", true)}
              <div>
                <Button type="button" variant="ghost" size="sm" onClick={() => {
                  setUseRecovery((v) => !v);
                  setCode("");
                  setError(null);
                }}>
                  {useRecovery ? "Dùng mã từ ứng dụng" : "Mất điện thoại? Dùng mã khôi phục"}
                </Button>
              </div>
              <div className="site-cluster site-cluster--sm">
                <Button type="submit" variant="danger" size="md" loading={busy}>
                  Xác nhận tắt
                </Button>
                {cancel}
              </div>
            </form>
          ) : null}

          {mode === "change" ? (
            <form className="ce-profile-mfa-step" onSubmit={handleChange} noValidate>
              <span className="ce-text-muted-sm">
                Bước 1/3: xác nhận bằng {hasPassword ? "mật khẩu và " : ""}mã từ thiết bị cũ (hoặc
                một mã khôi phục). Thiết bị cũ vẫn dùng được cho tới khi xác nhận thiết bị mới.
              </span>
              {hasPassword ? passwordInput : null}
              {codeInput("Mã từ thiết bị cũ", true)}
              <div>
                <Button type="button" variant="ghost" size="sm" onClick={() => {
                  setUseRecovery((v) => !v);
                  setCode("");
                  setError(null);
                }}>
                  {useRecovery ? "Dùng mã từ ứng dụng" : "Mất điện thoại cũ? Dùng mã khôi phục"}
                </Button>
              </div>
              <div className="site-cluster site-cluster--sm">
                <Button type="submit" variant="primary" size="md" loading={busy}>
                  Tiếp tục
                </Button>
                {cancel}
              </div>
            </form>
          ) : null}

          {mode === "regenerate" ? (
            <form className="ce-profile-mfa-step" onSubmit={handleRegenerate} noValidate>
              <span className="ce-text-muted-sm">
                Bộ mã cũ sẽ hết hiệu lực ngay. Nhập mã từ ứng dụng xác thực để tiếp tục.
              </span>
              {codeInput("Mã từ ứng dụng xác thực", false)}
              <div className="site-cluster site-cluster--sm">
                <Button type="submit" variant="primary" size="md" loading={busy}>
                  Tạo bộ mã mới
                </Button>
                {cancel}
              </div>
            </form>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

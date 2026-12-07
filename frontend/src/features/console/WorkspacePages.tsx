import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useRouter } from "../../app/router";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { BuildingIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import {
  WORKSPACE_ROLE_LABEL,
  isWorkspaceManager,
  useAuthStore,
} from "../auth/authStore";
import { apiErrorMessage, authApi } from "../auth/remoteAuth";
import { slugifyTenant, validateRequiredText } from "../auth/validation";
import { useTenantPlan } from "../plan/plan";
import { CONSOLE_PATHS } from "./consolePaths";

/**
 * Cài đặt workspace và tạo workspace mới, theo "Organization settings" của Supabase.
 */

/** /console/workspaces/new: tạo workspace mới, người tạo là owner, rồi chuyển sang đó. */
export function NewWorkspacePage() {
  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const { navigate } = useRouter();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!session) return null;
  const slug = slugifyTenant(name);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const err =
      validateRequiredText(name, "Tên workspace", 2) ??
      (slug.length < 2 ? "Tên workspace cần tạo được slug tối thiểu 2 ký tự." : null);
    setError(err);
    if (err || submitting) return;
    setSubmitting(true);
    authApi
      .createWorkspace(name.trim())
      .then((me) => {
        const s = applyRemoteSession(me);
        void client.invalidateQueries({ queryKey: ["workspaces"] });
        toast.success("Đã tạo workspace", `${s.tenantName} (@${s.tenantSlug})`);
        navigate(CONSOLE_PATHS.home, { replace: true });
      })
      .catch((e: unknown) => setError(apiErrorMessage(e)))
      .finally(() => setSubmitting(false));
  }

  return (
    <div className="ce-console-page">
      <div className="ce-console-hero">
        <div>
          <h1 className="ce-console-h1">Tạo workspace mới</h1>
          <p className="ce-console-lead">
            Mỗi workspace là một công ty hoặc nhóm riêng: repo, thành viên và gói dịch vụ
            tách biệt. Bạn là owner của workspace mới; workspace bắt đầu ở gói Starter.
          </p>
        </div>
      </div>
      <Card variant="default" padding="md">
        <CardContent>
          <form className="ce-auth-form" onSubmit={handleSubmit} noValidate>
            <div className="site-stack site-stack--sm">
              <InputField
                id="ws-name"
                label="Tên công ty / Workspace"
                type="text"
                autoComplete="organization"
                placeholder="Ví dụ: Công ty Cổ phần Ánh Dương"
                leftIcon={<BuildingIcon size={16} />}
                value={name}
                error={error}
                onChange={(e) => {
                  setName(e.target.value);
                  if (error) setError(null);
                }}
              />
              <div className="ce-slug-preview" aria-live="polite">
                <span>Địa chỉ workspace:</span>
                <code>{slug || "acme-tech"}</code>
              </div>
            </div>
            <div className="site-cluster site-cluster--sm">
              <Button type="submit" variant="primary" disabled={submitting}>
                {submitting ? "Đang tạo..." : "Tạo workspace"}
              </Button>
              <Link to={CONSOLE_PATHS.home} className="ce-link-accent-sm">
                Huỷ
              </Link>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

/** /console/workspace: đổi tên, rời, xoá workspace đang chọn. */
export function WorkspaceSettingsPage() {
  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const { navigate } = useRouter();
  const client = useQueryClient();
  const [name, setName] = useState(session?.tenantName ?? "");
  const [nameError, setNameError] = useState<string | null>(null);
  const [confirmName, setConfirmName] = useState("");
  const [busy, setBusy] = useState<"rename" | "leave" | "delete" | null>(null);
  const flags = useQuery({
    queryKey: ["me", "flags", session?.userId, session?.tenantId],
    queryFn: authApi.meFlags,
    enabled: session !== null,
  });
  const plan = useTenantPlan(session !== null).data;

  if (!session) return null;
  const role = session.workspaceRole;
  const canEdit = isWorkspaceManager(role);
  const isOwner = role === "owner";
  // Tài khoản công ty cấp không tự rời được (backend trả 403); chưa biết loại thì ẩn luôn.
  const canLeave = flags.data !== undefined && flags.data.account_kind !== "managed";
  // Workspace Enterprise chỉ Operator xoá được (backend trả 403); chưa biết gói thì ẩn.
  const canDelete = isOwner && plan !== undefined && plan.plan !== "enterprise";

  // Sau khi rời hoặc xoá: nạp lại hồ sơ (phiên đã chuyển sang workspace khác hoặc không còn).
  function afterChange(message: string) {
    void client.invalidateQueries({ queryKey: ["workspaces"] });
    return authApi.me().then((me) => {
      applyRemoteSession(me);
      toast.success(message, me.tenant_name ? `Đang ở ${me.tenant_name}` : undefined);
      navigate(me.tenant_id ? CONSOLE_PATHS.home : "/welcome", { replace: true });
    });
  }

  function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const err = validateRequiredText(name, "Tên workspace", 2);
    setNameError(err);
    if (err) return;
    setBusy("rename");
    authApi
      .renameWorkspace(name.trim())
      .then((me) => {
        applyRemoteSession(me);
        void client.invalidateQueries({ queryKey: ["workspaces"] });
        toast.success("Đã đổi tên workspace");
      })
      .catch((e: unknown) => setNameError(apiErrorMessage(e)))
      .finally(() => setBusy(null));
  }

  function leave() {
    if (!window.confirm(`Rời ${session?.tenantName}? Muốn quay lại phải được mời lại.`)) return;
    setBusy("leave");
    authApi
      .leaveWorkspace()
      .then(() => afterChange("Đã rời workspace"))
      .catch((e: unknown) => toast.error("Không rời được", apiErrorMessage(e)))
      .finally(() => setBusy(null));
  }

  function remove() {
    setBusy("delete");
    authApi
      .deleteWorkspace(confirmName)
      .then(() => afterChange("Đã xoá workspace"))
      .catch((e: unknown) => toast.error("Không xoá được", apiErrorMessage(e)))
      .finally(() => setBusy(null));
  }

  return (
    <div className="ce-console-page">
      <div className="ce-console-hero">
        <div>
          <h1 className="ce-console-h1">Cài đặt workspace</h1>
          <p className="ce-console-lead">
            <strong>{session.tenantName}</strong>{" "}
            <span className="site-mono">@{session.tenantSlug}</span>
            {role ? (
              <>
                {" "}
                · Vai trò của bạn:{" "}
                <Badge variant="accent" size="sm">
                  {WORKSPACE_ROLE_LABEL[role]}
                </Badge>
              </>
            ) : null}
          </p>
        </div>
      </div>

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Thông tin chung</CardTitle>
          <CardDescription>
            Đổi tên không đổi địa chỉ (slug), để link cũ vẫn dùng được.
            {canEdit ? "" : " Chỉ owner hoặc admin đổi được tên."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="ce-auth-form" onSubmit={rename} noValidate>
            <InputField
              id="ws-rename"
              label="Tên workspace"
              type="text"
              value={name}
              disabled={!canEdit}
              error={nameError}
              onChange={(e) => {
                setName(e.target.value);
                if (nameError) setNameError(null);
              }}
            />
            {canEdit ? (
              <div>
                <Button type="submit" variant="primary" disabled={busy !== null}>
                  {busy === "rename" ? "Đang lưu..." : "Lưu"}
                </Button>
              </div>
            ) : null}
          </form>
        </CardContent>
      </Card>

      {canLeave ? (
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Rời workspace</CardTitle>
            <CardDescription>
              Bạn mất quyền xem repo của workspace này. Owner cuối cùng phải trao vai trò owner
              cho người khác trước khi rời.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button type="button" variant="secondary" disabled={busy !== null} onClick={leave}>
              {busy === "leave" ? "Đang rời..." : "Rời workspace"}
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {flags.data?.account_kind === "managed" ? (
        <p className="ce-text-muted-sm">
          Tài khoản do công ty cấp không tự rời công ty được; nhờ owner hoặc admin công ty.
        </p>
      ) : null}
      {isOwner && plan?.plan === "enterprise" ? (
        <p className="ce-text-muted-sm">
          Workspace Enterprise gắn với hợp đồng nên không xoá ở đây. Muốn chấm dứt, liên hệ
          người phụ trách hợp đồng.
        </p>
      ) : null}

      {canDelete ? (
        <Card variant="default" padding="md" className="ce-danger-zone">
          <CardHeader>
            <CardTitle>Xoá workspace</CardTitle>
            <CardDescription>
              Xoá vĩnh viễn repo, đồ thị, lời mời và danh sách thành viên của workspace này.
              Không hoàn tác được. Tài khoản của các thành viên vẫn còn. Gõ lại đúng tên
              workspace để xác nhận.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="ce-auth-form">
              <InputField
                id="ws-confirm"
                label={`Gõ "${session.tenantName}" để xác nhận`}
                type="text"
                autoComplete="off"
                value={confirmName}
                onChange={(e) => setConfirmName(e.target.value)}
              />
              <div>
                <Button
                  type="button"
                  variant="danger"
                  disabled={busy !== null || confirmName.trim() !== session.tenantName}
                  onClick={remove}
                >
                  {busy === "delete" ? "Đang xoá..." : "Xoá workspace"}
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

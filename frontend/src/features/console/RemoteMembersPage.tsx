import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { CopyIcon, MailIcon, UserIcon } from "../../components/ui/Icons";
import { InputField, SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import {
  WORKSPACE_ROLE_LABEL,
  type WorkspaceRole,
  useAuthStore,
} from "../auth/authStore";
import {
  type InviteRole,
  type MemberCredential,
  type RemoteMember,
  apiErrorMessage,
  authApi,
} from "../auth/remoteAuth";
import { validateEmail } from "../auth/validation";
import { Link } from "../../app/router";
import { TENANT_PLAN_KEY, useTenantPlan } from "../plan/plan";
import { CONSOLE_PATHS } from "./consolePaths";
import { CredentialList, ProvisionMembersCard } from "./ProvisionMembersCard";
import { RepoAccessCard } from "./RepoAccessCard";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";

/**
 * Thành viên của workspace đang chọn, dữ liệu thật từ backend (/api/admin/users, /invites),
 * theo mô hình tổ chức của Supabase:
 *
 * - Mời bằng email, kể cả người đã có tài khoản (họ đăng nhập rồi bấm tham gia). Link mời
 *   chỉ hiện một lần; backend gửi link qua email, gửi hỏng thì admin tự gửi link.
 * - Vai trò owner / admin / developer / read-only. Chỉ owner trao hay đổi vai trò owner;
 *   workspace luôn còn ít nhất một owner (backend chặn, trang này chỉ báo lỗi).
 * - Khoá hay gỡ chỉ áp cho workspace này; tài khoản của người đó vẫn dùng ở nơi khác.
 * - Quyền xem từng repo (workspace không phải Enterprise) cấp ở cuối trang qua RepoAccessCard;
 *   Enterprise dùng trang Nhóm & quyền repo.
 */

const INVITE_ROLES: InviteRole[] = ["developer", "read_only", "admin"];
const ALL_ROLES: WorkspaceRole[] = ["owner", "admin", "developer", "read_only"];

const ROLE_HELP: Record<WorkspaceRole, string> = {
  owner: "Toàn quyền, gồm gói dịch vụ và xoá workspace",
  admin: "Quản lý thành viên, lời mời, repo và cài đặt",
  developer: "Xem repo theo quyền được cấp, quét lại repo",
  read_only: "Chỉ xem",
};

function initials(name: string, email: string): string {
  const parts = (name || email).trim().split(/[\s@.]+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ""}${parts[parts.length - 1][0] ?? ""}`.toUpperCase();
}

async function copyLink(link: string) {
  try {
    await navigator.clipboard.writeText(link);
    toast.success("Đã sao chép link mời");
  } catch {
    toast.warn("Không sao chép tự động được", "Hãy chọn và sao chép thủ công.");
  }
}

function formatDate(value: string | null): string {
  if (!value) return "chưa đăng nhập";
  return new Date(value).toLocaleDateString("vi-VN");
}

export function RemoteMembersPage() {
  const session = useAuthStore((s) => s.session);
  const client = useQueryClient();
  const myRole = session?.workspaceRole;
  const iAmOwner = myRole === "owner";

  const members = useQuery({ queryKey: ["members", session?.tenantId], queryFn: authApi.members });
  const invites = useQuery({ queryKey: ["invites", session?.tenantId], queryFn: authApi.invites });
  const plan = useTenantPlan();
  const seatCap = plan.data?.max_members ?? null;
  const seatsUsed = plan.data?.seats_used ?? 0;
  // Backend vẫn là nơi chặn (auth/seats.py); ở đây chỉ báo trước và khoá nút.
  const seatsFull = seatCap !== null && seatsUsed >= seatCap;

  const [email, setEmail] = useState("");
  const [role, setRole] = useState<InviteRole>("developer");
  const [emailError, setEmailError] = useState<string | null>(null);
  const [createdLink, setCreatedLink] = useState<{
    email: string;
    link: string;
    sent: boolean;
  } | null>(null);

  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["members"] });
    void client.invalidateQueries({ queryKey: ["invites"] });
    void client.invalidateQueries({ queryKey: TENANT_PLAN_KEY });
  };

  const invite = useMutation({
    mutationFn: () => authApi.createInvite({ email: email.trim(), role }),
    onSuccess: (res) => {
      setCreatedLink({ email: res.email, link: res.link, sent: res.email_sent });
      setEmail("");
      refresh();
    },
    onError: (err) => setEmailError(apiErrorMessage(err)),
  });

  const update = useMutation({
    mutationFn: (v: { id: string; patch: { role?: WorkspaceRole; is_active?: boolean } }) =>
      authApi.updateMember(v.id, v.patch),
    onSuccess: () => {
      toast.success("Đã cập nhật thành viên");
      refresh();
    },
    onError: (err) => toast.error("Không cập nhật được", apiErrorMessage(err)),
  });

  const remove = useMutation({
    mutationFn: (id: string) => authApi.removeMember(id),
    onSuccess: () => {
      toast.success("Đã gỡ khỏi workspace");
      refresh();
    },
    onError: (err) => toast.error("Không gỡ được", apiErrorMessage(err)),
  });

  const [reissued, setReissued] = useState<MemberCredential | null>(null);
  const reissue = useMutation({
    mutationFn: (id: string) => authApi.reissueMemberPassword(id),
    onSuccess: (cred) => {
      setReissued(cred);
      refresh();
    },
    onError: (err) => toast.error("Không cấp lại được mật khẩu", apiErrorMessage(err)),
  });

  const resetMfa = useMutation({
    mutationFn: (id: string) => authApi.resetMemberMfa(id),
    onSuccess: () => toast.success("Đã gỡ xác thực 2 lớp",
      "Lần đăng nhập sau người đó phải thiết lập lại nếu công ty bắt buộc MFA."),
    onError: (err) => toast.error("Không gỡ được xác thực 2 lớp", apiErrorMessage(err)),
  });

  const revoke = useMutation({
    mutationFn: (id: string) => authApi.revokeInvite(id),
    onSuccess: () => refresh(),
    onError: (err) => toast.error("Không thu hồi được", apiErrorMessage(err)),
  });

  function handleInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const err = validateEmail(email);
    setEmailError(err);
    if (err) return;
    setCreatedLink(null);
    invite.mutate();
  }

  // Teams là nhóm hợp tác kiểu Google Family: chỉ có chủ nhà và thành viên, chủ nhà không khoá
  // tài khoản hay xem hoạt động của thành viên. Backend vẫn là nơi chặn (core/plans.py).
  const isTeams = plan.data?.plan === "teams";
  // Enterprise: nhân viên vào bằng tài khoản admin cấp (mật khẩu tạm), không dùng lời mời.
  const isEnterprise = plan.data?.plan === "enterprise";
  // Mọi gói trừ Enterprise chỉ có owner và developer, không khoá được thành viên (core/plans.py).
  // Starter/Pro thường một người, nhưng workspace hạ từ Teams vẫn còn thành viên cũ.
  const familyPlan = plan.data !== undefined && !isEnterprise;
  const inviteRoles = familyPlan ? INVITE_ROLES.filter((r) => r === "developer") : INVITE_ROLES;
  const allRoles = familyPlan
    ? ALL_ROLES.filter((r) => r === "owner" || r === "developer") : ALL_ROLES;
  const roleLabel = (r: WorkspaceRole): string =>
    familyPlan
      ? (r === "owner" ? "Chủ nhà" : r === "developer" ? "Thành viên" : WORKSPACE_ROLE_LABEL[r])
      : WORKSPACE_ROLE_LABEL[r];
  /** Lựa chọn vai trò của một người. Vai trò cũ không còn trong gói (admin/read_only còn lại
   * sau khi hạ từ Enterprise) vẫn hiện, chỉ không chọn lại được; thiếu nó thì `<select>` hiện
   * nhầm lựa chọn đầu tiên ("Chủ nhà"). */
  const roleChoices = (m: RemoteMember): { role: WorkspaceRole; legacy: boolean }[] => {
    const base = (canManage(m) ? roleOptions : allRoles).map((r) => ({ role: r, legacy: false }));
    return base.some((o) => o.role === m.role) ? base : [...base, { role: m.role, legacy: true }];
  };

  // Admin không đụng được owner; chỉ owner trao vai trò owner.
  const canManage = (m: RemoteMember) => iAmOwner || m.role !== "owner";
  const roleOptions = allRoles.filter((r) => iAmOwner || r !== "owner");
  const pending = (invites.data ?? []).filter((i) => i.status === "pending");

  return (
    <div className="ce-console-page">
      <div className="ce-console-hero">
        <div>
          <h1 className="ce-console-h1">Thành viên</h1>
          <p className="ce-console-lead">
            Mời người vào <strong>{session?.tenantName}</strong> và đặt vai trò cho từng người.
            Một tài khoản có thể thuộc nhiều workspace; vai trò tính riêng ở mỗi nơi.
          </p>
        </div>
      </div>

      {isEnterprise ? (
        <ProvisionMembersCard seatsFull={seatsFull} onChanged={refresh} />
      ) : null}
      {/* Chưa biết gói thì chưa vẽ form mời, tránh chớp form lời mời ở workspace Enterprise. */}
      {plan.data === undefined ? <p className="ce-text-muted-sm"><SnowflakeLoader size={16} /> Đang tải...</p> : null}
      {reissued ? (
        <CredentialList items={[reissued]} onClose={() => setReissued(null)} />
      ) : null}

      {isEnterprise || plan.data === undefined ? null : (
      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Mời thành viên</CardTitle>
          <CardDescription>
            Hệ thống gửi link mời tới email. Người chưa có tài khoản tạo tài khoản qua link;
            người đã có tài khoản đăng nhập (email phải đã xác minh) rồi bấm tham gia. Link hết
            hạn sau 7 ngày.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {plan.data ? (
            <p className="ce-text-sm" role="status" style={{ marginBottom: 12 }}>
              Đã dùng <strong>{seatsUsed}</strong>
              {seatCap !== null ? ` / ${seatCap}` : ""} chỗ của gói {plan.data.name} (thành viên
              và lời mời đang chờ).
              {seatsFull
                ? " Hết chỗ: thu hồi lời mời, gỡ bớt thành viên hoặc nâng cấp gói để mời thêm."
                : ""}
            </p>
          ) : null}
          <form className="ce-members-invite" onSubmit={handleInvite} noValidate>
            <InputField
              id="inv-email"
              label="Email"
              type="email"
              autoComplete="off"
              placeholder="dev@congty.vn"
              leftIcon={<MailIcon size={16} />}
              value={email}
              error={emailError}
              onChange={(e) => {
                setEmail(e.target.value);
                if (emailError) setEmailError(null);
              }}
            />
            <SelectField
              id="inv-role"
              label="Vai trò"
              value={role}
              onChange={(e) => setRole(e.target.value as InviteRole)}
              options={inviteRoles.map((r) => ({
                value: r,
                label: `${roleLabel(r)} — ${ROLE_HELP[r]}`,
              }))}
            />
            <div className="ce-members-invite-submit">
              <Button type="submit" variant="primary" disabled={invite.isPending || seatsFull}>
                {invite.isPending ? "Đang tạo..." : "Tạo link mời"}
              </Button>
            </div>
          </form>

          {createdLink ? (
            <div className="ce-profile-secret-box" role="status">
              <p className="ce-text-sm">
                {createdLink.sent ? (
                  <>
                    Đã gửi email mời tới <strong>{createdLink.email}</strong>. Link dưới đây chỉ
                    hiện lần này, dùng khi người nhận không thấy thư:
                  </>
                ) : (
                  <>
                    Chưa gửi được email tới <strong>{createdLink.email}</strong>. Hãy tự gửi link
                    sau (chỉ hiện lần này):
                  </>
                )}
              </p>
              <div className="ce-profile-secret-value site-mono">{createdLink.link}</div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                leftIcon={<CopyIcon size={14} />}
                onClick={() => void copyLink(createdLink.link)}
              >
                Sao chép link
              </Button>
            </div>
          ) : null}

          {pending.length > 0 ? (
            <div className="site-stack site-stack--sm" style={{ marginTop: 16 }}>
              <strong className="ce-text-sm">Lời mời đang chờ</strong>
              <ul className="ce-members-list">
                {pending.map((i) => (
                  <li key={i.id} className="ce-members-row">
                    <div className="ce-members-main">
                      <div className="ce-members-who">
                        <strong>{i.email}</strong>
                        <span className="ce-text-muted-sm">
                          {roleLabel(i.role)} · hết hạn {formatDate(i.expires_at)}
                        </span>
                      </div>
                    </div>
                    <div className="ce-members-actions">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={revoke.isPending}
                        onClick={() => revoke.mutate(i.id)}
                      >
                        Thu hồi
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardContent>
      </Card>
      )}

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Danh sách thành viên</CardTitle>
          <CardDescription>
            {familyPlan
              ? "Gỡ: xoá khỏi workspace và mất quyền repo ở đây; tài khoản của họ không bị ảnh hưởng, muốn quay lại phải được mời lại. Thành viên tự rời workspace được bất cứ lúc nào."
              : "Khoá: người đó tạm không vào được workspace này. Gỡ: xoá khỏi workspace và mất quyền repo ở đây; muốn quay lại phải được mời lại."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {members.isLoading ? <p className="ce-text-muted-sm"><SnowflakeLoader size={16} /> Đang tải...</p> : null}
          {members.isError ? (
            <p className="ce-field-error" role="alert">
              {apiErrorMessage(members.error)}
            </p>
          ) : null}
          <ul className="ce-members-list">
            {(members.data ?? []).map((m) => {
              const isMe = m.id === session?.userId;
              const locked = !canManage(m) || update.isPending || remove.isPending;
              return (
                <li key={m.id} className={`ce-members-row${m.is_active ? "" : " is-inactive"}`}>
                  <div className="ce-members-main">
                    <span className="ce-profile-member-avatar" aria-hidden="true">
                      {initials(m.name, m.email)}
                    </span>
                    <div className="ce-members-who">
                      <strong>
                        {m.name || m.email}
                        {isMe ? " (bạn)" : ""}
                      </strong>
                      <span className="ce-text-muted-sm">
                        {m.email}
                        {m.github_login ? ` · GitHub @${m.github_login}` : ""}
                        {familyPlan
                          ? ""
                          : m.last_login_at
                            ? ` · đăng nhập ${formatDate(m.last_login_at)}`
                            : " · chưa đăng nhập"}
                      </span>
                    </div>
                    {m.account_kind === "managed" ? null : m.email_verified ? (
                      <Badge variant="success" size="sm" title="Email đã được xác minh">
                        Đã xác minh
                      </Badge>
                    ) : (
                      <Badge
                        variant="warn"
                        size="sm"
                        title="Chưa chứng minh được email này thuộc về người dùng. Cân nhắc trước khi trao quyền cao."
                      >
                        Chưa xác minh email
                      </Badge>
                    )}
                    {!m.is_active ? (
                      <Badge variant="warn" size="sm">
                        Đã khoá
                      </Badge>
                    ) : null}
                    {m.pending_activation ? (
                      <Badge
                        variant="neutral"
                        size="sm"
                        title={
                          m.temp_password_expires_at
                            ? `Mật khẩu tạm hết hạn ${formatDate(m.temp_password_expires_at)}`
                            : "Chưa đổi mật khẩu tạm"
                        }
                      >
                        Chờ kích hoạt
                      </Badge>
                    ) : null}
                  </div>
                  <div className="ce-members-actions">
                    <select
                      className="ce-select ce-members-role"
                      aria-label={`Vai trò của ${m.email}`}
                      value={m.role}
                      disabled={locked}
                      onChange={(e) =>
                        update.mutate({ id: m.id, patch: { role: e.target.value as WorkspaceRole } })
                      }
                    >
                      {roleChoices(m).map((o) => (
                        <option key={o.role} value={o.role} disabled={o.legacy}>
                          {o.legacy
                            ? `${WORKSPACE_ROLE_LABEL[o.role]} (vai trò cũ)`
                            : roleLabel(o.role)}
                        </option>
                      ))}
                    </select>
                    {familyPlan && m.is_active ? null : (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={locked}
                        onClick={() =>
                          update.mutate({ id: m.id, patch: { is_active: !m.is_active } })
                        }
                      >
                        {m.is_active ? "Khoá" : "Mở khoá"}
                      </Button>
                    )}
                    {m.account_kind === "managed" && !isMe ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={locked || reissue.isPending}
                        onClick={() => {
                          if (
                            window.confirm(
                              `Cấp mật khẩu tạm mới cho ${m.email}? Mật khẩu cũ và các phiên đang mở của họ sẽ mất hiệu lực.`,
                            )
                          ) {
                            reissue.mutate(m.id);
                          }
                        }}
                      >
                        Cấp lại mật khẩu
                      </Button>
                    ) : null}
                    {m.account_kind === "managed" && !isMe ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={locked || resetMfa.isPending}
                        onClick={() => {
                          if (
                            window.confirm(
                              `Gỡ xác thực 2 lớp của ${m.email}? Chỉ làm khi đã xác minh đúng người mất thiết bị. Các phiên đang mở của họ sẽ bị đăng xuất.`,
                            )
                          ) {
                            resetMfa.mutate(m.id);
                          }
                        }}
                      >
                        Gỡ MFA
                      </Button>
                    ) : null}
                    <Button
                      type="button"
                      variant="danger"
                      size="sm"
                      disabled={locked}
                      onClick={() => {
                        const who = isMe ? "chính bạn" : m.email;
                        const warning =
                          m.account_kind === "managed"
                            ? `Gỡ ${who} khỏi ${session?.tenantName}? Tài khoản công ty sẽ bị XOÁ và không hoàn tác được.`
                            : `Gỡ ${who} khỏi ${session?.tenantName}?`;
                        if (window.confirm(warning)) {
                          remove.mutate(m.id);
                        }
                      }}
                    >
                      Gỡ
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
          {isEnterprise ? (
            <p className="ce-text-muted-sm" style={{ marginTop: 12 }}>
              <UserIcon size={13} /> Quyền xem repo cấp cho từng người ở thẻ &quot;Quyền xem
              repo&quot; bên dưới, cấp theo nhóm và xem ma trận ở trang{" "}
              <Link to={CONSOLE_PATHS.access}>Nhóm &amp; quyền repo</Link>.
            </p>
          ) : null}
        </CardContent>
      </Card>

      {/* Quyền xem repo của từng người. Enterprise cấp theo người ở đây và theo nhóm ở trang
          Nhóm & quyền repo (trang đó dẫn về đây cho phần theo người). Teams luôn hiện, kể cả khi
          chưa có ai, để chủ nhà khoá repo trước khi mời người đầu tiên (repo ở chế độ "mọi
          thành viên" thì người mới vào thấy ngay). */}
      {plan.data === undefined || (!isEnterprise && !isTeams && (members.data?.length ?? 0) < 2)
        ? null : <RepoAccessCard members={members.data ?? []} company={isEnterprise} />}
    </div>
  );
}

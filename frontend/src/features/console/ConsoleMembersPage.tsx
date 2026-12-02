import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "../../api/client";
import { ErrorBox } from "../../components/common";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import {
  AlertTriangleIcon,
  CopyIcon,
  MailIcon,
  UserIcon,
  UsersIcon,
} from "../../components/ui/Icons";
import { InputField, SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { type MockUser, type UserRole, currentUserOf, useAuthStore } from "../auth/authStore";
import { validateEmail, validateRequiredText } from "../auth/validation";
import { RemoteMembersPage } from "./RemoteMembersPage";

/**
 * Quản trị thành viên (/console/members, chỉ admin; route bọc RequireAdmin).
 * Quy tắc nằm ở authStore (inviteMember, setMemberRole, setMemberActive, setRepoAccess):
 * chỉ admin, cùng workspace, luôn còn ít nhất một admin, không tự vô hiệu hoá mình,
 * vô hiệu hoá thì thu hồi ngay phiên và token. Trang này chỉ hiển thị và báo lỗi.
 */

const ROLE_LABEL: Record<UserRole, string> = { admin: "Admin", developer: "Developer" };

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ""}${parts[parts.length - 1][0] ?? ""}`.toUpperCase();
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Đã sao chép mật khẩu tạm");
  } catch {
    toast.warn("Không sao chép tự động được", "Hãy chọn và sao chép thủ công.");
  }
}

/** Phiên thật (backend) dùng RemoteMembersPage; phiên demo dùng bản lưu trên trình duyệt. */
export function ConsoleMembersPage() {
  const isRemote = useAuthStore((s) => s.session?.source === "api");
  return isRemote ? <RemoteMembersPage /> : <DemoMembersPage />;
}

function DemoMembersPage() {
  const session = useAuthStore((s) => s.session);
  const users = useAuthStore((s) => s.users);
  const repoAccess = useAuthStore((s) => s.repoAccess);
  const inviteMember = useAuthStore((s) => s.inviteMember);
  const setMemberRole = useAuthStore((s) => s.setMemberRole);
  const setMemberActive = useAuthStore((s) => s.setMemberActive);
  const setRepoAccess = useAuthStore((s) => s.setRepoAccess);
  const repos = useQuery({ queryKey: ["repos"], queryFn: api.repos });

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<UserRole>("developer");
  const [errors, setErrors] = useState<{ name?: string | null; email?: string | null }>({});
  const [created, setCreated] = useState<{ email: string; tempPassword: string } | null>(null);
  const [openAccessFor, setOpenAccessFor] = useState<string | null>(null);

  const me = currentUserOf({ session, users });
  if (!session || !me) return null;

  const members = users.filter((u) => u.tenantId === me.tenantId);
  const repoList = repos.data ?? [];

  async function handleInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nameErr = validateRequiredText(name, "Họ và tên", 2);
    const emailErr = validateEmail(email);
    if (nameErr || emailErr) {
      setErrors({ name: nameErr, email: emailErr });
      return;
    }
    setErrors({});
    const res = await inviteMember({ name, email, role });
    if (!res.ok) {
      setErrors({ email: res.error });
      return;
    }
    setCreated({ email: email.trim().toLowerCase(), tempPassword: res.tempPassword });
    setName("");
    setEmail("");
    setRole("developer");
    toast.success("Đã tạo tài khoản", "Gửi mật khẩu tạm cho thành viên qua kênh an toàn.");
  }

  function report(result: { ok: true } | { ok: false; error: string }, okMessage: string) {
    if (result.ok) toast.success(okMessage);
    else toast.warn("Không thực hiện được", result.error);
  }

  function toggleRepo(member: MockUser, repoId: string, checked: boolean) {
    const current = repoAccess[member.id] ?? [];
    const next = checked ? [...current, repoId] : current.filter((id) => id !== repoId);
    report(setRepoAccess(member.id, next), "Đã cập nhật quyền xem repo");
  }

  return (
    <div className="ce-console-page">
      <div className="ce-console-hero">
        <UsersIcon size={28} />
        <div>
          <h1 className="ce-console-h1">Thành viên &amp; quyền repo</h1>
          <p className="ce-console-lead">
            Workspace <strong>{me.tenantName}</strong> · {members.length} thành viên. Admin xem mọi
            repo; developer chỉ xem repo được cấp.
          </p>
        </div>
      </div>

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Mời thành viên</CardTitle>
          <CardDescription>
            Tạo tài khoản với mật khẩu tạm. Thành viên phải đổi mật khẩu ở lần đăng nhập đầu.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="ce-members-invite" onSubmit={handleInvite} noValidate>
            <InputField
              id="invite-name"
              label="Họ và tên"
              leftIcon={<UserIcon size={16} />}
              value={name}
              error={errors.name}
              onChange={(e) => {
                setName(e.target.value);
                if (errors.name) setErrors((p) => ({ ...p, name: null }));
              }}
            />
            <InputField
              id="invite-email"
              label="Email công việc"
              type="email"
              leftIcon={<MailIcon size={16} />}
              value={email}
              error={errors.email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (errors.email) setErrors((p) => ({ ...p, email: null }));
              }}
            />
            <SelectField
              id="invite-role"
              label="Vai trò"
              value={role}
              onChange={(e) => setRole(e.target.value as UserRole)}
              options={[
                { value: "developer", label: "Developer — chỉ xem repo được cấp" },
                { value: "admin", label: "Admin — quản trị workspace, xem mọi repo" },
              ]}
            />
            <div className="ce-members-invite-submit">
              <Button type="submit" variant="primary" size="md">
                Tạo tài khoản
              </Button>
            </div>
          </form>

          {created ? (
            <div className="ce-profile-secret-box" role="status">
              <div className="site-cluster site-cluster--sm">
                <AlertTriangleIcon size={17} />
                <strong>Mật khẩu tạm của {created.email}: chỉ hiện một lần</strong>
              </div>
              <div className="ce-profile-secret-value">{created.tempPassword}</div>
              <div className="site-cluster site-cluster--sm">
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  leftIcon={<CopyIcon size={14} />}
                  onClick={() => void copyText(created.tempPassword)}
                >
                  Sao chép
                </Button>
                <Button type="button" variant="secondary" size="sm" onClick={() => setCreated(null)}>
                  Đã gửi — ẩn mật khẩu
                </Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Danh sách thành viên</CardTitle>
          <CardDescription>
            Đổi vai trò hoặc vô hiệu hoá có hiệu lực ngay. Vô hiệu hoá sẽ thu hồi mọi phiên đăng
            nhập và token của người đó.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {repos.error ? <ErrorBox error={repos.error} /> : null}
          <ul className="ce-members-list">
            {members.map((m) => {
              const isSelf = m.id === me.id;
              const inactive = m.isActive === false;
              const granted = repoAccess[m.id] ?? [];
              const grantedCount = granted.filter((id) => repoList.some((r) => r.id === id)).length;
              return (
                <li key={m.id} className={`ce-members-row${inactive ? " is-inactive" : ""}`}>
                  <div className="ce-members-main">
                    <span className="ce-profile-member-avatar" aria-hidden="true">
                      {initials(m.name)}
                    </span>
                    <div className="ce-members-who">
                      <div className="site-cluster site-cluster--sm">
                        <strong>{m.name}</strong>
                        {isSelf ? (
                          <Badge variant="neutral" size="sm">
                            Bạn
                          </Badge>
                        ) : null}
                        {inactive ? (
                          <Badge variant="danger" size="sm">
                            Đã vô hiệu hoá
                          </Badge>
                        ) : null}
                        {m.mustChangePassword ? (
                          <Badge variant="warn" size="sm">
                            Chưa đổi mật khẩu tạm
                          </Badge>
                        ) : null}
                      </div>
                      <span className="ce-text-muted-sm">
                        {m.email} · {m.mfaEnabled ? "MFA bật" : "MFA tắt"}
                      </span>
                    </div>
                  </div>

                  <div className="ce-members-actions">
                    <label className="sr-only" htmlFor={`role-${m.id}`}>
                      Vai trò của {m.name}
                    </label>
                    <select
                      id={`role-${m.id}`}
                      className="ce-select ce-members-role"
                      value={m.role}
                      disabled={inactive}
                      onChange={(e) =>
                        report(
                          setMemberRole(m.id, e.target.value as UserRole),
                          `Đã đổi vai trò của ${m.name}`,
                        )
                      }
                    >
                      <option value="developer">{ROLE_LABEL.developer}</option>
                      <option value="admin">{ROLE_LABEL.admin}</option>
                    </select>

                    {m.role === "developer" && !inactive ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        aria-expanded={openAccessFor === m.id}
                        onClick={() => setOpenAccessFor(openAccessFor === m.id ? null : m.id)}
                      >
                        Quyền repo ({grantedCount}/{repoList.length})
                      </Button>
                    ) : (
                      <span className="ce-text-muted-sm ce-members-allrepos">
                        {m.role === "admin" ? "Xem mọi repo" : ""}
                      </span>
                    )}

                    {isSelf ? null : (
                      <Button
                        type="button"
                        variant={inactive ? "soft" : "danger"}
                        size="sm"
                        onClick={() =>
                          report(
                            setMemberActive(m.id, inactive),
                            inactive ? `Đã kích hoạt lại ${m.name}` : `Đã vô hiệu hoá ${m.name}`,
                          )
                        }
                      >
                        {inactive ? "Kích hoạt lại" : "Vô hiệu hoá"}
                      </Button>
                    )}
                  </div>

                  {openAccessFor === m.id ? (
                    <fieldset className="ce-members-access">
                      <legend>Repo {m.name} được xem</legend>
                      {repos.isLoading ? (
                        <span className="ce-text-muted-sm">Đang tải danh sách repo…</span>
                      ) : repoList.length === 0 ? (
                        <span className="ce-text-muted-sm">Workspace chưa có repo nào.</span>
                      ) : (
                        repoList.map((r) => (
                          <label key={r.id} className="ce-checkbox-label">
                            <input
                              type="checkbox"
                              checked={granted.includes(r.id)}
                              onChange={(e) => toggleRepo(m, r.id, e.target.checked)}
                            />
                            <span>{r.name}</span>
                          </label>
                        ))
                      )}
                    </fieldset>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField, SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../auth/authStore";
import {
  type AccessGroup,
  type AccessMatrix,
  type RepoRole,
  apiErrorMessage,
  authApi,
} from "../auth/remoteAuth";
import { useTenantPlan } from "../plan/plan";
import { DomainsCard, PolicyCard } from "./CompanyPolicyCards";
import "../../styles/ops.css";

/**
 * Nhóm thành viên và ma trận "ai thấy repo nào" của công ty Enterprise (backend
 * api/routers/admin_access.py). Repo mới mặc định ở chế độ `manual`: không ai ngoài owner/admin
 * thấy cho tới khi được cấp quyền, trực tiếp (trang Thành viên) hoặc qua nhóm ở đây. Quyền hiệu
 * lực của một người là mức cao nhất trong các nguồn. Chỉ `maintainer` mới quét lại được repo.
 */

const GROUPS_KEY = ["admin", "groups"] as const;
const MATRIX_KEY = ["admin", "access-matrix"] as const;
const ROLE_LABEL: Record<RepoRole, string> = { viewer: "Xem", maintainer: "Xem + quét lại" };
const MODE_LABEL: Record<string, string> = {
  tenant: "mọi thành viên",
  manual: "chỉ người được cấp",
  github: "theo GitHub",
};

function GroupCard({
  group,
  matrix,
  onChanged,
}: {
  group: AccessGroup;
  matrix: AccessMatrix;
  onChanged: () => void;
}) {
  const [newMember, setNewMember] = useState("");
  const [newRepo, setNewRepo] = useState("");
  const [newRole, setNewRole] = useState<RepoRole>("viewer");
  const nameOf = (id: string) => matrix.members.find((m) => m.id === id)?.email ?? id;
  const repoName = (id: string) => matrix.repos.find((r) => r.id === id)?.name ?? id;

  const run = useMutation({
    mutationFn: (fn: () => Promise<unknown>) => fn(),
    onSuccess: onChanged,
    onError: (err) => toast.error("Không thực hiện được", apiErrorMessage(err)),
  });

  const freeMembers = matrix.members.filter((m) => !group.member_ids.includes(m.id));
  const freeRepos = matrix.repos.filter((r) => !group.repos.some((g) => g.repo_id === r.id));

  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <div className="site-cluster site-cluster--sm" style={{ justifyContent: "space-between" }}>
          <CardTitle>{group.name}</CardTitle>
          <Button
            type="button"
            variant="danger"
            size="sm"
            disabled={run.isPending}
            onClick={() => {
              if (window.confirm(`Xoá nhóm ${group.name}? Thành viên mất quyền repo do nhóm cấp.`)) {
                run.mutate(() => authApi.deleteGroup(group.id));
              }
            }}
          >
            Xoá nhóm
          </Button>
        </div>
        {group.description ? <CardDescription>{group.description}</CardDescription> : null}
      </CardHeader>
      <CardContent>
        <div className="site-stack site-stack--sm">
          <strong className="ce-text-sm">Thành viên ({group.member_ids.length})</strong>
          <div className="site-cluster site-cluster--sm">
            {group.member_ids.map((id) => (
              <Badge key={id} variant="neutral" size="sm">
                {nameOf(id)}{" "}
                <button
                  type="button"
                  aria-label={`Gỡ ${nameOf(id)} khỏi nhóm`}
                  onClick={() => run.mutate(() => authApi.removeGroupMember(group.id, id))}
                >
                  ×
                </button>
              </Badge>
            ))}
            {group.member_ids.length === 0 ? <span className="ce-text-muted-sm">Chưa có ai.</span> : null}
          </div>
          <div className="site-cluster site-cluster--sm" style={{ alignItems: "flex-end" }}>
            <div style={{ minWidth: 240 }}>
              <SelectField
                id={`grp-member-${group.id}`}
                label="Thêm thành viên"
                value={newMember}
                onChange={(e) => setNewMember(e.target.value)}
                options={[
                  { value: "", label: "Chọn người..." },
                  ...freeMembers.map((m) => ({ value: m.id, label: m.email })),
                ]}
              />
            </div>
            <Button
              type="button"
              variant="secondary"
              disabled={!newMember || run.isPending}
              onClick={() => {
                run.mutate(() => authApi.addGroupMember(group.id, newMember));
                setNewMember("");
              }}
            >
              Thêm
            </Button>
          </div>

          <strong className="ce-text-sm">Quyền repo của nhóm ({group.repos.length})</strong>
          <ul className="ce-members-list">
            {group.repos.map((g) => (
              <li key={g.repo_id} className="ce-members-row">
                <div className="ce-members-who">
                  <strong>{repoName(g.repo_id)}</strong>
                  <span className="ce-text-muted-sm">
                    chế độ: {MODE_LABEL[matrix.repos.find((r) => r.id === g.repo_id)?.access_mode ?? ""] ?? "?"}
                  </span>
                </div>
                <select
                  className="ce-select ce-members-role"
                  aria-label={`Quyền của nhóm trên ${repoName(g.repo_id)}`}
                  value={g.role}
                  onChange={(e) =>
                    run.mutate(() => authApi.grantGroupRepo(group.id, g.repo_id, e.target.value as RepoRole))
                  }
                >
                  <option value="viewer">{ROLE_LABEL.viewer}</option>
                  <option value="maintainer">{ROLE_LABEL.maintainer}</option>
                </select>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => run.mutate(() => authApi.revokeGroupRepo(group.id, g.repo_id))}
                >
                  Thu hồi
                </Button>
              </li>
            ))}
          </ul>
          <div className="site-cluster site-cluster--sm" style={{ alignItems: "flex-end" }}>
            <div style={{ minWidth: 220 }}>
              <SelectField
                id={`grp-repo-${group.id}`}
                label="Cấp quyền repo"
                value={newRepo}
                onChange={(e) => setNewRepo(e.target.value)}
                options={[
                  { value: "", label: "Chọn repo..." },
                  ...freeRepos.map((r) => ({ value: r.id, label: r.name })),
                ]}
              />
            </div>
            <div style={{ minWidth: 180 }}>
              <SelectField
                id={`grp-role-${group.id}`}
                label="Mức"
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as RepoRole)}
                options={[
                  { value: "viewer", label: ROLE_LABEL.viewer },
                  { value: "maintainer", label: ROLE_LABEL.maintainer },
                ]}
              />
            </div>
            <Button
              type="button"
              variant="secondary"
              disabled={!newRepo || run.isPending}
              onClick={() => {
                run.mutate(() => authApi.grantGroupRepo(group.id, newRepo, newRole));
                setNewRepo("");
              }}
            >
              Cấp
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

export function ConsoleAccessPage() {
  const isRemote = useAuthStore((s) => s.session !== null);
  const plan = useTenantPlan();
  const isEnterprise = plan.data?.plan === "enterprise";
  const client = useQueryClient();
  const enabled = isRemote && isEnterprise;

  const groups = useQuery({ queryKey: GROUPS_KEY, queryFn: authApi.groups, enabled });
  const matrix = useQuery({ queryKey: MATRIX_KEY, queryFn: authApi.accessMatrix, enabled });
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const refresh = () => {
    void client.invalidateQueries({ queryKey: GROUPS_KEY });
    void client.invalidateQueries({ queryKey: MATRIX_KEY });
    void client.invalidateQueries({ queryKey: ["repos"] });
  };

  const create = useMutation({
    mutationFn: () => authApi.createGroup({ name: name.trim(), description: description.trim() }),
    onSuccess: () => {
      setName("");
      setDescription("");
      setFormError(null);
      refresh();
    },
    onError: (err) => setFormError(apiErrorMessage(err)),
  });

  const lockdown = useMutation({
    mutationFn: () => authApi.lockdownRepos(),
    onSuccess: (res) => {
      toast.success("Đã khoá chặt", `${res.changed} repo chuyển sang "chỉ người được cấp".`);
      refresh();
    },
    onError: (err) => toast.error("Không thực hiện được", apiErrorMessage(err)),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (name.trim().length < 2) {
      setFormError("Tên nhóm cần ít nhất 2 ký tự.");
      return;
    }
    create.mutate();
  }

  if (isRemote && plan.isPending) {
    // Chưa biết gói thì chưa gắn các thẻ Enterprise (PolicyCard, DomainsCard tự gọi API và nhận
    // 403 nếu workspace không phải Enterprise).
    return (
      <div className="ce-console-page">
        <p className="ce-text-muted-sm" role="status">Đang tải...</p>
      </div>
    );
  }

  if (!isRemote || !isEnterprise) {
    return (
      <div className="ce-console-page">
        <header className="ce-console-hero">
          <h1 className="ce-console-h1">Nhóm &amp; ma trận quyền repo</h1>
          <p className="ce-console-lead">
            Chỉ có ở gói Enterprise, khi đăng nhập bằng tài khoản thật.
          </p>
        </header>
      </div>
    );
  }

  const m = matrix.data;
  const openRepos = (m?.repos ?? []).filter((r) => r.access_mode === "tenant");

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Nhóm, quyền repo &amp; chính sách</h1>
        <p className="ce-console-lead">
          Quyết định từng người xem được repo nào. Repo mới mặc định chỉ owner/admin thấy; cấp quyền
          cho nhóm hoặc cho từng người (trang Thành viên). Chỉ người có quyền &quot;Xem + quét lại&quot;
          mới quét lại được repo.
        </p>
      </header>

      <PolicyCard />
      <DomainsCard />

      {matrix.isError ? (
        <p role="alert" className="ce-text-sm">
          Không tải được: {apiErrorMessage(matrix.error)}
        </p>
      ) : null}

      {openRepos.length > 0 ? (
        <div className="ce-callout ce-callout--info" role="status">
          <div>
            {openRepos.length} repo đang ở chế độ &quot;mọi thành viên&quot; (
            {openRepos.map((r) => r.name).join(", ")}). Mọi nhân viên đều thấy các repo này.
          </div>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={lockdown.isPending}
            onClick={() => {
              if (window.confirm("Đưa mọi repo về chế độ chỉ người được cấp mới thấy?")) {
                lockdown.mutate();
              }
            }}
          >
            Khoá chặt mọi repo
          </Button>
        </div>
      ) : null}

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Tạo nhóm</CardTitle>
        </CardHeader>
        <CardContent>
          <form className="ce-members-invite" onSubmit={submit} noValidate>
            <InputField
              id="grp-name"
              label="Tên nhóm"
              placeholder="Backend"
              value={name}
              error={formError}
              onChange={(e) => {
                setName(e.target.value);
                setFormError(null);
              }}
            />
            <InputField
              id="grp-desc"
              label="Mô tả"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <div className="ce-members-invite-submit">
              <Button type="submit" variant="primary" disabled={create.isPending}>
                Tạo nhóm
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {m && groups.data ? (
        groups.data.length === 0 ? (
          <p className="ce-text-muted-sm">Chưa có nhóm nào.</p>
        ) : (
          groups.data.map((g) => <GroupCard key={g.id} group={g} matrix={m} onChanged={refresh} />)
        )
      ) : null}

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Ma trận: ai thấy repo nào</CardTitle>
          {m ? <CardDescription>{m.note}</CardDescription> : null}
        </CardHeader>
        <CardContent>
          {m && m.members.length === 0 ? (
            <p className="ce-text-muted-sm">Chưa có nhân viên nào (ngoài owner/admin).</p>
          ) : null}
          {m && m.members.length > 0 && m.repos.length === 0 ? (
            <p className="ce-text-muted-sm">Chưa có repo nào để cấp quyền. Thêm repo ở trang Repo &amp; Explorer.</p>
          ) : null}
          {m && m.members.length > 0 && m.repos.length > 0 ? (
            <div className="ce-ops-table-wrap">
              <table className="ce-ops-table">
                <thead>
                  <tr>
                    <th scope="col">Nhân viên</th>
                    {m.repos.map((r) => (
                      <th key={r.id} scope="col" title={`Chế độ: ${MODE_LABEL[r.access_mode] ?? r.access_mode}`}>
                        {r.name}
                        <div className="ce-text-muted-sm">{MODE_LABEL[r.access_mode] ?? r.access_mode}</div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {m.members.map((member) => (
                    <tr key={member.id}>
                      <td>
                        <strong>{member.name || member.email}</strong>
                        <div className="ce-text-muted-sm">
                          {member.email}
                          {member.groups.length > 0 ? ` · ${member.groups.join(", ")}` : ""}
                          {member.is_active ? "" : " · đã khoá"}
                        </div>
                      </td>
                      {m.repos.map((r) => {
                        const cell = m.cells.find((c) => c.user_id === member.id && c.repo_id === r.id);
                        return (
                          <td key={r.id}>
                            {cell ? (
                              <Badge
                                size="sm"
                                variant={cell.access === "maintainer" ? "success" : "neutral"}
                                title={`Do: ${cell.via.join(", ")}`}
                              >
                                {cell.access === "maintainer" ? "Xem + quét" : "Xem"}
                              </Badge>
                            ) : (
                              <span className="ce-text-muted-sm">—</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}

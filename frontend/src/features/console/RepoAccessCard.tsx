import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { Repo } from "../../api/types";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { type RemoteMember, apiErrorMessage, authApi } from "../auth/remoteAuth";

/**
 * Quyền xem từng repo theo từng người. Dùng API sẵn có của backend (api/routers/repos.py): đổi
 * chế độ `tenant` (mọi thành viên thấy) / `manual` (chỉ người được cấp), và cấp hay thu hồi
 * quyền xem cho từng người. Chủ nhà (owner) và admin luôn thấy mọi repo, nên chỉ các thành
 * viên còn lại mới cần được cấp. Repo private mới thêm vào (mọi repo mới ở Enterprise) mặc định
 * ở `manual`. Enterprise còn cấp theo nhóm ở trang "Nhóm & quyền repo"; quyền qua nhóm hiện ở
 * đây nhưng chỉ gỡ được ở trang đó.
 */

const REPOS_KEY = ["repos"] as const;
const accessKey = (repoId: string) => ["repo-access", repoId] as const;

const MODE_LABEL: Record<string, string> = {
  tenant: "Mọi thành viên",
  manual: "Chỉ người được cấp",
  github: "Theo GitHub (chỉ chủ nhà thấy)",
};

function RepoRow({ repo, people, everyone }: {
  repo: Repo;
  /** Người cấp được quyền (không gồm owner/admin và người bị khoá). */
  people: RemoteMember[];
  /** Mọi thành viên, để hiện tên của quyền đã cấp cho người sau đó đổi vai trò hay bị khoá. */
  everyone: RemoteMember[];
}) {
  const client = useQueryClient();
  const mode = repo.access_mode ?? "tenant";
  const manual = mode === "manual";
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState("");

  const grants = useQuery({
    queryKey: accessKey(repo.id),
    queryFn: () => authApi.repoAccess(repo.id),
    enabled: manual,
  });
  const granted = new Set((grants.data ?? []).map((g) => g.user_id));
  const nameOf = (id: string) => {
    const m = everyone.find((p) => p.id === id);
    return m ? m.name || m.email : "Người không còn trong workspace";
  };
  const free = people.filter((p) => !granted.has(p.id));

  const refresh = () => {
    void client.invalidateQueries({ queryKey: REPOS_KEY });
    void client.invalidateQueries({ queryKey: accessKey(repo.id) });
  };
  const fail = (title: string) => (err: unknown) => toast.error(title, apiErrorMessage(err));

  const setMode = useMutation({
    mutationFn: (next: "tenant" | "manual") => authApi.setRepoAccessMode(repo.id, next),
    onSuccess: (_d, next) => {
      toast.success(
        next === "manual" ? "Chỉ người được cấp mới thấy repo" : "Mọi thành viên thấy repo",
      );
      if (next === "manual") setOpen(true);
      refresh();
    },
    onError: fail("Không đổi được chế độ"),
  });
  const grant = useMutation({
    mutationFn: (userId: string) => authApi.grantRepoAccess(repo.id, userId),
    onSuccess: () => {
      setPick("");
      refresh();
    },
    onError: fail("Không cấp được quyền"),
  });
  const revoke = useMutation({
    mutationFn: (userId: string) => authApi.revokeRepoAccess(repo.id, userId),
    onSuccess: refresh,
    onError: fail("Không thu hồi được"),
  });
  const busy = setMode.isPending || grant.isPending || revoke.isPending;

  return (
    <li className="ce-members-row" style={{ alignItems: "flex-start" }}>
      <div className="ce-members-who" style={{ flexBasis: 220 }}>
        <strong>{repo.name}</strong>
        <span className="ce-text-muted-sm">
          <Badge variant={mode === "tenant" ? "neutral" : "warn"} size="sm">
            {MODE_LABEL[mode] ?? mode}
          </Badge>
          {manual && grants.data ? ` · ${grants.data.length} người được cấp` : ""}
        </span>
      </div>

      <div className="ce-members-actions">
        {manual ? (
          <Button type="button" variant="ghost" size="sm" onClick={() => setOpen((v) => !v)}>
            {open ? "Thu gọn" : "Chọn người"}
          </Button>
        ) : null}
        {mode === "github" ? null : (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={busy}
            onClick={() => setMode.mutate(manual ? "tenant" : "manual")}
          >
            {manual ? "Mở cho mọi thành viên" : "Chỉ người được cấp"}
          </Button>
        )}
      </div>

      {manual && open ? (
        <div className="site-stack site-stack--sm" style={{ flexBasis: "100%" }}>
          {grants.isLoading ? <span className="ce-text-muted-sm">Đang tải...</span> : null}
          {grants.isError ? (
            <span className="ce-field-error" role="alert">
              {apiErrorMessage(grants.error)}
            </span>
          ) : null}
          {(grants.data ?? []).length === 0 && grants.isSuccess ? (
            <span className="ce-text-muted-sm">
              Chưa cấp cho ai: chỉ chủ nhà (owner/admin) thấy repo này. Chọn người bên dưới để
              cho họ xem.
            </span>
          ) : null}
          <div className="site-cluster site-cluster--sm">
            {(grants.data ?? []).map((g) => (
              <Badge key={g.user_id} variant="neutral" size="sm">
                {nameOf(g.user_id)}
                {g.source === "manual" ? (
                  <>
                    {" "}
                    <button
                      type="button"
                      aria-label={`Thu hồi quyền xem của ${nameOf(g.user_id)}`}
                      disabled={busy}
                      onClick={() => revoke.mutate(g.user_id)}
                    >
                      ×
                    </button>
                  </>
                ) : null}
              </Badge>
            ))}
          </div>
          {people.length === 0 ? (
            <span className="ce-text-muted-sm">
              Chưa có thành viên nào để cấp. Mời người ở phần trên.
            </span>
          ) : (
            <div className="site-cluster site-cluster--sm" style={{ alignItems: "flex-end" }}>
              <div style={{ minWidth: 240 }}>
                <SelectField
                  id={`repo-access-${repo.id}`}
                  label="Cho xem repo này"
                  value={pick}
                  onChange={(e) => setPick(e.target.value)}
                  options={[
                    { value: "", label: free.length ? "Chọn người..." : "Đã cấp cho tất cả" },
                    ...free.map((m) => ({ value: m.id, label: m.name || m.email })),
                  ]}
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                disabled={!pick || busy}
                onClick={() => grant.mutate(pick)}
              >
                Cấp quyền xem
              </Button>
            </div>
          )}
        </div>
      ) : null}
    </li>
  );
}

export function RepoAccessCard({ members, company = false }: {
  members: RemoteMember[];
  /** Workspace Enterprise: lời dẫn theo vai trò owner/admin và nhắc trang nhóm. */
  company?: boolean;
}) {
  const repos = useQuery({ queryKey: REPOS_KEY, queryFn: api.repos });
  // Chủ nhà và admin luôn thấy mọi repo; khoá tài khoản thì không cần cấp.
  const people = members.filter((m) => m.role !== "owner" && m.role !== "admin" && m.is_active);

  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Quyền xem repo</CardTitle>
        <CardDescription>
          {company
            ? "Owner và admin luôn thấy mọi repo. Với thành viên khác, mỗi repo hoặc mở cho "
              + "tất cả, hoặc chỉ những người được cấp (ở đây, hoặc qua nhóm ở trang Nhóm & quyền repo). "
              + "Repo mới mặc định chỉ owner/admin thấy."
            : "Chủ nhà luôn thấy mọi repo. Với thành viên, mỗi repo hoặc mở cho tất cả, hoặc chỉ "
              + "những người bạn chọn. Repo private mới thêm mặc định chỉ chủ nhà thấy."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {repos.isError ? (
          <p className="ce-field-error" role="alert">
            {apiErrorMessage(repos.error)}
          </p>
        ) : null}
        {repos.data && repos.data.length === 0 ? (
          <p className="ce-text-muted-sm">Chưa có repo nào. Thêm repo ở trang Repo &amp; Explorer.</p>
        ) : null}
        <ul className="ce-members-list">
          {(repos.data ?? []).map((r) => (
            <RepoRow key={r.id} repo={r} people={people} everyone={members} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

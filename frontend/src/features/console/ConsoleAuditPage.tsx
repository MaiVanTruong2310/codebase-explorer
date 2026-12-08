import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { SelectField } from "../../components/ui/InputField";
import { WORKSPACE_ROLE_LABEL, type WorkspaceRole, useAuthStore } from "../auth/authStore";
import {
  type AuditAction,
  type AuditEvent,
  type AuditUser,
  apiErrorMessage,
  authApi,
} from "../auth/remoteAuth";
import { useTenantPlan } from "../plan/plan";
import "../../styles/ops.css";

/**
 * Nhật ký hoạt động của workspace đang chọn (owner/admin), dữ liệu từ GET /api/admin/audit.
 * Backend ghi sự kiện cùng giao dịch với thay đổi (auth/audit.py), nên nhật ký chỉ có việc
 * đã thật sự xảy ra. Trang chỉ đọc: không sửa hay xoá được dòng nào.
 */

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "medium" });
const PAGE_SIZE = 50;

const ACTION_LABEL: Record<AuditAction, string> = {
  "workspace.created": "Tạo workspace",
  "workspace.renamed": "Đổi tên workspace",
  "workspace.plan_changed": "Đổi gói",
  "workspace.plan_expired": "Gói hết hạn, về Starter",
  "workspace.policy_changed": "Đổi chính sách bảo mật",
  "domain.added": "Thêm domain công ty",
  "domain.verified": "Xác minh domain công ty",
  "domain.removed": "Gỡ domain công ty",
  "domain.account_reclaimed": "Gỡ tài khoản chiếm email công ty",
  "billing.plan_requested": "Yêu cầu nâng gói",
  "billing.plan_request_cancelled": "Huỷ yêu cầu nâng gói",
  "billing.plan_request_approved": "Nâng gói được duyệt",
  "billing.plan_request_rejected": "Yêu cầu nâng gói bị từ chối",
  "member.role_changed": "Đổi vai trò",
  "member.deactivated": "Khoá thành viên",
  "member.reactivated": "Mở khoá thành viên",
  "member.removed": "Gỡ thành viên",
  "member.left": "Rời workspace",
  "member.login_ips_viewed": "Xem IP đăng nhập của thành viên",
  "member.account_created": "Cấp tài khoản",
  "member.temp_password_issued": "Cấp lại mật khẩu tạm",
  "group.created": "Tạo nhóm",
  "group.updated": "Đổi tên nhóm",
  "group.deleted": "Xoá nhóm",
  "group.member_added": "Thêm vào nhóm",
  "group.member_removed": "Gỡ khỏi nhóm",
  "group.repo_granted": "Cấp quyền repo cho nhóm",
  "group.repo_revoked": "Thu hồi quyền repo của nhóm",
  "audit.exported": "Xuất nhật ký",
  "platform.tenant_provisioned": "Operator tạo công ty",
  "platform.contract_updated": "Operator đổi hạn mức hợp đồng",
  "platform.owner_reissued": "Operator cấp lại owner",
  "invite.created": "Gửi lời mời",
  "invite.revoked": "Thu hồi lời mời",
  "invite.accepted": "Nhận lời mời",
  "repo.added": "Thêm repo",
  "repo.rescanned": "Quét lại repo",
  "repo.deleted": "Xoá repo",
  "repo.access_mode_changed": "Đổi chế độ quyền repo",
  "repo.access_granted": "Cấp quyền repo",
  "repo.access_revoked": "Thu hồi quyền repo",
  "github.connected": "Kết nối GitHub",
  "github.disconnected": "Gỡ kết nối GitHub",
  "account.password_changed": "Đổi mật khẩu",
  "account.password_reset": "Đặt lại mật khẩu",
  "account.reclaimed": "Lấy lại tài khoản",
  "account.mfa_enabled": "Bật xác thực 2 lớp",
  "account.mfa_disabled": "Tắt xác thực 2 lớp",
  "account.mfa_recovery_used": "Dùng mã khôi phục",
  "account.mfa_recovery_regenerated": "Tạo lại mã khôi phục",
  "account.mfa_challenge_locked": "Khoá bước nhập mã (sai nhiều lần)",
  "account.mfa_device_changed": "Đổi thiết bị xác thực 2 lớp",
  "account.mcp_token_revoked": "Thu hồi kết nối MCP",
  "member.mfa_reset": "Gỡ xác thực 2 lớp của thành viên",
};

/** Sự kiện cần chú ý: tô màu cảnh báo. */
const WARN = new Set<AuditAction>([
  "member.removed", "member.deactivated", "invite.revoked", "repo.deleted",
  "domain.account_reclaimed",
]);

const FILTERS: AuditAction[] = [
  "member.account_created",
  "member.temp_password_issued",
  "group.created",
  "group.repo_granted",
  "group.repo_revoked",
  "audit.exported",
  "member.role_changed",
  "member.deactivated",
  "member.removed",
  "member.left",
  "member.login_ips_viewed",
  "invite.created",
  "invite.accepted",
  "invite.revoked",
  "repo.added",
  "repo.rescanned",
  "repo.deleted",
  "repo.access_mode_changed",
  "repo.access_granted",
  "repo.access_revoked",
  "github.connected",
  "github.disconnected",
  "workspace.renamed",
  "workspace.plan_changed",
  "workspace.plan_expired",
  "workspace.policy_changed",
  "domain.added",
  "domain.verified",
  "domain.removed",
  "domain.account_reclaimed",
  "billing.plan_requested",
  "billing.plan_request_approved",
  "billing.plan_request_rejected",
];

const ACCESS_MODE_LABEL: Record<string, string> = {
  tenant: "mọi thành viên",
  manual: "chỉ người được cấp",
  github: "theo GitHub",
};

function who(user: AuditUser | null): string {
  if (!user) return "tài khoản đã xoá";
  return user.name ? `${user.name} (${user.email})` : user.email;
}

function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function role(value: unknown): string {
  const v = str(value);
  return v in WORKSPACE_ROLE_LABEL ? WORKSPACE_ROLE_LABEL[v as WorkspaceRole] : v;
}

/** Chính sách công ty ({require_mfa, session_max_hours}) thành chữ ngắn. */
function policyText(value: unknown): string {
  if (typeof value !== "object" || value === null) return "?";
  const p = value as { require_mfa?: unknown; session_max_hours?: unknown };
  const mfa = p.require_mfa === true ? "bắt buộc MFA" : "không bắt buộc MFA";
  const hours = typeof p.session_max_hours === "number"
    ? `phiên tối đa ${p.session_max_hours} giờ`
    : "phiên không giới hạn";
  return `${mfa}, ${hours}`;
}

/** Mô tả một dòng bằng chữ; chỉ dùng giá trị backend đã lưu trong `details`. */
function describe(e: AuditEvent): string {
  const d = e.details;
  switch (e.action) {
    case "member.role_changed":
      return `${who(e.target)}: ${role(d.from)} → ${role(d.to)}`;
    case "member.deactivated":
    case "member.reactivated":
      return who(e.target);
    case "member.removed":
      // Tài khoản công ty bị xoá khi gỡ: nhật ký giữ email trong `details`.
      return `${d.email ? str(d.email) : who(e.target)} (${role(d.role)})`;
    case "member.account_created":
      return `${who(e.target)} · ${role(d.role)}`;
    case "member.temp_password_issued":
      return who(e.target);
    case "group.created":
    case "group.deleted":
      return str(d.name);
    case "group.updated":
      return `${str(d.from)} → ${str(d.name)}`;
    case "group.member_added":
    case "group.member_removed":
      return `${who(e.target)} · ${str(d.name)}`;
    case "group.repo_granted":
    case "group.repo_revoked":
      return `${str(d.group)} · ${str(d.name)} · ${str(d.role)}`;
    case "audit.exported":
      return `${str(d.format).toUpperCase()} · ${typeof d.rows === "number" ? d.rows : 0} dòng`;
    case "platform.tenant_provisioned":
      return `${str(d.name)} · ${str(d.domain)}`;
    case "platform.owner_reissued":
      return `${str(d.email)} · ${str(d.reason)}`;
    case "platform.contract_updated":
      return "";
    case "member.left":
      return `${role(d.role)}`;
    case "account.mcp_token_revoked":
      // Người dùng tự thu hồi một kết nối Claude của mình trong workspace này.
      return d.family_id ? `Kết nối ${str(d.family_id).slice(0, 8)}` : "";
    case "member.login_ips_viewed":
      return typeof d.members === "number" ? `${d.members} thành viên` : "";
    case "invite.created":
    case "invite.revoked":
      return `${str(d.email)} · ${role(d.role)}`;
    case "invite.accepted":
      return `${str(d.email)} · ${role(d.role)}${d.new_account ? " · tài khoản mới" : ""}`;
    case "repo.added":
      return d.url ? `${str(d.name)} · ${str(d.url)}` : `${str(d.name)} · thư mục trên máy chủ`;
    case "repo.rescanned":
      return d.commit ? `${str(d.name)} · commit ${str(d.commit).slice(0, 7)}` : str(d.name);
    case "repo.deleted":
      return `${str(d.name)} · ${str(d.source) === "github" ? "GitHub" : "thư mục trên máy chủ"}`;
    case "repo.access_mode_changed":
      return `${str(d.name)}: ${ACCESS_MODE_LABEL[str(d.from)] ?? str(d.from)} → ${
        ACCESS_MODE_LABEL[str(d.to)] ?? str(d.to)
      }`;
    case "repo.access_granted":
      return `${str(d.name)} · ${who(e.target)} · ${str(d.role)}`;
    case "repo.access_revoked":
      return `${str(d.name)} · ${who(e.target)}`;
    case "github.connected":
      return str(d.account);
    case "github.disconnected":
      return `${str(d.account)}${d.reason === "uninstalled" ? " · App bị gỡ trên GitHub" : ""}`;
    case "workspace.created":
      return str(d.name);
    case "workspace.renamed":
      return `${str(d.from)} → ${str(d.to)}`;
    case "workspace.plan_changed":
    case "workspace.plan_expired":
      return `${str(d.from)} → ${str(d.to)}`;
    case "workspace.policy_changed":
      return `${policyText(d.from)} → ${policyText(d.to)}`;
    case "domain.added":
    case "domain.verified":
    case "domain.removed":
      return str(d.domain);
    case "domain.account_reclaimed":
      return `${str(d.email)} · chưa xác minh email${
        typeof d.workspaces_removed === "number" && d.workspaces_removed > 0
          ? ` · xoá ${d.workspaces_removed} workspace riêng`
          : ""
      }`;
    case "billing.plan_requested":
    case "billing.plan_request_cancelled":
    case "billing.plan_request_approved":
    case "billing.plan_request_rejected":
      return `${d.kind === "renewal" ? `Gia hạn ${str(d.to)}` : `${str(d.from)} → ${str(d.to)}`}`
        + ` · ${str(d.reference)}${
        d.note ? ` · ${str(d.note)}` : ""
      }`;
    default:
      return "";
  }
}

export function ConsoleAuditPage() {
  const isRemote = useAuthStore((s) => s.session !== null);
  const [action, setAction] = useState<AuditAction | "">("");

  const query = useInfiniteQuery({
    queryKey: ["admin", "audit", action],
    enabled: isRemote,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      authApi.audit({ before: pageParam, action: action || null, limit: PAGE_SIZE }),
    getNextPageParam: (last) => last.next_before,
  });

  const events = query.data?.pages.flatMap((p) => p.items) ?? [];
  const canExport = useTenantPlan().data?.plan === "enterprise";
  const exportHref = (format: "csv" | "json") =>
    `/api/admin/audit/export?format=${format}${action ? `&action=${encodeURIComponent(action)}` : ""}`;

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Nhật ký hoạt động</h1>
        <p className="ce-console-lead">
          Thay đổi về thành viên, lời mời, repo và cài đặt của workspace này, mới nhất trước.
          Không sửa hay xoá được từ giao diện. Xoá workspace thì nhật ký bị xoá theo.
        </p>
      </header>

      {!isRemote ? (
        <p className="ce-text-muted-sm">
          Cần đăng nhập để xem nhật ký.
        </p>
      ) : (
        <div className="site-stack site-stack--sm">
          <div style={{ maxWidth: 320 }}>
            <SelectField
              id="audit-action"
              label="Loại sự kiện"
              value={action}
              onChange={(e) => setAction(e.target.value as AuditAction | "")}
              options={[
                { value: "", label: "Tất cả" },
                ...FILTERS.map((a) => ({ value: a, label: ACTION_LABEL[a] })),
              ]}
            />
          </div>
          {canExport ? (
            <p className="ce-text-sm">
              Xuất toàn bộ nhật ký (theo loại sự kiện đang chọn):{" "}
              <a className="ce-link-accent" href={exportHref("csv")} download>
                CSV
              </a>
              {" · "}
              <a className="ce-link-accent" href={exportHref("json")} download>
                JSON
              </a>
              . Mỗi lần xuất được ghi vào nhật ký.
            </p>
          ) : null}

          {query.isError ? (
            <p role="alert" className="ce-text-sm">
              Không tải được nhật ký: {apiErrorMessage(query.error)}
            </p>
          ) : null}

          <div className="ce-ops-table-wrap">
            <table className="ce-ops-table">
              <thead>
                <tr>
                  <th scope="col">Thời gian</th>
                  <th scope="col">Người thực hiện</th>
                  <th scope="col">Hành động</th>
                  <th scope="col">Chi tiết</th>
                  <th scope="col">IP</th>
                </tr>
              </thead>
              <tbody>
                {events.map((e) => (
                  <tr key={e.id} className={WARN.has(e.action) ? "is-warn" : undefined}>
                    <td className="site-mono">{TIME_FMT.format(new Date(e.created_at))}</td>
                    <td>{who(e.actor)}</td>
                    <td>{ACTION_LABEL[e.action] ?? e.action}</td>
                    <td>{describe(e)}</td>
                    <td className="site-mono">{e.ip ?? "—"}</td>
                  </tr>
                ))}
                {events.length === 0 && !query.isLoading ? (
                  <tr>
                    <td colSpan={5} className="muted">
                      Chưa có sự kiện nào.
                    </td>
                  </tr>
                ) : null}
                {query.isLoading ? (
                  <tr>
                    <td colSpan={5} className="muted">
                      Đang tải...
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          {query.hasNextPage ? (
            <div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={query.isFetchingNextPage}
                onClick={() => void query.fetchNextPage()}
              >
                {query.isFetchingNextPage ? "Đang tải..." : "Xem thêm"}
              </Button>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

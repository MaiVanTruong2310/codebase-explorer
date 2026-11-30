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
  "invite.created": "Gửi lời mời",
  "invite.revoked": "Thu hồi lời mời",
  "invite.accepted": "Nhận lời mời",
  "repo.added": "Thêm repo",
  "repo.rescanned": "Quét lại repo",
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
};

/** Sự kiện cần chú ý: tô màu cảnh báo. */
const WARN = new Set<AuditAction>(["member.removed", "member.deactivated", "invite.revoked"]);

const FILTERS: AuditAction[] = [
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
  "repo.access_mode_changed",
  "repo.access_granted",
  "repo.access_revoked",
  "github.connected",
  "github.disconnected",
  "workspace.renamed",
  "workspace.plan_changed",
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
      return `${who(e.target)} (${role(d.role)})`;
    case "member.left":
      return `${role(d.role)}`;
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
      return `${str(d.from)} → ${str(d.to)}`;
    case "billing.plan_requested":
    case "billing.plan_request_cancelled":
    case "billing.plan_request_approved":
    case "billing.plan_request_rejected":
      return `${str(d.from)} → ${str(d.to)} · ${str(d.reference)}${
        d.note ? ` · ${str(d.note)}` : ""
      }`;
    default:
      return "";
  }
}

export function ConsoleAuditPage() {
  const isRemote = useAuthStore((s) => s.session?.source === "api");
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
          Nhật ký chỉ có khi đăng nhập bằng tài khoản thật; phiên demo không ghi nhật ký.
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

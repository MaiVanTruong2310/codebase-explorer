import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InfoIcon } from "../../components/ui/Icons";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { toast } from "../../components/ui/Toast";
import { MCP_GRANTS_KEY as GRANTS_KEY, type McpGrant, authApi } from "../auth/remoteAuth";
import { McpConnectStepsCard, McpServerUrlCard, McpToolsCard } from "../mcp/McpConnect";

function when(value: string | null): string {
  return value ? new Date(value).toLocaleString("vi-VN") : "chưa dùng";
}

/** Kết nối MCP đang uỷ quyền (backend `GET/DELETE /api/me/mcp-tokens`). */
function McpGrantsCard() {
  const qc = useQueryClient();
  const grants = useQuery({ queryKey: GRANTS_KEY, queryFn: authApi.mcpGrants });
  const revoke = useMutation({
    mutationFn: (familyId: string) => authApi.revokeMcpGrant(familyId),
    onSuccess: () => {
      toast.success("Đã thu hồi kết nối");
      void qc.invalidateQueries({ queryKey: GRANTS_KEY });
    },
    onError: () => toast.error("Không thu hồi được kết nối"),
  });

  const rows: McpGrant[] = grants.data ?? [];
  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Kết nối đang hoạt động</CardTitle>
        <CardDescription>
          Ứng dụng đang được phép đọc đồ thị code thay bạn. Thu hồi thì ứng dụng mất quyền ngay
          và phải đăng nhập lại.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {grants.isLoading ? <span className="ce-text-muted-sm">Đang tải…</span> : null}
        {grants.isError ? (
          <span className="ce-text-muted-sm">Không tải được danh sách kết nối.</span>
        ) : null}
        {grants.isSuccess && rows.length === 0 ? (
          <span className="ce-text-muted-sm">Chưa có kết nối nào.</span>
        ) : null}
        <ul className="site-stack site-stack--sm">
          {rows.map((g) => (
            <li key={g.family_id} className="site-cluster site-cluster--sm">
              <span>
                <strong>{g.client_name ?? "Ứng dụng không tên"}</strong>
                {" · "}{g.workspace_name}
                <span className="ce-text-muted-sm">
                  {" · "}kết nối {when(g.created_at)} · dùng gần nhất {when(g.last_used_at)}
                </span>
              </span>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={revoke.isPending}
                onClick={() => {
                  if (window.confirm("Thu hồi kết nối này?")) revoke.mutate(g.family_id);
                }}
              >
                Thu hồi
              </Button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

/** Tab "Kết nối MCP" trong cài đặt tài khoản (khối dùng chung ở features/mcp/McpConnect.tsx). */
export function McpConnectTab() {
  return (
    <div className="site-stack">
      <div className="ce-callout ce-callout--info" role="status">
        <InfoIcon size={17} />
        <span>
          Claude kết nối bằng đăng nhập (OAuth), không cần tạo token. Khi kết nối, trình duyệt
          mở trang đồng ý của Codebase Explorer để bạn chọn workspace. Claude chỉ đọc đồ thị
          code (tên, đường dẫn, số dòng, lời gọi), không đọc mã nguồn và không thay đổi dữ liệu.
        </span>
      </div>

      <McpServerUrlCard />
      <McpGrantsCard />
      <McpConnectStepsCard />
      <McpToolsCard />

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Quyền truy cập</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="site-stack site-stack--sm">
            <li>
              Bị gỡ khỏi workspace hoặc tài khoản bị khoá thì kết nối mất quyền ngay ở lần gọi
              tiếp theo.
            </li>
            <li>
              Đổi hoặc đặt lại mật khẩu, bật hoặc đổi thiết bị xác thực 2 lớp sẽ thu hồi mọi
              kết nối. Đăng xuất khỏi trình duyệt <strong>không</strong> thu hồi kết nối MCP: muốn
              cắt một kết nối, bấm "Thu hồi" ở thẻ kết nối phía trên.
            </li>
            <li>Token truy cập hết hạn sau 1 giờ; Claude tự gia hạn khi bạn còn dùng.</li>
            <li>
              Token cá nhân cho ứng dụng không hỗ trợ đăng nhập OAuth <PlannedTag />
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}

import { useQuery } from "@tanstack/react-query";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { ClockIcon, RefreshIcon } from "../../components/ui/Icons";
import { fetchMaintenance, returnPath } from "../../features/maintenance/maintenance";
import "../../styles/pages-auth.css";

const POLL_MS = 30_000;
const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

/**
 * Trang bảo trì. Người dùng được chuyển tới đây khi API trả 503 `maintenance`. Trang tự hỏi
 * lại trạng thái mỗi 30 giây; bảo trì xong thì hiện nút quay lại trang đang dùng.
 */
export function MaintenancePage() {
  const status = useQuery({
    queryKey: ["maintenance"],
    queryFn: fetchMaintenance,
    refetchInterval: POLL_MS,
    retry: false,
  });
  const data = status.data;
  const done = data !== undefined && !data.enabled;
  const endsAt = data?.ends_at ? TIME_FMT.format(new Date(data.ends_at)) : null;

  return (
    <SiteLayout>
      <section className="site-section site-dot-grid ce-error-shell">
        <div className="site-container">
          <Card variant="elevated" padding="none" className="ce-error-card">
            <CardHeader>
              <div className="ce-error-code-row">
                <Badge variant={done ? "success" : "warn"} size="md" mono>
                  {done ? "Đã hoạt động lại" : "Đang bảo trì"}
                </Badge>
                {endsAt && !done ? (
                  <span className="ce-text-muted-sm">
                    <span className="site-cluster site-cluster--sm">
                      <ClockIcon size={15} /> Dự kiến xong lúc {endsAt}
                    </span>
                  </span>
                ) : null}
              </div>
              <CardTitle as="h1">
                {done ? "Bảo trì đã xong" : "Hệ thống đang bảo trì"}
              </CardTitle>
              <CardDescription>
                {done
                  ? "Dịch vụ đã hoạt động bình thường. Bạn có thể quay lại trang đang dùng."
                  : (data?.message ??
                    "Hệ thống đang được bảo trì để nâng cấp. Vui lòng quay lại sau ít phút.")}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="site-stack">
                {!done ? (
                  <p className="ce-text-muted-sm">
                    Trong lúc bảo trì, tạm thời không đăng nhập và không dùng được console. Dữ liệu
                    của bạn không bị ảnh hưởng. Trang này tự kiểm tra lại mỗi 30 giây.
                  </p>
                ) : null}
                <div className="ce-error-actions">
                  {done ? (
                    <ButtonLink to={returnPath()} variant="primary" size="md">
                      Quay lại
                    </ButtonLink>
                  ) : (
                    <Button
                      type="button"
                      variant="secondary"
                      size="md"
                      leftIcon={<RefreshIcon size={16} />}
                      disabled={status.isFetching}
                      onClick={() => void status.refetch()}
                    >
                      {status.isFetching ? "Đang kiểm tra..." : "Kiểm tra lại"}
                    </Button>
                  )}
                  <ButtonLink to="/" variant="ghost" size="md">
                    Về trang chủ
                  </ButtonLink>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

import { Link, useRouter } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { SnowflakeStage } from "../../components/ui/SnowflakeStage";
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  ArrowLeftIcon,
  ArrowRightIcon,
  RefreshIcon,
  ShieldCheckIcon,
} from "../../components/ui/Icons";
import "../../styles/pages-auth.css";

export interface ErrorPageProps {
  code?: 403 | 404 | 500;
  onRetry?: () => void;
}

const ERROR_DETAILS = {
  403: {
    badgeVariant: "warn" as const,
    title: "403 — Không có quyền truy cập",
    description:
      "Tài khoản hiện tại không đủ quyền RBAC (Admin/Developer) hoặc chưa được cấp quyền xem tài nguyên trong workspace này.",
    hints: [
      "Vai trò Developer chỉ xem được thông tin gói & KMS ở chế độ chỉ đọc.",
      "Liên hệ Admin Workspace để kiểm tra phân quyền repo_access.",
    ],
  },
  404: {
    badgeVariant: "neutral" as const,
    title: "404 — Không tìm thấy trang hoặc tài nguyên",
    description:
      "Đường dẫn không tồn tại hoặc tài nguyên không thuộc quyền truy cập của workspace hiện tại.",
    hints: [
      "Vì lý do bảo mật đa tenant, repository không tồn tại và repository của tenant khác đều trả cùng trạng thái 404.",
      "Kiểm tra lại URL hoặc mở Demo Sandbox để khám phá kho mã nguồn mẫu.",
    ],
  },
  500: {
    badgeVariant: "danger" as const,
    title: "500 — Đã xảy ra sự cố tạm thời",
    description:
      "Hệ thống chưa thể hoàn tất thao tác vào lúc này. Không có dữ liệu mã nguồn nào bị lộ; bạn có thể thử lại hoặc chuyển sang Demo Sandbox ngoại tuyến.",
    hints: [
      "Thử tải lại trang hoặc kiểm tra trạng thái các dịch vụ tại trang Cập nhật.",
      "Sử dụng Demo Sandbox (/app?demo=1) để tiếp tục trải nghiệm giao diện không cần backend.",
    ],
  },
};

const POPULAR_LINKS = [
  { to: "/", label: "Trang chủ" },
  { to: "/docs", label: "Tài liệu kỹ thuật" },
  { to: "/pricing", label: "Bảng giá" },
  { to: "/app?demo=1", label: "Demo Sandbox" },
];

/** Trang lỗi chuẩn hóa cho 403, 404 (bảo mật cross-tenant) và 500 khôi phục sự cố. */
export function ErrorPage({ code = 404, onRetry }: ErrorPageProps) {
  const { pathname, search, navigate } = useRouter();
  const detail = ERROR_DETAILS[code];
  const fullRequestedPath = `${pathname}${search}`;

  function handleGoBack() {
    if (window.history.length > 1) {
      window.history.back();
    } else {
      navigate("/");
    }
  }

  return (
    <SiteLayout>
      <section className="site-section site-dot-grid ce-error-shell">
        <div className="site-container">
          <Card variant="elevated" padding="none" className="ce-error-card">
            <CardHeader>
              {code === 404 ? (
                <div className="ce-error-flake">
                  <SnowflakeStage stage={3} broken size={72} />
                  <span className="ce-text-muted-sm">Không tìm thấy cạnh nào dẫn tới trang này.</span>
                </div>
              ) : null}
              <div className="ce-error-code-row">
                <Badge variant={detail.badgeVariant} size="md" mono>
                  HTTP {code}
                </Badge>
                <span className="ce-text-muted-sm">
                  {code === 403 ? (
                    <span className="site-cluster site-cluster--sm">
                      <ShieldCheckIcon size={15} /> Kiểm soát quyền RBAC
                    </span>
                  ) : code === 500 ? (
                    <span className="site-cluster site-cluster--sm">
                      <AlertCircleIcon size={15} /> Khôi phục an toàn
                    </span>
                  ) : (
                    <span className="site-cluster site-cluster--sm">
                      <AlertTriangleIcon size={15} /> Bảo vệ cách ly tenant
                    </span>
                  )}
                </span>
              </div>

              <CardTitle as="h1">{detail.title}</CardTitle>
              <CardDescription>{detail.description}</CardDescription>
            </CardHeader>

            <CardContent>
              <div className="site-stack">
                <code className="ce-error-path">{fullRequestedPath}</code>

                <ul className="ce-error-hints">
                  {detail.hints.map((hint) => (
                    <li key={hint}>{hint}</li>
                  ))}
                </ul>

                <div className="ce-error-actions">
                  {code === 403 ? (
                    <>
                      <ButtonLink to="/console" variant="primary" size="md">
                        Về console
                      </ButtonLink>
                      <ButtonLink to="/" variant="secondary" size="md">
                        Về Trang chủ
                      </ButtonLink>
                      <ButtonLink to="/login" variant="soft" size="md">
                        Đổi tài khoản
                      </ButtonLink>
                      <ButtonLink to="/contact" variant="ghost" size="md">
                        Liên hệ quản trị viên
                      </ButtonLink>
                    </>
                  ) : code === 500 ? (
                    <>
                      <Button
                        type="button"
                        variant="primary"
                        size="md"
                        leftIcon={<RefreshIcon size={15} />}
                        onClick={() => {
                          if (onRetry) {
                            onRetry();
                          } else {
                            window.location.reload();
                          }
                        }}
                      >
                        Thử lại
                      </Button>
                      <ButtonLink to="/app?demo=1" variant="soft" size="md">
                        Mở Demo Sandbox
                      </ButtonLink>
                      <ButtonLink to="/changelog" variant="secondary" size="md">
                        Trạng thái hệ thống
                      </ButtonLink>
                      <ButtonLink to="/contact" variant="ghost" size="md">
                        Báo sự cố
                      </ButtonLink>
                    </>
                  ) : (
                    <>
                      <ButtonLink to="/" variant="primary" size="md">
                        Về Trang chủ
                      </ButtonLink>
                      <ButtonLink to="/app?demo=1" variant="soft" size="md">
                        Mở Demo Sandbox
                      </ButtonLink>
                      <Button
                        type="button"
                        variant="secondary"
                        size="md"
                        leftIcon={<ArrowLeftIcon size={15} />}
                        onClick={handleGoBack}
                      >
                        Quay lại
                      </Button>
                    </>
                  )}
                </div>

                {code === 404 ? (
                  <div className="site-stack site-stack--sm">
                    <span className="ce-section-kicker">Các trang phổ biến</span>
                    <div className="ce-error-links-grid">
                      {POPULAR_LINKS.map((item) => (
                        <Link key={item.to} to={item.to} className="ce-error-quick-link">
                          <span>{item.label}</span>
                          <ArrowRightIcon size={14} />
                        </Link>
                      ))}
                    </div>
                  </div>
                ) : null}

                <div className="ce-error-switcher">
                  <span className="ce-text-muted-xs">Kiểm tra nhanh:</span>
                  {([403, 404, 500] as const).map((c) => (
                    <ButtonLink
                      key={c}
                      to={`/${c}`}
                      variant={code === c ? "soft" : "ghost"}
                      size="sm"
                    >
                      {c}
                    </ButtonLink>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default ErrorPage;

import "../../styles/pages-marketing.css";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { CodeBlock } from "../../components/ui/CodeBlock";
import {
  ArrowRightIcon,
  DatabaseIcon,
  KeyIcon,
  LockIcon,
  ShieldCheckIcon,
} from "../../components/ui/Icons";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { Tabs, type TabItem } from "../../components/ui/Tabs";

/**
 * Trang bảo mật (/security). Phần đã có code (không lưu mã nguồn, trình đọc code an toàn,
 * cách ly tenant) được trình bày trước; phần theo thiết kế (KMS BYOK, phân quyền theo repo,
 * che log) gắn nhãn "Sắp có".
 */

const IAM_KEY_POLICY_JSON = `{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "CodebaseExplorerTenantByokPolicy",
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::<account>:role/codebase-explorer-worker"
      },
      "Action": ["kms:GenerateDataKey", "kms:Decrypt"],
      "Resource": "*",
      "Condition": {
        "StringEquals": {
          "kms:EncryptionContext:tenant_id": "\${tenant_id}"
        }
      }
    }
  ]
}`;

interface LimitRow {
  control: string;
  limit: string;
  module: string;
  effect: string;
  planned?: boolean;
}

const SCAN_LIMITS_ROWS: LimitRow[] = [
  {
    control: "Kích thước file",
    limit: "≤ 5 MB",
    module: "analysis/discover/limits.py",
    effect: "Bỏ qua file quá lớn (thường là file sinh tự động) để bảo vệ bộ nhớ parser.",
  },
  {
    control: "Số file mỗi repo",
    limit: "≤ 20.000 file",
    module: "analysis/discover/limits.py",
    effect: "Dừng quét với RepoTooLargeError. Django có 2.937 file.",
  },
  {
    control: "Đọc code mỗi lần",
    limit: "≤ 2.000 dòng",
    module: "analysis/discover/code_reader.py",
    effect: "Không thể tải cả repo qua GET /code trong một yêu cầu.",
  },
  {
    control: "Đường dẫn & symlink",
    limit: "Chặn '..', đường dẫn tuyệt đối, symlink",
    module: "analysis/discover/code_reader.py",
    effect: "Kiểm tra từng thành phần đường dẫn trước khi mở file.",
  },
  {
    control: "Độ sâu duyệt đồ thị",
    limit: "1..10 (impact mặc định 5)",
    module: "store/queries/_walk.py",
    effect: "Recursive CTE có trần độ sâu, tránh bùng nổ trên repo lớn.",
  },
  {
    control: "Đăng nhập & phiên làm việc",
    limit: "Cookie HttpOnly, token lưu dạng SHA-256",
    module: "auth/sessions.py",
    effect: "Đăng xuất, đổi mật khẩu hay bị vô hiệu hoá có hiệu lực ngay ở request kế tiếp.",
  },
  {
    control: "Đăng nhập sai nhiều lần",
    limit: "10 lần / 15 phút",
    module: "auth/rate_limit.py",
    effect: "Đếm theo email và theo IP, trả 429 khi vượt ngưỡng.",
  },
  {
    control: "Che dữ liệu nhạy cảm trong log",
    limit: "Ẩn token, code, tên ký hiệu",
    module: "core/logging_redaction.py",
    effect: "Không ghi code, token hay tên ký hiệu vào log.",
    planned: true,
  },
];

const ARCHITECTURE_TABS: TabItem[] = [
  {
    id: "isolation",
    label: "Cách ly workspace",
    badge: (
      <Badge variant="success" size="sm" dot>
        Đã có
      </Badge>
    ),
    content: (
      <Card variant="muted" padding="md">
        <CardHeader>
          <CardTitle as="h3">Khóa ghép (tenant_id, repo_id) và quy tắc 404</CardTitle>
          <CardDescription>
            Dữ liệu của workspace này không lọt sang workspace khác, ở cả tầng truy vấn lẫn mã
            phản hồi HTTP. Workspace lấy từ phiên đăng nhập của người gọi, và cách ly được kiểm
            chứng bằng bộ test tenant_isolation.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="ce-sec-flow">
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">LỚP 01</span>
              <strong>Mở repo qua tenancy</strong>
              <span className="ce-mkt-muted">
                Router chỉ nhận repo qua tenancy.open_repo, hàm này kiểm tra repo thuộc tenant.
                Router không truy vấn DB trực tiếp.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">LỚP 02</span>
              <strong>Khóa ghép ở mọi bảng</strong>
              <span className="ce-mkt-muted">
                Node, cạnh và refs dùng khóa (tenant_id, repo_id, ...). Mỗi truy vấn vẫn lọc
                tenant_id ở từng bảng.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">LỚP 03</span>
              <strong>Phân quyền theo repo</strong>
              <span className="ce-mkt-muted">
                Admin chọn repo mở cho cả workspace hoặc chỉ những developer được cấp; repo không
                được xem trả 404.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">LỚP 04</span>
              <strong>404 cho mọi trường hợp</strong>
              <span className="ce-mkt-muted">
                Repo không tồn tại hay thuộc tenant khác đều trả 404, nên không dò được ID.
              </span>
            </div>
          </div>
        </CardContent>
      </Card>
    ),
  },
  {
    id: "sandbox",
    label: "Đọc code an toàn",
    badge: (
      <Badge variant="success" size="sm" dot>
        Đã có
      </Badge>
    ),
    content: (
      <Card variant="muted" padding="md">
        <CardHeader>
          <CardTitle as="h3">Không lưu mã nguồn, chỉ đọc khi bạn mở</CardTitle>
          <CardDescription>
            Database chỉ giữ vị trí. Mỗi lần xem code đều đi qua code_reader.py với các kiểm tra
            đường dẫn.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="ce-sec-flow">
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">KIỂM TRA 01</span>
              <strong>Chỉ lưu vị trí</strong>
              <span className="ce-mkt-muted">
                Đường dẫn tương đối, dòng đầu, dòng cuối và commit đã quét. Không có dòng code
                nào trong DB.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">KIỂM TRA 02</span>
              <strong>Chặn &apos;..&apos; và đường dẫn tuyệt đối</strong>
              <span className="ce-mkt-muted">
                Đường dẫn được phân tích bằng PurePosixPath và bị từ chối nếu thoát khỏi gốc repo.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">KIỂM TRA 03</span>
              <strong>Từ chối symlink</strong>
              <span className="ce-mkt-muted">
                Kiểm tra từng thư mục trên đường đi và file đích; gặp symlink là dừng.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">KIỂM TRA 04</span>
              <strong>Tối đa 2.000 dòng</strong>
              <span className="ce-mkt-muted">
                Mỗi yêu cầu GET /code trả tối đa 2.000 dòng.
              </span>
            </div>
          </div>
        </CardContent>
      </Card>
    ),
  },
  {
    id: "kms",
    label: "Mã hóa KMS BYOK",
    badge: <PlannedTag />,
    content: (
      <Card variant="muted" padding="md">
        <CardHeader>
          <CardTitle as="h3">Mã hóa phong bì bằng khóa AWS KMS của bạn</CardTitle>
          <CardDescription>
            Theo thiết kế: bạn giữ khóa (customer managed key) trên AWS KMS, ràng buộc theo
            tenant_id. Thu hồi quyền là dừng giải mã ngay.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="ce-sec-flow">
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">BƯỚC 01</span>
              <strong>Khai báo khóa</strong>
              <span className="ce-mkt-muted">
                Admin nhập ARN khóa KMS và áp dụng key policy giới hạn theo tenant_id.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">BƯỚC 02</span>
              <strong>Xin data key</strong>
              <span className="ce-mkt-muted">
                Worker gọi GenerateDataKey, giữ khóa tạm trong RAM để mã hóa tên định danh.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">BƯỚC 03</span>
              <strong>Chỉ lưu khóa đã bọc</strong>
              <span className="ce-mkt-muted">
                PostgreSQL chỉ giữ data key đã được KMS mã hóa, không bao giờ giữ khóa gốc.
              </span>
            </div>
            <div className="ce-sec-step">
              <span className="ce-sec-step-num">BƯỚC 04</span>
              <strong>Thu hồi: key_revoked</strong>
              <span className="ce-mkt-muted">
                Khi bạn thu hồi quyền KMS, tenant chuyển sang key_revoked và mọi lần giải mã dừng.
              </span>
            </div>
          </div>
        </CardContent>
      </Card>
    ),
  },
];

/** Trang kiến trúc bảo mật (/security). */
export function SecurityPage() {
  return (
    <SiteLayout className="site-shell--framed">
      {/* Hero & 4 cam kết */}
      <section className="site-section site-hero-glow">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-head">
            <div className="ce-mkt-eyebrow">
              <span className="ce-dev-shiny-badge">
                <ShieldCheckIcon size={13} />
                <span>Bảo mật & giới hạn tài nguyên</span>
              </span>
            </div>
            <h1 className="site-h1">
              Mã nguồn của bạn{" "}
              <span className="ce-dev-gradient-text">không nằm trong database</span> của chúng tôi
            </h1>
            <p className="site-lead">
              Chúng tôi không lưu nội dung code, cách ly từng workspace ở mọi bảng, và đặt giới
              hạn cho mỗi lần quét và mỗi lần đọc. Workspace Enterprise bắt buộc được MFA cho cả
              công ty; chưa có SSO doanh nghiệp. Phần nào đang phát triển được ghi rõ là{" "}
              <PlannedTag />.
            </p>
          </div>

          <div className="site-grid site-grid--4">
            <Card variant="default" padding="md" className="ce-sec-kpi">
              <CardHeader>
                <DatabaseIcon size={20} />
                <CardTitle as="h2">0 dòng code</CardTitle>
                <CardDescription>
                  trong PostgreSQL. Chỉ lưu đường dẫn, số dòng và cạnh gọi.
                </CardDescription>
              </CardHeader>
            </Card>
            <Card variant="default" padding="md" className="ce-sec-kpi">
              <CardHeader>
                <LockIcon size={20} />
                <CardTitle as="h2">404 cho tenant khác</CardTitle>
                <CardDescription>
                  Khóa ghép (tenant_id, repo_id) ở mọi bảng đồ thị.
                </CardDescription>
              </CardHeader>
            </Card>
            <Card variant="default" padding="md" className="ce-sec-kpi">
              <CardHeader>
                <ShieldCheckIcon size={20} />
                <CardTitle as="h2">2.000 dòng</CardTitle>
                <CardDescription>
                  tối đa mỗi lần đọc code; chặn &apos;..&apos; và symlink.
                </CardDescription>
              </CardHeader>
            </Card>
            <Card variant="default" padding="md" className="ce-sec-kpi">
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <KeyIcon size={20} />
                  <PlannedTag />
                </div>
                <CardTitle as="h2">KMS BYOK</CardTitle>
                <CardDescription>
                  Mã hóa tên định danh bằng khóa AWS KMS do bạn giữ.
                </CardDescription>
              </CardHeader>
            </Card>
          </div>
        </div>
      </section>

      {/* Ba lớp bảo vệ */}
      <section className="site-section">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">01 // CÁCH BẢO VỆ</span>
            <h2 className="site-h2">Ba lớp bảo vệ độc lập</h2>
            <p className="site-lead">
              Cách ly workspace và đọc code an toàn đã có; mã hóa bằng khóa của bạn đang phát
              triển.
            </p>
          </div>

          <Tabs
            items={ARCHITECTURE_TABS}
            defaultValue="isolation"
            ariaLabel="Các lớp bảo vệ"
            variant="pill"
          />
        </div>
      </section>

      {/* Giới hạn tài nguyên */}
      <section className="site-section">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">02 // GIỚI HẠN</span>
            <h2 className="site-h2">Giới hạn quét và đọc</h2>
            <p className="site-lead">Các ngưỡng mặc định, đọc thẳng từ mã nguồn backend.</p>
          </div>

          <div className="ce-table-scroll" role="region" aria-label="Bảng giới hạn tài nguyên">
            <table className="ce-table">
              <thead>
                <tr>
                  <th scope="col">Kiểm soát</th>
                  <th scope="col">Ngưỡng</th>
                  <th scope="col">Mô-đun</th>
                  <th scope="col">Tác dụng</th>
                </tr>
              </thead>
              <tbody>
                {SCAN_LIMITS_ROWS.map((row) => (
                  <tr key={row.control}>
                    <th scope="row" className="ce-table-row-th">
                      {row.control}
                      {row.planned ? (
                        <>
                          {" "}
                          <PlannedTag />
                        </>
                      ) : null}
                    </th>
                    <td>{row.limit}</td>
                    <td className="site-mono">{row.module}</td>
                    <td>{row.effect}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Mẫu key policy */}
      <section className="site-section">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">03 // KMS BYOK</span>
            <h2 className="site-h2">
              Key policy tối thiểu <PlannedTag />
            </h2>
            <p className="site-lead">
              Chỉ cấp <code className="ce-mkt-inline-code">kms:GenerateDataKey</code> và{" "}
              <code className="ce-mkt-inline-code">kms:Decrypt</code>, với điều kiện khớp đúng{" "}
              <code className="ce-mkt-inline-code">kms:EncryptionContext:tenant_id</code>.
            </p>
          </div>

          <CodeBlock
            code={IAM_KEY_POLICY_JSON}
            language="json"
            filename="infra/customer-kms/key-policy.template.json"
            showLineNumbers
          />

          <div className="site-cluster">
            <ButtonLink
              to="/docs/kms-byok"
              variant="primary"
              size="md"
              rightIcon={<ArrowRightIcon size={15} />}
            >
              Đọc tài liệu bảo mật
            </ButtonLink>
            <ButtonLink to="/contact?plan=enterprise&topic=enterprise" variant="secondary" size="md">
              Tư vấn triển khai Enterprise
            </ButtonLink>
            <ButtonLink to="/legal" variant="ghost" size="md">
              Phụ lục xử lý mã nguồn (DPA)
            </ButtonLink>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default SecurityPage;

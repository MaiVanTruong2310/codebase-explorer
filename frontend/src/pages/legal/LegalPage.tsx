import "../../styles/pages-marketing.css";
import { useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Tabs, type TabItem } from "../../components/ui/Tabs";
import { PLAN_LIMITS_NOTE, TECH_LIMITS } from "../../features/pricing/pricingData";

type LegalTabId = "terms" | "privacy" | "dpa";

interface LegalSectionItem {
  id: string;
  heading: string;
  paragraphs: string[];
}

const LEGAL_SECTIONS: Record<LegalTabId, LegalSectionItem[]> = {
  terms: [
    {
      id: "terms-scope",
      heading: "1. Phạm vi dịch vụ B2B SaaS",
      paragraphs: [
        "Codebase Explorer cung cấp công cụ phân tích tĩnh Tree-sitter AST, bản đồ Call Graph, đánh giá phạm vi ảnh hưởng (Impact Analysis) và nhận diện tool / resource / prompt của MCP server cho mã nguồn Python và Java.",
        "Tính năng, hạn mức và thời gian phản hồi hỗ trợ của các gói Starter (Free), Pro, Teams và Enterprise BYOK theo bảng giá tại /pricing. " +
          PLAN_LIMITS_NOTE,
      ],
    },
    {
      id: "terms-rbac",
      heading: "2. Tài khoản, Workspace (Tenant) & phân quyền",
      paragraphs: [
        "Hiện có: mỗi doanh nghiệp là một workspace (tenant) riêng. Mọi bản ghi đồ thị gắn khóa ghép (tenant_id, repo_id); repo của workspace khác luôn trả 404 như repo không tồn tại.",
        "Chưa có trong bản Beta: đăng nhập và đăng ký tài khoản thật, vai trò Admin / Developer, phân quyền theo từng kho mã, MFA và MCP API Token. Trong bản Beta, mọi thao tác chạy dưới một tài khoản thử nghiệm dùng chung; không đưa mã nguồn nhạy cảm vào bản Beta công khai.",
        "Khi các tính năng trên phát hành: Quản trị viên (Admin) phân quyền thành viên (Developer) theo từng kho mã và quản lý vòng đời token; người dùng có trách nhiệm bảo mật thông tin đăng nhập, bật MFA khi được yêu cầu và thu hồi token khi thiết bị ngừng sử dụng.",
      ],
    },
    {
      id: "terms-limits",
      heading: "3. Giới hạn sử dụng hợp lệ (ScanLimits)",
      paragraphs: [
        `Nhằm bảo đảm ổn định cho toàn bộ hệ thống multi-tenant, các lượt phân tích tuân thủ ScanLimits mặc định: tối đa ${TECH_LIMITS.maxFileSize} mỗi tệp mã nguồn (tệp lớn hơn bị bỏ qua), ${TECH_LIMITS.maxFilesPerRepo} tệp mã nguồn mỗi kho mã, độ sâu duyệt đồ thị 1..${TECH_LIMITS.maxDepth} và tối đa ${TECH_LIMITS.maxCodeLines} dòng mỗi lần đọc mã.`,
      ],
    },
  ],
  privacy: [
    {
      id: "privacy-zero-code",
      heading: "1. Cam kết Zero-Source-in-DB",
      paragraphs: [
        "Codebase Explorer không lưu trữ nội dung mã nguồn của khách hàng trong cơ sở dữ liệu PostgreSQL. Hệ thống chỉ lưu trữ metadata cấu trúc AST (tên symbol, đường dẫn tương đối, số dòng và cạnh gọi hàm).",
        "Khi người dùng xem mã nguồn trực tiếp trên Explorer IDE, mô-đun code_reader.py đọc tức thời từ nguồn gốc và giới hạn tối đa 2.000 dòng cho mỗi lần truy vấn.",
      ],
    },
    {
      id: "privacy-isolation",
      heading: "2. Cách ly dữ liệu đa tenant & Quy tắc 404",
      paragraphs: [
        "Mọi bản ghi đồ thị được gắn khóa ghép bắt buộc (tenant_id, repo_id). Mọi truy vấn tới tài nguyên không thuộc tenant hiện tại đều trả về HTTP 404 đồng nhất để loại bỏ nguy cơ dò tìm tài nguyên chéo công ty.",
      ],
    },
    {
      id: "privacy-redaction",
      heading: "3. Lọc nhật ký hệ thống & Quyền xóa dữ liệu",
      paragraphs: [
        "Bộ lọc che dữ liệu nhạy cảm trong nhật ký (loại bỏ token, thông tin xác thực và tên symbol trước khi ghi log) đang phát triển, chưa có trong bản Beta.",
        "Khách hàng có quyền yêu cầu xóa toàn bộ metadata đồ thị khi chấm dứt sử dụng dịch vụ.",
      ],
    },
  ],
  dpa: [
    {
      id: "dpa-reader",
      heading: "1. Cơ chế đọc mã nguồn sandbox (code_reader.py)",
      paragraphs: [
        "Tệp nguồn chỉ được đọc khi người dùng mở một node, qua repo thuộc đúng workspace. Đường dẫn luôn được kiểm tra: từ chối đường dẫn tuyệt đối và '..', chặn mọi liên kết tượng trưng (symlink), tối đa 2.000 dòng mỗi lần.",
        "Kiểm tra người dùng đã xác thực và quyền xem theo từng kho mã sẽ được thêm khi có đăng nhập; bản Beta chưa có hai lớp này.",
      ],
    },
    {
      id: "dpa-kms",
      heading: "2. Mã hóa phong bì AWS KMS BYOK & Thu hồi khóa (đang phát triển)",
      paragraphs: [
        "Tính năng này chưa có trong bản Beta; mục này mô tả cách nó sẽ hoạt động khi phát hành. Với khách hàng gói Enterprise BYOK, tên biến và định danh symbol sẽ được mã hóa bằng Data Encryption Key (DEK) cấp bởi Customer Managed Key trên AWS KMS, thông qua cặp quyền kms:GenerateDataKey và kms:Decrypt kèm EncryptionContext tenant_id.",
        "Khách hàng có toàn quyền thu hồi khóa bất kỳ lúc nào trên AWS IAM. Khi phát hiện thu hồi, hệ thống sẽ chuyển trạng thái sang key_revoked và ngừng mọi tiến trình giải mã ngay lập tức.",
      ],
    },
    {
      id: "dpa-retention",
      heading: "3. Xử lý mã nguồn khi phân tích",
      paragraphs: [
        "Bản Beta phân tích trực tiếp thư mục repo trên máy chạy backend, không tạo bản sao tạm và không ghi nội dung mã vào database. Mỗi lần quét lại, đồ thị cũ của repo được xóa và ghi lại trong cùng một giao dịch.",
        "Khi có đồng bộ GitHub (đang phát triển), mã nguồn tải về worker để phân tích sẽ được xóa ngay sau khi ghi xong đồ thị.",
      ],
    },
  ],
};

function resolveLegalTab(raw: string | null): LegalTabId {
  if (raw === "terms" || raw === "privacy" || raw === "dpa") {
    return raw;
  }
  return "terms";
}

/** Trang Điều khoản sử dụng, Chính sách bảo mật & Phụ lục xử lý mã nguồn (/legal). */
export function LegalPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = resolveLegalTab(searchParams.get("tab"));

  function handleTabChange(nextId: string) {
    const resolved = resolveLegalTab(nextId);
    setSearchParams({ tab: resolved }, { replace: true });
  }

  function renderTabLayout(tabId: LegalTabId) {
    const sections = LEGAL_SECTIONS[tabId];
    return (
      <div className="ce-legal-layout">
        <nav className="ce-legal-toc" aria-label="Mục lục văn bản">
          <p className="ce-docs-toc-title">Mục lục điều khoản</p>
          <ul className="ce-docs-toc-list">
            {sections.map((sec) => (
              <li key={sec.id}>
                <a href={`#${sec.id}`} className="ce-docs-toc-link">
                  {sec.heading}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <Card variant="default" padding="lg">
          <CardContent className="ce-legal-prose">
            {sections.map((sec) => (
              <section key={sec.id} id={sec.id} className="ce-legal-section">
                <h2 className="site-h2 ce-mkt-anchor">{sec.heading}</h2>
                {sec.paragraphs.map((p) => (
                  <p key={p}>{p}</p>
                ))}
              </section>
            ))}
          </CardContent>
        </Card>
      </div>
    );
  }

  const tabItems: TabItem[] = [
    {
      id: "terms",
      label: "Điều khoản sử dụng",
      content: renderTabLayout("terms"),
    },
    {
      id: "privacy",
      label: "Chính sách bảo mật",
      content: renderTabLayout("privacy"),
    },
    {
      id: "dpa",
      label: "Phụ lục xử lý mã nguồn",
      content: renderTabLayout("dpa"),
    },
  ];

  return (
    <SiteLayout>
      <section className="site-section site-hero-glow">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-head">
            <div className="ce-mkt-eyebrow">
              <Badge variant="neutral" size="md">
                Pháp lý &amp; Tuân thủ
              </Badge>
              <Badge variant="success" size="md" dot>
                Cập nhật 2026-11
              </Badge>
            </div>
            <h1 className="site-h1">Điều khoản sử dụng &amp; Chính sách bảo mật</h1>
            <p className="site-lead">
              Quy định minh bạch về xử lý metadata AST và cam kết Zero-Source-in-DB. Mục nào mô tả
              tính năng chưa có trong bản Beta (đăng nhập, phân quyền, KMS BYOK) đều ghi rõ là đang
              phát triển.
            </p>
          </div>

          <Tabs
            items={tabItems}
            value={activeTab}
            onValueChange={handleTabChange}
            ariaLabel="Văn bản pháp lý Codebase Explorer"
            variant="underline"
          />

          <Card variant="muted" padding="md">
            <CardHeader>
              <CardTitle as="h3">Cần bản phụ lục DPA ký kết riêng cho doanh nghiệp?</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="site-cluster">
                <ButtonLink to="/security" variant="soft" size="sm">
                  Xem chi tiết kỹ thuật tại /security
                </ButtonLink>
                <ButtonLink to="/contact?plan=enterprise&topic=enterprise" variant="secondary" size="sm">
                  Liên hệ đội ngũ Enterprise
                </ButtonLink>
                <ButtonLink to="/register" variant="ghost" size="sm">
                  Quay lại đăng ký
                </ButtonLink>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>
    </SiteLayout>
  );
}

export default LegalPage;

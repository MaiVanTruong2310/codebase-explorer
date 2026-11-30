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
        "Mỗi doanh nghiệp là một workspace (tenant) riêng. Mọi bản ghi đồ thị gắn khóa ghép (tenant_id, repo_id); repo của workspace khác luôn trả 404 như repo không tồn tại.",
        "Đăng ký tạo workspace mới, người đăng ký là Quản trị viên (Admin). Đăng nhập bằng email và mật khẩu (băm argon2id) hoặc bằng tài khoản GitHub / Google có email đã xác minh; phiên lưu trong cookie HttpOnly và thu hồi được. Admin mời thành viên (Developer) và chọn repo mở cho cả workspace hay chỉ người được cấp.",
        "Người dùng có thể bật xác thực 2 lớp (TOTP) bằng ứng dụng như Microsoft Authenticator hoặc Google Authenticator; khi bật, mỗi lần đăng nhập (kể cả qua GitHub / Google) cần thêm mã 6 chữ số hoặc một mã khôi phục dùng một lần. Secret TOTP được mã hoá AES-GCM trong cơ sở dữ liệu. Chưa có trong bản Beta: bắt buộc MFA theo workspace, SSO doanh nghiệp và MCP API Token. Người dùng có trách nhiệm bảo mật thông tin đăng nhập, mã khôi phục và đăng xuất khỏi thiết bị không còn dùng.",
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
    {
      id: "privacy-account-data",
      heading: "4. Dữ liệu tài khoản chúng tôi thu thập",
      paragraphs: [
        "Khi bạn tạo tài khoản hoặc đăng nhập, Codebase Explorer lưu: email, họ tên, chức danh (nếu bạn hoặc người mời bạn nhập) và vai trò trong workspace; mã băm Argon2 của mật khẩu nếu bạn đăng ký bằng mật khẩu (không lưu mật khẩu gốc); thông tin phiên đăng nhập gồm mã băm của token phiên, loại trình duyệt, thời điểm tạo, lần dùng cuối và thời điểm hết hạn; và thông tin lời mời (email, tên, vai trò, hạn) do quản trị viên workspace gửi.",
        "Nếu bạn đăng nhập bằng GitHub hoặc Google, chúng tôi lưu thêm tên nhà cung cấp, mã định danh số của tài khoản ở nhà cung cấp (GitHub id, Google sub), tên hiển thị (tên GitHub hoặc email Google) và thời điểm đăng nhập gần nhất. Chúng tôi chỉ dùng email mà nhà cung cấp xác nhận là đã xác minh.",
        "Chúng tôi không lưu token truy cập của GitHub hay Google sau khi đăng nhập, và không lưu nội dung mã nguồn của bạn trong cơ sở dữ liệu (xem mục 1).",
      ],
    },
    {
      id: "privacy-provider-data",
      heading: "5. Dữ liệu nhận từ Google và GitHub",
      paragraphs: [
        "Khi bạn chọn đăng nhập bằng Google, ứng dụng chỉ xin các quyền openid, email và profile. Khi bạn chọn đăng nhập bằng GitHub, ứng dụng chỉ xin quyền đọc địa chỉ email của bạn. Thông tin này chỉ dùng để xác minh bạn là ai, tạo hoặc đăng nhập đúng tài khoản, hiển thị tên và email trong ứng dụng, và liên kết nhiều cách đăng nhập vào cùng một tài khoản khi email đã xác minh trùng khớp.",
        "Việc Codebase Explorer sử dụng và chuyển giao thông tin nhận từ các API của Google tuân thủ Chính sách Dữ liệu Người dùng của Google API Services (Google API Services User Data Policy), bao gồm các yêu cầu Sử dụng Hạn chế (Limited Use). ZeroSalary cam kết không bán và không làm lộ thông tin của bạn. Chúng tôi không dùng dữ liệu này để quảng cáo, không dùng vào mục đích đánh cắp thông tin hoặc khi chưa có sự cho phép của bạn, và không chuyển cho bên thứ ba ngoài các nhà cung cấp hạ tầng nêu ở mục 6.",
      ],
    },
    {
      id: "privacy-processors",
      heading: "6. Nhà cung cấp hạ tầng",
      paragraphs: [
        "Để vận hành dịch vụ, dữ liệu tài khoản được xử lý bởi Vercel (lưu trữ giao diện web), Railway (máy chủ ứng dụng, khu vực Singapore) và Supabase (cơ sở dữ liệu PostgreSQL, khu vực Singapore). Dữ liệu tài khoản vì vậy được lưu và xử lý bên ngoài Việt Nam.",
        "Chúng tôi chỉ chuyển dữ liệu ra nước ngoài để vận hành dịch vụ. Khi bạn đăng ký và đồng ý Điều khoản dịch vụ, hoặc đăng nhập và tiếp tục sử dụng dịch vụ, bạn đồng ý để dữ liệu tài khoản của mình được xử lý ở nước ngoài như nêu trên. Chúng tôi hướng tới tuân thủ quy định của pháp luật Việt Nam về bảo vệ dữ liệu cá nhân, bao gồm Nghị định 13/2023/NĐ-CP.",
      ],
    },
    {
      id: "privacy-cookies",
      heading: "7. Cookie",
      paragraphs: [
        "Chúng tôi dùng cookie phiên đăng nhập (chỉ gửi qua HTTPS) để giữ bạn đăng nhập, và một cookie tạm tên cbx_oauth tồn tại tối đa 10 phút trong lúc đăng nhập GitHub hoặc Google để chống giả mạo yêu cầu. Chúng tôi không dùng cookie quảng cáo hay theo dõi.",
        "Phiên đăng nhập mặc định hết hạn sau 30 ngày; nếu bạn bỏ chọn ghi nhớ đăng nhập, phiên hết hạn sau 12 giờ.",
      ],
    },
    {
      id: "privacy-rights",
      heading: "8. Thời gian lưu giữ và quyền của bạn",
      paragraphs: [
        "Bạn có thể xem và thu hồi các phiên đăng nhập đang hoạt động, đổi mật khẩu, và gỡ liên kết GitHub hoặc Google khỏi tài khoản ngay trong ứng dụng. Lời mời hết hạn sau 7 ngày nếu không được chấp nhận.",
        "Hiện chưa có chức năng tự xóa tài khoản trong ứng dụng. Để yêu cầu xóa tài khoản và dữ liệu liên quan, hãy gửi email tới maitruong23102005@gmail.com. Trong giai đoạn Beta, chúng tôi chưa cam kết một thời hạn xử lý cụ thể nhưng sẽ xử lý trong thời gian hợp lý.",
        "Dữ liệu tài khoản được giữ trong thời gian tài khoản còn hoạt động. Sau khi bạn xóa tài khoản hoặc ngừng sử dụng dịch vụ, chúng tôi giữ dữ liệu trong tối đa 6 tháng rồi xóa.",
      ],
    },
    {
      id: "privacy-contact",
      heading: "9. Liên hệ và cập nhật",
      paragraphs: [
        "Codebase Explorer đang ở giai đoạn Beta và do ZeroSalary vận hành. Mọi câu hỏi về quyền riêng tư vui lòng gửi tới maitruong23102005@gmail.com hoặc qua trang Liên hệ của ứng dụng. Chúng tôi sẽ cập nhật trang này khi cách xử lý dữ liệu thay đổi. Áp dụng từ ngày 27/11/2026.",
      ],
    },
  ],
  dpa: [
    {
      id: "dpa-reader",
      heading: "1. Cơ chế đọc mã nguồn sandbox (code_reader.py)",
      paragraphs: [
        "Tệp nguồn chỉ được đọc khi người dùng mở một node, qua repo thuộc đúng workspace. Đường dẫn luôn được kiểm tra: từ chối đường dẫn tuyệt đối và '..', chặn mọi liên kết tượng trưng (symlink), tối đa 2.000 dòng mỗi lần.",
        "Mỗi yêu cầu đọc mã đều kiểm tra phiên đăng nhập và quyền xem repo của người dùng; repo không được xem trả 404 như repo không tồn tại.",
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
              tính năng chưa có trong bản Beta (MFA bắt buộc theo workspace, SSO, KMS BYOK) đều ghi rõ là đang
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

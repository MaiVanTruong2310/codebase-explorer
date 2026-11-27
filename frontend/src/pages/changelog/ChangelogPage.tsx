import { useState } from "react";
import "../../styles/pages-marketing.css";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { ChevronDownIcon, FilterIcon, InfoIcon, SparklesIcon } from "../../components/ui/Icons";
import { type FlakeStage, SnowflakeStage } from "../../components/ui/SnowflakeStage";

/**
 * Nhật ký phát hành & trạng thái (/changelog). Mốc thời gian bám theo lịch sử git của repo;
 * phần chưa merge vào main ghi rõ "trên nhánh". Trạng thái dịch vụ cập nhật tay theo code,
 * không phải giám sát thời gian thực.
 */

type ReleaseCategory = "all" | "parser" | "mcp" | "security" | "ui";

interface ServiceHealthItem {
  id: string;
  name: string;
  statusLabel: string;
  variant: "success" | "warn";
  note: string;
}

interface ChangelogEntry {
  id: string;
  version: string;
  date: string;
  /** true nếu thay đổi còn nằm trên nhánh phát triển, chưa merge vào main. */
  unreleased?: boolean;
  category: Exclude<ReleaseCategory, "all">;
  categoryLabel: string;
  title: string;
  summary: string;
  details: string[];
}

const SERVICE_HEALTH: ServiceHealthItem[] = [
  {
    id: "python-engine",
    name: "Phân tích Python & Java",
    statusLabel: "Hoạt động",
    variant: "success",
    note: "Mỗi ngôn ngữ một module tree-sitter + resolve; Java có cạnh OVERRIDES.",
  },
  {
    id: "graph-api",
    name: "Truy vấn đồ thị & API",
    statusLabel: "Hoạt động",
    variant: "success",
    note: "graph, impact, tests-for, trace, architecture, dead-code, changes.",
  },
  {
    id: "zero-source",
    name: "Không lưu mã nguồn & cách ly",
    statusLabel: "Hoạt động",
    variant: "success",
    note: "Chỉ lưu vị trí; khóa (tenant, repo) và 404 cho tenant khác.",
  },
  {
    id: "mcp-detect",
    name: "Nhận diện MCP trong code",
    statusLabel: "Hoạt động",
    variant: "success",
    note: "Node mcp:tool/resource/prompt, cạnh MCP_CALLS và DISPATCHES.",
  },
  {
    id: "languages",
    name: "Thêm ngôn ngữ",
    statusLabel: "Đang phát triển",
    variant: "warn",
    note: "TypeScript, JavaScript, Go, C#: mỗi ngôn ngữ cần parser và resolver riêng.",
  },
  {
    id: "github-sync",
    name: "Đồng bộ GitHub",
    statusLabel: "Đang phát triển",
    variant: "warn",
    note: "GitHub App, gộp job theo (repo, nhánh), quét gia tăng, SSE.",
  },
  {
    id: "mcp-server",
    name: "MCP server & đăng nhập",
    statusLabel: "Đang phát triển",
    variant: "warn",
    note: "Token theo scope cho Claude Code, Cursor; tài khoản, MFA, phân quyền.",
  },
  {
    id: "kms-service",
    name: "AWS KMS BYOK",
    statusLabel: "Đang phát triển",
    variant: "warn",
    note: "Mã hóa phong bì tên định danh, trạng thái key_revoked.",
  },
];

const CATEGORY_FILTERS: { id: ReleaseCategory; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "parser", label: "Phân tích" },
  { id: "mcp", label: "Truy vấn & MCP" },
  { id: "security", label: "Bảo mật" },
  { id: "ui", label: "Giao diện" },
];

const CHANGELOG_ENTRIES: ChangelogEntry[] = [
  {
    id: "ui-redesign",
    version: "v0.6",
    date: "2026-11-26",
    unreleased: true,
    category: "ui",
    categoryLabel: "Giao diện",
    title: "Giao diện mới, demo Django thật và định hướng đa ngôn ngữ",
    summary:
      "Đổi toàn bộ giao diện sang theme tối viền mảnh; trang chủ có demo phạm vi ảnh hưởng chạy trên dữ liệu Django thật; mọi tính năng chưa có code được gắn nhãn \"Sắp có\".",
    details: [
      "Hero trang chủ: chọn reverse, timezone.now, escape hoặc send_mail để xem số hàm và test bị ảnh hưởng theo từng tầng gọi. Dữ liệu sinh từ API impact bằng scripts/demo/build_home_demo.py.",
      "Bảng giá, tài liệu, bảo mật, changelog ghi rõ phần nào đã có, phần nào đang phát triển.",
      "Định vị lại: bản đồ code cho mọi ngôn ngữ, bắt đầu với Python.",
    ],
  },
  {
    id: "java",
    version: "v0.5",
    date: "2026-11-26",
    category: "parser",
    categoryLabel: "Phân tích",
    title: "Hỗ trợ Java, cạnh OVERRIDES và pipeline theo từng ngôn ngữ",
    summary:
      "Pipeline tách thành module theo ngôn ngữ; thêm Java (class, interface, enum, record, method, constructor), nhận diện test JUnit/TestNG và cạnh OVERRIDES để impact đi qua interface.",
    details: [
      "Repo trộn Python và Java được quét chung; lời gọi, kế thừa, import chỉ nối trong cùng ngôn ngữ.",
      "Đầu cuối qua API: jsoup 216 file Java quét và ghi DB trong 5,1 s, 16.029 cạnh gọi, 406 cạnh OVERRIDES, 2.083 bài test.",
      "Đồ thị Python của Django không đổi so với bản trước (golden diff bằng 0).",
      "Độ chính xác Java chưa chấm: tập kiểm tra 4 repo đã đóng băng, đang chờ chấm.",
    ],
  },
  {
    id: "multilang-phase0",
    version: "v0.4",
    date: "2026-11-26",
    category: "parser",
    categoryLabel: "Phân tích",
    title: "Chuẩn bị đa ngôn ngữ: tách pipeline theo ngôn ngữ",
    summary: "Tách phần phân tích Python thành một module ngôn ngữ để thêm ngôn ngữ mới không đụng tới phần chung.",
    details: [
      "Mỗi ngôn ngữ khai báo phần mở rộng file và thư mục cần bỏ qua (ví dụ thư mục build của Maven).",
    ],
  },
  {
    id: "graph-queries",
    version: "v0.3",
    date: "2026-11-17",
    category: "mcp",
    categoryLabel: "Truy vấn & MCP",
    title: "Sáu truy vấn mới, nhận diện test và số đo trên repo công khai",
    summary:
      "Thêm tests-for, trace, file-neighbors, architecture, dead-code và changes; nhận diện test pytest và unittest lúc quét; đo tốc độ trên requests, flask, fastapi và django.",
    details: [
      "Cạnh USES_FIXTURE nối test với fixture pytest qua tên tham số.",
      "Kết quả ước lượng (tests-for, dead-code) trả kèm limitations, chỉ báo số đếm.",
      "Django: 2.937 file, 91.605 cạnh, quét khoảng 28 giây. Đo cũng tìm ra hai lỗi: file-neighbors chạy hơn 7 phút trên Django, và nhận diện test bỏ sót gần hết test unittest.",
    ],
  },
  {
    id: "resolver-fixes",
    version: "v0.2",
    date: "2026-11-17",
    category: "parser",
    categoryLabel: "Phân tích",
    title: "Resolver: re-export, lớp ngoài được kế thừa, suy kiểu từ annotation",
    summary:
      "Giảm các lời gọi bị resolve sai hoặc bỏ sót ở ba chỗ mù của bộ resolve.",
    details: [
      "from pkg import name ưu tiên thuộc tính re-export trong pkg/__init__ trước submodule cùng tên.",
      "Suy kiểu receiver từ annotation của tham số, field và kiểu trả về, kể cả alias Annotated[...].",
      "Kiểu không cho biết gì (Any, TypeVar, object) quay về đoán theo tên thay vì gán external.",
    ],
  },
  {
    id: "mvp",
    version: "v0.1",
    date: "2026-11-16",
    category: "parser",
    categoryLabel: "Phân tích",
    title: "Bản MVP: phân tích Python, đồ thị gọi, impact và giao diện Explorer",
    summary:
      "Đường ống tree-sitter cho Python, ba mức tin cậy, PostgreSQL cách ly theo tenant, REST API và giao diện 3 cột.",
    details: [
      "Lời gọi có hơn 5 ứng viên được lưu ở bảng refs thay vì tạo cạnh.",
      "Nhận diện tool / resource / prompt của MCP server thành node mcp:*.",
      "Khóa ghép (tenant_id, repo_id), repo của tenant khác trả 404; không lưu mã nguồn, code_reader.py chặn '..' và symlink, tối đa 2.000 dòng.",
      "Giao diện: cây thư mục, đồ thị Cytoscape, impact, trình đọc code CodeMirror.",
    ],
  },
  {
    id: "init",
    version: "v0.0",
    date: "2026-10-26",
    category: "security",
    categoryLabel: "Thiết kế",
    title: "Khởi tạo dự án và tài liệu thiết kế",
    summary:
      "Cấu trúc repo, thiết kế hệ thống, mô hình mối đe dọa và runbook thu hồi khóa KMS.",
    details: [
      "Thiết kế đích: GitHub App, quét gia tăng, KMS BYOK, SSE, phân quyền theo repo.",
      "docs/security: threat model và key revocation runbook.",
    ],
  },
];

/** Giai đoạn bông tuyết theo tuổi mốc: mới nhất = 4 (đủ nhánh), cũ nhất = 0 (chỉ nút tâm). */
function timelineStage(id: string): FlakeStage {
  const index = CHANGELOG_ENTRIES.findIndex((e) => e.id === id);
  return Math.max(0, Math.min(4, CHANGELOG_ENTRIES.length - 1 - index)) as FlakeStage;
}

/** Trang Nhật ký phát hành & Trạng thái hệ thống (/changelog). */
export function ChangelogPage() {
  const [activeCategory, setActiveCategory] = useState<ReleaseCategory>("all");
  const [expandedIds, setExpandedIds] = useState<string[]>([]);

  const filteredEntries =
    activeCategory === "all"
      ? CHANGELOG_ENTRIES
      : CHANGELOG_ENTRIES.filter((entry) => entry.category === activeCategory);

  function handleSelectCategory(category: ReleaseCategory) {
    setActiveCategory(category);
    if (category === "all") {
      setExpandedIds([]);
    }
  }

  function toggleExpand(id: string) {
    setExpandedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  return (
    <SiteLayout className="site-shell--framed">
      <section className="site-section site-hero-glow">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-head">
            <div className="ce-mkt-eyebrow">
              <span className="ce-dev-shiny-badge">
                <SparklesIcon size={13} />
                <span>Phát hành & trạng thái</span>
              </span>
            </div>
            <h1 className="site-h1">
              Có gì <span className="ce-dev-gradient-text">mới</span>, và cái gì đang làm
            </h1>
            <p className="site-lead">
              Mốc thời gian theo lịch sử git của dự án. Trạng thái bên dưới phản ánh code hiện có,
              không phải hứa hẹn.
            </p>
          </div>

          <div className="site-stack site-stack--sm">
            <div className="site-grid site-grid--4" aria-label="Trạng thái các thành phần">
              {SERVICE_HEALTH.map((service) => (
                <Card key={service.id} variant="default" padding="sm">
                  <CardHeader>
                    <div className="site-cluster ce-justify-between">
                      <strong className="ce-text-sm">{service.name}</strong>
                      <Badge variant={service.variant} size="sm" dot>
                        {service.statusLabel}
                      </Badge>
                    </div>
                    <CardDescription className="ce-text-xs">{service.note}</CardDescription>
                  </CardHeader>
                </Card>
              ))}
            </div>

            <div className="ce-callout ce-callout--info">
              <span className="ce-compare-icon" aria-hidden="true">
                <InfoIcon size={16} />
              </span>
              <span>
                Trạng thái được cập nhật tay theo code trong repo, không phải giám sát thời gian
                thực. Trang này không gửi yêu cầu mạng nào.
              </span>
            </div>
          </div>
        </div>
      </section>

      <section className="site-section">
        <div className="site-container site-stack site-stack--lg">
          <div className="site-stack site-stack--sm">
            <div className="site-cluster site-cluster--sm">
              <FilterIcon size={16} />
              <strong className="ce-text-sm">Lọc theo phân hệ</strong>
            </div>
            <div className="ce-filter-group" role="group" aria-label="Lọc nhật ký theo phân hệ">
              {CATEGORY_FILTERS.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
                  className="ce-filter-btn"
                  aria-pressed={activeCategory === cat.id}
                  onClick={() => handleSelectCategory(cat.id)}
                >
                  {cat.label}
                </button>
              ))}
            </div>
          </div>

          {filteredEntries.length === 0 ? (
            <Card variant="muted" padding="md">
              <CardHeader>
                <CardTitle as="h2">Không có bản phát hành nào trong nhóm này</CardTitle>
                <CardDescription>Thử chuyển bộ lọc để xem các mốc khác.</CardDescription>
              </CardHeader>
              <CardContent>
                <div>
                  <Button variant="secondary" size="sm" onClick={() => handleSelectCategory("all")}>
                    Xem tất cả
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : (
            <ol className="ce-changelog-list ce-timeline">
              {filteredEntries.map((entry) => {
                const isExpanded = expandedIds.includes(entry.id);
                const panelId = `changelog-details-${entry.id}`;
                return (
                  <li key={entry.id} className="ce-timeline-item">
                    {/* Mốc càng mới, bông tuyết càng nhiều nhánh: dự án "mọc" theo thời gian. */}
                    <span className="ce-timeline-dot" aria-hidden="true">
                      <SnowflakeStage stage={timelineStage(entry.id)} size={22} />
                    </span>
                    <div className="ce-changelog-row">
                      <div className="ce-changelog-meta">
                        <span className="ce-timeline-version">{entry.version}</span>
                        <span className="ce-mkt-muted site-mono ce-text-xs">{entry.date}</span>
                        <div className="site-cluster site-cluster--sm">
                          <Badge variant="accent" size="sm">
                            {entry.categoryLabel}
                          </Badge>
                          {entry.unreleased ? (
                            <Badge variant="warn" size="sm">
                              Trên nhánh, chưa merge
                            </Badge>
                          ) : null}
                        </div>
                      </div>

                      <div className="site-stack site-stack--sm">
                        <CardTitle as="h2">{entry.title}</CardTitle>
                        <CardDescription>{entry.summary}</CardDescription>

                        <button
                          type="button"
                          className="ce-expand-btn"
                          aria-expanded={isExpanded}
                          aria-controls={panelId}
                          onClick={() => toggleExpand(entry.id)}
                        >
                          <span>{isExpanded ? "Thu gọn chi tiết" : "Chi tiết kỹ thuật"}</span>
                          <ChevronDownIcon size={14} />
                        </button>

                        {isExpanded ? (
                          <ul id={panelId} className="ce-docs-list">
                            {entry.details.map((detail) => (
                              <li key={detail}>{detail}</li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}

          <div className="site-cluster">
            <ButtonLink to="/docs" variant="soft" size="md">
              Xem tài liệu kỹ thuật
            </ButtonLink>
            <ButtonLink to="/app?demo=1" variant="secondary" size="md">
              Mở Demo Sandbox
            </ButtonLink>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default ChangelogPage;

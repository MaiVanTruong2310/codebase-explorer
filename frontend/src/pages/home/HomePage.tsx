import "../../styles/pages-marketing.css";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { ButtonLink } from "../../components/ui/Button";
import {
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { CodeBlock } from "../../components/ui/CodeBlock";
import {
  ArrowRightIcon,
  CheckIcon,
  ClockIcon,
  CodeIcon,
  GitBranchIcon,
  InfoIcon,
  LayersIcon,
  NetworkIcon,
  ShieldCheckIcon,
  SparklesIcon,
} from "../../components/ui/Icons";
import { SnowflakeGrow } from "../../components/ui/SnowflakeGrow";
import { Tabs } from "../../components/ui/Tabs";
import { DjangoImpactDemo } from "../../features/home/DjangoImpactDemo";
import {
  BENCHMARK_CAVEATS,
  BENCHMARK_ROWS,
  HERO_METRICS,
  LANGUAGES,
  QUICKSTART_TABS,
  ROADMAP_ITEMS,
} from "../../features/home/homeData";
import { SpotlightCard } from "../../features/home/SpotlightCard";
import { WorkflowTabs } from "../../features/home/WorkflowTabs";

/** Ba tình huống dùng thật, mỗi cái gắn với truy vấn đã có trong backend. */
const USE_CASES = [
  {
    icon: <LayersIcon size={20} />,
    title: "Tiếp quản code cũ",
    description:
      "Nhìn ra các cụm module, file phụ thuộc nhau ra sao và hàm nào được gọi nhiều nhất trước khi đọc dòng code đầu tiên.",
    queries: ["architecture", "file-neighbors", "graph"],
  },
  {
    icon: <GitBranchIcon size={20} />,
    title: "Refactor an toàn",
    description:
      "Trước khi đổi chữ ký một hàm, xem mọi nơi gọi tới nó theo nhiều tầng và danh sách test cần chạy lại.",
    queries: ["impact", "tests-for"],
  },
  {
    icon: <CodeIcon size={20} />,
    title: "Review thay đổi",
    description:
      "Đưa vào các dòng đã sửa trong một PR, nhận lại các hàm bị chạm tới và những nơi chịu ảnh hưởng gián tiếp.",
    queries: ["changes", "trace"],
  },
];

/** Trang chủ giới thiệu Codebase Explorer (/). Mọi số liệu và tính năng phải có trong code thật. */
export function HomePage() {
  const quickstartTabItems = QUICKSTART_TABS.map((item) => ({
    id: item.id,
    label: item.label,
    content: (
      <CodeBlock code={item.code} language={item.language} filename={item.filename} />
    ),
  }));

  return (
    <SiteLayout className="site-shell--framed">
      {/* 1. Hero: lợi ích trước, công nghệ sau */}
      <section className="site-section ce-dev-hero">
        <div className="ce-dev-grid-bg" aria-hidden="true" />
        <div className="ce-dev-spotlight" aria-hidden="true" />
        <SnowflakeGrow className="ce-hero-flake" />

        <div className="site-container site-stack site-stack--lg ce-dev-hero-inner">
          <div className="ce-home-hero-grid">
            <div className="site-stack site-stack--lg">
              <div className="ce-mkt-eyebrow">
                <span className="ce-dev-shiny-badge">
                  <SparklesIcon size={13} />
                  <span>Bản đồ code cho mọi ngôn ngữ: đã có Python, Java, TypeScript và JavaScript</span>
                </span>
              </div>

              <div className="site-stack">
                <h1 className="site-h1 ce-dev-h1">
                  Sửa một hàm,{" "}
                  <span className="ce-dev-gradient-text">biết ngay thứ gì sẽ vỡ</span>
                </h1>
                <p className="site-lead ce-home-lead">
                  Codebase Explorer dựng đồ thị gọi hàm cho cả repo: ai gọi gì, test nào cần chạy
                  lại, và nói rõ chỗ nào nó chưa chắc.
                </p>
              </div>

              <div className="site-cluster">
                <ButtonLink
                  to="/register"
                  variant="primary"
                  size="lg"
                  rightIcon={<ArrowRightIcon size={17} />}
                >
                  Bắt đầu miễn phí
                </ButtonLink>
                <ButtonLink to="/docs" variant="secondary" size="lg">
                  Đọc tài liệu
                </ButtonLink>
              </div>

              <div className="ce-home-metrics" aria-label="Số đo thực tế">
                {HERO_METRICS.map((metric) => (
                  <div key={metric.value} className="ce-home-metric">
                    <span className="ce-home-metric-val">{metric.value}</span>
                    <span className="ce-home-metric-label">{metric.label}</span>
                  </div>
                ))}
              </div>
            </div>

            <DjangoImpactDemo />
          </div>

          {/* Ngôn ngữ: chỉ đánh dấu "đã hỗ trợ" khi parser và resolver đã có test */}
          <div className="ce-dev-tech-strip" aria-label="Ngôn ngữ được hỗ trợ">
            <span className="ce-dev-tech-title site-mono">NGÔN NGỮ</span>
            <ul className="ce-dev-tech-list ce-lang-list">
              {LANGUAGES.map((lang) => (
                <li
                  key={lang.name}
                  className={`ce-dev-tech-pill ce-lang-pill ce-lang-pill--${lang.status}`}
                >
                  {lang.status === "ready" ? (
                    <CheckIcon size={13} />
                  ) : (
                    <ClockIcon size={13} />
                  )}
                  <span>{lang.name}</span>
                  <span className="ce-lang-status">
                    {lang.status === "ready" ? "đã hỗ trợ" : "sắp có"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* 2. Ba tình huống dùng */}
      <section className="site-section ce-dev-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">01 // DÙNG KHI NÀO</span>
            <h2 className="site-h2">Ba lúc bạn cần một bản đồ thay vì grep</h2>
          </div>

          <div className="site-grid site-grid--3">
            {USE_CASES.map((item) => (
              <SpotlightCard key={item.title} variant="default">
                <CardHeader>
                  <span className="ce-usecase-icon">{item.icon}</span>
                  <CardTitle as="h3">{item.title}</CardTitle>
                  <CardDescription>{item.description}</CardDescription>
                </CardHeader>
                <CardFooter>
                  <div className="site-cluster site-cluster--sm">
                    {item.queries.map((q) => (
                      <Badge key={q} variant="neutral" size="sm" mono>
                        {q}
                      </Badge>
                    ))}
                  </div>
                </CardFooter>
              </SpotlightCard>
            ))}
          </div>
        </div>
      </section>

      {/* 3. Năng lực cốt lõi (bento) */}
      <section className="site-section ce-dev-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">02 // NĂNG LỰC</span>
            <h2 className="site-h2">Đồ thị gọi hàm mà bạn kiểm chứng được</h2>
            <p className="site-lead">
              Mỗi cạnh ghi lại cách nó được tìm ra. Chỗ nào chỉ là đoán, công cụ nói là đoán.
            </p>
          </div>

          <div className="ce-bento-grid">
            <SpotlightCard className="ce-bento-span-7" variant="default">
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <NetworkIcon size={20} />
                </div>
                <CardTitle as="h3">Call graph với 3 mức tin cậy</CardTitle>
                <CardDescription>
                  Cao khi tìm qua phạm vi hoặc import, vừa khi suy từ kiểu hoặc đoán theo tên,
                  thấp khi có nhiều ứng viên. Lời gọi có hơn 5 ứng viên được lưu riêng, không
                  thành cạnh giả.
                </CardDescription>
              </CardHeader>

              <div className="ce-bento-visual" aria-label="Minh họa phân bổ độ tin cậy cạnh">
                <div className="ce-conf-bar" role="img" aria-label="Minh họa: cao, vừa, thấp">
                  <span className="ce-conf-seg ce-conf-seg--high" />
                  <span className="ce-conf-seg ce-conf-seg--medium" />
                  <span className="ce-conf-seg ce-conf-seg--low" />
                </div>
                <div className="ce-bento-legend site-mono">
                  <span className="ce-conf-indicator">
                    <span className="ce-conf-circle ce-conf-circle--high" aria-hidden="true" />
                    high (scope/import)
                  </span>
                  <span className="ce-conf-indicator">
                    <span className="ce-conf-circle ce-conf-circle--medium" aria-hidden="true" />
                    medium (kiểu/tên)
                  </span>
                  <span className="ce-conf-indicator">
                    <span className="ce-conf-circle ce-conf-circle--low" aria-hidden="true" />
                    low / refs (&gt;5)
                  </span>
                </div>
              </div>

              <CardFooter>
                <ButtonLink to="/docs/call-graph" variant="soft" size="sm">
                  Đọc đặc tả Call Graph
                </ButtonLink>
              </CardFooter>
            </SpotlightCard>

            <SpotlightCard className="ce-bento-span-5" variant="default">
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <GitBranchIcon size={20} />
                  <Badge variant="neutral" size="sm" mono>
                    depth 1..10
                  </Badge>
                </div>
                <CardTitle as="h3">Impact, tests-for &amp; trace</CardTitle>
                <CardDescription>
                  Tính phạm vi ảnh hưởng khi sửa một hàm, liệt kê test liên quan và tìm các đường
                  gọi ngắn nhất giữa hai hàm. Với Java, đi qua cả method override của interface.
                  Kết quả luôn kèm danh sách giới hạn.
                </CardDescription>
              </CardHeader>

              <div className="ce-bento-visual ce-bento-terminal site-mono" aria-hidden="true">
                <div className="ce-bento-term-line">
                  <span className="ce-bento-term-prompt">$</span>
                  <span>GET /impact?node=…&amp;depth=5</span>
                </div>
                <div className="ce-bento-term-out">
                  <span>callers: 14 · depth tối đa 3</span>
                  <span>tests-for: 4 test</span>
                </div>
              </div>

              <CardFooter>
                <ButtonLink to="/docs/impact-analysis" variant="soft" size="sm">
                  Khám phá Impact &amp; Trace
                </ButtonLink>
              </CardFooter>
            </SpotlightCard>

            <SpotlightCard className="ce-bento-span-5" variant="default">
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <SparklesIcon size={20} />
                  <Badge variant="kind-mcp" size="sm" mono>
                    mcp:tool:*
                  </Badge>
                </div>
                <CardTitle as="h3">Thấy cả luồng gọi qua MCP</CardTitle>
                <CardDescription>
                  Nhận diện tool, resource và prompt của MCP server, rồi nối nơi gọi{" "}
                  <code>call_tool(&quot;x&quot;)</code> tới đúng hàm xử lý. Luồng mà grep không
                  thấy được.
                </CardDescription>
              </CardHeader>

              <div className="ce-bento-visual ce-beam-flow site-mono" aria-hidden="true">
                <span className="ce-beam-node">call_tool</span>
                <span className="ce-beam-track">
                  <span className="ce-beam-pulse" />
                </span>
                <span className="ce-beam-node ce-beam-node--mcp">mcp:tool:x</span>
                <span className="ce-beam-track">
                  <span className="ce-beam-pulse ce-beam-pulse--delay" />
                </span>
                <span className="ce-beam-node">@mcp.tool</span>
              </div>

              <CardFooter>
                <ButtonLink to="/docs/mcp-api" variant="soft" size="sm">
                  Đọc về node MCP
                </ButtonLink>
              </CardFooter>
            </SpotlightCard>

            <SpotlightCard className="ce-bento-span-7" variant="default">
              <CardHeader>
                <div className="site-cluster site-cluster--sm">
                  <ShieldCheckIcon size={20} />
                </div>
                <CardTitle as="h3">Không lưu mã nguồn, cách ly từng workspace</CardTitle>
                <CardDescription>
                  Database chỉ giữ đường dẫn và số dòng. Mọi bảng dùng khóa ghép (tenant, repo), và
                  repo của workspace khác trả 404 giống như không tồn tại.
                </CardDescription>
              </CardHeader>

              <div className="ce-bento-visual ce-sec-mini-pipe site-mono" aria-hidden="true">
                <span className="ce-sec-pipe-chip">Thư mục repo</span>
                <span className="ce-sec-pipe-arrow">&rarr;</span>
                <span className="ce-sec-pipe-chip">Đường dẫn + dòng</span>
                <span className="ce-sec-pipe-arrow">&rarr;</span>
                <span className="ce-sec-pipe-chip ce-sec-pipe-chip--accent">(tenant, repo)</span>
                <span className="ce-sec-pipe-arrow">&rarr;</span>
                <span className="ce-sec-pipe-chip">404 Guard</span>
              </div>

              <CardFooter>
                <ButtonLink to="/security" variant="soft" size="sm">
                  Xem kiến trúc bảo mật
                </ButtonLink>
              </CardFooter>
            </SpotlightCard>
          </div>
        </div>
      </section>

      {/* 4. Quy trình 3 bước */}
      <section className="site-section ce-dev-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">03 // CÁCH HOẠT ĐỘNG</span>
            <h2 className="site-h2">Từ thư mục mã nguồn đến bản đồ ảnh hưởng</h2>
          </div>

          <WorkflowTabs />
        </div>
      </section>

      {/* 5. Số đo công khai, kể cả số xấu */}
      <section className="site-section ce-dev-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">04 // SỐ ĐO</span>
            <h2 className="site-h2">Số đo công khai, kể cả số chưa đẹp</h2>
            <p className="site-lead">
              Quét 7 repo mã nguồn mở (Python và Java), ghim theo commit. Thời gian gồm cả phân
              tích và ghi vào PostgreSQL.
            </p>
          </div>

          <div className="ce-bench-grid">
            <div className="ce-table-scroll">
              <table className="ce-table ce-bench-table">
                <thead>
                  <tr>
                    <th scope="col">Repo</th>
                    <th scope="col">Ngôn ngữ</th>
                    <th scope="col">File</th>
                    <th scope="col">Cạnh gọi</th>
                    <th scope="col">Thời gian quét</th>
                  </tr>
                </thead>
                <tbody>
                  {BENCHMARK_ROWS.map((row) => (
                    <tr key={row.repo}>
                      <th scope="row" className="site-mono">
                        {row.repo}
                      </th>
                      <td className="ce-bench-lang">{row.language}</td>
                      <td>{row.files}</td>
                      <td>{row.calls}</td>
                      <td className="ce-bench-scan">{row.scan}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <ul className="ce-bench-caveats">
              {BENCHMARK_CAVEATS.map((item) => (
                <li key={item}>
                  <InfoIcon size={16} />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* 6. Quickstart */}
      <section className="site-section ce-dev-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">05 // BẮT ĐẦU</span>
            <h2 className="site-h2">Chạy thử trên máy bạn</h2>
          </div>

          <Tabs
            items={quickstartTabItems}
            defaultValue={QUICKSTART_TABS[0].id}
            ariaLabel="Các đoạn lệnh khởi động nhanh"
            variant="underline"
          />
        </div>
      </section>

      {/* 7. Lộ trình: tính năng chưa có code được ghi rõ là "đang làm" */}
      <section className="site-section ce-dev-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">06 // ĐANG LÀM</span>
            <h2 className="site-h2">Sắp có</h2>
          </div>

          <ul className="ce-roadmap-list">
            {ROADMAP_ITEMS.map((item) => (
              <li key={item} className="ce-roadmap-item">
                <ClockIcon size={16} />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* 8. CTA cuối trang */}
      <section className="site-section site-section--compact">
        <div className="site-container">
          <div className="ce-cta-banner ce-cta-banner--beam">
            <div className="site-stack site-stack--sm ce-cta-copy">
              <h2 className="site-h2">Xem codebase của bạn dưới dạng bản đồ</h2>
              <p className="site-lead">
                Tạo tài khoản Starter miễn phí và quét repo đầu tiên của bạn.
              </p>
            </div>
            <div className="site-cluster">
              <ButtonLink
                to="/register"
                variant="primary"
                size="lg"
                rightIcon={<ArrowRightIcon size={16} />}
              >
                Bắt đầu miễn phí
              </ButtonLink>
              <ButtonLink to="/pricing" variant="secondary" size="lg">
                Xem bảng giá
              </ButtonLink>
            </div>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default HomePage;

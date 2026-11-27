import { useEffect, useState } from "react";
import "../../styles/pages-marketing.css";
import { Link, useParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { CodeBlock } from "../../components/ui/CodeBlock";
import {
  AlertTriangleIcon,
  ArrowLeftIcon,
  ArrowRightIcon,
  BookOpenIcon,
  ChevronDownIcon,
  ClockIcon,
  InfoIcon,
  SearchIcon,
} from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { PlannedTag } from "../../components/ui/PlannedTag";
import {
  DOC_CHAPTERS,
  DOC_STATUS_LABEL,
  filterChapters,
} from "../../features/docs/docsData";
import { McpConfigGenerator } from "../../features/docs/McpConfigGenerator";

/** Trung tâm Tài liệu Kỹ thuật 3 cột (/docs & /docs/:slug). */
export function DocsPage() {
  const { slug } = useParams<{ slug?: string }>();
  const requestedSlug = slug || "quickstart";

  const activeIndex = DOC_CHAPTERS.findIndex((ch) => ch.slug === requestedSlug);
  const activeChapter = activeIndex >= 0 ? DOC_CHAPTERS[activeIndex] : null;
  const prevChapter = activeIndex > 0 ? DOC_CHAPTERS[activeIndex - 1] : null;
  const nextChapter =
    activeIndex >= 0 && activeIndex < DOC_CHAPTERS.length - 1
      ? DOC_CHAPTERS[activeIndex + 1]
      : null;

  const [searchQuery, setSearchQuery] = useState("");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const filteredChapters = filterChapters(DOC_CHAPTERS, searchQuery);

  useEffect(() => {
    setMobileNavOpen(false);
    if (activeChapter) {
      document.title = `${activeChapter.shortTitle} — Tài liệu Codebase Explorer`;
    } else {
      document.title = "Không tìm thấy tài liệu — Codebase Explorer";
    }
  }, [activeChapter]);

  return (
    <SiteLayout className="site-shell--framed">
      <section className="site-section site-section--compact">
        <div className="site-container site-container--wide">
          <div className="ce-docs-layout">
            {/* Cột trái: Tìm kiếm & Danh mục 7 chương */}
            <aside className="ce-docs-sidebar" aria-label="Điều hướng tài liệu">
              <button
                type="button"
                className="ce-docs-mobile-toggle"
                aria-expanded={mobileNavOpen}
                aria-controls="docs-sidebar-nav"
                onClick={() => setMobileNavOpen((prev) => !prev)}
              >
                <span className="site-cluster site-cluster--sm">
                  <BookOpenIcon size={16} />
                  <span>Danh mục tài liệu ({filteredChapters.length})</span>
                </span>
                <ChevronDownIcon size={16} />
              </button>

              <InputField
                type="search"
                label="Tìm kiếm tài liệu"
                placeholder="Tìm theo từ khóa (VD: MCP, KMS, AST)..."
                leftIcon={<SearchIcon size={15} />}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />

              <nav
                id="docs-sidebar-nav"
                aria-label="Danh mục 7 chương tài liệu"
                className={`ce-docs-nav ${mobileNavOpen ? "ce-docs-nav--open" : ""}`.trim()}
              >
                {filteredChapters.length === 0 ? (
                  <div className="ce-callout ce-callout--info ce-callout--stack">
                    <p className="ce-m-0 ce-fw-600">Không tìm thấy tài liệu phù hợp</p>
                    <p className="ce-mkt-muted ce-text-xs">
                      Thử từ khóa khác như <code className="ce-mkt-inline-code">MCP</code>,{" "}
                      <code className="ce-mkt-inline-code">KMS</code> hoặc{" "}
                      <code className="ce-mkt-inline-code">AST</code>.
                    </p>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setSearchQuery("")}
                    >
                      Xóa tìm kiếm
                    </Button>
                  </div>
                ) : (
                  filteredChapters.map((chapter) => {
                    const isCurrent = activeChapter?.slug === chapter.slug;
                    return (
                      <Link
                        key={chapter.slug}
                        to={`/docs/${chapter.slug}`}
                        className="ce-docs-nav-item"
                        aria-current={isCurrent ? "page" : undefined}
                        onClick={() => setMobileNavOpen(false)}
                      >
                        <span className="ce-docs-nav-num">
                          {String(chapter.order).padStart(2, "0")}
                        </span>
                        <span className="ce-docs-nav-label">{chapter.shortTitle}</span>
                        {chapter.status !== "ready" ? (
                          <span
                            className={`ce-docs-nav-status ce-docs-nav-status--${chapter.status}`}
                            title={DOC_STATUS_LABEL[chapter.status]}
                            aria-label={DOC_STATUS_LABEL[chapter.status]}
                          />
                        ) : null}
                      </Link>
                    );
                  })
                )}
              </nav>
            </aside>

            {/* Cột giữa: Nội dung chương + Trình tạo MCP Config */}
            <div className="ce-docs-content">
              {!activeChapter ? (
                <article className="ce-docs-prose">
                  <div className="site-stack site-stack--sm">
                    <div className="site-cluster site-cluster--sm">
                      <span className="ce-mkt-muted ce-text-xs">
                        Tài liệu / 404
                      </span>
                      <Badge variant="warn" size="sm" mono>
                        UNKNOWN_SLUG
                      </Badge>
                    </div>
                    <h1 className="site-h1">Không tìm thấy chương tài liệu</h1>
                    <p className="site-lead">
                      Đường dẫn{" "}
                      <code className="ce-mkt-inline-code site-break">/docs/{requestedSlug}</code>{" "}
                      không khớp với 7 chương tài liệu hiện hành.
                    </p>
                  </div>

                  <div className="ce-callout ce-callout--warn ce-callout--stack">
                    <div className="site-cluster site-cluster--sm">
                      <AlertTriangleIcon size={18} />
                      <strong>Chương tài liệu không tồn tại hoặc đã được di chuyển</strong>
                    </div>
                    <p className="ce-m-0">
                      Hãy chọn một trong 7 chương tài liệu ở thanh bên hoặc quay về phần Bắt đầu
                      nhanh để tiếp tục.
                    </p>
                    <div>
                      <ButtonLink to="/docs/quickstart" variant="primary" size="sm">
                        Quay về Bắt đầu nhanh
                      </ButtonLink>
                    </div>
                  </div>
                </article>
              ) : (
                <article className="ce-docs-prose">
                  <div className="site-stack site-stack--sm">
                    <div className="site-cluster site-cluster--sm">
                      <span className="ce-mkt-muted ce-text-xs">
                        Tài liệu / {activeChapter.shortTitle}
                      </span>
                      <Badge variant="accent" size="sm" mono>
                        {activeChapter.badge}
                      </Badge>
                      {activeChapter.status === "ready" ? (
                        <Badge variant="success" size="sm" dot>
                          {DOC_STATUS_LABEL.ready}
                        </Badge>
                      ) : (
                        <PlannedTag label={DOC_STATUS_LABEL[activeChapter.status]} />
                      )}
                    </div>
                    <h1 className="site-h1">{activeChapter.title}</h1>
                    <p className="site-lead">{activeChapter.summary}</p>
                  </div>

                  {activeChapter.statusNote ? (
                    <div className="ce-callout ce-callout--warn">
                      <span className="ce-compare-icon" aria-hidden="true">
                        <ClockIcon size={17} />
                      </span>
                      <div className="site-stack site-stack--sm">
                        <strong>
                          {activeChapter.status === "planned"
                            ? "Tính năng đang phát triển"
                            : "Một phần đang phát triển"}
                        </strong>
                        <span>{activeChapter.statusNote}</span>
                      </div>
                    </div>
                  ) : null}

                  {activeChapter.sections.map((section) => (
                    <section key={section.id} id={section.id} className="ce-docs-section">
                      <h2 className="site-h2 ce-mkt-anchor">
                        {section.heading}
                        {section.planned ? (
                          <>
                            {" "}
                            <PlannedTag />
                          </>
                        ) : null}
                      </h2>

                      {section.paragraphs.map((paragraph) => (
                        <p key={paragraph}>{paragraph}</p>
                      ))}

                      {section.bullets ? (
                        <ul className="ce-docs-list">
                          {section.bullets.map((bullet) => (
                            <li key={bullet}>{bullet}</li>
                          ))}
                        </ul>
                      ) : null}

                      {section.callout ? (
                        <div className={`ce-callout ce-callout--${section.callout.tone}`}>
                          <span className="ce-compare-icon" aria-hidden="true">
                            {section.callout.tone === "warn" ? (
                              <AlertTriangleIcon size={17} />
                            ) : (
                              <InfoIcon size={17} />
                            )}
                          </span>
                          <div className="site-stack site-stack--sm">
                            <strong>{section.callout.title}</strong>
                            <span>{section.callout.body}</span>
                          </div>
                        </div>
                      ) : null}

                      {section.paramsTable ? (
                        <div className="ce-table-scroll">
                          <table className="ce-table">
                            <thead>
                              <tr>
                                <th scope="col">Tham số / Thành phần</th>
                                <th scope="col">Kiểu</th>
                                <th scope="col">Mặc định</th>
                                <th scope="col">Mô tả</th>
                              </tr>
                            </thead>
                            <tbody>
                              {section.paramsTable.map((row) => (
                                <tr key={row.name}>
                                  <td className="site-mono site-break ce-fw-600">
                                    {row.name}
                                  </td>
                                  <td className="site-mono">{row.type}</td>
                                  <td className="site-mono">{row.defaultValue ?? "—"}</td>
                                  <td>{row.description}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : null}

                      {section.code ? (
                        <CodeBlock
                          code={section.code.code}
                          language={section.code.language}
                          filename={section.code.filename}
                        />
                      ) : null}
                    </section>
                  ))}

                  {/* Điều hướng Chương trước / Chương sau */}
                  <div className="ce-docs-pager">
                    <div>
                      {prevChapter ? (
                        <ButtonLink
                          to={`/docs/${prevChapter.slug}`}
                          variant="secondary"
                          size="sm"
                          leftIcon={<ArrowLeftIcon size={15} />}
                        >
                          {prevChapter.shortTitle}
                        </ButtonLink>
                      ) : null}
                    </div>
                    <div className="ce-justify-self-end">
                      {nextChapter ? (
                        <ButtonLink
                          to={`/docs/${nextChapter.slug}`}
                          variant="secondary"
                          size="sm"
                          rightIcon={<ArrowRightIcon size={15} />}
                        >
                          {nextChapter.shortTitle}
                        </ButtonLink>
                      ) : null}
                    </div>
                  </div>
                </article>
              )}

              {/* Trình tạo cấu hình MCP luôn sẵn sàng ngay trong <main> trên /docs và /docs/:slug */}
              <section id="mcp-config-generator" className="ce-docs-section">
                <McpConfigGenerator />
              </section>
            </div>

            {/* Cột phải: Mục lục Trên trang này */}
            <aside className="ce-docs-toc" aria-label="Trên trang này">
              <p className="ce-docs-toc-title">Trên trang này</p>
              <ul className="ce-docs-toc-list">
                {activeChapter?.sections.map((section) => (
                  <li key={section.id}>
                    <a href={`#${section.id}`} className="ce-docs-toc-link">
                      {section.heading}
                    </a>
                  </li>
                ))}
                <li>
                  <a href="#mcp-config-generator" className="ce-docs-toc-link">
                    Trình tạo cấu hình MCP
                  </a>
                </li>
              </ul>
            </aside>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default DocsPage;

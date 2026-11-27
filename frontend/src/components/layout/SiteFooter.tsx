import { Link } from "../../app/router";
import { Badge } from "../ui/Badge";
import { BrandMark } from "../ui/Icons";

const FOOTER_COLUMNS = [
  {
    title: "Sản phẩm",
    links: [
      { to: "/", label: "Trang chủ" },
      { to: "/pricing", label: "Bảng giá" },
      { to: "/app?demo=1", label: "Demo Sandbox" },
      { to: "/contact", label: "Liên hệ tư vấn" },
    ],
  },
  {
    title: "Tài liệu & Kiến trúc",
    links: [
      { to: "/docs", label: "Tổng quan tài liệu" },
      { to: "/docs/quickstart", label: "Bắt đầu nhanh" },
      { to: "/docs/mcp-api", label: "MCP & API Reference" },
      { to: "/security", label: "Kiến trúc bảo mật" },
    ],
  },
  {
    title: "Tài khoản",
    links: [
      { to: "/login", label: "Đăng nhập" },
      { to: "/register", label: "Đăng ký Workspace" },
      { to: "/forgot-password", label: "Quên mật khẩu" },
      { to: "/console", label: "Console" },
    ],
  },
  {
    title: "Hệ thống & Pháp lý",
    links: [
      { to: "/changelog", label: "Cập nhật & Trạng thái" },
      { to: "/legal", label: "Điều khoản & Bảo mật" },
      { to: "/403", label: "Lỗi 403" },
      { to: "/404", label: "Lỗi 404" },
      { to: "/500", label: "Lỗi 500" },
    ],
  },
];

const FOOTER_FLAKES = [30, 24, 19, 15, 12, 9, 7];

/** Chân trang 4 cột liên kết đầy đủ tới mọi route đã đặc tả, không có dead link. */
export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="site-container">
        <div className="site-footer-grid">
          <div className="site-footer-brand">
            <Link to="/" className="site-brand">
              <BrandMark size={22} />
              <span>Codebase Explorer</span>
            </Link>
            <p className="site-footer-tagline">
              Bản đồ gọi hàm và phân tích ảnh hưởng cho codebase của bạn. Hiện hỗ trợ Python và
              Java, thêm ngôn ngữ khác sắp ra mắt.
            </p>
            <div>
              <Badge variant="neutral" size="sm" mono>
                Beta · Python, Java
              </Badge>
            </div>
          </div>

          {FOOTER_COLUMNS.map((col) => (
            <div key={col.title} className="site-footer-col">
              <h2 className="site-footer-title">{col.title}</h2>
              <ul className="site-footer-list">
                {col.links.map((item) => (
                  <li key={item.to}>
                    <Link to={item.to} className="site-footer-link">
                      {item.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        {/* Trang trí: bông tuyết nhỏ dần, mờ dần như đang tan */}
        <div className="site-footer-flakes" aria-hidden="true">
          {FOOTER_FLAKES.map((size, i) => (
            <BrandMark key={size} size={size} className={`site-footer-flake site-footer-flake--${i}`} />
          ))}
        </div>

        <div className="site-footer-bottom">
          <span>&copy; {new Date().getFullYear()} Codebase Explorer.</span>
          <span className="site-mono">Zero Source in DB &bull; Tree-sitter &bull; Multi-tenant</span>
        </div>
      </div>
    </footer>
  );
}

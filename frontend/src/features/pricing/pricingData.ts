import type { BillingCycle, PlanId } from "../auth/authStore";

/**
 * Nguồn duy nhất mô tả các gói: tính năng, hạn mức, kênh hỗ trợ. Trang Bảng giá, Đăng ký,
 * Hồ sơ, Điều khoản và Liên hệ đều đọc từ file này; không chép lại mô tả gói ở nơi khác.
 *
 * Giá khớp bảng giá backend áp dụng (`billing/pricing.py`, mặc định `PAID_PLAN_PRICES_VND`).
 * Pro và Teams thu phí bằng chuyển khoản VietQR, chưa có thanh toán thẻ tự động. Tính năng
 * chưa có code được đánh dấu `planned`; tính năng đã có thì không được ghi "sắp có".
 *
 * Hạn mức theo gói (số repo, số file, độ sâu, tính năng phân tích, số người) được backend áp
 * thật trong `backend/src/explorer/core/plans.py`; số ở đây phải khớp file đó. Teams chưa mua
 * được số seat cụ thể (chưa có thanh toán) nên dùng mức trần 500. `TECH_LIMITS` là giới hạn kỹ thuật chung
 * (`analysis/discover/limits.py`, `store/queries/rows.py::MAX_DEPTH`).
 */

/** Giới hạn kỹ thuật chung; gói trả phí dùng tới mức này. */
export const TECH_LIMITS = {
  maxFilesPerRepo: "20.000",
  maxFileSize: "5 MB",
  maxDepth: 10,
  maxCodeLines: "2.000",
} as const;

export const PLAN_LIMITS_NOTE =
  `Hạn mức theo gói được áp ở backend: số repo, số file mỗi repo, độ sâu đồ thị, tính năng ` +
  `phân tích và số người (gồm cả lời mời đang chờ). Nâng gói trả bằng chuyển khoản VietQR và có hiệu ` +
  `lực khi đội vận hành xác nhận đã nhận tiền; hạ gói có hiệu lực ngay. Mọi gói dùng chung giới hạn kỹ thuật ${TECH_LIMITS.maxFileSize} mỗi file ` +
  `và ${TECH_LIMITS.maxCodeLines} dòng mỗi lần đọc code.`;

/** Tóm tắt một gói, dùng ở trang Đăng ký và Hồ sơ. */
export interface PlanSummary {
  name: string;
  repoLimit: string;
  fileLimit: string;
  seats: string;
  /** Tính năng phân tích chính, một câu. */
  analysis: string;
  support: string;
}

export const PLAN_SUMMARY: Record<PlanId, PlanSummary> = {
  starter: {
    name: "Starter (Free)",
    repoLimit: "1 repo",
    fileLimit: "≤ 500 file",
    seats: "1 người dùng",
    analysis: "Call graph độ sâu ≤ 3; chưa có impact, tests-for, trace.",
    support: "Tài liệu",
  },
  pro: {
    name: "Pro",
    repoLimit: "10 repo",
    fileLimit: "≤ 20.000 file mỗi repo",
    seats: "1 người dùng",
    analysis:
      "Impact, tests-for, trace, dead-code và architecture; impact/trace tới độ sâu 10, call graph tới 4.",
    support: "Email, phản hồi ≤ 24 giờ làm việc",
  },
  teams: {
    name: "Teams",
    repoLimit: "Không giới hạn repo",
    fileLimit: "≤ 20.000 file mỗi repo",
    seats: "2 – 500 seat",
    analysis: "Mọi tính năng của Pro; nhiều thành viên, chủ nhà chọn ai được xem repo nào.",
    support: "Ưu tiên, phản hồi ≤ 8 giờ làm việc",
  },
  enterprise: {
    name: "Enterprise BYOK",
    repoLimit: "Không giới hạn repo",
    fileLimit: "Theo hợp đồng (hiện ≤ 20.000 file mỗi repo)",
    seats: "Không giới hạn",
    analysis:
      "Mọi tính năng của Teams, thêm vai trò admin/read_only, nhóm thành viên, ma trận quyền repo và xuất nhật ký; KMS BYOK, VPC riêng và SSO đang phát triển.",
    support: "Kỹ sư riêng, phản hồi ≤ 4 giờ làm việc",
  },
};

export interface PlanFeature {
  text: string;
  /** true nếu tính năng nằm trong kế hoạch, chưa có trong sản phẩm. */
  planned?: boolean;
}

export interface PricingTier {
  id: PlanId;
  name: string;
  tagline: string;
  monthlyPriceVnd: number | null;
  annualPriceVnd: number | null;
  unitLabel: string;
  popular?: boolean;
  ctaLabel: string;
  features: PlanFeature[];
}

export interface ComparisonRow {
  criterion: string;
  planned?: boolean;
  starter: string;
  pro: string;
  teams: string;
  enterprise: string;
}

export interface ComparisonGroup {
  id: string;
  title: string;
  rows: ComparisonRow[];
}

export interface PricingFaqItem {
  id: string;
  question: string;
  answer: string;
}

export const PRICING_TIERS: PricingTier[] = [
  {
    id: "starter",
    name: "Starter (Free)",
    tagline: "Cho kỹ sư cá nhân muốn xem nhanh cấu trúc một repo nhỏ.",
    monthlyPriceVnd: 0,
    annualPriceVnd: 0,
    unitLabel: "1 người dùng",
    ctaLabel: "Bắt đầu miễn phí",
    features: [
      { text: "1 repo, tối đa 500 file mã nguồn" },
      { text: "Call graph với 3 mức tin cậy (độ sâu ≤ 3)" },
      { text: "Xem code trực tiếp, không lưu mã nguồn" },
    ],
  },
  {
    id: "pro",
    name: "Pro",
    tagline: "Cho kỹ sư tiếp quản và refactor codebase lớn.",
    monthlyPriceVnd: 390_000,
    annualPriceVnd: 312_000,
    unitLabel: "/tháng",
    popular: true,
    ctaLabel: "Chọn gói Pro",
    features: [
      { text: "10 repo, tối đa 20.000 file mỗi repo" },
      { text: "Impact, tests-for, trace, dead-code, architecture (impact/trace tới độ sâu 10)" },
      { text: "Nhận diện tool / resource / prompt của MCP server" },
      { text: "Hỗ trợ qua email, phản hồi ≤ 24 giờ làm việc" },
      { text: "Đồng bộ tự động theo nhánh GitHub", planned: true },
      { text: "Kết nối MCP cho Claude, Cursor bằng tài khoản của bạn" },
    ],
  },
  {
    id: "teams",
    name: "Teams",
    tagline: "Cho nhóm nhiều người cùng xem một bộ repo, phân quyền theo repo.",
    monthlyPriceVnd: 690_000,
    annualPriceVnd: 552_000,
    unitLabel: "/seat/tháng (tối thiểu 2 seat)",
    ctaLabel: "Chọn gói Teams",
    features: [
      { text: "Mọi tính năng của Pro, không giới hạn số repo" },
      { text: "Hỗ trợ ưu tiên, phản hồi ≤ 8 giờ làm việc" },
      { text: "Nhiều thành viên chung một workspace" },
      { text: "Chủ nhà và thành viên cùng hợp tác, quyền xem theo repo" },
      { text: "Chỉ có hai vai trò (chủ nhà, thành viên); chủ nhà gỡ được thành viên khỏi workspace nhưng không khoá được tài khoản của họ" },
      { text: "Cập nhật realtime khi có push (SSE)", planned: true },
      { text: "Kết nối MCP theo từng workspace, mỗi người dùng tài khoản của mình" },
    ],
  },
  {
    id: "enterprise",
    name: "Enterprise BYOK",
    tagline: "Cho doanh nghiệp muốn tự giữ khóa mã hóa và hạ tầng riêng.",
    monthlyPriceVnd: null,
    annualPriceVnd: null,
    unitLabel: "Báo giá theo hạ tầng",
    ctaLabel: "Liên hệ tư vấn",
    features: [
      { text: "Mọi tính năng của Teams, không giới hạn số người" },
      { text: "Vai trò admin và read_only, nhóm thành viên, ma trận quyền theo repo, khoá tài khoản thành viên" },
      { text: "Xuất nhật ký hoạt động; quét lại repo cần quyền maintainer hoặc admin" },
      { text: "Kỹ sư hỗ trợ riêng, phản hồi ≤ 4 giờ làm việc" },
      { text: "Mã hóa tên định danh bằng AWS KMS của bạn (BYOK)", planned: true },
      { text: "Triển khai VPC riêng hoặc self-host", planned: true },
      { text: "SSO doanh nghiệp", planned: true },
      { text: "SLA uptime theo hợp đồng", planned: true },
    ],
  },
];

export const COMPARISON_GROUPS: ComparisonGroup[] = [
  {
    id: "analysis",
    title: "Phân tích & đồ thị",
    rows: [
      {
        criterion: "Ngôn ngữ hỗ trợ",
        starter: "Python, Java, TypeScript, JavaScript, C#, Go",
        pro: "Python, Java, TypeScript, JavaScript, C#, Go",
        teams: "Python, Java, TypeScript, JavaScript, C#, Go",
        enterprise: "Python, Java, TypeScript, JavaScript, C#, Go",
      },
      {
        criterion: "Số repo",
        starter: "1 repo",
        pro: "10 repo",
        teams: "Không giới hạn",
        enterprise: "Không giới hạn",
      },
      {
        criterion: "Số file mã nguồn mỗi repo",
        starter: "≤ 500 file",
        pro: "≤ 20.000 file",
        teams: "≤ 20.000 file",
        enterprise: "Theo hợp đồng (hiện ≤ 20.000)",
      },
      {
        criterion: "Độ sâu duyệt đồ thị",
        starter: "Call graph ≤ 3",
        pro: "Call graph ≤ 4, impact/trace ≤ 10",
        teams: "Call graph ≤ 4, impact/trace ≤ 10",
        enterprise: "Call graph ≤ 4, impact/trace ≤ 10",
      },
      {
        criterion: "Impact, tests-for & trace",
        starter: "Không có",
        pro: "Đầy đủ",
        teams: "Đầy đủ",
        enterprise: "Đầy đủ",
      },
      {
        criterion: "Dead-code & architecture",
        starter: "—",
        pro: "Có",
        teams: "Có",
        enterprise: "Có",
      },
    ],
  },
  {
    id: "sync-mcp",
    title: "Đồng bộ & MCP",
    rows: [
      {
        criterion: "Nhận diện tool / resource / prompt MCP",
        starter: "Có",
        pro: "Có",
        teams: "Có",
        enterprise: "Có",
      },
      {
        criterion: "Đồng bộ theo nhánh GitHub (GitHub App)",
        planned: true,
        starter: "Quét thủ công",
        pro: "Webhook",
        teams: "Webhook + realtime",
        enterprise: "Hàng đợi riêng",
      },
      {
        criterion: "Kết nối MCP (Claude, Cursor)",
        starter: "Không có",
        pro: "Có",
        teams: "Có, theo workspace",
        enterprise: "Có, theo workspace",
      },
      {
        criterion: "Số thành viên",
        starter: "1 người",
        pro: "1 người",
        teams: "2 – 500 seat",
        enterprise: "Không giới hạn",
      },
    ],
  },
  {
    id: "access",
    title: "Quản trị & phân quyền",
    rows: [
      {
        criterion: "Vai trò trong workspace",
        starter: "Chủ sở hữu (1 người)",
        pro: "Chủ sở hữu (1 người)",
        teams: "Chủ nhà, thành viên",
        enterprise: "Owner, admin, developer, read_only",
      },
      {
        criterion: "Quyền xem theo repo",
        starter: "—",
        pro: "—",
        teams: "Có",
        enterprise: "Có + nhóm thành viên, ma trận quyền",
      },
      {
        criterion: "Khoá tài khoản thành viên",
        starter: "—",
        pro: "—",
        teams: "Không (chỉ gỡ khỏi workspace)",
        enterprise: "Có",
      },
      {
        criterion: "Xuất nhật ký hoạt động",
        starter: "—",
        pro: "—",
        teams: "—",
        enterprise: "Có",
      },
      {
        criterion: "Ai được quét lại repo",
        starter: "Chủ sở hữu",
        pro: "Chủ sở hữu",
        teams: "Chủ nhà, thành viên",
        enterprise: "Owner, admin, maintainer của repo",
      },
    ],
  },
  {
    id: "security",
    title: "Bảo mật & cách ly",
    rows: [
      {
        criterion: "Không lưu mã nguồn trong DB",
        starter: "Có",
        pro: "Có",
        teams: "Có",
        enterprise: "Có",
      },
      {
        criterion: "Cách ly (tenant, repo), trả 404 cho tenant khác",
        starter: "Có",
        pro: "Có",
        teams: "Có",
        enterprise: "Có + VPC riêng",
      },
      {
        criterion: "Đăng nhập bằng mật khẩu, GitHub, Google",
        starter: "Có",
        pro: "Có",
        teams: "Có",
        enterprise: "Có",
      },
      {
        criterion: "Xác thực hai bước (MFA)",
        starter: "Tùy chọn",
        pro: "Tùy chọn",
        teams: "Tùy chọn",
        enterprise: "Tùy chọn, công ty có thể bắt buộc",
      },
      {
        criterion: "SSO doanh nghiệp",
        planned: true,
        starter: "—",
        pro: "—",
        teams: "—",
        enterprise: "Có",
      },
      {
        criterion: "AWS KMS BYOK",
        planned: true,
        starter: "—",
        pro: "—",
        teams: "—",
        enterprise: "Có",
      },
    ],
  },
  {
    id: "support",
    title: "Hỗ trợ & triển khai",
    rows: [
      {
        criterion: "Self-host / VPC",
        planned: true,
        starter: "—",
        pro: "—",
        teams: "—",
        enterprise: "Có",
      },
      {
        criterion: "Kênh hỗ trợ (giờ làm việc)",
        starter: PLAN_SUMMARY.starter.support,
        pro: "Email, ≤ 24 giờ",
        teams: "Ưu tiên, ≤ 8 giờ",
        enterprise: "Kỹ sư riêng, ≤ 4 giờ",
      },
      {
        criterion: "SLA uptime",
        planned: true,
        starter: "—",
        pro: "—",
        teams: "—",
        enterprise: "Theo hợp đồng",
      },
    ],
  },
];

export const PRICING_FAQS: PricingFaqItem[] = [
  {
    id: "faq-beta",
    question: "Hiện tại có thu phí không?",
    answer:
      "Starter miễn phí. Pro và Teams thu phí theo giá trên trang, trả bằng chuyển khoản qua mã VietQR trong Console; chưa có thanh toán thẻ tự động. Các tính năng gắn nhãn \"Sắp có\" chưa nằm trong sản phẩm. " +
      PLAN_LIMITS_NOTE,
  },
  {
    id: "faq-languages",
    question: "Codebase Explorer hỗ trợ những ngôn ngữ nào?",
    answer:
      "Hiện tại là Python, Java, TypeScript, JavaScript, C# và Go, kể cả repo trộn nhiều ngôn ngữ (nhưng chưa có cạnh nối lời gọi giữa các ngôn ngữ khác họ). Mỗi ngôn ngữ chỉ được đánh dấu \"đã hỗ trợ\" khi có parser, bộ resolve lời gọi và bộ test riêng; độ chính xác khác nhau giữa các ngôn ngữ.",
  },
  {
    id: "faq-starter",
    question: "Gói Starter (Free) giới hạn những gì?",
    answer:
      "1 repo tối đa 500 file, call graph với độ sâu đến 3, chưa có impact, tests-for, trace, dead-code và architecture. Repo đã quét trước khi hạ xuống Starter vẫn xem được call graph, nhưng quét lại sẽ lỗi nếu vượt 500 file.",
  },
  {
    id: "faq-teams-seat",
    question: "Cách tính chi phí theo seat của gói Teams?",
    answer:
      "Tối thiểu 2 seat, tối đa 500 seat. Số seat đã trả là số người tối đa của workspace (thành viên và lời mời đang chờ). Thanh toán theo năm có giá mỗi seat thấp hơn; giá theo tháng và theo năm đang áp dụng hiện trên thẻ Teams và bảng ước tính ở trên.",
  },
  {
    id: "faq-zero-source",
    question: "Codebase Explorer có lưu mã nguồn của tôi không?",
    answer:
      "Không. Database chỉ lưu tên node, đường dẫn, số dòng và cạnh gọi hàm. Khi bạn mở code, hệ thống đọc trực tiếp từ thư mục repo, chặn '..' và symlink, tối đa 2.000 dòng mỗi lần.",
  },
  {
    id: "faq-kms-byok",
    question: "AWS KMS BYOK trên gói Enterprise sẽ hoạt động ra sao?",
    answer:
      "Tính năng đang phát triển. Theo thiết kế, bạn cấp quyền GenerateDataKey và Decrypt trên khóa KMS của mình, gắn điều kiện theo tenant_id. Tên định danh được mã hóa phong bì; khi bạn thu hồi quyền, hệ thống chuyển sang key_revoked và dừng giải mã ngay.",
  },
  {
    id: "faq-billing",
    question: "Có thể đổi gói hoặc xuất hóa đơn VAT không?",
    answer:
      "Có. Nâng gói trả bằng VietQR trong Console và có hiệu lực khi đội vận hành xác nhận đã nhận tiền; hạ gói có hiệu lực ngay. Cần hợp đồng hoặc hóa đơn VAT thì gửi yêu cầu qua trang Liên hệ (/contact?plan=enterprise).",
  },
];

export function formatVnd(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN").format(amount)}đ`;
}

export function getTierUnitPrice(tier: PricingTier, cycle: BillingCycle): number | null {
  return cycle === "annual" ? tier.annualPriceVnd : tier.monthlyPriceVnd;
}

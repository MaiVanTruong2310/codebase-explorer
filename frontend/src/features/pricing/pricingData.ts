import type { BillingCycle, PlanId } from "../auth/authStore";

/**
 * Nguồn duy nhất mô tả các gói: tính năng, hạn mức, kênh hỗ trợ. Trang Bảng giá, Đăng ký,
 * Hồ sơ, Điều khoản và Liên hệ đều đọc từ file này; không chép lại mô tả gói ở nơi khác.
 *
 * Giá là giá dự kiến theo kế hoạch (docs/design/ui-non-core-plan.md §4.6); sản phẩm đang Beta và
 * chưa thu phí. Tính năng chưa có code được đánh dấu `planned`.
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
    analysis: "Call graph độ sâu ≤ 3; impact, tests-for, trace chỉ trong Demo Sandbox.",
    support: "Tài liệu",
  },
  pro: {
    name: "Pro",
    repoLimit: "10 repo",
    fileLimit: "≤ 20.000 file mỗi repo",
    seats: "1 người dùng",
    analysis: "Impact, tests-for, trace, dead-code và architecture, độ sâu 1..10.",
    support: "Email, phản hồi ≤ 24 giờ làm việc",
  },
  teams: {
    name: "Teams",
    repoLimit: "Không giới hạn repo",
    fileLimit: "≤ 20.000 file mỗi repo",
    seats: "2 – 500 seat",
    analysis: "Mọi tính năng của Pro; nhiều thành viên và phân quyền theo repo sắp có.",
    support: "Ưu tiên, phản hồi ≤ 8 giờ làm việc",
  },
  enterprise: {
    name: "Enterprise BYOK",
    repoLimit: "Không giới hạn repo",
    fileLimit: "Tùy chỉnh theo hợp đồng",
    seats: "Không giới hạn",
    analysis: "Mọi tính năng của Teams; KMS BYOK, VPC riêng và audit log đang phát triển.",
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
      { text: "Impact, tests-for, trace: dùng thử trong Demo Sandbox" },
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
      { text: "Impact, tests-for, trace, dead-code, architecture (độ sâu 1..10)" },
      { text: "Nhận diện tool / resource / prompt của MCP server" },
      { text: "Hỗ trợ qua email, phản hồi ≤ 24 giờ làm việc" },
      { text: "Đồng bộ tự động theo nhánh GitHub", planned: true },
      { text: "MCP token cá nhân cho Claude Code, Cursor", planned: true },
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
      { text: "Cập nhật realtime khi có push (SSE)", planned: true },
      { text: "MCP token nhóm theo scope", planned: true },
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
      { text: "Mọi tính năng của Teams" },
      { text: "Kỹ sư hỗ trợ riêng, phản hồi ≤ 4 giờ làm việc" },
      { text: "Mã hóa tên định danh bằng AWS KMS của bạn (BYOK)", planned: true },
      { text: "Triển khai VPC riêng hoặc self-host", planned: true },
      { text: "Audit log và SSO doanh nghiệp", planned: true },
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
        starter: "Python, Java",
        pro: "Python, Java",
        teams: "Python, Java",
        enterprise: "Python, Java",
      },
      {
        criterion: "Thêm TypeScript, JavaScript, Go, C#",
        planned: true,
        starter: "Có khi phát hành",
        pro: "Có khi phát hành",
        teams: "Có khi phát hành",
        enterprise: "Có khi phát hành",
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
        enterprise: "Tùy chỉnh",
      },
      {
        criterion: "Độ sâu duyệt đồ thị",
        starter: "≤ 3",
        pro: "1..10",
        teams: "1..10",
        enterprise: "1..10",
      },
      {
        criterion: "Impact, tests-for & trace",
        starter: "Chỉ trong Demo Sandbox",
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
        criterion: "MCP server & token theo scope",
        planned: true,
        starter: "—",
        pro: "Token cá nhân",
        teams: "Token nhóm",
        enterprise: "Token + audit",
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
        criterion: "MFA & SSO doanh nghiệp",
        planned: true,
        starter: "MFA tùy chọn",
        pro: "MFA tùy chọn",
        teams: "MFA tùy chọn",
        enterprise: "MFA bắt buộc + SSO",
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
        criterion: "Demo Sandbox",
        starter: "Có",
        pro: "Có",
        teams: "Có",
        enterprise: "Có",
      },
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
      "Hiện tại là Python và Java, kể cả repo trộn hai ngôn ngữ (nhưng chưa có cạnh nối lời gọi giữa hai ngôn ngữ). TypeScript, JavaScript, Go và C# đang được thêm. Mỗi ngôn ngữ chỉ được đánh dấu \"đã hỗ trợ\" khi có parser, bộ resolve lời gọi và bộ test riêng; độ chính xác khác nhau giữa các ngôn ngữ.",
  },
  {
    id: "faq-starter",
    question: "Gói Starter (Free) giới hạn những gì?",
    answer:
      "1 repo tối đa 500 file, call graph với độ sâu đến 3, chưa có impact, tests-for, trace, dead-code và architecture. Các tính năng này dùng thử được trong Demo Sandbox tại /app?demo=1, không cần tài khoản. Repo đã quét trước khi hạ xuống Starter vẫn xem được call graph, nhưng quét lại sẽ lỗi nếu vượt 500 file.",
  },
  {
    id: "faq-teams-seat",
    question: "Cách tính chi phí theo seat của gói Teams?",
    answer:
      "Tối thiểu 2 seat, tối đa 500 seat trên bảng ước tính. Thanh toán theo năm giảm 20%: từ 690.000đ xuống 552.000đ mỗi seat mỗi tháng.",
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
      "Có, khi bắt đầu thu phí. Gói Teams và Enterprise cần hợp đồng hoặc hóa đơn VAT thì gửi yêu cầu qua trang Liên hệ (/contact?plan=enterprise).",
  },
];

export function formatVnd(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN").format(amount)}đ`;
}

export function getTierUnitPrice(tier: PricingTier, cycle: BillingCycle): number | null {
  return cycle === "annual" ? tier.annualPriceVnd : tier.monthlyPriceVnd;
}

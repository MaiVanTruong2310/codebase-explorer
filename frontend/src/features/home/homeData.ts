import type { BadgeVariant } from "../../components/ui/Badge";

export type PreviewMode = "graph" | "impact" | "mcp";
export type ConfidenceLevel = "high" | "medium" | "low";

export interface GraphPreviewNode {
  id: string;
  symbol: string;
  file: string;
  kind: "function" | "method" | "mcp";
  kindLabel: string;
  kindBadge: Extract<BadgeVariant, "kind-function" | "kind-method" | "kind-mcp">;
  tier: 1 | 2 | 3;
  isGodNode?: boolean;
  fanIn?: number;
  blastDepth?: number;
  blastAffected: boolean;
  mcpRelated: boolean;
  summary: string;
}

export interface GraphPreviewEdge {
  from: string;
  to: string;
  edgeKind: "CALLS" | "MCP_CALLS" | "USES_FIXTURE";
  confidence: ConfidenceLevel;
  via: string;
}

export interface WorkflowStepItem {
  id: string;
  label: string;
  badge: string;
  title: string;
  description: string;
  bullets: string[];
  filename: string;
  language: string;
  code: string;
}

export interface QuickstartTabItem {
  id: string;
  label: string;
  filename: string;
  language: string;
  code: string;
}

/** Số đo thật lấy từ docs/benchmarks/core-public-repos.md (đo 2026-11-17, một máy dev). */
export const HERO_METRICS = [
  {
    value: "28 giây",
    label: "Quét toàn bộ Django: 2.937 file, 91.605 cạnh, gồm cả ghi vào DB",
  },
  {
    value: "3 mức tin cậy",
    label: "Mỗi cạnh gọi ghi rõ cao / vừa / thấp và lý do, không giấu chỗ chưa chắc",
  },
  {
    value: "0 dòng code trong DB",
    label: "Chỉ lưu đường dẫn và số dòng; code được đọc trực tiếp từ ổ đĩa khi cần",
  },
];

export type LanguageStatus = "ready" | "planned";

export interface LanguageItem {
  name: string;
  status: LanguageStatus;
}

/** Ngôn ngữ đã hỗ trợ và dự kiến. Chỉ đổi sang "ready" khi parser + resolver đã có test. */
export const LANGUAGES: LanguageItem[] = [
  { name: "Python", status: "ready" },
  { name: "Java", status: "ready" },
  { name: "TypeScript", status: "ready" },
  { name: "JavaScript", status: "ready" },
  { name: "C#", status: "ready" },
  { name: "Go", status: "ready" },
];

export interface BenchmarkRow {
  repo: string;
  language: string;
  files: string;
  /** Cạnh gọi (CALLS), cùng cách đếm cho mọi ngôn ngữ. */
  calls: string;
  scan: string;
}

/**
 * Quy mô và thời gian quét (gồm ghi DB) trên repo công khai.
 * Python: docs/benchmarks/core-public-repos.md (CALLS = high + medium + low).
 * Java: docs/benchmarks/java-phase1.md, mục "Kiểm đầu cuối qua API".
 * TS/JS: thời gian ghi DB ở docs/benchmarks/core-public-repos.md (date-fns, quét lần đầu); số CALLS
 * lấy từ docs/benchmarks/ts-testset.md (lần chấm 2), không đo cùng một lần.
 */
export const BENCHMARK_ROWS: BenchmarkRow[] = [
  { repo: "requests", language: "Python", files: "37", calls: "1.142", scan: "0,6 s" },
  { repo: "flask", language: "Python", files: "83", calls: "1.471", scan: "0,8 s" },
  { repo: "fastapi", language: "Python", files: "1.219", calls: "11.484", scan: "5–8 s" },
  { repo: "django", language: "Python", files: "2.937", calls: "70.680", scan: "28 s" },
  { repo: "spring-petclinic", language: "Java", files: "50", calls: "295", scan: "1,3 s" },
  { repo: "jsoup", language: "Java", files: "216", calls: "16.029", scan: "5,1 s" },
  { repo: "py4j", language: "Python + Java", files: "149 + 58", calls: "3.517", scan: "2,4 s" },
  { repo: "date-fns", language: "TypeScript + JS", files: "1.778", calls: "2.760", scan: "13,4 s" },
];

/** Những giới hạn đã biết, hiển thị công khai cạnh số đo. */
export const BENCHMARK_CAVEATS = [
  "Đây là số đo tốc độ và quy mô, chưa phải độ chính xác: chưa có nhãn độc lập và chưa đo recall.",
  "Java: tập kiểm tra 4 repo đã chọn và đóng băng nhưng chưa chấm; 15 lời gọi tự kiểm trên spring-petclinic đều đúng, nhưng đó là tập dùng để tinh chỉnh.",
  "Không có cạnh nối Python với Java trong cùng repo (py4j gọi Java qua proxy lúc chạy), nên impact của method Java không thấy nơi gọi phía Python.",
  "fastapi có nhiều cạnh độ tin cậy thấp (6.307) hơn cạnh cao (3.617) vì nhiều hàm trùng tên.",
  "Go và C# chưa có số đo quét kèm ghi DB nên chưa có trong bảng. Go mới có số phân tích trong bộ nhớ (go-zero 1.027 file .go: 7,6 s, không ghi DB).",
  "date-fns: thời gian ghi DB và số cạnh CALLS lấy từ hai lần đo khác nhau.",
  "Đo một lần mỗi repo trên một máy dev Windows. Một lần quét lại Django sau đó mất 597 s ở bước ghi DB, chưa giải thích được.",
];

/** Tính năng đang làm, chưa có trong sản phẩm. */
export const ROADMAP_ITEMS = [
  "Đồng bộ tự động theo nhánh GitHub",
  "Thêm tool MCP phân tích (impact, trace, tests-for); hiện có 4 tool chỉ đọc",
  "Mã hóa tên định danh bằng AWS KMS BYOK",
];

export const GRAPH_PREVIEW_NODES: GraphPreviewNode[] = [
  {
    id: "api_checkout",
    symbol: "app/api.py::handle_checkout",
    file: "app/api.py:42",
    kind: "function",
    kindLabel: "function",
    kindBadge: "kind-function",
    tier: 1,
    blastDepth: 1,
    blastAffected: true,
    mcpRelated: true,
    summary: "Endpoint FastAPI tiếp nhận yêu cầu thanh toán và ủy quyền xử lý sang CheckoutService.",
  },
  {
    id: "billing_process",
    symbol: "services/billing.py::CheckoutService.process",
    file: "services/billing.py:118",
    kind: "method",
    kindLabel: "method",
    kindBadge: "kind-method",
    tier: 2,
    isGodNode: true,
    fanIn: 14,
    blastDepth: 0,
    blastAffected: true,
    mcpRelated: true,
    summary: "God Node trung tâm (fan-in = 14) điều phối MCP tool charge, ghi sổ ledger và gửi thông báo.",
  },
  {
    id: "mcp_charge",
    symbol: "mcp:tool:charge",
    file: "tools/payment_mcp.py:19",
    kind: "mcp",
    kindLabel: "mcp",
    kindBadge: "kind-mcp",
    tier: 3,
    blastDepth: 1,
    blastAffected: true,
    mcpRelated: true,
    summary:
      'Node ảo MCP: nơi gọi call_tool("charge") nối tới đây (MCP_CALLS), node này nối tới hàm @mcp.tool() (DISPATCHES).',
  },
  {
    id: "ledger_tx",
    symbol: "services/ledger.py::record_tx",
    file: "services/ledger.py:74",
    kind: "function",
    kindLabel: "function",
    kindBadge: "kind-function",
    tier: 3,
    blastDepth: 1,
    blastAffected: true,
    mcpRelated: false,
    summary: "Ghi bút toán giao dịch sau khi đối chiếu type annotation mức độ tin cậy vừa.",
  },
  {
    id: "notify_receipt",
    symbol: "workers/notify.py::dispatch_receipt",
    file: "workers/notify.py:31",
    kind: "function",
    kindLabel: "function",
    kindBadge: "kind-function",
    tier: 3,
    blastDepth: 2,
    blastAffected: false,
    mcpRelated: false,
    summary: "Lời gọi đa hình 3/5 ứng viên (cạnh confidence thấp; nếu > 5 ứng viên sẽ lưu vào bảng refs).",
  },
  {
    id: "test_checkout",
    symbol: "tests/test_checkout.py::test_charge_flow",
    file: "tests/test_checkout.py:15",
    kind: "function",
    kindLabel: "function",
    kindBadge: "kind-function",
    tier: 1,
    blastDepth: 1,
    blastAffected: true,
    mcpRelated: false,
    summary: "Ca kiểm thử pytest được liên kết tự động qua truy vấn tests-for (mặc định depth 5).",
  },
];

export const GRAPH_PREVIEW_EDGES: GraphPreviewEdge[] = [
  {
    from: "api_checkout",
    to: "billing_process",
    edgeKind: "CALLS",
    confidence: "high",
    via: "import",
  },
  {
    from: "test_checkout",
    to: "billing_process",
    edgeKind: "USES_FIXTURE",
    confidence: "high",
    via: "pytest_fixture",
  },
  {
    from: "billing_process",
    to: "mcp_charge",
    edgeKind: "MCP_CALLS",
    confidence: "medium",
    via: "call_tool(\"charge\")",
  },
  {
    from: "billing_process",
    to: "ledger_tx",
    edgeKind: "CALLS",
    confidence: "medium",
    via: "type_annotation",
  },
  {
    from: "billing_process",
    to: "notify_receipt",
    edgeKind: "CALLS",
    confidence: "low",
    via: "3/5 candidates (refs threshold <= 5)",
  },
];

export const WORKFLOW_STEPS: WorkflowStepItem[] = [
  {
    id: "scan",
    label: "1. Quét thư mục",
    badge: "explorer.cli scan",
    title: "Trỏ vào một thư mục mã nguồn trên máy chạy backend",
    description:
      "Quét đồng bộ bằng CLI hoặc thêm repo trong giao diện. Mỗi repo thuộc một workspace (tenant); repo của workspace khác luôn trả 404.",
    bullets: [
      "Giới hạn an toàn: bỏ qua file lớn hơn 5 MB, dừng khi quá 20.000 file, không theo symlink.",
      "Không lưu nội dung mã nguồn trong PostgreSQL, chỉ lưu đường dẫn và số dòng.",
      "Hỗ trợ Python, Java, TypeScript, JavaScript, C# và Go, kể cả repo trộn nhiều ngôn ngữ (lời gọi chỉ nối trong cùng họ ngôn ngữ).",
    ],
    filename: "scan.sh",
    language: "bash",
    code: `# Quét một thư mục và ghi đồ thị vào PostgreSQL
python -m explorer.cli scan ./my-repo --name my-repo`,
  },
  {
    id: "analyze",
    label: "2. Phân tích cú pháp",
    badge: "tree-sitter",
    title: "Dựng đồ thị gọi hàm, ghi rõ độ tin cậy của từng cạnh",
    description:
      "Tree-sitter đọc cây cú pháp, sau đó bộ resolve tìm hàm đích cho từng lời gọi và ghi lại cách tìm ra nó.",
    bullets: [
      "Cao: tìm qua phạm vi, import, self, super. Vừa: suy từ phép gán hoặc annotation, hoặc đoán theo tên.",
      "Java không đoán theo tên: method override được nối bằng cạnh OVERRIDES, nên impact đi qua được interface.",
      "Nhận diện tool, resource, prompt của MCP server và nối nơi gọi tới hàm xử lý.",
    ],
    filename: "analyze.sh",
    language: "bash",
    code: `# Chạy pipeline không cần DB, in thống kê và xuất JSON
python -m explorer.analysis ./my-repo --json graph.json`,
  },
  {
    id: "explore",
    label: "3. Khám phá & đánh giá",
    badge: "impact · tests-for · trace",
    title: "Xem ai gọi gì, sửa một hàm sẽ ảnh hưởng tới đâu",
    description:
      "Mở đồ thị 3 cột trong Explorer, hoặc gọi thẳng REST API cho impact, tests-for, trace, file-neighbors, dead-code.",
    bullets: [
      "Độ sâu duyệt từ 1 đến 10 (impact mặc định 5), có giới hạn để chạy được trên repo lớn.",
      "Kết quả ước lượng luôn trả kèm danh sách giới hạn, chỉ báo số đếm, không chấm điểm rủi ro.",
      "Code được đọc trực tiếp từ ổ đĩa khi xem, tối đa 2.000 dòng mỗi lần.",
    ],
    filename: "impact.sh",
    language: "bash",
    code: `# Những hàm và test bị ảnh hưởng khi sửa một method (depth 5)
curl "http://localhost:8000/api/repos/$REPO_ID/impact?node=services/billing.py::CheckoutService.process&depth=5"`,
  },
];

export const QUICKSTART_TABS: QuickstartTabItem[] = [
  {
    id: "cli",
    label: "Chạy cục bộ",
    filename: "terminal.sh",
    language: "bash",
    code: `# Phân tích nhanh, không cần DB
python -m explorer.analysis ./my-repo --json out.json

# Lưu đồ thị vào PostgreSQL (cổng 5433) rồi mở API
docker compose up -d db
python -m alembic upgrade head
python -m explorer.cli seed
python -m explorer.cli scan ./my-repo --name my-repo
python -m uvicorn explorer.api.main:app --port 8000`,
  },
  {
    id: "api",
    label: "REST API",
    filename: "queries.sh",
    language: "bash",
    code: `API=http://localhost:8000/api/repos/$REPO_ID
NODE=services/billing.py::CheckoutService.process

curl "$API/impact?node=$NODE&depth=5"      # ai bị ảnh hưởng
curl "$API/tests-for?node=$NODE"          # test nào cần chạy lại
curl "$API/dead-code"                      # hàm không ai gọi`,
  },
  {
    id: "docker",
    label: "Docker Compose",
    filename: "docker-compose.yml",
    language: "yaml",
    code: `services:
  db:
    image: postgres:16
    ports:
      - "5433:5432"
    environment:
      POSTGRES_DB: explorer
      POSTGRES_USER: explorer
      POSTGRES_PASSWORD: explorer`,
  },
];

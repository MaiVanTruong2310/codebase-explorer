/**
 * Nội dung 7 chương tài liệu (/docs). Chương mô tả code đã có dùng status "ready"; chương theo
 * thiết kế chưa phát hành (docs/design, README phần thiết kế đích) dùng "planned" hoặc "partial".
 * Mọi số liệu và tham số API phải khớp với backend hiện tại.
 */

export type DocSlug =
  | "quickstart"
  | "ast-pipeline"
  | "call-graph"
  | "impact-analysis"
  | "github-sync"
  | "kms-byok"
  | "mcp-api";

/** ready: đã có trong sản phẩm; partial: một phần đã có; planned: mới là thiết kế. */
export type DocStatus = "ready" | "partial" | "planned";

export const DOC_STATUS_LABEL: Record<DocStatus, string> = {
  ready: "Đã có",
  partial: "Một phần đã có",
  planned: "Sắp có",
};

export interface DocParamRow {
  name: string;
  type: string;
  defaultValue?: string;
  description: string;
}

export interface DocSection {
  id: string;
  heading: string;
  /** Mục mô tả tính năng chưa phát hành trong một chương "partial". */
  planned?: boolean;
  paragraphs: string[];
  bullets?: string[];
  callout?: {
    tone: "info" | "warn" | "success";
    title: string;
    body: string;
  };
  code?: {
    code: string;
    language: string;
    filename?: string;
  };
  paramsTable?: DocParamRow[];
}

export interface DocChapter {
  slug: DocSlug;
  order: number;
  title: string;
  shortTitle: string;
  summary: string;
  badge: string;
  status: DocStatus;
  /** Giải thích ngắn phần nào đã có, phần nào chưa (cho status khác "ready"). */
  statusNote?: string;
  keywords: string[];
  sections: DocSection[];
}

export const DOC_CHAPTERS: DocChapter[] = [
  {
    slug: "quickstart",
    order: 1,
    title: "Bắt đầu nhanh",
    shortTitle: "Bắt đầu nhanh",
    summary:
      "Chạy phân tích cục bộ không cần database, hoặc dựng đủ PostgreSQL và API trên máy.",
    badge: "01 · Quickstart",
    status: "ready",
    keywords: ["quickstart", "bat dau nhanh", "sandbox", "cli", "docker", "alembic", "uvicorn"],
    sections: [
      {
        id: "sandbox-va-khoi-dong",
        heading: "1. Chọn cách chạy",
        paragraphs: [
          "Để chạy trên repo của bạn, có hai cách: chỉ chạy phân tích (explorer.analysis, không cần database), hoặc chạy đủ API và PostgreSQL (explorer.cli).",
        ],
        callout: {
          tone: "info",
          title: "Số đo trên repo công khai",
          body: "Quét toàn bộ Django (2.937 file, 91.605 cạnh) mất khoảng 28 giây, gồm cả ghi vào PostgreSQL, trên một máy dev Windows. Máy bận có thể chậm hơn 3 đến 6 lần. Đây là số đo tốc độ, chưa phải độ chính xác.",
        },
      },
      {
        id: "cli-phan-tich-khong-db",
        heading: "2. Phân tích cục bộ, không cần database",
        paragraphs: [
          "explorer.analysis chạy trên một thư mục mã nguồn, in thống kê lời gọi theo cách resolve (calls_by_via) và lý do không resolve được (calls_by_reason), và có thể xuất JSON gồm node, cạnh và độ tin cậy. Hiện hỗ trợ Python (.py) và Java (.java), kể cả repo trộn hai ngôn ngữ; các ngôn ngữ khác đang được thêm.",
        ],
        code: {
          filename: "cli-analysis.sh",
          language: "bash",
          code: `# Môi trường backend: Python 3.12
cd backend
python -m venv .venv
.venv/bin/pip install -e .          # Windows: .venv\\Scripts\\pip

# Phân tích một thư mục và xuất đồ thị JSON
.venv/bin/python -m explorer.analysis ./my-repo --json graph.json`,
        },
      },
      {
        id: "khoi-chay-local-stack",
        heading: "3. Chạy đủ PostgreSQL và API trên máy",
        paragraphs: [
          "Để dùng các truy vấn graph, impact, tests-for, trace và giao diện Explorer, khởi động PostgreSQL (cổng 5433), chạy migration, tạo tài khoản test rồi quét repo.",
        ],
        code: {
          filename: "local-stack.sh",
          language: "bash",
          code: `docker compose up -d db               # từ thư mục gốc
cd backend
python -m alembic upgrade head
python -m explorer.cli seed           # tenant + tài khoản test
python -m explorer.cli scan ./my-repo --name my-repo
python -m uvicorn explorer.api.main:app --reload --port 8000`,
        },
      },
    ],
  },
  {
    slug: "ast-pipeline",
    order: 2,
    title: "Đường ống phân tích",
    shortTitle: "Đường ống phân tích",
    summary:
      "Năm bước từ tìm file an toàn tới ghi đồ thị: discover, parsing bằng tree-sitter theo từng ngôn ngữ (Python, Java, TypeScript, JavaScript, C#, Go), resolve, dựng Graph và ghi vào database.",
    badge: "02 · Pipeline",
    status: "ready",
    keywords: ["ast", "tree-sitter", "discover", "scanlimits", "parsing", "pipeline", "writer"],
    sections: [
      {
        id: "nam-giai-doan-pipeline",
        heading: "1. Năm bước của analysis/pipeline.py",
        paragraphs: [
          "Mỗi bước là một mô-đun riêng, chạy và kiểm thử được mà không cần database:",
        ],
        bullets: [
          "discover/: tìm file nguồn, áp dụng giới hạn kích thước và số file, không theo symlink.",
          "languages/ (python.py, java.py, typescript.py, csharp.py, go.py): mỗi họ ngôn ngữ một module. File được chia theo phần mở rộng; grammar tree-sitter của từng ngôn ngữ đọc cây cú pháp, lấy class, hàm, method, import, lời gọi (Python thêm tool / resource / prompt của MCP server).",
          "resolve/: tìm hàm đích cho từng lời gọi qua phạm vi, import, self / super và suy kiểu từ phép gán hoặc annotation; gắn mức tin cậy. Java dùng kiểu khai báo và chọn overload theo kiểu đối số, không đoán theo tên.",
          "graph.py::Graph: dựng đồ thị trong bộ nhớ.",
          "graph_buffer/writer.py: xoá đồ thị cũ của repo rồi ghi lại trong một giao dịch. Chưa có generation và quét gia tăng.",
        ],
        callout: {
          tone: "info",
          title: "Thêm ngôn ngữ mới",
          body: "Mỗi ngôn ngữ cần parser và bộ resolve riêng, vì quy tắc import, phạm vi và kiểu khác nhau. Một ngôn ngữ chỉ được đánh dấu \"đã hỗ trợ\" khi có bộ test và số đo riêng.",
        },
      },
      {
        id: "ngon-ngu-ho-tro",
        heading: "2. Ngôn ngữ hỗ trợ",
        paragraphs: [
          "Mỗi họ ngôn ngữ có parser và bộ resolve riêng; lời gọi chỉ được nối trong cùng họ (TypeScript và JavaScript là một họ). Bài test và điểm vào được nhận diện theo quy ước của từng ngôn ngữ:",
        ],
        bullets: [
          "Python (.py): test pytest (test_*.py, hàm test*, class Test*) và unittest (lớp cha *TestCase); fixture pytest nối qua tên tham số (USES_FIXTURE). Điểm vào: decorator framework (route, task, MCP tool…).",
          "Java (.java): test @Test, @ParameterizedTest… (JUnit 4/5, TestNG). Điểm vào: annotation framework (@GetMapping, @Scheduled, @Bean…). Chọn overload theo kiểu đối số; cạnh OVERRIDES.",
          "TypeScript / JavaScript (.ts .tsx .mts .cts .js .jsx .mjs .cjs): mỗi it/test trong file *.test.*, *.spec.*, __tests__… là một bài test; beforeEach… nối qua USES_FIXTURE. Điểm vào: decorator NestJS/Angular…, file theo quy ước Next.js, API export của package.",
          "C# (.cs): test [Fact], [Theory] (xUnit), [Test], [TestCase] (NUnit), [TestMethod] (MSTest). Điểm vào: attribute ASP.NET Core, Azure Functions…, static Main. Chưa đọc đăng ký DI. Chưa có tập kiểm tra độc lập.",
          "Go (.go): test TestXxx, BenchmarkXxx, FuzzXxx, ExampleXxx trong *_test.go và suite testify; TestMain nối qua USES_FIXTURE. Điểm vào: func main, func init, hàm exported của thư viện, code sinh tự động. Interface thoả mãn ngầm được nối bằng OVERRIDES.",
        ],
        callout: {
          tone: "info",
          title: "Độ chính xác khác nhau giữa các ngôn ngữ",
          body: "Số đo trên trang chủ là tốc độ và quy mô, chưa phải độ chính xác. Giới hạn nhận diện test của từng ngôn ngữ được trả kèm kết quả tests-for (limitations).",
        },
      },
      {
        id: "thuc-the-va-dinh-danh-node",
        heading: "3. Loại node và cách đặt ID",
        paragraphs: [
          "ID node là đường dẫn tương đối (thư mục, file) hoặc <file>::<tên trong file>, không chứa số dòng. Quan hệ chứa nằm ở parent_id, không phải cạnh.",
        ],
        paramsTable: [
          {
            name: "directory",
            type: "thư mục",
            defaultValue: "app/services",
            description: "Thư mục trong repo.",
          },
          {
            name: "file",
            type: "file nguồn",
            defaultValue: "app/api.py",
            description: "File dưới ngưỡng kích thước tối đa.",
          },
          {
            name: "class",
            type: "định nghĩa",
            defaultValue: "app/api.py::Engine",
            description: "Lớp (Java, C#: cả interface, enum, record; Go: type struct, interface và type khác); kế thừa và nhúng struct Go là cạnh INHERITS.",
          },
          {
            name: "function / method",
            type: "hàm",
            defaultValue: "app/core.py::Engine.run",
            description: "Hàm cấp module hoặc method trong class (Java: cả constructor).",
          },
          {
            name: "mcp",
            type: "node ảo",
            defaultValue: "mcp:tool:charge",
            description: "Tool, resource hoặc prompt của MCP server.",
          },
        ],
      },
      {
        id: "gioi-han-quet-scan-limits",
        heading: "4. Giới hạn quét (ScanLimits)",
        paragraphs: ["discover/limits.py đặt các ngưỡng mặc định:"],
        bullets: [
          "Bỏ qua file lớn hơn 5 MB.",
          "Dừng quét khi repo có hơn 20.000 file (RepoTooLargeError).",
          "Không theo symlink; trình đọc code từ chối đường dẫn chứa '..'.",
        ],
      },
    ],
  },
  {
    slug: "call-graph",
    order: 3,
    title: "Call graph & 3 mức tin cậy",
    shortTitle: "Call graph & độ tin cậy",
    summary:
      "Cách mỗi cạnh gọi được gắn mức tin cậy cao, vừa, thấp; tám loại cạnh; và tham số của GET /api/repos/{id}/graph.",
    badge: "03 · Call Graph",
    status: "ready",
    keywords: ["call graph", "confidence", "tin cay", "high", "medium", "low", "edges", "cte"],
    sections: [
      {
        id: "phan-loai-do-tin-cay",
        heading: "1. Ba mức tin cậy",
        paragraphs: [
          "Mỗi lời gọi ghi lại cách nó được tìm ra (via) hoặc lý do không tìm ra (reason). Mức tin cậy suy ra từ via:",
        ],
        bullets: [
          "Cao (high): tìm qua phạm vi, import, self, super hoặc star import.",
          "Vừa (medium): suy từ phép gán hoặc annotation, hoặc đoán theo tên khi chỉ có một ứng viên.",
          "Thấp (low): lời gọi có từ 2 đến 5 ứng viên. Hơn 5 ứng viên thì không tạo cạnh mà lưu ở bảng refs.",
          "Java: lời gọi qua field, tham số hay biến có kiểu khai báo đang để mức vừa; resolver Java không đoán theo tên, nên receiver là tham số lambda hay kiểu generic T thì không thành cạnh.",
        ],
        callout: {
          tone: "warn",
          title: "Giới hạn đã biết",
          body: "Kiểu hợp Foo | Path chỉ resolve tới Foo; chưa suy kiểu phần tử của list[T]; bỏ qua *args: T. Kiểu không cho biết gì (Any, TypeVar, object) được coi là \"không biết\" và quay về đoán theo tên.",
        },
      },
      {
        id: "sau-loai-canh-do-thi",
        heading: "2. Tám loại cạnh",
        paragraphs: [
          "Bốn loại đầu là cạnh gọi: impact, tests-for và trace đi theo chúng. Ba loại sau không phải lời gọi.",
        ],
        bullets: [
          "CALLS: lời gọi hàm hoặc method.",
          "MCP_CALLS: nơi gọi call_tool(\"x\"), read_resource(...) tới node mcp:*.",
          "DISPATCHES: node mcp:* tới hàm đăng ký với MCP server.",
          "USES_FIXTURE: test hoặc fixture yêu cầu fixture pytest qua tên tham số.",
          "IMPORTS, INHERITS: import giữa file và kế thừa giữa class.",
          "OVERRIDES (Java, TypeScript, C#, Go): method override hoặc cài đặt method của lớp cha hoặc interface (Go: method của kiểu cài interface). Không phải lời gọi, nhưng impact, tests-for, trace và changes đi theo cạnh này (tham số follow_overrides, mặc định bật).",
          "REFERENCES: hàm được truyền như giá trị (callback), không phải lời gọi trực tiếp.",
        ],
      },
      {
        id: "truy-van-graph-va-file-neighbors",
        heading: "3. Tham số GET /api/repos/{id}/graph",
        paragraphs: ["Trả về các node và cạnh quanh một node gốc:"],
        paramsTable: [
          {
            name: "node",
            type: "string (bắt buộc)",
            description: "ID node, ví dụ services/billing.py::CheckoutService.process.",
          },
          {
            name: "depth",
            type: "integer (1..10)",
            defaultValue: "1",
            description: "Số bước đi ra từ node gốc.",
          },
          {
            name: "min_confidence",
            type: '"high" | "medium" | "low"',
            defaultValue: '"low"',
            description: "Bỏ các cạnh có mức tin cậy thấp hơn.",
          },
          {
            name: "imports / inherits",
            type: "boolean",
            defaultValue: "false",
            description: "Thêm cạnh IMPORTS hoặc INHERITS.",
          },
          {
            name: "overrides / references",
            type: "boolean",
            defaultValue: "false",
            description: "Thêm cạnh OVERRIDES (ghi đè, cài đặt interface) hoặc REFERENCES (hàm truyền như giá trị).",
          },
          {
            name: "members",
            type: "boolean",
            defaultValue: "true",
            description: "Với file hoặc class, tính cả hàm và method bên trong.",
          },
        ],
      },
    ],
  },
  {
    slug: "impact-analysis",
    order: 4,
    title: "Impact, tests-for, trace & refs",
    shortTitle: "Impact & trace",
    summary:
      "Sửa một hàm thì ảnh hưởng tới đâu, test nào cần chạy lại, đường gọi nào nối hai hàm, và vì sao một số lời gọi chỉ nằm ở bảng refs.",
    badge: "04 · Impact & Trace",
    status: "ready",
    keywords: ["impact", "blast radius", "trace", "tests-for", "refs", "dead-code", "limitations"],
    sections: [
      {
        id: "blast-radius-va-cte",
        heading: "1. Phạm vi ảnh hưởng theo từng tầng",
        paragraphs: [
          "GET /impact đi ngược theo cạnh gọi từ node bị sửa, độ sâu 1..10 (mặc định 5), độ tin cậy từ vừa trở lên. Với Java, TypeScript, C# và Go, đi qua cả cạnh OVERRIDES (follow_overrides=true mặc định; giao diện có công tắc \"Qua ghi đè\"), nên sửa method cài đặt thấy được nơi gọi qua interface hoặc lớp cha. Kết quả có danh sách node kèm khoảng cách (distance), tổng số test bị ảnh hưởng (affected_tests_total) và các điểm vào theo decorator (affected_entries).",
          "Ví dụ trên Django: sửa django/urls/base.py::reverse ảnh hưởng 1.027 hàm, trong đó 883 là test.",
        ],
        callout: {
          tone: "warn",
          title: "Kết quả luôn kèm giới hạn",
          body: "tests-for và dead-code trả kèm trường limitations. Phân tích tĩnh không thấy lời gọi qua getattr, importlib, template, signal hay reflection lúc chạy. Kết quả chỉ báo số đếm, không chấm điểm rủi ro.",
        },
      },
      {
        id: "bang-refs-va-ambiguous",
        heading: "2. Bảng refs cho lời gọi có hơn 5 ứng viên",
        paragraphs: [
          "Khi một lời gọi như obj.save() khớp với hơn 5 định nghĩa, tạo cạnh tới tất cả sẽ làm impact phình to và sai. Lời gọi đó được lưu vào bảng refs; impact trả chúng ở mục possible_refs để bạn tự xem.",
        ],
      },
      {
        id: "tests-for-trace-va-dead-code",
        heading: "3. Đánh giá thay đổi: POST /changes và GET /trace",
        paragraphs: [
          "POST /changes nhận các khoảng dòng đã sửa (ví dụ lấy từ git diff --unified=0), trả node bị sửa, vùng ảnh hưởng và test liên quan. GET /trace tìm tối đa k đường gọi ngắn nhất giữa hai hàm.",
        ],
        code: {
          filename: "trace-example.sh",
          language: "bash",
          code: `API=http://localhost:8000/api/repos/$REPO_ID

# Tối đa 5 đường gọi từ API handler tới hàm ghi sổ
curl "$API/trace?source=app/api.py::handle_checkout&target=services/ledger.py::record_tx&depth=5&k_paths=5"

# Ảnh hưởng của các dòng 40-57 trong một file
curl -X POST "$API/changes" -H "Content-Type: application/json" \\
  -d '{"files": [{"path": "app/api.py", "lines": [[40, 57]]}]}'`,
        },
      },
    ],
  },
  {
    slug: "github-sync",
    order: 5,
    title: "Đồng bộ theo nhánh GitHub",
    shortTitle: "Đồng bộ GitHub",
    summary:
      "Thiết kế: GitHub App nhận webhook push, gộp job theo (repo, nhánh), quét gia tăng và đẩy cập nhật realtime tới trình duyệt.",
    badge: "05 · GitHub Sync",
    status: "planned",
    statusNote:
      "Chương này mô tả thiết kế. Hiện tại repo được quét thủ công bằng explorer.cli scan hoặc nút \"Quét lại\" trong Explorer.",
    keywords: ["github", "webhook", "hmac", "sqs", "sse", "branch", "incremental", "generation"],
    sections: [
      {
        id: "luong-webhook-sqs-sse",
        heading: "1. Webhook, hàng đợi và cập nhật realtime",
        paragraphs: [
          "Khi có push, API kiểm tra chữ ký X-Hub-Signature-256 bằng secret của GitHub App rồi đẩy job vào hàng đợi theo khóa (repo, nhánh).",
          "Nhiều push liên tiếp trong vài giây được gộp thành một lần quét. Quét xong, server gửi Server-Sent Events tới trình duyệt đang mở repo đó.",
        ],
      },
      {
        id: "generation-va-con-tro",
        heading: "2. Generation: đọc bản cũ trong lúc ghi bản mới",
        paragraphs: [
          "Worker ghi đồ thị mới (generation N+1) trong khi người dùng vẫn truy vấn generation N. Ghi xong mới đổi con trỏ sang bản mới. Quét gia tăng so SHA từng file và chỉ phân tích lại file đổi.",
        ],
      },
      {
        id: "cau-hinh-moi-truong",
        heading: "3. Biến môi trường dự kiến",
        paragraphs: ["Tên biến theo thiết kế trong backend/README.md:"],
        code: {
          filename: ".env.example",
          language: "bash",
          code: `DATABASE_URL=postgresql://explorer:explorer@localhost:5433/explorer
CE_GITHUB_APP_ID=<id của GitHub App>
CE_GITHUB_WEBHOOK_SECRET=<secret, lưu trong Secrets Manager>
CE_SQS_QUEUE_URL=<url hàng đợi>`,
        },
      },
    ],
  },
  {
    slug: "kms-byok",
    order: 6,
    title: "Bảo mật: không lưu mã nguồn & KMS BYOK",
    shortTitle: "Bảo mật & KMS BYOK",
    summary:
      "Database không giữ mã nguồn, cách ly từng workspace và trả 404 cho tenant khác; mã hóa tên định danh bằng khóa AWS KMS của khách hàng.",
    badge: "06 · Security",
    status: "partial",
    statusNote:
      "Đã có: không lưu mã nguồn, trình đọc code an toàn, cách ly (tenant, repo) và 404. Sắp có: mã hóa bằng AWS KMS BYOK.",
    keywords: ["kms", "byok", "aws", "zero-code", "key_revoked", "code_reader", "tenant", "404"],
    sections: [
      {
        id: "zero-source-in-db",
        heading: "1. Không lưu mã nguồn trong database",
        paragraphs: [
          "PostgreSQL chỉ lưu đường dẫn tương đối, số dòng đầu và cuối, tên node và cạnh. Không lưu nội dung code.",
          "Khi bạn mở code (GET /api/repos/{id}/code), discover/code_reader.py đọc trực tiếp từ thư mục repo: từ chối đường dẫn tuyệt đối, '..' và symlink, tối đa 2.000 dòng mỗi lần.",
        ],
      },
      {
        id: "cach-ly-tenant-404",
        heading: "2. Cách ly workspace và quy tắc 404",
        paragraphs: [
          "Bảng đồ thị dùng khóa ghép (tenant_id, repo_id, ...). Router chỉ nhận repo qua tenancy.open_repo, hàm này kiểm tra repo thuộc tenant; mọi truy vấn vẫn lọc tenant_id ở từng bảng. Repo của tenant khác trả 404, giống như repo không tồn tại.",
        ],
      },
      {
        id: "envelope-encryption-kms",
        heading: "3. Mã hóa phong bì bằng AWS KMS BYOK",
        planned: true,
        paragraphs: [
          "Tên định danh được mã hóa bằng data key (DEK) sinh từ khóa KMS của khách hàng qua kms:GenerateDataKey và kms:Decrypt, kèm EncryptionContext tenant_id.",
          "Khi khách hàng thu hồi quyền KMS, tenant chuyển sang trạng thái key_revoked và mọi lần giải mã dừng ngay.",
        ],
      },
      {
        id: "key-policy-mau",
        heading: "4. Mẫu key policy cho khách hàng",
        planned: true,
        paragraphs: [
          "Chỉ cấp hai quyền tối thiểu (GenerateDataKey, Decrypt) và ràng buộc đúng tenant_id:",
        ],
        code: {
          filename: "infra/customer-kms/key-policy.template.json",
          language: "json",
          code: `{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowCodebaseExplorerTenantDEK",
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
}`,
        },
      },
    ],
  },
  {
    slug: "mcp-api",
    order: 7,
    title: "MCP & tham chiếu REST API",
    shortTitle: "MCP & API Reference",
    summary:
      "Node ảo cho tool, resource và prompt của MCP server; MCP server để Claude đọc đồ thị; và bảng endpoint REST API.",
    badge: "07 · MCP & API",
    status: "partial",
    statusNote:
      "Đã có: nhận diện MCP trong code, REST API, MCP server cho Claude và Claude Code (đăng nhập OAuth, 4 tool chỉ đọc). Sắp có: các tool phân tích nâng cao, token cá nhân.",
    keywords: ["mcp", "mcp_calls", "dispatches", "api", "rest", "token", "scope", "claude", "oauth", "connector"],
    sections: [
      {
        id: "node-ao-mcp-tool-resource",
        heading: "1. Node ảo MCP (MCP_CALLS / DISPATCHES)",
        paragraphs: [
          "parsing/python/mcp.py nhận diện hàm đăng ký với MCP server (@mcp.tool(), @mcp.resource(...), @mcp.prompt()) và tạo node mcp:tool:<tên>, mcp:resource:<uri>, mcp:prompt:<tên>.",
          "Nơi gọi call_tool(\"x\") nối tới node mcp:tool:x bằng cạnh MCP_CALLS, rồi node đó nối tới hàm xử lý bằng DISPATCHES. Nhờ vậy impact đi xuyên qua ranh giới MCP.",
        ],
      },
      {
        id: "bang-endpoint-rest-api",
        heading: "2. REST API",
        paragraphs: [
          "Mọi endpoint nằm dưới /api/repos/{id}. ID node truyền qua query ?node= vì chứa / và ::.",
        ],
        paramsTable: [
          {
            name: "GET /tree",
            type: "cây",
            defaultValue: "?parent=",
            description: "Con trực tiếp của một thư mục hoặc file.",
          },
          {
            name: "GET /search",
            type: "tìm kiếm",
            defaultValue: "?q=&limit=20",
            description: "Tìm node theo tên.",
          },
          {
            name: "GET /graph",
            type: "đồ thị",
            defaultValue: "depth=1 (1..10)",
            description: "Node và cạnh quanh một node.",
          },
          {
            name: "GET /impact",
            type: "ảnh hưởng",
            defaultValue: "depth=5 (1..10)",
            description: "Node bị ảnh hưởng theo tầng, kèm số test.",
          },
          {
            name: "GET /tests-for",
            type: "test",
            defaultValue: "depth=5 (1..10)",
            description: "Test liên quan tới một node, kèm limitations.",
          },
          {
            name: "GET /trace",
            type: "đường gọi",
            defaultValue: "k_paths=5",
            description: "Các đường gọi ngắn nhất từ source tới target.",
          },
          {
            name: "GET /file-neighbors",
            type: "phụ thuộc file",
            description: "File mà một file phụ thuộc và file phụ thuộc vào nó (import, gọi hàm, MCP).",
          },
          {
            name: "GET /architecture",
            type: "kiến trúc",
            defaultValue: "limit=20",
            description: "Số lượng, điểm nóng (fan-in cao), vòng import và điểm vào.",
          },
          {
            name: "GET /dead-code",
            type: "code chết",
            defaultValue: "limit=200",
            description: "Hàm không có nơi gọi, kèm limitations.",
          },
          {
            name: "POST /changes",
            type: "đánh giá diff",
            description: "Từ các dòng đã sửa tới vùng ảnh hưởng và test.",
          },
          {
            name: "GET /code",
            type: "đọc code",
            defaultValue: "≤ 2.000 dòng",
            description: "Đọc code trực tiếp từ thư mục repo.",
          },
        ],
      },
      {
        id: "mcp-server-cho-claude",
        heading: "3. MCP server cho Claude",
        paragraphs: [
          "Địa chỉ MCP server là /api/mcp trên cùng domain với ứng dụng (Streamable HTTP). Claude đăng nhập bằng OAuth 2.0: tự đăng ký client, mở trang đồng ý để bạn chọn workspace, rồi nhận token có PKCE và refresh token xoay vòng. Không cần tạo token bằng tay. Cách kết nối từng bước nằm ở cuối trang.",
          "Mỗi lần gọi tool, máy chủ kiểm lại bạn còn trong workspace, tài khoản còn hoạt động, gói dịch vụ và quyền xem từng repo. Tool chỉ trả tên, đường dẫn, số dòng và cạnh gọi; không trả mã nguồn hay docstring.",
          "Xem và thu hồi từng kết nối ở Tài khoản → Kết nối MCP. Đổi hoặc đặt lại mật khẩu, bật hoặc đổi thiết bị xác thực 2 lớp cũng thu hồi mọi kết nối; đăng xuất khỏi trình duyệt thì không.",
        ],
        bullets: [
          "list_repos: các repo bạn xem được trong workspace đã chọn.",
          "search_nodes: tìm file, lớp, hàm theo tên.",
          "get_node: một node và các node con trực tiếp.",
          "get_neighbors: nơi gọi và được gọi quanh một node, kèm mức tin cậy và giới hạn của cách suy ra.",
        ],
      },
      {
        id: "mcp-sap-co",
        heading: "4. Sắp có cho MCP",
        planned: true,
        paragraphs: [
          "Các tool impact, tests-for, trace, dead-code và architecture qua MCP (scope read:impact); token cá nhân cho ứng dụng không hỗ trợ đăng nhập OAuth.",
        ],
      },
    ],
  },
];

/** Lọc danh sách chương bằng so khớp chuỗi thuần túy (không dùng RegExp trên input người dùng). */
export function filterChapters(chapters: DocChapter[], query: string): DocChapter[] {
  const q = query.trim().toLowerCase();
  if (!q) return chapters;
  return chapters.filter((chapter) => {
    const haystack = [
      chapter.slug,
      chapter.title,
      chapter.shortTitle,
      chapter.summary,
      ...chapter.keywords,
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
}

import type {
  Architecture,
  Confidence,
  DeadCode,
  EdgeInfo,
  FileNeighbor,
  FileNeighbors,
  NodeInfo,
  RefInfo,
  Repo,
  TestsFor,
  Trace,
} from "../../api/types";

export interface SandboxRepoFixture {
  repo: Repo;
  defaultNodeId: string;
  nodes: NodeInfo[];
  edges: EdgeInfo[];
  refs: RefInfo[];
  files: Record<string, string[]>;
  architecture: Architecture;
  deadCode: DeadCode;
}

export const SANDBOX_TESTS_LIMITATIONS: string[] = [
  "Chỉ nhận diện bài test theo quy ước tên mặc định của pytest (test_* hoặc Class Test*).",
  "Đi ngược cạnh CALLS và USES_FIXTURE tĩnh; không bắt được lời gọi động qua getattr/importlib hoặc parametrize phức tạp.",
];

export const SANDBOX_DEAD_CODE_LIMITATIONS: string[] = [
  "Danh sách chỉ là ứng viên để xem lại, không phải kết luận chắc chắn hàm không được gọi.",
  "Phân tích tĩnh không thấy lời gọi qua reflection (getattr, globals), đăng ký callback động, hoặc gọi từ repo/service bên ngoài.",
  "Hàm có decorator điểm vào chưa nằm trong danh mục nhận diện cũng có thể xuất hiện trong danh sách ứng viên.",
];

export const SANDBOX_REPOS: SandboxRepoFixture[] = [
  {
    repo: {
      id: "fastapi-payments-demo",
      name: "fastapi-payments-demo",
      status: "ready",
      error: null,
      stats: {
        python_files: 5,
        parse_error_files: [],
        nodes: { directory: 6, file: 5, class: 1, function: 6, method: 2, mcp: 1 },
        edges: { CALLS: 6, MCP_CALLS: 1, DISPATCHES: 1 },
        refs: 1,
        call_edges_by_confidence: { high: 6, medium: 1, low: 1 },
      },
      scanned_at: "2026-11-17T03:00:00Z",
      commit_sha: "a91f4c2",
      pipeline_version: "ast-v1",
      created_at: "2026-11-15T08:00:00Z",
    },
    defaultNodeId: "app/api/checkout.py::handle_checkout",
    nodes: [
      {
        id: ".",
        kind: "directory",
        name: "fastapi-payments-demo",
        path: ".",
        parent_id: null,
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app",
        kind: "directory",
        name: "app",
        path: "app",
        parent_id: ".",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/api",
        kind: "directory",
        name: "api",
        path: "app/api",
        parent_id: "app",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/api/checkout.py",
        kind: "file",
        name: "checkout.py",
        path: "app/api/checkout.py",
        parent_id: "app/api",
        qualname: null,
        line: 1,
        end_line: 27,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/api/checkout.py::handle_checkout",
        kind: "function",
        name: "handle_checkout",
        path: "app/api/checkout.py",
        parent_id: "app/api/checkout.py",
        qualname: "handle_checkout",
        line: 10,
        end_line: 23,
        has_error: false,
        has_children: false,
        decorators: ["router.post"],
        entry_decorator: "router.post",
        is_test: false,
      },
      {
        id: "app/api/checkout.py::verify_webhook_sig",
        kind: "function",
        name: "verify_webhook_sig",
        path: "app/api/checkout.py",
        parent_id: "app/api/checkout.py",
        qualname: "verify_webhook_sig",
        line: 26,
        end_line: 27,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/services",
        kind: "directory",
        name: "services",
        path: "app/services",
        parent_id: "app",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/services/fraud.py",
        kind: "file",
        name: "fraud.py",
        path: "app/services/fraud.py",
        parent_id: "app/services",
        qualname: null,
        line: 1,
        end_line: 6,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/services/fraud.py::score_risk",
        kind: "function",
        name: "score_risk",
        path: "app/services/fraud.py",
        parent_id: "app/services/fraud.py",
        qualname: "score_risk",
        line: 1,
        end_line: 6,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/services/ledger.py",
        kind: "file",
        name: "ledger.py",
        path: "app/services/ledger.py",
        parent_id: "app/services",
        qualname: null,
        line: 1,
        end_line: 16,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/services/ledger.py::record_tx",
        kind: "function",
        name: "record_tx",
        path: "app/services/ledger.py",
        parent_id: "app/services/ledger.py",
        qualname: "record_tx",
        line: 4,
        end_line: 10,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/services/ledger.py::mcp_charge_handler",
        kind: "function",
        name: "mcp_charge_handler",
        path: "app/services/ledger.py",
        parent_id: "app/services/ledger.py",
        qualname: "mcp_charge_handler",
        line: 13,
        end_line: 16,
        has_error: false,
        has_children: false,
        decorators: ["mcp.tool"],
        entry_decorator: "mcp.tool",
        is_test: false,
      },
      {
        id: "app/models",
        kind: "directory",
        name: "models",
        path: "app/models",
        parent_id: "app",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/models/order.py",
        kind: "file",
        name: "order.py",
        path: "app/models/order.py",
        parent_id: "app/models",
        qualname: null,
        line: 1,
        end_line: 14,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/models/order.py::Order",
        kind: "class",
        name: "Order",
        path: "app/models/order.py",
        parent_id: "app/models/order.py",
        qualname: "Order",
        line: 1,
        end_line: 14,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/models/order.py::Order.validate",
        kind: "method",
        name: "validate",
        path: "app/models/order.py",
        parent_id: "app/models/order.py::Order",
        qualname: "Order.validate",
        line: 8,
        end_line: 10,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "app/models/order.py::Order.mark_paid",
        kind: "method",
        name: "mark_paid",
        path: "app/models/order.py",
        parent_id: "app/models/order.py::Order",
        qualname: "Order.mark_paid",
        line: 12,
        end_line: 14,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "mcp:tool:charge_card",
        kind: "mcp",
        name: "charge_card",
        path: "mcp:tool:charge_card",
        parent_id: ".",
        qualname: "mcp:tool:charge_card",
        line: null,
        end_line: null,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "tests",
        kind: "directory",
        name: "tests",
        path: "tests",
        parent_id: ".",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "tests/test_checkout.py",
        kind: "file",
        name: "test_checkout.py",
        path: "tests/test_checkout.py",
        parent_id: "tests",
        qualname: null,
        line: 1,
        end_line: 9,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: true,
      },
      {
        id: "tests/test_checkout.py::test_checkout_ok",
        kind: "function",
        name: "test_checkout_ok",
        path: "tests/test_checkout.py",
        parent_id: "tests/test_checkout.py",
        qualname: "test_checkout_ok",
        line: 5,
        end_line: 9,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: true,
      },
    ],
    edges: [
      {
        source: "tests/test_checkout.py::test_checkout_ok",
        target: "app/api/checkout.py::handle_checkout",
        kind: "CALLS",
        confidence: "high",
        lines: [8],
      },
      {
        source: "app/api/checkout.py::handle_checkout",
        target: "app/services/fraud.py::score_risk",
        kind: "CALLS",
        confidence: "high",
        lines: [13],
      },
      {
        source: "app/api/checkout.py::handle_checkout",
        target: "app/models/order.py::Order.validate",
        kind: "CALLS",
        confidence: "medium",
        lines: [16],
      },
      {
        source: "app/api/checkout.py::handle_checkout",
        target: "mcp:tool:charge_card",
        kind: "MCP_CALLS",
        confidence: "high",
        lines: [17],
      },
      {
        source: "mcp:tool:charge_card",
        target: "app/services/ledger.py::mcp_charge_handler",
        kind: "DISPATCHES",
        confidence: "high",
        lines: [13],
      },
      {
        source: "app/services/ledger.py::mcp_charge_handler",
        target: "app/services/ledger.py::record_tx",
        kind: "CALLS",
        confidence: "high",
        lines: [16],
      },
      {
        source: "app/api/checkout.py::handle_checkout",
        target: "app/models/order.py::Order.mark_paid",
        kind: "CALLS",
        confidence: "high",
        lines: [21],
      },
      {
        source: "app/api/checkout.py::handle_checkout",
        target: "app/services/ledger.py::record_tx",
        kind: "CALLS",
        confidence: "low",
        lines: [22],
      },
      {
        source: "app/api/checkout.py",
        target: "app/models/order.py",
        kind: "IMPORTS",
        confidence: "high",
        lines: [2],
      },
      {
        source: "app/api/checkout.py",
        target: "app/services/fraud.py",
        kind: "IMPORTS",
        confidence: "high",
        lines: [3],
      },
      {
        source: "app/api/checkout.py",
        target: "app/services/ledger.py",
        kind: "IMPORTS",
        confidence: "high",
        lines: [4],
      },
      {
        source: "tests/test_checkout.py",
        target: "app/api/checkout.py",
        kind: "IMPORTS",
        confidence: "high",
        lines: [2],
      },
      {
        source: "tests/test_checkout.py",
        target: "app/models/order.py",
        kind: "IMPORTS",
        confidence: "high",
        lines: [3],
      },
    ],
    refs: [
      {
        source: "app/api/checkout.py::handle_checkout",
        line: 16,
        name: "validate",
        via: "payload.validate()",
        candidates: [
          "app/models/order.py::Order.validate",
          "app/schemas/payment.py::CardInput.validate",
          "app/schemas/billing.py::Address.validate",
          "app/services/coupon.py::Coupon.validate",
          "app/services/tax.py::TaxRule.validate",
          "app/services/currency.py::Rate.validate",
        ],
      },
    ],
    files: {
      "app/api/checkout.py": [
        "from fastapi import APIRouter, HTTPException",
        "from app.models.order import Order",
        "from app.services.fraud import score_risk",
        "from app.services.ledger import record_tx",
        "from app.mcp_client import call_tool",
        "",
        'router = APIRouter(prefix="/checkout")',
        "",
        "",
        '@router.post("/pay")',
        "async def handle_checkout(order: Order, token: str):",
        '    """Xử lý thanh toán qua MCP charge_card và ghi sổ ledger."""',
        "    risk = score_risk(order.tenant_id, order.total_vnd)",
        "    if risk > 0.85:",
        '        raise HTTPException(status_code=403, detail="Risk threshold exceeded")',
        "    order.validate()",
        "    receipt = await call_tool(",
        '        "charge_card",',
        '        {"order_id": order.id, "amount": order.total_vnd, "token": token},',
        "    )",
        "    order.mark_paid(receipt.tx_id)",
        "    record_tx(order.id, receipt.tx_id)",
        "    return {'status': 'paid', 'tx_id': receipt.tx_id}",
        "",
        "",
        "def verify_webhook_sig(raw_body: bytes, sig_header: str) -> bool:",
        "    return len(sig_header) == 64 and len(raw_body) > 0",
      ],
      "app/services/fraud.py": [
        "def score_risk(tenant_id: str, amount_vnd: int) -> float:",
        '    """Chấm điểm rủi ro giao dịch theo hạn mức tenant."""',
        "    base = 0.12 if tenant_id else 0.55",
        "    if amount_vnd > 50_000_000:",
        "        return min(0.95, base + 0.65)",
        "    return base",
      ],
      "app/services/ledger.py": [
        "from datetime import datetime, timezone",
        "",
        "",
        "def record_tx(order_id: str, tx_id: str) -> dict[str, str]:",
        '    """Ghi nhận giao dịch thanh toán thành công."""',
        "    return {",
        '        "order_id": order_id,',
        '        "tx_id": tx_id,',
        '        "recorded_at": datetime.now(timezone.utc).isoformat(),',
        "    }",
        "",
        "",
        '@mcp.tool("charge_card")',
        "def mcp_charge_handler(order_id: str, amount: int) -> dict[str, str]:",
        '    tx_id = f"tx_{order_id}_{amount}"',
        "    return record_tx(order_id, tx_id)",
      ],
      "app/models/order.py": [
        "class Order:",
        "    def __init__(self, id: str, tenant_id: str, total_vnd: int):",
        "        self.id = id",
        "        self.tenant_id = tenant_id",
        "        self.total_vnd = total_vnd",
        "        self.paid = False",
        "",
        "    def validate(self) -> None:",
        "        if self.total_vnd <= 0:",
        '            raise ValueError("total_vnd must be positive")',
        "",
        "    def mark_paid(self, tx_id: str) -> None:",
        "        self.paid = True",
        "        self.tx_id = tx_id",
      ],
      "tests/test_checkout.py": [
        "import pytest",
        "from app.api.checkout import handle_checkout",
        "from app.models.order import Order",
        "",
        "@pytest.mark.asyncio",
        "async def test_checkout_ok():",
        '    order = Order("ord-01", "acme-tech", 450_000)',
        '    res = await handle_checkout(order, "tok_demo")',
        '    assert res["status"] == "paid"',
      ],
    },
    architecture: {
      node_counts: { directory: 6, file: 5, class: 1, function: 6, method: 2, mcp: 1 },
      edge_counts: { CALLS: 6, IMPORTS: 5, MCP_CALLS: 1, DISPATCHES: 1 },
      tests_total: 1,
      entries: { "router.post": 1, "mcp.tool": 1 },
      hotspots: [
        {
          node: {
            id: "app/services/ledger.py::record_tx",
            kind: "function",
            name: "record_tx",
            path: "app/services/ledger.py",
            parent_id: "app/services/ledger.py",
            qualname: "record_tx",
            line: 4,
            end_line: 10,
            has_error: false,
            has_children: false,
            decorators: [],
            entry_decorator: null,
            is_test: false,
          },
          fan_in: 2,
          fan_out: 0,
        },
        {
          node: {
            id: "app/api/checkout.py::handle_checkout",
            kind: "function",
            name: "handle_checkout",
            path: "app/api/checkout.py",
            parent_id: "app/api/checkout.py",
            qualname: "handle_checkout",
            line: 10,
            end_line: 23,
            has_error: false,
            has_children: false,
            decorators: ["router.post"],
            entry_decorator: "router.post",
            is_test: false,
          },
          fan_in: 1,
          fan_out: 5,
        },
        {
          node: {
            id: "app/services/fraud.py::score_risk",
            kind: "function",
            name: "score_risk",
            path: "app/services/fraud.py",
            parent_id: "app/services/fraud.py",
            qualname: "score_risk",
            line: 1,
            end_line: 6,
            has_error: false,
            has_children: false,
            decorators: [],
            entry_decorator: null,
            is_test: false,
          },
          fan_in: 1,
          fan_out: 0,
        },
      ],
      import_cycles: [["app/services/fraud.py", "app/services/ledger.py"]],
      import_cycles_total: 1,
      min_confidence: "medium",
    },
    deadCode: {
      total: 1,
      candidates: [
        {
          id: "app/api/checkout.py::verify_webhook_sig",
          kind: "function",
          name: "verify_webhook_sig",
          path: "app/api/checkout.py",
          parent_id: "app/api/checkout.py",
          qualname: "verify_webhook_sig",
          line: 26,
          end_line: 27,
          has_error: false,
          has_children: false,
          decorators: [],
          entry_decorator: null,
          is_test: false,
        },
      ],
      truncated: false,
      limitations: SANDBOX_DEAD_CODE_LIMITATIONS,
    },
  },
  {
    repo: {
      id: "legacy-erp-python",
      name: "legacy-erp-python",
      status: "ready",
      error: null,
      stats: {
        python_files: 4,
        parse_error_files: [],
        nodes: { directory: 3, file: 4, class: 0, function: 4, method: 0, mcp: 0 },
        edges: { CALLS: 3 },
        refs: 0,
        call_edges_by_confidence: { high: 2, medium: 1 },
      },
      scanned_at: "2026-11-16T11:30:00Z",
      commit_sha: "4e8d20b",
      pipeline_version: "ast-v1",
      created_at: "2026-11-14T09:00:00Z",
    },
    defaultNodeId: "billing/invoice.py::generate_invoice",
    nodes: [
      {
        id: ".",
        kind: "directory",
        name: "legacy-erp-python",
        path: ".",
        parent_id: null,
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "billing",
        kind: "directory",
        name: "billing",
        path: "billing",
        parent_id: ".",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "billing/invoice.py",
        kind: "file",
        name: "invoice.py",
        path: "billing/invoice.py",
        parent_id: "billing",
        qualname: null,
        line: 1,
        end_line: 9,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "billing/invoice.py::generate_invoice",
        kind: "function",
        name: "generate_invoice",
        path: "billing/invoice.py",
        parent_id: "billing/invoice.py",
        qualname: "generate_invoice",
        line: 4,
        end_line: 9,
        has_error: false,
        has_children: false,
        decorators: ["cli.command"],
        entry_decorator: "cli.command",
        is_test: false,
      },
      {
        id: "billing/tax.py",
        kind: "file",
        name: "tax.py",
        path: "billing/tax.py",
        parent_id: "billing",
        qualname: null,
        line: 1,
        end_line: 3,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "billing/tax.py::calc_vat",
        kind: "function",
        name: "calc_vat",
        path: "billing/tax.py",
        parent_id: "billing/tax.py",
        qualname: "calc_vat",
        line: 1,
        end_line: 3,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "billing/gateway.py",
        kind: "file",
        name: "gateway.py",
        path: "billing/gateway.py",
        parent_id: "billing",
        qualname: null,
        line: 1,
        end_line: 2,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "billing/gateway.py::dispatch_erp",
        kind: "function",
        name: "dispatch_erp",
        path: "billing/gateway.py",
        parent_id: "billing/gateway.py",
        qualname: "dispatch_erp",
        line: 1,
        end_line: 2,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "tests",
        kind: "directory",
        name: "tests",
        path: "tests",
        parent_id: ".",
        qualname: null,
        line: null,
        end_line: null,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: false,
      },
      {
        id: "tests/test_invoice.py",
        kind: "file",
        name: "test_invoice.py",
        path: "tests/test_invoice.py",
        parent_id: "tests",
        qualname: null,
        line: 1,
        end_line: 4,
        has_error: false,
        has_children: true,
        decorators: [],
        entry_decorator: null,
        is_test: true,
      },
      {
        id: "tests/test_invoice.py::test_vat_vn",
        kind: "function",
        name: "test_vat_vn",
        path: "tests/test_invoice.py",
        parent_id: "tests/test_invoice.py",
        qualname: "test_vat_vn",
        line: 3,
        end_line: 4,
        has_error: false,
        has_children: false,
        decorators: [],
        entry_decorator: null,
        is_test: true,
      },
    ],
    edges: [
      {
        source: "tests/test_invoice.py::test_vat_vn",
        target: "billing/invoice.py::generate_invoice",
        kind: "CALLS",
        confidence: "high",
        lines: [4],
      },
      {
        source: "billing/invoice.py::generate_invoice",
        target: "billing/tax.py::calc_vat",
        kind: "CALLS",
        confidence: "high",
        lines: [6],
      },
      {
        source: "billing/invoice.py::generate_invoice",
        target: "billing/gateway.py::dispatch_erp",
        kind: "CALLS",
        confidence: "medium",
        lines: [8],
      },
    ],
    refs: [],
    files: {
      "billing/invoice.py": [
        "from billing.tax import calc_vat",
        "from billing.gateway import dispatch_erp",
        "",
        '@cli.command("invoice")',
        "def generate_invoice(subtotal: int, region: str = 'VN'):",
        "    vat = calc_vat(subtotal, region)",
        "    total = subtotal + vat",
        "    dispatch_erp({'subtotal': subtotal, 'vat': vat, 'total': total})",
        "    return total",
      ],
      "billing/tax.py": [
        "def calc_vat(amount: int, region: str) -> int:",
        "    rate = 0.08 if region == 'VN' else 0.10",
        "    return int(round(amount * rate))",
      ],
      "billing/gateway.py": [
        "def dispatch_erp(payload: dict[str, int]) -> bool:",
        "    return payload.get('total', 0) > 0",
      ],
      "tests/test_invoice.py": [
        "from billing.invoice import generate_invoice",
        "",
        "def test_vat_vn():",
        "    assert generate_invoice(1_000_000, 'VN') == 1_080_000",
      ],
    },
    architecture: {
      node_counts: { directory: 3, file: 4, class: 0, function: 4, method: 0, mcp: 0 },
      edge_counts: { CALLS: 3, IMPORTS: 3 },
      tests_total: 1,
      entries: { "cli.command": 1 },
      hotspots: [
        {
          node: {
            id: "billing/invoice.py::generate_invoice",
            kind: "function",
            name: "generate_invoice",
            path: "billing/invoice.py",
            parent_id: "billing/invoice.py",
            qualname: "generate_invoice",
            line: 4,
            end_line: 9,
            has_error: false,
            has_children: false,
            decorators: ["cli.command"],
            entry_decorator: "cli.command",
            is_test: false,
          },
          fan_in: 1,
          fan_out: 2,
        },
      ],
      import_cycles: [],
      import_cycles_total: 0,
      min_confidence: "medium",
    },
    deadCode: {
      total: 0,
      candidates: [],
      truncated: false,
      limitations: SANDBOX_DEAD_CODE_LIMITATIONS,
    },
  },
];

const CONF_RANK: Record<Confidence, number> = { high: 3, medium: 2, low: 1 };

function passConfidence(conf: Confidence | null, min: Confidence): boolean {
  if (!conf) return true;
  return CONF_RANK[conf] >= CONF_RANK[min];
}

/** Tạo dữ liệu mẫu `TestsFor` nhất quán với cây node của repo sandbox. */
export function getSandboxTestsFor(
  fixture: SandboxRepoFixture,
  nodeId: string,
  depth = 6,
  minConfidence: Confidence = "low",
): TestsFor {
  const nodeMap = new Map(fixture.nodes.map((n) => [n.id, n]));
  const root = nodeMap.get(nodeId) ?? fixture.nodes[0];
  const validEdges = fixture.edges.filter((e) => passConfidence(e.confidence, minConfidence));

  // Nếu chọn file hoặc class, lấy cả các hàm/method con bên trong làm điểm xuất phát
  const seeds = fixture.nodes
    .filter((n) => n.id === root.id || (root.kind === "file" && n.path === root.path) || n.parent_id === root.id)
    .map((n) => n.id);

  const visited = new Map<string, { distance: number; confidence: Confidence }>();
  let frontier: { id: string; conf: Confidence }[] = [];
  for (const s of seeds) {
    visited.set(s, { distance: 0, confidence: "high" });
    frontier.push({ id: s, conf: "high" });
  }

  for (let d = 1; d <= depth; d++) {
    const next: { id: string; conf: Confidence }[] = [];
    for (const item of frontier) {
      for (const e of validEdges) {
        if (e.target === item.id && !visited.has(e.source)) {
          const edgeConf = e.confidence ?? "high";
          const worstConf: Confidence =
            CONF_RANK[edgeConf] < CONF_RANK[item.conf] ? edgeConf : item.conf;
          visited.set(e.source, { distance: d, confidence: worstConf });
          next.push({ id: e.source, conf: worstConf });
        }
      }
    }
    frontier = next;
  }

  const tests: { node: NodeInfo; distance: number; confidence: Confidence }[] = [];
  for (const [id, info] of visited.entries()) {
    const n = nodeMap.get(id);
    if (n && n.is_test && n.kind !== "file" && n.kind !== "directory") {
      tests.push({ node: n, distance: info.distance, confidence: info.confidence });
    }
  }
  tests.sort((a, b) => a.distance - b.distance || a.node.id.localeCompare(b.node.id));

  return {
    root,
    depth,
    min_confidence: minConfidence,
    total: tests.length,
    tests,
    truncated: false,
    limitations: SANDBOX_TESTS_LIMITATIONS,
  };
}

/** Tạo dữ liệu mẫu `FileNeighbors` nhất quán với cây node của repo sandbox. */
export function getSandboxFileNeighbors(
  fixture: SandboxRepoFixture,
  nodeId: string,
  minConfidence: Confidence = "low",
): FileNeighbors {
  const nodeMap = new Map(fixture.nodes.map((n) => [n.id, n]));
  const rawNode = nodeMap.get(nodeId) ?? fixture.nodes[0];
  const fileNode =
    rawNode.kind === "file"
      ? rawNode
      : (nodeMap.get(rawNode.path) ?? fixture.nodes.find((n) => n.kind === "file") ?? rawNode);

  const validEdges = fixture.edges.filter((e) => passConfidence(e.confidence, minConfidence));
  const outMap = new Map<string, FileNeighbor>();
  const inMap = new Map<string, FileNeighbor>();

  const ensureNeighbor = (map: Map<string, FileNeighbor>, fNode: NodeInfo): FileNeighbor => {
    let entry = map.get(fNode.id);
    if (!entry) {
      entry = {
        file: fNode,
        imports: false,
        edge_count: 0,
        call_site_count: 0,
        via_mcp: false,
      };
      map.set(fNode.id, entry);
    }
    return entry;
  };

  for (const e of validEdges) {
    const srcNode = nodeMap.get(e.source);
    const tgtNode = nodeMap.get(e.target);
    if (!srcNode || !tgtNode) continue;

    // Cạnh trực tiếp giữa 2 file hoặc hàm trong 2 file
    if (srcNode.kind !== "mcp" && tgtNode.kind !== "mcp") {
      const srcFile = nodeMap.get(srcNode.path);
      const tgtFile = nodeMap.get(tgtNode.path);
      if (!srcFile || !tgtFile || srcFile.id === tgtFile.id) continue;

      if (srcFile.id === fileNode.id) {
        const item = ensureNeighbor(outMap, tgtFile);
        item.edge_count += 1;
        if (e.kind === "IMPORTS") item.imports = true;
        else item.call_site_count += Math.max(1, e.lines.length);
      } else if (tgtFile.id === fileNode.id) {
        const item = ensureNeighbor(inMap, srcFile);
        item.edge_count += 1;
        if (e.kind === "IMPORTS") item.imports = true;
        else item.call_site_count += Math.max(1, e.lines.length);
      }
    }

    // Cạnh qua MCP: fileA -> mcp:tool:X -> fileB
    if (e.kind === "MCP_CALLS" && tgtNode.kind === "mcp") {
      const callerFile = nodeMap.get(srcNode.path);
      for (const dEdge of validEdges) {
        if (dEdge.source === tgtNode.id && dEdge.kind === "DISPATCHES") {
          const handlerNode = nodeMap.get(dEdge.target);
          const handlerFile = handlerNode ? nodeMap.get(handlerNode.path) : undefined;
          if (callerFile && handlerFile && callerFile.id !== handlerFile.id) {
            if (callerFile.id === fileNode.id) {
              const item = ensureNeighbor(outMap, handlerFile);
              item.edge_count += 1;
              item.call_site_count += Math.max(1, e.lines.length);
              item.via_mcp = true;
            } else if (handlerFile.id === fileNode.id) {
              const item = ensureNeighbor(inMap, callerFile);
              item.edge_count += 1;
              item.call_site_count += Math.max(1, e.lines.length);
              item.via_mcp = true;
            }
          }
        }
      }
    }
  }

  return {
    file: fileNode,
    min_confidence: minConfidence,
    outgoing: [...outMap.values()],
    incoming: [...inMap.values()],
  };
}

/** Tạo dữ liệu mẫu `Trace` (đường gọi ngắn nhất) giữa 2 node trong repo sandbox. */
export function getSandboxTrace(
  fixture: SandboxRepoFixture,
  sourceId: string,
  targetId: string,
  depth = 8,
  minConfidence: Confidence = "low",
): Trace {
  const nodeMap = new Map(fixture.nodes.map((n) => [n.id, n]));
  const source = nodeMap.get(sourceId) ?? fixture.nodes[0];
  const target = nodeMap.get(targetId) ?? fixture.nodes[0];
  const validEdges = fixture.edges.filter((e) => passConfidence(e.confidence, minConfidence));

  if (source.id === target.id) {
    return {
      source,
      target,
      depth,
      min_confidence: minConfidence,
      distance: 0,
      paths: [[source.id]],
      nodes: [source],
      edges: [],
      truncated: false,
    };
  }

  // BFS tìm các đường ngắn nhất từ source tới target trong tối đa `depth` bước
  let queue: string[][] = [[source.id]];
  const foundPaths: string[][] = [];
  let shortestDistance: number | null = null;

  for (let d = 1; d <= depth; d++) {
    const nextQueue: string[][] = [];
    for (const path of queue) {
      const last = path[path.length - 1];
      for (const e of validEdges) {
        if (e.source === last && !path.includes(e.target)) {
          const candidate = [...path, e.target];
          if (e.target === target.id) {
            foundPaths.push(candidate);
            shortestDistance = d;
          } else if (shortestDistance === null) {
            nextQueue.push(candidate);
          }
        }
      }
    }
    if (shortestDistance !== null || nextQueue.length === 0) break;
    queue = nextQueue;
  }

  const pathNodeIds = new Set<string>();
  const pathEdges: EdgeInfo[] = [];
  for (const p of foundPaths) {
    for (let i = 0; i < p.length; i++) {
      pathNodeIds.add(p[i]);
      if (i + 1 < p.length) {
        const edge = validEdges.find((e) => e.source === p[i] && e.target === p[i + 1]);
        if (edge && !pathEdges.some((x) => x.source === edge.source && x.target === edge.target)) {
          pathEdges.push(edge);
        }
      }
    }
  }

  return {
    source,
    target,
    depth,
    min_confidence: minConfidence,
    distance: shortestDistance,
    paths: foundPaths,
    nodes: [...pathNodeIds].map((id) => nodeMap.get(id)).filter((n): n is NodeInfo => Boolean(n)),
    edges: pathEdges,
    truncated: false,
  };
}


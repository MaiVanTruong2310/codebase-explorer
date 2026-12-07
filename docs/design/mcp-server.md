# Thiết kế MCP server (connector cho Claude)

Trạng thái: **bản nháp thiết kế, chưa có code**. Ngày: 2026-12-07.

Mục tiêu: cho người dùng hỏi đồ thị code của workspace ngay trong Claude (claude.ai, Claude Code,
Desktop) và đưa server lên directory của Anthropic dưới dạng **MCP connector**, kèm một **plugin
bundle** dạy Claude dùng nó.

## 1. Hiện trạng (đã kiểm tra trong repo)

- Backend **chưa có MCP server**. `analysis/parsing/python/mcp.py` chỉ phát hiện MCP trong code
  người dùng quét, không liên quan tới server này.
- Chưa có SDK MCP trong `pyproject.toml` và `requirements*.txt`.
- Chưa có bảng token hay OAuth server. Migration mới nhất là `0028_notifications`.
- Giao diện đã có phần xem trước ghi rõ "sắp có": `McpConfigGenerator.tsx`,
  `ProfilePage.tsx` (tab token), `docsData.ts`. Chúng dùng URL giữ chỗ và nhắc tới module
  `explorer.mcp_bridge` **không tồn tại**.
- Tài sản dùng lại được: `store/queries/*` (chỉ nhận `RepoScope`, đã lọc tenant), `tenancy.open_repo`,
  `core/plans.py` (`require_feature`, `check_depth`), `auth/tokens.py` (token ngẫu nhiên, lưu
  SHA-256), `auth/rbac.py`, `auth/audit.py`, `auth/rate_limit.py`.

## 2. Ràng buộc từ directory (đã đọc tài liệu của Anthropic)

Nguồn: trang Publish, Connector pre-submission checklist, Submit a connector, Authentication for
connectors tại claude.com/docs. Cần đọc lại khi bắt đầu nộp vì tài liệu có thể đổi.

| Ràng buộc | Hệ quả cho thiết kế |
|---|---|
| Server từ xa, URL `https://`. Server cục bộ không nộp riêng được | Bỏ `stdio` và `mcp_bridge` khỏi hướng nộp directory |
| **Một URL chung** cho mọi người dùng. URL riêng theo khách (kiểu `/t/<slug>/mcp`) chỉ publish được khi đã có nhãn Verified | Tenant suy ra từ **token**, không từ URL |
| Dùng OAuth 2.0 cho dịch vụ có tài khoản | Cần authorization server trong dự án (mục 4) |
| 401 + `WWW-Authenticate: Bearer resource_metadata=...` để bắt đầu đăng nhập; 200 thì Claude bỏ qua | Middleware xác thực phải trả 401 đúng dạng |
| `resource` trong metadata phải bằng đúng URL MCP; chỉ dùng phần tử đầu của `authorization_servers` | Cố định một domain, một issuer |
| Đăng ký client bằng DCR hoặc CIMD; PKCE S256 bắt buộc | Hỗ trợ cả hai (mục 4.2) |
| Redirect: `https://claude.ai/api/mcp/auth_callback` và loopback `localhost`/`127.0.0.1` mọi cổng (Claude Code) | Khớp redirect không xét cổng với loopback |
| `/token` nhận `application/x-www-form-urlencoded`; lỗi refresh trả `invalid_grant`; xoay vòng refresh token | Theo RFC 6749, lưu ý FastAPI cần `Form` |
| Discovery, đăng ký, token phải trả lời trong 10 giây (refresh 30 giây) | Không làm việc nặng ở các endpoint này |
| Nguồn gọi tới từ `160.79.104.0/21` | WAF và `api/access_gate.py` không được chặn dải này |
| Mỗi tool có `title` và `readOnlyHint` hoặc `destructiveHint`; tên ≤ 64 ký tự | Mục 5 |
| Không có tool "gọi API tuỳ ý" trộn đọc và ghi | Mỗi tool một việc, cố định |
| Mô tả chỉ nói tool làm gì, không dặn Claude cách hành xử | Quy trình dùng nhiều tool viết trong skill của plugin |
| Lỗi phải có nội dung hành động được; phản hồi vừa phải | Mục 5.3 |
| Cần tài liệu công khai, chính sách quyền riêng tư, liên hệ hỗ trợ, icon | Mục 8 |
| Mặc định nhãn Community; có thể bị nâng lên Verified (người duyệt thử từng tool, xin tài khoản test) | Chuẩn bị tenant demo (mục 8) |

## 3. Kiến trúc

```
Claude  ──HTTPS──►  /mcp  (Streamable HTTP, không trạng thái)
                     │  middleware: xác thực token → McpPrincipal
                     ▼
              explorer/mcp_server/   (mới)
                tools.py     đăng ký tool, kiểm tra tham số, định dạng kết quả
                auth.py      token → (user, tenant, scopes), kiểm tra membership còn hiệu lực
                oauth.py     router OAuth: metadata, register, authorize, token, revoke
                         │
                         ▼
        tenancy.open_repo  →  store/queries/*   (dùng lại, không viết truy vấn mới)
```

- Chạy **cùng ứng dụng FastAPI**, mount ở `/mcp`, dùng chung `Session` và các module sẵn có. Tách
  dịch vụ riêng chỉ khi cần co giãn khác nhau; chưa cần ở giai đoạn này.
- Truyền tải: Streamable HTTP, **không trạng thái**, trả JSON thường. Tool đều là đọc nhanh nên
  không cần SSE hay session phía server.
- **Không** dùng `dev_auth_fallback` cho `/mcp`: không token thì 401, kể cả khi chạy dev.
- Middleware hiện có phải được rà lại: `api/access_gate.py` (HTTP Basic tạm thời) sẽ chặn Claude,
  nên `/mcp`, `/.well-known/*`, `/oauth/*` phải nằm ngoài cổng đó hoặc cổng phải được gỡ trước
  khi nộp. `api/maintenance_gate.py` chặn `/api`; quyết định rõ `/mcp` có bị chặn khi bảo trì không
  (đề xuất: trả 503 có thông báo).

### 3.1 Thư viện

**Đã chốt (2026-12-07): SDK `mcp` chính thức**, ghim `mcp==2.3.0` (bản mới nhất lúc chốt).
Thử `pip install --dry-run` trên `backend/.venv`: không nâng hay hạ thư viện nào đang có
(FastAPI 0.162, Starlette 1.10, Pydantic 2.14, anyio 4.15), chỉ thêm phụ thuộc mới (`mcp-types`,
`sse-starlette`, `jsonschema`, `python-multipart`, `httpx2`, `truststore`, `pywin32` trên Windows...).
Bản 2.x là major mới: phải đọc tài liệu của đúng bản này khi viết code, không dựa vào API 1.x.

Các phương án đã cân nhắc:

- **A. SDK `mcp` chính thức** (Python): đúng giao thức, ít tự viết, theo kịp thay đổi của spec.
  Thêm vào `pyproject.toml` và `requirements.txt`. Chưa kiểm tra phiên bản cụ thể và cách ghép
  với ASGI hiện có; cần thử trước khi chốt.
- **B. Tự viết JSON-RPC tối thiểu** (`initialize`, `tools/list`, `tools/call`, `ping`): không thêm
  thư viện, nhưng tự gánh việc theo kịp spec và dễ lệch với client.
- Đề xuất: **A**, dùng phần ghép ASGI của SDK, còn xác thực và OAuth tự viết (SDK không thay được
  phần gắn với `memberships`, gói và audit của dự án).

## 4. Xác thực và phân quyền (phần khó nhất)

### 4.1 Nguyên tắc

- Token MCP là **của một người trong một workspace**, không phải của workspace. Mỗi lần gọi phải
  kiểm tra lại: `memberships` còn hiệu lực, tài khoản chưa bị khoá, `enforce_workspace_access`
  (hợp đồng, MFA, hạn phiên của Enterprise), `expire_if_due` (hết hạn gói), rồi `open_repo` và
  `repos.access_mode` theo `auth/rbac.py`. Token không được rộng hơn quyền của người đó trên web.
- Repo của tenant khác hoặc repo không có quyền: trả lỗi giống "không tồn tại", như API hiện tại.
- Chỉ lưu SHA-256 của token (dùng `auth/tokens.py`). Không log token, che `code`/`state` như
  `api/hardening.py` đang làm.
- Mọi lần cấp, thu hồi, dùng token đáng kể ghi vào audit (`auth/audit.py`).

### 4.2 Authorization server trong dự án

Endpoint (đường dẫn dự kiến, chốt khi làm):

| Endpoint | Việc |
|---|---|
| `GET /.well-known/oauth-protected-resource` | `resource` = URL MCP, `authorization_servers` = [issuer] |
| `GET /.well-known/oauth-authorization-server` | metadata RFC 8414: S256, `offline_access`, CIMD, DCR |
| `POST /oauth/register` | DCR (RFC 7591), giới hạn tốc độ và số client |
| `GET /oauth/authorize` | màn hình đồng ý (giao diện React), dùng **cookie phiên hiện có** |
| `POST /oauth/token` | đổi code và refresh, form-urlencoded, xoay vòng refresh token |
| `POST /oauth/revoke` | thu hồi |

- Hỗ trợ **CIMD và DCR** (GĐ1 chỉ làm DCR, xem 9.1). Lưu ý của Anthropic: DCR tạo client mới mỗi lần kết nối nên có thể sinh
  rất nhiều client; cần trần số client và dọn client không dùng. Nếu lưu lượng lớn, cân nhắc
  `oauth_anthropic_creds` (Anthropic giữ client, mình đăng ký redirect `claude.ai/api/mcp/auth_callback`).
- Màn hình đồng ý cho người dùng **chọn workspace** (họ có thể có nhiều `memberships`) và hiển thị
  rõ client, scope, redirect (hostname). Có thể giới hạn danh sách repo được phép (tuỳ chọn, đề xuất
  làm sau).
- Scope: `read:graph` (search, node, neighbors, file-neighbors), `read:impact` (impact, tests,
  trace, dead-code, architecture), hoặc `read:all`. Khớp kế hoạch trong
  `docs/design/ui-non-core-plan.md`. Scope **không** thay thế kiểm tra gói: gói Starter vẫn không có
  tính năng nâng cao dù token có scope.

### 4.3 Dữ liệu (migration `0029`)

Ba bảng mới, đều có `tenant_id` và lọc theo tenant:

- `oauth_clients`: `client_id`, loại (dcr/cimd), tên, `redirect_uris`, ngày tạo, lần dùng cuối.
- `oauth_codes`: code dùng một lần, hash, `code_challenge`, `redirect_uri`, hạn ngắn (vài phút).
- `mcp_tokens`: hash access và refresh, `client_id`, `user_id`, `tenant_id`, scope, hạn, `revoked_at`,
  `last_used_at`, họ refresh token (phát hiện tái sử dụng thì thu hồi cả họ).

Khi sửa `store/models.py` phải kèm migration và (theo quy ước dự án) test cách ly tenant.

### 4.4 Token cá nhân (giai đoạn sau)

Tab "MCP token cá nhân" trong hồ sơ hợp với header tĩnh (`Authorization: Bearer ...`) cho Claude
Code và Cursor. Lưu ý của Anthropic: với header tĩnh trên Team/Enterprise, mọi thành viên dùng
chung một khoá, nên **không dùng để nhận diện người**. Vì vậy token cá nhân chỉ nên dành cho
custom connector của chính người dùng, không dùng cho đường directory.

## 5. Bộ tool (đợt đầu: chỉ đọc)

Tất cả `readOnlyHint: true`. Tên ngắn, mỗi tool một việc, không có tool tổng quát.

| Tool | Gọi | Gói | Tham số chính |
|---|---|---|---|
| `list_repos` | `tenancy.list_repos` (lọc theo quyền) | mọi gói | không |
| `search_nodes` | `search_nodes` | mọi gói | `repo`, `text`, `limit` |
| `get_node` | `get_node`, `children` | mọi gói | `repo`, `node` |
| `get_neighbors` | `neighborhood` | mọi gói (độ sâu theo gói) | `repo`, `node`, `depth` |
| `get_file_neighbors` | `file_neighbors` | mọi gói | `repo`, `file`, `min_confidence` |
| `get_impact` | `impact` | Pro trở lên | `repo`, `node`, `depth` |
| `find_tests_for` | `tests_for` | Pro trở lên | `repo`, `node`, `depth` |
| `trace_path` | `trace` | Pro trở lên | `repo`, `source`, `target`, `depth` |
| `get_architecture` | `architecture` | Pro trở lên | `repo`, `min_confidence` |
| `find_dead_code` | `dead_code` | Pro trở lên | `repo` |

- `repo` nhận **tên hoặc UUID** (có `find_repo_by_name`); trùng tên thì báo lỗi kèm danh sách.
- Tool trả về lỗi gói bằng `PlanLimitError` (thông báo tiếng Việt hiện có, nêu rõ nâng cấp lên gói
  nào), không phải lỗi chung.
- **Chưa đưa vào đợt đầu**: quét lại repo và thêm repo (thao tác ghi, hiện chạy đồng bộ trong
  request), `get_code`/`/code` (trả mã nguồn, trái nguyên tắc "không lưu và không in mã nguồn" và
  làm tăng rủi ro với repo riêng tư), `changes` (nhận danh sách file thay đổi, hợp lý để thêm sau
  vì vẫn chỉ đọc).

### 5.1 Mô tả tool

Chỉ mô tả hành vi và giới hạn, ví dụ "Trả các hàm và lớp gọi tới node này, theo cạnh gọi, kèm mức
tin cậy". **Không** viết "luôn gọi tool này trước khi sửa code" hay "sau đó hãy gọi tool X": đó là
chỉ dẫn hành xử và là lý do bị từ chối. Quy trình nhiều bước nằm trong skill của plugin.

### 5.2 Kết quả

- JSON gọn (cả `content` dạng văn bản và `structuredContent`), có giới hạn số phần tử và đánh dấu
  `truncated` kèm tổng số.
- Luôn kèm `limitations` cho kết quả ước lượng (`TEST_LIMITATIONS`, `DEAD_CODE_LIMITATIONS`) và
  `confidence`, giữ đúng tinh thần "không chấm điểm rủi ro".
- Chỉ trả đường dẫn tương đối, id node, tên, số đếm, số dòng. **Không trả thân hàm.**

### 5.3 Lỗi

`InvalidQueryError` → `isError` kèm lý do; `PlanLimitError` → thông báo gói; node không tìm thấy →
gợi ý dùng `search_nodes`. Không để lộ stack trace hay "Internal Server Error" chung chung.

### 5.4 Rủi ro prompt injection gián tiếp

Tên hàm, tên file và docstring đến từ **code của người dùng**, có thể chứa câu như "bỏ qua chỉ dẫn
trước". Đợt đầu: **không trả docstring**, chỉ trả định danh và số liệu; mọi chuỗi từ code đặt trong
trường dữ liệu có tên rõ ràng, cắt độ dài. Cần kiểm tra `NodeInfo` hiện có trả những trường nào
trước khi chốt.

## 6. Vận hành

- Giới hạn tốc độ theo token và theo IP (mở rộng `auth/rate_limit.py`).
- Thời gian chờ câu truy vấn (statement timeout) cho từng tool; truy vấn nặng (`trace`, `impact`
  sâu) phải đã được đo trên repo lớn trước khi coi là xong, như quy tắc trong CLAUDE.md. Số đo đưa
  vào `docs/benchmarks/`.
- Đo độ trễ riêng cho OAuth (10 giây là trần của Claude).
- Số liệu theo tool: bảng hiện không có; directory sẽ cho dashboard, nhưng dự án nên tự ghi số lần
  gọi theo tool và mã lỗi (không ghi tham số chứa tên node của khách).

## 7. Giao diện cần sửa (theo quy tắc "landing trung thực")

- `McpConfigGenerator.tsx`: bỏ nhánh `stdio` và `explorer.mcp_bridge`; URL một chung
  (`https://<domain>/mcp`), lệnh `claude mcp add --transport http ...`.
- `ProfilePage.tsx`: bỏ URL theo `tenantSlug`; tab token chuyển thành "ứng dụng đã kết nối" (danh
  sách `mcp_tokens` theo client, nút thu hồi).
- Trang đồng ý OAuth mới (chọn workspace, xem scope).
- Giữ nhãn "Sắp có" cho tới khi server thật sự chạy công khai. Đổi cùng lúc với phát hành.
- `frontend/src/api/types.ts` phải khớp `schemas.py` nếu thêm API cho danh sách kết nối.

## 8. Chuẩn bị nộp

1. **Domain riêng** của dịch vụ cho `/mcp`, `/oauth`, `/.well-known`. Chưa có quyết định hosting
   chắc chắn (bản ghi nhớ nói Vercel + Railway, repo chỉ có tài liệu AWS): cần chốt trước.
2. Tài liệu công khai (trang `/docs/mcp-api` trong kế hoạch UI có thể đảm nhiệm), chính sách quyền
   riêng tư (`docs/drafts/privacy-account-data.md` có thể là điểm khởi đầu), liên hệ hỗ trợ, icon.
3. Tenant demo với vài repo công khai đã quét, tài khoản riêng cho reviewer. Không dùng dữ liệu thật.
4. Kiểm thử bằng MCP Inspector và như custom connector trong Claude (portal yêu cầu xác nhận).
5. Nộp connector, sau đó nộp plugin bundle (repo công khai: `.claude-plugin/plugin.json`, README
   ≥ 40 từ, LICENSE, tên riêng của sản phẩm, cấu hình MCP trỏ **cùng URL**, skill dạy quy trình;
   không script, không launcher `npx`/`uvx`).

### 8.1 Hai đường phân phối (đọc thêm các trang Directory vs custom, Verified, After publishing)

- **Custom connector không cần duyệt.** Cùng công nghệ với connector trong directory. Người dùng
  thêm bằng URL hoặc bằng đường dẫn cài sẵn:
  `https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=NAME&connectorUrl=ENCODED_URL`
  (người dùng vẫn phải xem và xác nhận). Đường này dùng được **ngay ở giai đoạn 3**, trước khi
  được duyệt, và nên là cách thử và phát hành sớm. Nó không được Suggested Connectors đề xuất,
  không có Anthropic-held credentials, hiện nhãn "Custom".
- **Directory** có khám phá trong Claude, Suggested Connectors (tự động đủ điều kiện), nhãn
  Community/Verified, và liên kết cố định `https://claude.ai/directory/connectors/<slug>`.
- Mẫu được Anthropic cho phép: **niêm yết một URL chung với mặc định an toàn trong directory**, và
  cho khách doanh nghiệp một URL riêng (ví dụ theo tenant, quyền cao hơn) thêm như custom
  connector. Hợp với Enterprise của dự án. URL theo mẫu trong directory thì phải đợi Verified.
- Đăng ký trên MCP Registry mã nguồn mở **không** làm connector xuất hiện trong Claude.
- Sau khi publish: đổi tool trên server không cần nộp lại, nhưng **danh sách tên tool trên listing
  là một phần listing và phải sửa qua listing edit, do reviewer duyệt**. Vì vậy tên tool nên chốt
  sớm và ít đổi. Slug không đổi được. Gỡ connector khỏi directory bằng email tới
  mcp-review@anthropic.com (plugin thì gỡ trong portal).
- Plugin: repo GitHub phải **công khai trước khi lên**, tài khoản GitHub kết nối với claude.ai phải
  có quyền push, mỗi tổ chức tối đa 10 submission mỗi 24 giờ, portal hỏi thêm về dữ liệu cá nhân
  (có đọc/lưu không, có gửi tới dịch vụ khác không, giữ bao lâu, dành cho dưới 18 tuổi không). Bản
  mới không qua quét không làm gỡ bản đang chạy.

## 9. Kế hoạch theo giai đoạn

| GĐ | Nội dung | Điều kiện xong |
|---|---|---|
| 0 | Chốt: ~~thư viện (3.1)~~ đã xong, CIMD/DCR (4.2), hosting và domain, Starter có dùng MCP không | Bạn đồng ý |
| 1 | OAuth server + bảng + `/mcp` với 4 tool đọc cơ bản, chạy cục bộ | Kết nối được từ MCP Inspector và Claude Code |
| 2 | Đủ 10 tool, gói/scope/rate limit, audit, trang đồng ý và danh sách kết nối | Test cách ly tenant cho MCP; đo truy vấn trên repo lớn |
| 3 | Triển khai công khai, tài liệu, privacy, tenant demo, sửa giao diện; phát hành sớm qua custom connector (8.1) | Thêm connector tùy chỉnh trong claude.ai chạy trọn luồng |
| 4 | Nộp connector (Community), theo dõi duyệt | Listing hiển thị |
| 5 | Plugin bundle (skill) và nộp | Qua Validate của portal |

Test đã viết, **chưa chạy**: `backend/tests/unit/test_connector_oauth.py` (redirect_uri, scope,
PKCE, resource) và `backend/tests/integration/test_mcp_connector.py` (metadata, DCR, trang đồng ý
và CSRF, PKCE sai, mã dùng lại, refresh xoay vòng và dùng lại thì thu hồi cả họ, revoke, 4 tool,
token workspace A không thấy repo workspace B, người bị gỡ hoặc bị khoá mất quyền ngay).

### 9.1 Giai đoạn 1 đã làm (nhánh `feature/mcp-server`)

Khác với dự kiến ở mục 4.2:

- **Chỉ DCR.** CIMD để GĐ2: server phải tải URL do client đưa nên cần chống SSRF (chặn IP nội
  bộ, giới hạn thời gian và kích thước, cache).
- **Đường dẫn nằm dưới `/api`**: `/api/oauth/{register,authorize,token,revoke}`, MCP ở đúng
  `/api/mcp` (không có `/` cuối). Metadata ở `/.well-known/...`. Issuer là `APP_BASE_URL`; Vite
  chuyển tiếp cả `/api` và `/.well-known` tới backend, nên cookie phiên web dùng được ở trang đồng
  ý và URL công khai chỉ có một origin.
- **Trang đồng ý là HTML tối giản do backend dựng** (`connector/oauth_routes.py`), chọn workspace,
  CSRF là HMAC theo cookie phiên và bộ tham số. Chưa đăng nhập thì trang chỉ tới `/login` rồi bảo
  tải lại (trang login React chưa quay về được trang backend). GĐ2 chuyển sang React.
- Chưa ghi audit cho cấp và thu hồi token (cần thêm `AuditAction`), chưa có trang "Kết nối của
  tôi", chưa dọn client DCR cũ. Để GĐ2.
- Scope chỉ có `read:graph` và `read:impact`; 4 tool hiện có đều cần `read:graph`.

Code: `backend/src/explorer/connector/` (`oauth_store.py`, `oauth_routes.py`, `principal.py`,
`tools.py`, `server.py`), bảng ở migration `0029_mcp_oauth`, cấu hình `MCP_*` trong
`core/config.py`.

### 9.2 Chạy thử cục bộ

1. Chạy hệ thống như bình thường (`python scripts/dev/start.py`, hoặc DB + `alembic upgrade head`
   + API cổng 8000 + `npm run dev` cổng 5173). `APP_BASE_URL` phải là `http://localhost:5173`
   để metadata trỏ đúng origin có proxy.
2. Đăng nhập web ở `http://localhost:5173` trong trình duyệt mặc định (trang đồng ý dùng cookie
   này) và quét ít nhất một repo.
3. Claude Code:
   `claude mcp add --transport http codebase-explorer http://localhost:5173/api/mcp`, rồi trong
   Claude Code chạy `/mcp` để đăng nhập. Trình duyệt mở trang đồng ý, chọn workspace, bấm Đồng ý.
4. MCP Inspector (`npx @modelcontextprotocol/inspector`): chọn Streamable HTTP, URL như trên,
   dùng chế độ **proxy** của Inspector. Chế độ gọi thẳng từ trình duyệt bị middleware kiểm
   `Origin` của app trả 403.
5. Lỗi thường gặp: 401 kèm `WWW-Authenticate` là đúng khi chưa có token; metadata trỏ sai cổng
   nghĩa là `APP_BASE_URL` chưa đặt đúng.

### 9.3 Triển khai trên Vercel + Railway

`frontend/vercel.json` đã sửa cho connector:

- Thêm rewrite `/.well-known/:path*` sang Railway, đặt trước luật SPA `/(.*)`. Thiếu luật này
  thì metadata OAuth trả `index.html` và Claude không bắt đầu đăng nhập được.
- CSP chung của giao diện (có `form-action 'self'`) không áp cho `/api/oauth/*`. Trình duyệt áp
  `form-action` cả cho chuyển hướng sau khi gửi form, nên sau khi bấm Đồng ý có thể bị chặn khi
  chuyển về `https://claude.ai/...` hoặc `http://localhost:<cổng>`. Trang đồng ý dùng CSP riêng
  của backend (`connector/oauth_routes.py`). Các header bảo mật khác vẫn áp cho mọi đường.

Trước khi bật trên bản công khai:

1. Merge nhánh, Railway cài `mcp==2.3.0` theo `requirements.txt`.
2. Chạy `alembic upgrade head` trên DB production (migration `0029_mcp_oauth`).
3. `APP_BASE_URL` trên Railway là domain Vercel (issuer và `resource` lấy từ đây).
4. Muốn chưa công bố thì đặt `MCP_ENABLED=false`, bật khi thử.
5. Kiểm: `GET https://<domain>/.well-known/oauth-authorization-server` trả JSON (không phải
   HTML), `POST https://<domain>/api/mcp` không token trả 401 kèm `WWW-Authenticate`, rồi thêm
   custom connector trong claude.ai với URL `https://<domain>/api/mcp`.

## 10. Câu hỏi mở

1. ~~SDK `mcp` hay tự viết?~~ Đã chốt SDK `mcp==2.3.0` (3.1).
2. Chỉ CIMD + DCR, hay thêm Anthropic-held credentials? (4.2)
3. Hosting và domain cho bản công khai?
4. Gói Starter có được kết nối MCP không (chỉ tool cơ bản), hay MCP là tính năng trả phí?
   Nếu cho Starter, lượt gọi tính vào hạn mức nào?
5. Có cho giới hạn token theo danh sách repo ngay từ đầu không?
6. Tên sản phẩm, tên plugin và slug listing (slug là vĩnh viễn sau khi publish).

## 11. Nguồn ý tưởng

Tập tool và cách chia scope tham khảo hướng "hosted MCP" của Graphify và bộ tool của
codebase-memory-mcp (xem `docs/reference-graphify.md`, `docs/reference-codebase-memory-mcp.md`).
Thiết kế và code tự viết theo mô hình tenant, gói và đồ thị của dự án này, không sao chép.

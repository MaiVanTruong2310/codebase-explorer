"""Repo: liệt kê, thêm (thư mục cục bộ hoặc repo GitHub, kể cả private qua GitHub App), quét
lại, cây thư mục, quyền xem repo."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...analysis.discover import RepoTooLargeError, ScanLimits
from ...analysis.graph import ROOT_ID
from ...auth.audit import record
from ...auth.rbac import can_rescan, is_admin, repo_role_of
from ...auth.seats import lock_tenant
from ...billing.contracts import limits_for
from ...core.config import get_settings
from ...core.errors import NotFoundError
from ...core.plans import (
    PlanLimits,
    check_depth,
    check_new_repo,
    require_feature,
    require_repo_access,
)
from ...github import app_auth
from ...github.app_auth import InstallationNotLinkedError
from ...github.commits import list_commits
from ...github.installations import find_repo_access, has_active_installation
from ...github.tarball import (
    GitHubRepo,
    GitHubSourceError,
    make_client,
    parse_github_url,
    resolve_commit,
    validate_ref,
)
from ...store.models import SCAN_CHANGE_KINDS, Membership, Repo, RepoAccess
from ...store.queries import children, scan_updates
from ...store.queries.scan_updates import MAX_ITEMS as MAX_SCAN_CHANGES
from ...tenancy import (
    TenantContext,
    count_repos,
    create_repo,
    find_repo_by_name,
    list_repos,
    open_repo,
)
from ...worker.commit_compare import compare_github, to_dict
from ...worker.compare_guard import CompareBusyError, CompareGuard
from ...worker.scan_orchestrator import FAILED, is_scanning, scan_repo
from ...worker.upstream import Upstream
from ..auth_schemas import RepoAccessIn, RepoAccessOut, RepoPatch
from ..compare_schemas import CommitOut, CommitsOut, CompareOut
from ..deps import (
    AdminDep,
    ContextDep,
    PlanDep,
    Principal,
    PrincipalDep,
    ScopeDep,
    SessionDep,
    UpstreamDep,
    client_ip,
)
from ..schemas import (
    NodeOut,
    RepoCreate,
    RepoGitHubCreate,
    RepoOut,
    RepoUpdatesOut,
    ScanChangeOut,
    ScanUpdatesOut,
)
from .auth import GitHubAppDep

MAX_COMPARE_DEPTH = 10

router = APIRouter(prefix="/repos", tags=["repos"])


def _scan_limits(plan: PlanLimits) -> ScanLimits:
    """Số file mỗi repo theo gói; các giới hạn khác (kích thước file) giữ mặc định."""
    return ScanLimits(max_files=plan.max_files)


@router.get("")
def get_repos(session: SessionDep, ctx: ContextDep) -> list[RepoOut]:
    """Chỉ các repo user được xem (xem explorer.auth.rbac)."""
    return [RepoOut.model_validate(r) for r in list_repos(session, ctx)]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_repo(body: RepoCreate, request: Request, session: SessionDep, admin: AdminDep,
             plan: PlanDep) -> RepoOut:
    """Thêm một thư mục trên máy chạy backend và quét ngay (đồng bộ). Chỉ admin: thao tác
    này đọc thư mục bất kỳ trên máy chủ.

    Lần quét đầu lỗi thì xóa repo vừa tạo (chưa có đồ thị nào) rồi trả lỗi, để người dùng
    sửa thư mục và thêm lại cùng tên. Giữ lại thì repo kẹt ở trạng thái `failed`: không mở
    được vì chưa có đồ thị, và thêm lại bị 409.

    Gói của workspace giới hạn số repo (403) và số file mỗi repo (422 khi quét).
    """
    ctx = admin.context
    if not get_settings().local_scan_allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "quét thư mục cục bộ đang tắt")
    check_new_repo(plan, count_repos(session, ctx))
    path = Path(body.path).expanduser()
    if not path.is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "đường dẫn không phải thư mục")
    path = path.resolve()
    name = body.name or path.name
    limits = _reserve_repo_slot(session, ctx, plan)
    _ensure_name_free(session, ctx, name)
    try:
        repo = create_repo(session, ctx, name, str(path))
    except IntegrityError:
        # Hai request thêm cùng tên cùng lúc: ràng buộc unique (tenant, name) chặn lượt sau.
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "đã có repo cùng tên") from None
    repo.access_mode = default_access_mode(limits.plan)
    return _scan_new(session, admin, repo, limits, client_ip(request))


# Mã lỗi ổn định để giao diện đưa người dùng tới bước "Kết nối GitHub".
GITHUB_NOT_CONNECTED = "github_not_connected"


@router.post("/github", status_code=status.HTTP_201_CREATED)
def add_github_repo(body: RepoGitHubCreate, request: Request, session: SessionDep,
                    admin: AdminDep, plan: PlanDep, app: GitHubAppDep) -> RepoOut:
    """Thêm một repo GitHub và quét ngay (đồng bộ), giống `add_repo`. Chỉ admin, và theo hạn
    mức gói của workspace như `add_repo`.

    Khi máy chủ đã cấu hình GitHub App (docs/design/github-private-repos-plan.md):

    - workspace chưa kết nối GitHub thì 409 `github_not_connected`, kể cả repo công khai;
    - repo mà một installation của workspace đọc được (kể cả private) được gắn installation
      đó và quét bằng token của nó. Repo private mặc định ở chế độ quyền `manual`: chỉ
      owner/admin thấy cho tới khi được cấp thêm, vì thành viên khác có thể không có quyền
      repo đó trên GitHub;
    - repo không installation nào đọc được thì thử như repo công khai (không token).

    Chỉ lưu URL đã chuẩn hoá (không có thông tin đăng nhập) và nhánh/tag. Repo lớn có thể
    quét lâu hơn timeout của proxy; khi đó cần hàng đợi (làm sau).
    """
    ctx = admin.context
    if not get_settings().github_scan_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "quét repo GitHub đang tắt")
    check_new_repo(plan, count_repos(session, ctx))
    source = parse_github_url(body.url)
    ref = validate_ref(body.ref) if body.ref is not None else None
    installation_id: int | None = None
    github_repo_id: int | None = None
    private = False
    if get_settings().github_connect_enforced and not has_active_installation(session, ctx.tenant_id):
        raise HTTPException(status.HTTP_409_CONFLICT, GITHUB_NOT_CONNECTED)
    if app is not None:
        found = find_repo_access(session, app, ctx.tenant_id, source.owner, source.name)
        if found is not None:
            installation_id, info = found
            github_repo_id, private = info.id, info.private
            source = GitHubRepo(info.owner, info.name)  # tên chuẩn theo GitHub
            if session.scalar(select(Repo.id).where(Repo.tenant_id == ctx.tenant_id,
                                                    Repo.github_repo_id == info.id)):
                raise HTTPException(status.HTTP_409_CONFLICT, "repo này đã được thêm")
    name = body.name or source.name
    limits = _reserve_repo_slot(session, ctx, plan)
    _ensure_name_free(session, ctx, name)
    try:
        repo = create_repo(session, ctx, name, None, source_url=source.url, source_ref=ref,
                           github_repo_id=github_repo_id)
    except IntegrityError:
        # Hai request thêm cùng repo GitHub cùng lúc: ràng buộc unique (tenant, github_repo_id)
        # hoặc (tenant, name) chặn lượt sau; SELECT kiểm trước không đủ vì không khoá.
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "repo này đã được thêm") from None
    repo.github_installation_id, repo.github_repo_id = installation_id, github_repo_id
    repo.access_mode = "manual" if private else default_access_mode(limits.plan)
    return _scan_new(session, admin, repo, limits, client_ip(request))


def default_access_mode(plan: str) -> str:
    """Chế độ quyền của repo mới. Enterprise mặc định `manual` (không ai ngoài owner/admin
    thấy cho tới khi được cấp, trực tiếp hoặc qua nhóm); các gói khác `tenant`."""
    return "manual" if plan == "enterprise" else "tenant"


def _reserve_repo_slot(session: Session, ctx: TenantContext, plan: PlanLimits) -> PlanLimits:
    """Giữ chỗ cho repo mới: khoá dòng `tenants` rồi đếm lại và kiểm hạn mức, trong cùng giao
    dịch với việc tạo repo (khoá giữ tới commit). Chỉ đếm không khoá thì nhiều request thêm repo
    song song cùng thấy "còn chỗ" và vượt hạn mức. Gọi SAU các lời gọi mạng (GitHub API) để
    không giữ khoá trong lúc chờ. Trả hạn mức mới nhất để lần quét đầu dùng đúng số file."""
    # Đọc lại tenant sau khoá (populate_existing + scalar) và tính hạn mức từ gói MỚI NHẤT: gói
    # lấy lúc bắt đầu request có thể đã đổi (Operator duyệt hoặc hạ gói) trong lúc chờ khoá.
    tenant = lock_tenant(session, ctx.tenant_id)
    if tenant is None:
        return plan
    limits = limits_for(session, tenant)
    check_new_repo(limits, count_repos(session, ctx))
    return limits


def _ensure_name_free(session: Session, ctx: TenantContext, name: str) -> None:
    if find_repo_by_name(session, ctx, name) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "đã có repo cùng tên")


def _scan_new(session: Session, admin: Principal, repo: Repo, plan: PlanLimits,
              ip: str) -> RepoOut:
    """Quét lần đầu repo vừa tạo. Lỗi thì xóa repo (chưa có đồ thị nào) rồi ném lại. Chỉ
    ghi sự kiện `repo.added` khi quét thành công (repo thật sự được giữ lại). Không ghi đường
    dẫn trên máy chủ vào nhật ký."""
    ctx = admin.context
    session.commit()
    try:
        scan_repo(session, open_repo(session, ctx, repo.id), _scan_limits(plan))
    except Exception:
        # scan_repo đã rollback phần đồ thị và commit trạng thái failed; xóa luôn repo.
        session.delete(repo)
        session.commit()
        raise
    details: dict[str, object] = {"repo_id": str(repo.id), "name": repo.name,
                                  "source": "github" if repo.source_url else "local"}
    if repo.source_url:
        details["url"] = repo.source_url
    if repo.github_installation_id is not None:
        details["via"] = "github_app"
    record(session, "repo.added", tenant_id=ctx.tenant_id, actor_id=admin.user.id,
           details=details, ip=ip)
    session.commit()
    return RepoOut.model_validate(repo)


@router.get("/{repo_id}")
def get_repo(scope: ScopeDep) -> RepoOut:
    return RepoOut.model_validate(scope.repo)


@router.patch("/{repo_id}")
def patch_repo(body: RepoPatch, request: Request, scope: ScopeDep, session: SessionDep,
               admin: AdminDep, plan: PlanDep) -> RepoOut:
    """Đổi chế độ quyền xem: `tenant` (mọi thành viên) hoặc `manual` (chỉ người được cấp).
    Chuyển sang `manual` cần gói có phân quyền theo repo (Teams trở lên); chuyển về `tenant`
    thì gói nào cũng được, để workspace đã hạ gói tự gỡ giới hạn."""
    if body.access_mode != "tenant":
        require_repo_access(plan)
    old = scope.repo.access_mode
    scope.repo.access_mode = body.access_mode
    if body.access_mode != old:
        record(session, "repo.access_mode_changed", tenant_id=scope.tenant_id,
               actor_id=admin.user.id,
               details={"repo_id": str(scope.repo_id), "name": scope.repo.name, "from": old,
                        "to": body.access_mode}, ip=client_ip(request))
    session.commit()
    return RepoOut.model_validate(scope.repo)


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repo(request: Request, scope: ScopeDep, session: SessionDep,
                admin: AdminDep) -> Response:
    """Xoá repo khỏi workspace (owner/admin): đồ thị, lần quét, quyền xem của repo đều xoá
    theo (khoá ngoại ON DELETE CASCADE). Không đụng tới mã nguồn: repo cục bộ vẫn nằm trên máy
    chủ, repo GitHub vẫn ở GitHub. Dùng khi hạ gói và vượt số repo, hoặc khi không cần nữa.

    Repo đang quét thì 409, để không xoá giữa chừng một giao dịch ghi đồ thị. Khoá dòng `repos`
    rồi đọc lại trạng thái: `_claim` của lượt quét (worker/scan_orchestrator.py) là UPDATE trên
    cùng dòng nên chờ khoá này, còn bản `scope.repo` đọc trước đó có thể đã cũ. Hai request xoá
    cùng lúc: request sau chờ khoá rồi thấy dòng đã mất nên trả 404."""
    repo = session.scalar(
        select(Repo).where(Repo.tenant_id == scope.tenant_id, Repo.id == scope.repo_id)
        .with_for_update().execution_options(populate_existing=True))
    if repo is None:
        raise NotFoundError("repo")
    if is_scanning(repo):
        raise HTTPException(status.HTTP_409_CONFLICT, "repo đang được quét, thử lại sau")
    record(session, "repo.deleted", tenant_id=scope.tenant_id, actor_id=admin.user.id,
           details={"repo_id": str(scope.repo_id), "name": repo.name,
                    "source": "github" if repo.source_url else "local"},
           ip=client_ip(request))
    session.delete(repo)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{repo_id}/scan")
def rescan(request: Request, scope: ScopeDep, session: SessionDep, principal: PrincipalDep,
           plan: PlanDep, upstream: UpstreamDep) -> RepoOut:
    """Quét lại theo gói hiện tại: repo vượt số file của gói thì quét lỗi (422) nhưng đồ thị
    của lần quét thành công trước vẫn giữ nguyên để xem.

    Owner, admin, developer, và maintainer của repo được quét lại (auth/rbac.py). Quét chạy
    đồng bộ và tốn tài nguyên, nên với người không phải owner/admin (`_check_member_rescan`):

    - repo đang quét: 409;
    - biết được commit mới nhất của nguồn (worker/upstream.py): chỉ quét khi có commit mới,
      không có thì 409;
    - không biết (thư mục không phải repo git, GitHub lỗi) hoặc lần quét trước lỗi: quét
      được nếu đã qua `RESCAN_COOLDOWN` kể từ lần quét thành công gần nhất, chưa thì 429.

    Sau khi quét, `changes_summary` của repo và `GET /scan-changes` cho biết node nào thêm,
    sửa, xoá so với lần trước."""
    ctx = principal.context
    repo_role = repo_role_of(session, scope.tenant_id, scope.repo_id, ctx.user_id)
    if not can_rescan(ctx, repo_role, developers_rescan=plan.members_can_rescan):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "cần vai trò developer, hoặc quyền maintainer trên repo này"
            if plan.members_can_rescan else "cần quyền maintainer trên repo này")
    # Workspace đã ngắt kết nối GitHub thì không quét lại được, và báo trước khi đổi trạng thái
    # repo hay gọi GitHub (kể cả khi kết quả kiểm commit đang nằm trong bộ đệm).
    app_auth.ensure_repo_access(session, scope.repo)
    if not is_admin(ctx):
        _check_member_rescan(scope.repo, upstream.get(scope.repo))
    scan_repo(session, scope, _scan_limits(plan))
    record(session, "repo.rescanned", tenant_id=scope.tenant_id, actor_id=ctx.user_id,
           details={"repo_id": str(scope.repo_id), "name": scope.repo.name,
                    "commit": scope.repo.commit_sha}, ip=client_ip(request))
    session.commit()
    return RepoOut.model_validate(scope.repo)


# Khoảng chờ giữa hai lần quét lại do người không phải owner/admin yêu cầu, khi không biết
# nguồn có commit mới hay không.
RESCAN_COOLDOWN = timedelta(minutes=10)


def _check_member_rescan(repo: Repo, up: Upstream) -> None:
    if is_scanning(repo):
        raise HTTPException(status.HTTP_409_CONFLICT, "repo đang được quét, thử lại sau")
    if repo.status != FAILED and up.latest is not None:
        if up.latest == repo.commit_sha:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "repo chưa có bản mới so với lần quét gần nhất")
        return
    if repo.scanned_at is not None:
        wait = repo.scanned_at + RESCAN_COOLDOWN - datetime.now(UTC)
        if wait > timedelta(0):
            minutes = max(1, int(wait.total_seconds() // 60) + 1)
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"repo vừa được quét, thử lại sau khoảng {minutes} phút")


@router.get("/{repo_id}/updates")
def updates(scope: ScopeDep, session: SessionDep, upstream: UpstreamDep) -> RepoUpdatesOut:
    """Nguồn của repo có commit mới hơn đồ thị đang có không. Kết quả được giữ vài phút cho
    mỗi repo (worker/upstream.py), nên gọi khi mở repo không tốn lượt gọi GitHub mỗi lần."""
    repo = scope.repo
    app_auth.ensure_repo_access(session, repo)
    up = upstream.get(repo)
    has_update = None if up.latest is None else up.latest != repo.commit_sha
    return RepoUpdatesOut(source=up.source, current_commit=repo.commit_sha,
                          latest_commit=up.latest, has_update=has_update,
                          checked_at=up.checked_at, error=up.error)


def _github_source(session: Session, repo: Repo) -> tuple[GitHubRepo, str | None]:
    """Repo GitHub và token đọc nó. Chỉ nguồn GitHub được so sánh trên máy chủ: máy chủ không
    chạy `git` trong thư mục của người dùng (xem worker/commit_compare.py).

    Kiểm quyền (DB) rồi `commit` TRƯỚC khi xin token và gọi GitHub: giữ giao dịch "idle in
    transaction" suốt các lượt gọi mạng (mỗi lượt tới 30 giây) làm cạn pool kết nối."""
    if not repo.source_url:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "chỉ repo GitHub mới xem lịch sử và so sánh commit trên máy chủ; "
                            "repo cục bộ dùng `python -m explorer.worker.commit_compare`")
    try:
        app_auth.ensure_repo_access(session, repo)
        session.commit()
        token = app_auth.installation_token_for(repo)
        return parse_github_url(repo.source_url), token
    except InstallationNotLinkedError:
        raise  # app có handler riêng (workspace đã ngắt kết nối GitHub)
    except (GitHubSourceError, httpx.HTTPError) as exc:  # gồm GitHubAppError
        raise _github_error(exc) from exc


def _github_error(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc) if isinstance(
        exc, GitHubSourceError) else f"không gọi được GitHub ({type(exc).__name__})")


def _checked_ref(ref: str) -> str:
    """Tên nhánh, tag hay SHA hợp lệ (đã bỏ khoảng trắng); sai cú pháp là lỗi của người gọi
    (400), không phải lỗi của GitHub."""
    try:
        return validate_ref(ref.strip())
    except GitHubSourceError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/{repo_id}/commits")
def commits(scope: ScopeDep, session: SessionDep, plan: PlanDep, ref: str | None = Query(
                default=None, max_length=200, description="nhánh hoặc tag; bỏ trống: nhánh gốc"),
            limit: int = Query(default=30, ge=1, le=100)) -> CommitsOut:
    """Commit gần đây của nhánh, mới nhất trước, để chọn hai commit đem so sánh. Chỉ lấy mã
    commit, dòng đầu thông điệp, tên tác giả và thời điểm. Cùng gói với `/compare` (`impact`):
    repo công khai gọi GitHub không xác thực, chỉ 60 lượt mỗi giờ dùng chung cả máy chủ."""
    require_feature(plan, "impact")
    repo = scope.repo
    chosen = _checked_ref(ref) if ref else repo.source_ref
    source, token = _github_source(session, repo)
    try:
        with make_client() as client:
            rows = list_commits(client, source, chosen, limit, token)
    except (GitHubSourceError, httpx.HTTPError) as exc:
        raise _github_error(exc) from exc
    return CommitsOut(ref=chosen, commits=[CommitOut(
        sha=c.sha, title=c.title, author=c.author, committed_at=c.committed_at) for c in rows])


# So sánh quét hai commit, mỗi lần tốn vài chục giây và nhiều bộ nhớ (worker/compare_guard.py).
_COMPARE = CompareGuard()
_SHA_FULL = re.compile(r"[0-9a-f]{40}")


def _to_sha(client: httpx.Client, source: GitHubRepo, rev: str, token: str | None) -> str:
    rev = _checked_ref(rev)
    if _SHA_FULL.fullmatch(rev.lower()):
        return rev.lower()
    return resolve_commit(client, source, rev, token)


@router.get("/{repo_id}/compare")
def compare_commits(scope: ScopeDep, session: SessionDep, plan: PlanDep,
                    base: str = Query(min_length=1, max_length=200,
                                      description="commit gốc: mã SHA, nhánh hoặc tag"),
                    head: str = Query(min_length=1, max_length=200,
                                      description="commit mới: mã SHA, nhánh hoặc tag"),
                    depth: int = Query(default=5, ge=1, le=MAX_COMPARE_DEPTH)) -> CompareOut:
    """Hàm, method, class bị thêm, sửa, xoá giữa hai commit và những nơi gọi tới chúng (gồm
    bài test). Tính năng của gói có `impact`. Máy chủ tải mã nguồn từng commit, dựng đồ thị
    trong bộ nhớ rồi xoá ngay; không ghi gì vào DB và không lưu mã nguồn. Đây là ước lượng
    tĩnh, giới hạn kèm trong `limitations`.

    Mỗi workspace chạy tối đa một lượt so sánh một lúc, và nhiều người cùng so một cặp commit
    thì chỉ quét một lần (429 khi hết chỗ)."""
    require_feature(plan, "impact")
    check_depth(plan, depth)
    repo_name, repo_url = scope.repo.name, scope.repo.source_url or ""
    tenant, repo_id = str(scope.tenant_id), str(scope.repo_id)
    source, token = _github_source(session, scope.repo)
    try:
        with make_client() as client:
            base_sha = _to_sha(client, source, base, token)
            head_sha = _to_sha(client, source, head, token)
    except (GitHubSourceError, httpx.HTTPError) as exc:
        raise _github_error(exc) from exc
    key = (tenant, repo_id, base_sha, head_sha, depth, plan.max_files)
    hit = _COMPARE.get(key)
    if hit is not None:
        return CompareOut.model_validate({**hit, "cached": True})
    with _COMPARE.single_flight(key):
        hit = _COMPARE.get(key)  # lượt trùng khoá chạy trước đã xong
        if hit is not None:
            return CompareOut.model_validate({**hit, "cached": True})
        try:
            with _COMPARE.slot(tenant):
                result = compare_github(repo_url, base_sha, head_sha, token, repo_name,
                                        _scan_limits(plan), depth)
        except CompareBusyError:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                "đang có lượt so sánh khác chạy, thử lại sau ít phút") from None
        except RepoTooLargeError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
        except (GitHubSourceError, httpx.HTTPError) as exc:
            raise _github_error(exc) from exc
        payload = to_dict(base_sha, head_sha, result)
        _COMPARE.put(key, payload)
    return CompareOut.model_validate(payload)


ChangeParam = Query(default=None, description="lọc: added, modified, removed")
ChangeLimitParam = Query(default=500, ge=1, le=MAX_SCAN_CHANGES)


@router.get("/{repo_id}/scan-changes")
def scan_changes(scope: ScopeDep, change: list[str] | None = ChangeParam,
                 limit: int = ChangeLimitParam) -> ScanUpdatesOut:
    """Node thêm, sửa, xoá ở lần quét gần nhất so với lần trước, kèm giới hạn của cách so."""
    result = scan_updates(scope, change or SCAN_CHANGE_KINDS, limit)
    return ScanUpdatesOut(summary=result.summary,
                          items=[ScanChangeOut(node_id=i.node_id, change=i.change, kind=i.kind,
                                               name=i.name, path=i.path, line=i.line)
                                 for i in result.items],
                          total=result.total, limitations=result.limitations)


@router.get("/{repo_id}/tree")
def tree(scope: ScopeDep, parent: str = Query(default=ROOT_ID, min_length=1)) -> list[NodeOut]:
    """Con trực tiếp của `parent` (mặc định là gốc repo), kèm cờ `has_children`."""
    return [NodeOut.model_validate(n) for n in children(scope, parent)]


@router.get("/{repo_id}/access")
def get_access(scope: ScopeDep, session: SessionDep, _admin: AdminDep) -> list[RepoAccessOut]:
    rows = session.scalars(select(RepoAccess).where(RepoAccess.tenant_id == scope.tenant_id,
                                                    RepoAccess.repo_id == scope.repo_id)
                           .order_by(RepoAccess.created_at))
    return [RepoAccessOut.model_validate(r) for r in rows]


@router.put("/{repo_id}/access/{user_id}")
def grant_access(user_id: uuid.UUID, body: RepoAccessIn, request: Request, scope: ScopeDep,
                 session: SessionDep, admin: AdminDep, plan: PlanDep) -> RepoAccessOut:
    """Cấp quyền tay (`source = 'manual'`); có hiệu lực khi repo ở chế độ `manual`."""
    require_repo_access(plan)
    if session.get(Membership, (scope.tenant_id, user_id)) is None:
        raise NotFoundError("user")
    row = session.get(RepoAccess, (scope.tenant_id, scope.repo_id, user_id))
    if row is None:
        row = RepoAccess(tenant_id=scope.tenant_id, repo_id=scope.repo_id, user_id=user_id,
                         source="manual", granted_by=admin.user.id)
        session.add(row)
    elif row.source != "manual":
        raise HTTPException(status.HTTP_409_CONFLICT, "quyền này do đồng bộ GitHub quản lý")
    old_role = None if row in session.new else row.role
    row.role = body.role
    if old_role != body.role:
        record(session, "repo.access_granted", tenant_id=scope.tenant_id,
               actor_id=admin.user.id, target_id=user_id,
               details={"repo_id": str(scope.repo_id), "name": scope.repo.name,
                        "role": body.role, "from": old_role}, ip=client_ip(request))
    try:
        session.commit()
    except IntegrityError:
        # Hai request cấp quyền lần đầu cho cùng người cùng lúc: cả hai cùng chèn một dòng.
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "quyền vừa được người khác cập nhật, tải lại rồi thử lại") from None
    return RepoAccessOut.model_validate(row)


@router.delete("/{repo_id}/access/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access(user_id: uuid.UUID, request: Request, scope: ScopeDep, session: SessionDep,
                  admin: AdminDep) -> Response:
    row = session.get(RepoAccess, (scope.tenant_id, scope.repo_id, user_id))
    if row is None or row.source != "manual":
        raise NotFoundError("access")
    record(session, "repo.access_revoked", tenant_id=scope.tenant_id, actor_id=admin.user.id,
           target_id=user_id,
           details={"repo_id": str(scope.repo_id), "name": scope.repo.name, "role": row.role},
           ip=client_ip(request))
    session.delete(row)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

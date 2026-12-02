"""Đi theo cạnh bằng recursive CTE có giới hạn độ sâu."""

from __future__ import annotations

from sqlalchemy import text

from ...tenancy import RepoScope

CALLERS = "callers"  # đi ngược cạnh: ai gọi tới
CALLEES = "callees"  # đi xuôi cạnh: gọi tới ai

# UNION (không phải UNION ALL) loại hàng trùng (id, depth); `depth < :max_depth` chặn vòng
# lặp, nên số hàng tối đa là số node nhân độ sâu.
_WALK = """
WITH RECURSIVE walk(id, depth) AS (
    SELECT s.id, 0 FROM unnest(CAST(:start AS text[])) AS s(id)
    UNION
    SELECT e.{next_col}, w.depth + 1
    FROM edges e JOIN walk w ON e.{join_col} = w.id
    WHERE e.tenant_id = :tenant_id AND e.repo_id = :repo_id
      AND e.kind = ANY(:kinds)
      AND (e.confidence IS NULL OR e.confidence = ANY(:confidence))
      AND w.depth < :max_depth
)
SELECT id, MIN(depth) AS distance FROM walk GROUP BY id
"""
_SQL = {
    CALLERS: text(_WALK.format(next_col="source_id", join_col="target_id")),
    CALLEES: text(_WALK.format(next_col="target_id", join_col="source_id")),
}

# Như _WALK, thêm cạnh thuộc `reverse_kinds` đi theo chiều ngược lại. Dùng cho OVERRIDES:
# đi xuôi lời gọi thì đi từ method của interface sang method ghi đè nó; đi ngược lời gọi
# (impact) thì đi từ method ghi đè lên method của interface, rồi tới nơi gọi interface.
_WALK_WITH_REVERSE = """
WITH RECURSIVE walk(id, depth) AS (
    SELECT s.id, 0 FROM unnest(CAST(:start AS text[])) AS s(id)
    UNION
    SELECT step.next_id, w.depth + 1
    FROM walk w CROSS JOIN LATERAL (
        SELECT e.{next_col} AS next_id FROM edges e
        WHERE e.tenant_id = :tenant_id AND e.repo_id = :repo_id AND e.{join_col} = w.id
          AND e.kind = ANY(:kinds)
          AND (e.confidence IS NULL OR e.confidence = ANY(:confidence))
        UNION ALL
        SELECT e.{join_col} FROM edges e
        WHERE e.tenant_id = :tenant_id AND e.repo_id = :repo_id AND e.{next_col} = w.id
          AND e.kind = ANY(:reverse_kinds)
    ) step
    WHERE w.depth < :max_depth
)
SELECT id, MIN(depth) AS distance FROM walk GROUP BY id
"""
_SQL_WITH_REVERSE = {
    CALLERS: text(_WALK_WITH_REVERSE.format(next_col="source_id", join_col="target_id")),
    CALLEES: text(_WALK_WITH_REVERSE.format(next_col="target_id", join_col="source_id")),
}

_DESCENDANTS = text("""
WITH RECURSIVE sub(id) AS (
    SELECT CAST(:node_id AS text)
    UNION
    SELECT n.id FROM nodes n JOIN sub ON n.parent_id = sub.id
    WHERE n.tenant_id = :tenant_id AND n.repo_id = :repo_id
)
SELECT id FROM sub
""")


_DESCENDANTS_MANY = text("""
WITH RECURSIVE sub(id) AS (
    SELECT s.id FROM unnest(CAST(:ids AS text[])) AS s(id)
    UNION
    SELECT n.id FROM nodes n JOIN sub ON n.parent_id = sub.id
    WHERE n.tenant_id = :tenant_id AND n.repo_id = :repo_id
)
SELECT id FROM sub
""")


def descendants_many(scope: RepoScope, node_ids: list[str]) -> list[str]:
    """Hợp của `descendants` cho nhiều node trong MỘT câu SQL (mảng làm tham số, không dính
    giới hạn số bind parameter). Gọi `descendants` trong vòng lặp thì mỗi node một câu SQL."""
    if not node_ids:
        return []
    rows = scope.session.execute(_DESCENDANTS_MANY, {
        "ids": node_ids, "tenant_id": scope.tenant_id, "repo_id": scope.repo_id})
    return [r[0] for r in rows]


def _has_edges(scope: RepoScope, kinds: list[str]) -> bool:
    """Repo có cạnh thuộc `kinds` không, theo thống kê của lần quét gần nhất (`repos.stats`).
    Không có thống kê thì coi là có, để kết quả không bị thiếu. Dùng để bỏ nhánh đi ngược
    OVERRIDES ở repo không có cạnh này (repo Python): nhánh đó làm truy vấn chậm khoảng gấp
    đôi trên django dù không tìm thấy gì (docs/benchmarks/java-phase1.md)."""
    stats = scope.repo.stats or {}
    edges = stats.get("edges")
    if not isinstance(edges, dict):
        return True
    return any(edges.get(k, 0) for k in kinds)


def walk(scope: RepoScope, start: list[str], direction: str, kinds: list[str],
         confidence: list[str], max_depth: int,
         reverse_kinds: list[str] | None = None) -> dict[str, int]:
    """Trả về {id node: khoảng cách nhỏ nhất tới tập `start`}, gồm cả `start` (0).

    Cạnh thuộc `reverse_kinds` (không lọc theo mức tin cậy) được đi theo chiều ngược với
    `direction`; mỗi bước như vậy cũng tính là một bước khoảng cách."""
    params = {"start": start, "tenant_id": scope.tenant_id, "repo_id": scope.repo_id,
              "kinds": kinds, "confidence": confidence, "max_depth": max_depth}
    if reverse_kinds and _has_edges(scope, reverse_kinds):
        sql = _SQL_WITH_REVERSE[direction]
        params["reverse_kinds"] = reverse_kinds
    else:
        sql = _SQL[direction]
    rows = scope.session.execute(sql, params)
    return {node_id: distance for node_id, distance in rows}


def descendants(scope: RepoScope, node_id: str) -> list[str]:
    """`node_id` và mọi node nằm trong nó (file > class > method...)."""
    rows = scope.session.execute(_DESCENDANTS, {
        "node_id": node_id, "tenant_id": scope.tenant_id, "repo_id": scope.repo_id})
    return [r[0] for r in rows]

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

_DESCENDANTS = text("""
WITH RECURSIVE sub(id) AS (
    SELECT CAST(:node_id AS text)
    UNION
    SELECT n.id FROM nodes n JOIN sub ON n.parent_id = sub.id
    WHERE n.tenant_id = :tenant_id AND n.repo_id = :repo_id
)
SELECT id FROM sub
""")


def walk(scope: RepoScope, start: list[str], direction: str, kinds: list[str],
         confidence: list[str], max_depth: int) -> dict[str, int]:
    """Trả về {id node: khoảng cách nhỏ nhất tới tập `start`}, gồm cả `start` (0)."""
    rows = scope.session.execute(_SQL[direction], {
        "start": start, "tenant_id": scope.tenant_id, "repo_id": scope.repo_id,
        "kinds": kinds, "confidence": confidence, "max_depth": max_depth})
    return {node_id: distance for node_id, distance in rows}


def descendants(scope: RepoScope, node_id: str) -> list[str]:
    """`node_id` và mọi node nằm trong nó (file > class > method...)."""
    rows = scope.session.execute(_DESCENDANTS, {
        "node_id": node_id, "tenant_id": scope.tenant_id, "repo_id": scope.repo_id})
    return [r[0] for r in rows]

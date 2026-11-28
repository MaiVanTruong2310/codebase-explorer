"""Ghi đồ thị của một lần quét vào cơ sở dữ liệu.

Core quét toàn bộ: xóa đồ thị cũ của repo rồi ghi lại, trong giao dịch của caller. Người
đang xem không thấy đồ thị nửa cũ nửa mới vì giao dịch chỉ hiện ra khi commit.
Generation và cập nhật gia tăng làm sau.
"""

from __future__ import annotations

from sqlalchemy import delete, insert, text

from ...store.models import Edge, Node, Ref
from ...tenancy import RepoScope
from ..graph import Graph


def write_graph(scope: RepoScope, graph: Graph) -> None:
    # render_nulls: ghi NULL thay vì bỏ cột, để các dòng có/không có giá trị None vẫn gộp
    # chung một lô INSERT (không có nó, T24 bị tách thành hơn 1.000 lệnh, mất khoảng 22 s).
    session, t, r = scope.session, scope.tenant_id, scope.repo_id
    for model in (Ref, Edge, Node):
        session.execute(delete(model).where(model.tenant_id == t, model.repo_id == r))
    if graph.nodes:
        session.execute(insert(Node).execution_options(render_nulls=True), [
            {"tenant_id": t, "repo_id": r, "id": n.id, "kind": n.kind, "name": n.name,
             "path": n.path, "parent_id": n.parent, "qualname": n.qualname, "line": n.line,
             "end_line": n.end_line, "has_error": n.has_error, "decorators": n.decorators,
             "is_test": n.is_test, "body_hash": n.body_hash}
            for n in graph.nodes])
    if graph.edges:
        session.execute(insert(Edge).execution_options(render_nulls=True), [
            {"tenant_id": t, "repo_id": r, "source_id": e.source, "target_id": e.target,
             "kind": e.kind, "confidence": e.confidence, "lines": e.lines}
            for e in graph.edges])
    if graph.refs:
        session.execute(insert(Ref).execution_options(render_nulls=True), [
            {"tenant_id": t, "repo_id": r, "source_id": f.source, "line": f.line,
             "name": f.name, "via": f.via, "candidates": f.candidates}
            for f in graph.refs])
    # Cập nhật thống kê ngay sau khi nạp: không có nó, truy vấn đầu tiên trên một repo lớn vừa
    # quét dùng thống kê cũ (bảng rỗng) và có thể chọn kế hoạch chậm hơn hàng trăm lần.
    for table in (Node.__tablename__, Edge.__tablename__, Ref.__tablename__):
        session.execute(text(f"ANALYZE {table}"))

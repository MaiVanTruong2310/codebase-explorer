"""Cây thư mục > file > class > hàm, tải theo từng cấp."""

from __future__ import annotations

from sqlalchemy import case, exists, select
from sqlalchemy.orm import aliased

from ...analysis.graph import DIRECTORY, FILE, ROOT_ID
from ...core.errors import NotFoundError
from ...tenancy import RepoScope
from ..models import Node
from .rows import NodeInfo


def get_node(scope: RepoScope, node_id: str) -> NodeInfo:
    node = scope.session.scalar(select(Node).where(Node.tenant_id == scope.tenant_id,
                                                   Node.repo_id == scope.repo_id,
                                                   Node.id == node_id))
    if node is None:
        raise NotFoundError("node")
    return NodeInfo.of(node)


def children(scope: RepoScope, parent_id: str = ROOT_ID) -> list[NodeInfo]:
    """Con trực tiếp của `parent_id`: thư mục trước, rồi file, rồi class/hàm theo dòng."""
    get_node(scope, parent_id)
    child = aliased(Node)
    has_children = exists().where(child.tenant_id == Node.tenant_id,
                                  child.repo_id == Node.repo_id,
                                  child.parent_id == Node.id)
    order = case((Node.kind == DIRECTORY, 0), (Node.kind == FILE, 1), else_=2)
    rows = scope.session.execute(
        select(Node, has_children.label("has_children"))
        .where(Node.tenant_id == scope.tenant_id, Node.repo_id == scope.repo_id,
               Node.parent_id == parent_id)
        # COLLATE "C": so theo byte, không phụ thuộc locale của DB (en_US bỏ qua dấu chấm
        # nên ".github" bị xếp như "github").
        .order_by(order, Node.line, Node.name.collate("C")))
    return [NodeInfo.of(node, flag) for node, flag in rows]

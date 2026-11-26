"""Đường ống phân tích: discover -> (mỗi ngôn ngữ: parsing -> resolve) -> đồ thị.

Ngôn ngữ được đăng ký ở `languages/`: Python và Java.

Core hiện quét toàn bộ một thư mục cục bộ. `incremental/` và `graph_buffer/` làm sau.
"""

from .graph import (
    CALL_KINDS,
    CALLS,
    DIRECTORY,
    DISPATCHES,
    FILE,
    IMPORTS,
    INHERITS,
    MCP,
    MCP_CALLS,
    OVERRIDES,
    PIPELINE_VERSION,
    REFERENCES,
    ROOT_ID,
    USES_FIXTURE,
    Edge,
    Graph,
    Node,
    Ref,
)
from .pipeline import analyze

__all__ = ["CALLS", "CALL_KINDS", "DIRECTORY", "DISPATCHES", "FILE", "IMPORTS", "INHERITS",
           "MCP", "MCP_CALLS", "OVERRIDES", "PIPELINE_VERSION", "REFERENCES", "ROOT_ID",
           "USES_FIXTURE", "Edge", "Graph", "Node", "Ref", "analyze"]

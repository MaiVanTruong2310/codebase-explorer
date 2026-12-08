import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../../api/client";
import type { NodeInfo } from "../../api/types";
import { languageOfPath } from "../../api/languages";
import { ErrorBox, KindBadge, Spinner } from "../../components/common";
import { LanguageDot } from "../../components/ui/LanguageBar";
import { SidebarIcon } from "../../components/Resizer";
import { useExplorer } from "../../state/explorer";
import { ChangeChip, useChangeMap } from "../updates/UpdatesBar";

/** Cây thư mục > file > class > hàm. Mỗi cấp chỉ tải khi được mở. */
export function RepoTree({ repoId, onHide }: { repoId: string; onHide: () => void }) {
  const collapseAll = useExplorer((s) => s.collapseAll);
  return (
    <nav className="tree" aria-label="Cây mã nguồn">
      <div className="pane-head">
        <span>Mã nguồn</span>
        <span className="pane-actions">
          <button className="icon-btn" onClick={collapseAll} title="Thu gọn tất cả" aria-label="Thu gọn tất cả">
            ⊟
          </button>
          <button className="icon-btn" onClick={onHide} title="Ẩn cây (Ctrl+B)" aria-label="Ẩn cây mã nguồn">
            <SidebarIcon side="left" />
          </button>
        </span>
      </div>
      <div className="tree-body">
        <TreeLevel repoId={repoId} parent="." depth={0} />
      </div>
    </nav>
  );
}

function TreeLevel({ repoId, parent, depth }: { repoId: string; parent: string; depth: number }) {
  const { data, error, isLoading } = useQuery({
    queryKey: ["tree", repoId, parent],
    queryFn: () => api.tree(repoId, parent),
  });
  if (isLoading) return <div className="tree-loading"><Spinner /></div>;
  if (error) return <ErrorBox error={error} />;
  if (!data?.length) return depth === 0 ? <p className="muted pad">Repo không có file mã nguồn được hỗ trợ (.py, .java, .ts/.js, .cs, .go).</p> : null;
  // Nhóm con thụt vào một nấc so với cha (CSS .tree-group), có đường dẫn hướng bên trái.
  return (
    <ul role={depth === 0 ? "tree" : "group"} className={depth > 0 ? "tree-group" : undefined}>
      {data.map((node) => (
        <TreeRow key={node.id} repoId={repoId} node={node} depth={depth} />
      ))}
    </ul>
  );
}

function TreeRow({ repoId, node, depth }: { repoId: string; node: NodeInfo; depth: number }) {
  const expanded = useExplorer((s) => s.expanded.has(node.id));
  const selected = useExplorer((s) => s.nodeId === node.id);
  const select = useExplorer((s) => s.select);
  const toggle = useExplorer((s) => s.toggle);
  const rowRef = useRef<HTMLDivElement>(null);
  const canExpand = node.has_children === true;
  const isDef = node.qualname !== null;
  // Nhãn Mới / Đã sửa so với lần quét trước (cùng một truy vấn cho mọi dòng của cây).
  const change = useChangeMap(repoId).get(node.id);
  const lang = node.kind === "file" ? languageOfPath(node.path) : null;

  useEffect(() => {
    if (selected) rowRef.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  return (
    <li role="treeitem" aria-expanded={canExpand ? expanded : undefined} aria-selected={selected}>
      <div ref={rowRef} className={`tree-row${selected ? " selected" : ""}`}>
        <button
          className="caret"
          tabIndex={-1}
          aria-label={expanded ? "Thu gọn" : "Mở"}
          disabled={!canExpand}
          onClick={() => toggle(node.id)}
        >
          {canExpand && <span className={`chev${expanded ? " open" : ""}`} aria-hidden />}
        </button>
        <button
          className="tree-label"
          title={node.id}
          onClick={() => {
            select(node.id);
            if (canExpand && !expanded && !isDef) toggle(node.id);
          }}
        >
          <KindBadge kind={node.kind} open={node.kind === "directory" && expanded} />
          <span className={`tree-name${node.kind === "directory" ? " dir" : ""}`}>{node.name}</span>
          {node.kind === "file" && lang && <LanguageDot color={lang.color} title={lang.name} />}
          {node.has_error && (
            <span className="warn" title="tree-sitter gặp lỗi cú pháp trong file này">
              !
            </span>
          )}
          {change && <ChangeChip change={change} />}
          {isDef && node.line !== null && <span className="tree-line">{node.line}</span>}
        </button>
      </div>
      {canExpand && expanded && <TreeLevel repoId={repoId} parent={node.id} depth={depth + 1} />}
    </li>
  );
}

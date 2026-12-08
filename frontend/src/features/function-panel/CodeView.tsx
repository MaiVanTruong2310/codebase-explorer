import { go } from "@codemirror/lang-go";
import { java } from "@codemirror/lang-java";
import { javascript } from "@codemirror/lang-javascript";
import { python } from "@codemirror/lang-python";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { csharp } from "@codemirror/legacy-modes/mode/clike";
import type { Extension } from "@codemirror/state";
import { tags as t } from "@lezer/highlight";
import { EditorView, basicSetup } from "codemirror";
import { useEffect, useRef } from "react";

/**
 * Màu tô cú pháp lấy từ biến --syn-* (styles/themes.css) nên đổi theo giao diện đang chọn.
 * Không có bảng này, CodeMirror dùng bảng màu dành cho nền sáng và chữ khoá chìm trên nền tối.
 */
const highlightStyle = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.definitionKeyword, t.moduleKeyword, t.operatorKeyword], color: "var(--syn-keyword)" },
  { tag: [t.string, t.special(t.string), t.regexp], color: "var(--syn-string)" },
  { tag: [t.number, t.bool, t.null, t.atom], color: "var(--syn-number)" },
  { tag: [t.comment, t.lineComment, t.blockComment, t.docComment], color: "var(--syn-comment)", fontStyle: "italic" },
  { tag: [t.function(t.variableName), t.function(t.propertyName), t.definition(t.function(t.variableName))], color: "var(--syn-function)" },
  { tag: [t.typeName, t.className, t.namespace], color: "var(--syn-type)" },
  { tag: [t.operator, t.derefOperator], color: "var(--syn-operator)" },
  { tag: [t.self, t.standard(t.variableName)], color: "var(--syn-keyword)" },
]);

const theme = EditorView.theme({
  "&": { backgroundColor: "var(--surface-2)", color: "var(--text)", fontSize: "12.5px", height: "100%" },
  ".cm-gutters": { backgroundColor: "var(--surface-2)", color: "var(--muted)", border: "none" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: "transparent" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": { backgroundColor: "var(--highlight)" },
  ".cm-scroller": { fontFamily: "var(--mono)" },
});

/** Tạo một lần: StreamLanguage là đối tượng ngôn ngữ, không cần dựng lại mỗi lần mở file. */
const csharpLanguage = StreamLanguage.define(csharp);

/**
 * Tô màu cú pháp theo phần mở rộng file, đủ các họ ngôn ngữ backend phân tích được: Python (.py),
 * TypeScript/JavaScript (kèm JSX theo đuôi), Java (.java), Go (.go) và C# (.cs, dùng chế độ clike
 * của @codemirror/legacy-modes vì CodeMirror 6 chưa có gói C# chính thức). Đuôi khác hiện dạng
 * chữ thường thay vì tô sai bằng luật của ngôn ngữ khác.
 */
function languageFor(path: string | undefined): Extension[] {
  const lower = path?.toLowerCase() ?? "";
  if (!path || lower.endsWith(".py")) return [python()];
  const ext = lower.slice(lower.lastIndexOf("."));
  if ([".ts", ".mts", ".cts"].includes(ext)) return [javascript({ typescript: true })];
  if (ext === ".tsx") return [javascript({ typescript: true, jsx: true })];
  if ([".js", ".mjs", ".cjs", ".jsx"].includes(ext)) return [javascript({ jsx: true })];
  if (ext === ".java") return [java()];
  if (ext === ".go") return [go()];
  if (ext === ".cs") return [csharpLanguage];
  return [];
}

/** Code chỉ đọc. `highlight` (dòng trong `text`, tính từ 1) được chọn và cuộn tới. */
export function CodeView({
  text,
  highlight,
  path,
}: {
  text: string;
  highlight?: [number, number];
  /** Đường dẫn file, để chọn luật tô màu cú pháp. */
  path?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [from, to] = highlight ?? [0, 0];

  useEffect(() => {
    if (!ref.current) return;
    const view = new EditorView({
      doc: text,
      extensions: [
        basicSetup,
        ...languageFor(path),
        syntaxHighlighting(highlightStyle),
        theme,
        EditorView.editable.of(false),
      ],
      parent: ref.current,
    });
    const lines = view.state.doc.lines;
    if (from >= 1 && from <= lines) {
      const start = view.state.doc.line(from).from;
      const end = view.state.doc.line(Math.min(Math.max(to, from), lines)).to;
      view.dispatch({
        selection: { anchor: start, head: end },
        effects: EditorView.scrollIntoView(start, { y: "start", yMargin: 24 }),
      });
    }
    return () => view.destroy();
  }, [text, from, to, path]);

  return <div ref={ref} className="code" />;
}

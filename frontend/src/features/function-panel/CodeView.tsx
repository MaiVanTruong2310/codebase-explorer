import { python } from "@codemirror/lang-python";
import { EditorView, basicSetup } from "codemirror";
import { useEffect, useRef } from "react";

const theme = EditorView.theme({
  "&": { backgroundColor: "var(--surface-2)", color: "var(--text)", fontSize: "12.5px", height: "100%" },
  ".cm-gutters": { backgroundColor: "var(--surface-2)", color: "var(--muted)", border: "none" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: "transparent" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": { backgroundColor: "var(--highlight)" },
  ".cm-scroller": { fontFamily: "var(--mono)" },
});

/** Code chỉ đọc. `highlight` (dòng trong `text`, tính từ 1) được chọn và cuộn tới. */
export function CodeView({ text, highlight }: { text: string; highlight?: [number, number] }) {
  const ref = useRef<HTMLDivElement>(null);
  const [from, to] = highlight ?? [0, 0];

  useEffect(() => {
    if (!ref.current) return;
    const view = new EditorView({
      doc: text,
      extensions: [basicSetup, python(), theme, EditorView.editable.of(false)],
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
  }, [text, from, to]);

  return <div ref={ref} className="code" />;
}

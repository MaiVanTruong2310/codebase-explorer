import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { api } from "../api/client";
import { KindBadge, displayName, mcpLabel } from "./common";

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

/** Tìm file, class, hàm trong repo. Phím tắt: "/" hoặc Ctrl+K. */
export function SearchBox({ repoId, onPick }: { repoId: string; onPick: (nodeId: string) => void }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const q = useDebounced(text.trim(), 150);

  const { data, isFetching } = useQuery({
    queryKey: ["search", repoId, q],
    queryFn: () => api.search(repoId, q, 20),
    enabled: q.length > 0,
    placeholderData: (prev) => prev,
  });
  const results = q ? (data ?? []) : [];

  useEffect(() => setActive(0), [q]);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      const typing = e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
      if ((e.key === "/" && !typing) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) {
        e.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const pick = (id: string) => {
    onPick(id);
    setOpen(false);
    inputRef.current?.blur();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => Math.min(a + 1, results.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter" && results[active]) {
      e.preventDefault();
      pick(results[active].id);
    } else if (e.key === "Escape") {
      setOpen(false);
      inputRef.current?.blur();
    }
  };

  const showList = open && q.length > 0;
  return (
    <div className="search">
      <input
        ref={inputRef}
        type="search"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-activedescendant={showList && results[active] ? `${listId}-${active}` : undefined}
        aria-label="Tìm file, class, hàm"
        placeholder="Tìm file, class, hàm…"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKeyDown}
      />
      {!text && (
        <kbd className="search-kbd" aria-hidden>
          /
        </kbd>
      )}
      {showList && (
        <ul className="search-results" id={listId} role="listbox">
          {results.length === 0 ? (
            <li className="search-empty">{isFetching ? "Đang tìm…" : "Không tìm thấy."}</li>
          ) : (
            results.map((n, i) => (
              <li
                key={n.id}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className={i === active ? "active" : undefined}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(n.id);
                }}
                onMouseEnter={() => setActive(i)}
              >
                <KindBadge kind={n.kind} />
                <span className="search-name">{mcpLabel(n.id) ?? displayName(n)}</span>
                <span className="search-path">{n.path}</span>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

import { useId, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";

export interface TabItem {
  id: string;
  label: ReactNode;
  badge?: ReactNode;
  disabled?: boolean;
  content: ReactNode;
}

export interface TabsProps {
  items: TabItem[];
  value?: string;
  defaultValue?: string;
  onValueChange?: (id: string) => void;
  ariaLabel: string;
  variant?: "pill" | "underline";
  className?: string;
}

/** Component Tabs chuẩn WAI-ARIA hỗ trợ điều hướng bàn phím ArrowLeft/ArrowRight/Home/End. */
export function Tabs({
  items,
  value,
  defaultValue,
  onValueChange,
  ariaLabel,
  variant = "pill",
  className = "",
}: TabsProps) {
  const baseId = useId();
  const firstEnabled = items.find((item) => !item.disabled)?.id ?? items[0]?.id ?? "";
  const [internalValue, setInternalValue] = useState(defaultValue ?? firstEnabled);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const activeId = value !== undefined ? value : internalValue;

  function selectTab(nextId: string) {
    if (value === undefined) {
      setInternalValue(nextId);
    }
    onValueChange?.(nextId);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const enabledItems = items.filter((item) => !item.disabled);
    if (enabledItems.length === 0) return;

    const currentIndex = enabledItems.findIndex((item) => item.id === activeId);
    let nextIndex = currentIndex;

    if (event.key === "ArrowRight") {
      nextIndex = currentIndex < 0 ? 0 : (currentIndex + 1) % enabledItems.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex =
        currentIndex < 0
          ? enabledItems.length - 1
          : (currentIndex - 1 + enabledItems.length) % enabledItems.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = enabledItems.length - 1;
    } else {
      return;
    }

    event.preventDefault();
    const target = enabledItems[nextIndex];
    if (target) {
      selectTab(target.id);
      tabRefs.current[target.id]?.focus();
    }
  }

  return (
    <div className={`ce-tabs ${className}`.trim()}>
      <div
        role="tablist"
        aria-label={ariaLabel}
        className={`ce-tabs-list ce-tabs-list--${variant}`}
        onKeyDown={handleKeyDown}
      >
        {items.map((item) => {
          const isActive = item.id === activeId;
          const tabId = `${baseId}-tab-${item.id}`;
          const panelId = `${baseId}-panel-${item.id}`;
          return (
            <button
              key={item.id}
              ref={(el) => {
                tabRefs.current[item.id] = el;
              }}
              id={tabId}
              type="button"
              role="tab"
              aria-selected={isActive}
              aria-controls={panelId}
              tabIndex={isActive ? 0 : -1}
              disabled={item.disabled}
              className="ce-tab"
              onClick={() => selectTab(item.id)}
            >
              <span>{item.label}</span>
              {item.badge}
            </button>
          );
        })}
      </div>

      {items.map((item) => {
        const isActive = item.id === activeId;
        const tabId = `${baseId}-tab-${item.id}`;
        const panelId = `${baseId}-panel-${item.id}`;
        return (
          <div
            key={item.id}
            id={panelId}
            role="tabpanel"
            aria-labelledby={tabId}
            hidden={!isActive}
            tabIndex={0}
            className="ce-tab-panel"
          >
            {isActive ? item.content : null}
          </div>
        );
      })}
    </div>
  );
}

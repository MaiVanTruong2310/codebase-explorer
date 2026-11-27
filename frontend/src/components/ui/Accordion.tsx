import { useId, useState } from "react";
import type { ReactNode } from "react";
import { ChevronDownIcon } from "./Icons";

export interface AccordionItem {
  id: string;
  title: ReactNode;
  content: ReactNode;
  defaultOpen?: boolean;
}

export interface AccordionProps {
  items: AccordionItem[];
  allowMultiple?: boolean;
  className?: string;
}

/** Danh sách đóng/mở nội dung (FAQ, ghi chú kỹ thuật) chuẩn WAI-ARIA. */
export function Accordion({ items, allowMultiple = true, className = "" }: AccordionProps) {
  const baseId = useId();
  const [openIds, setOpenIds] = useState<string[]>(() =>
    items.filter((item) => item.defaultOpen).map((item) => item.id),
  );

  function toggleItem(id: string) {
    setOpenIds((prev) => {
      const isOpen = prev.includes(id);
      if (isOpen) {
        return prev.filter((item) => item !== id);
      }
      return allowMultiple ? [...prev, id] : [id];
    });
  }

  return (
    <div className={`ce-accordion ${className}`.trim()}>
      {items.map((item) => {
        const isOpen = openIds.includes(item.id);
        const triggerId = `${baseId}-trigger-${item.id}`;
        const panelId = `${baseId}-panel-${item.id}`;

        return (
          <div key={item.id} className="ce-accordion-item">
            <h3 className="ce-accordion-heading">
              <button
                id={triggerId}
                type="button"
                aria-expanded={isOpen}
                aria-controls={panelId}
                className="ce-accordion-trigger"
                onClick={() => toggleItem(item.id)}
              >
                <span>{item.title}</span>
                <ChevronDownIcon size={18} className="ce-accordion-chevron" />
              </button>
            </h3>
            <div
              id={panelId}
              role="region"
              aria-labelledby={triggerId}
              hidden={!isOpen}
              className="ce-accordion-panel"
            >
              {item.content}
            </div>
          </div>
        );
      })}
    </div>
  );
}

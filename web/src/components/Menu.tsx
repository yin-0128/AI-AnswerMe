import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon, type IconName } from "./Icon";

export interface MenuItem {
  label: string;
  icon?: IconName;
  checked?: boolean;
  danger?: boolean;
  separate?: boolean; // a line above it
  onSelect: () => void;
}

interface Props {
  label: string; // for screen readers
  className: string;
  items: MenuItem[];
  note?: string;
  children: ReactNode;
}

const GAP = 6;

/** A button that opens a small menu, usable with the arrow keys. */
export function Menu({ label, className, items, note, children }: Props) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open || !menu.current || !button.current) return;
    const at = button.current.getBoundingClientRect();
    const { offsetWidth: width, offsetHeight: height } = menu.current;
    const below = at.bottom + GAP + height <= innerHeight - 8;
    menu.current.style.left = `${Math.max(8, Math.min(at.left, innerWidth - width - 8))}px`;
    menu.current.style.top = `${below ? at.bottom + GAP : Math.max(8, at.top - height - GAP)}px`;
    menu.current.querySelector("button")?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      const target = event.target as Node;
      if (!menu.current?.contains(target) && !button.current?.contains(target)) setOpen(false);
    };
    const close = () => setOpen(false);
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", close);
    };
  }, [open]);

  const closeAndReturn = () => {
    setOpen(false);
    button.current?.focus();
  };

  const onKeyDown = (event: React.KeyboardEvent) => {
    const entries = [...menu.current!.querySelectorAll("button")];
    const index = entries.indexOf(document.activeElement as HTMLButtonElement);
    const move = { ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: -1 }[event.key];
    if (move !== undefined) {
      event.preventDefault();
      entries.at(move % entries.length)?.focus();
    } else if (event.key === "Escape") {
      event.stopPropagation();
      closeAndReturn();
    } else if (event.key === "Tab") setOpen(false);
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className={className}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {children}
      </button>
      {open &&
        createPortal(
          <div ref={menu} className="menu" role="menu" aria-label={label} onKeyDown={onKeyDown}>
            {items.map((item) => (
              <button
                key={item.label}
                type="button"
                role={item.checked === undefined ? "menuitem" : "menuitemradio"}
                aria-checked={item.checked}
                className={item.danger ? "danger" : item.separate ? "separate" : undefined}
                onClick={() => {
                  closeAndReturn();
                  item.onSelect();
                }}
              >
                {item.icon && <Icon name={item.icon} />}
                <span>{item.label}</span>
                {item.checked && <Icon name="check" />}
              </button>
            ))}
            {note && <p>{note}</p>}
          </div>,
          document.body,
        )}
    </>
  );
}

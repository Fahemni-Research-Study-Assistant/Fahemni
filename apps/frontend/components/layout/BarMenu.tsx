"use client";

import { useEffect, useEffectEvent, useRef, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";

/** A button in the top bar with a panel under it. The panel is hidden, not removed, so an import continues. */
export default function BarMenu({ label, icon, open, onToggle, children }: {
  label: string;
  icon: ReactNode;
  open: boolean;
  onToggle: (open: boolean) => void;
  children: ReactNode;
}) {
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useEffectEvent(() => onToggle(false));

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) close();
    }
    function onKeyDown(event: KeyboardEvent) {
      // Escape in a confirmation closes only that confirmation.
      if (event.key !== "Escape" || (event.target as Element).closest?.("dialog")) return;
      if (root.current?.contains(document.activeElement)) button.current?.focus();
      close();
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={root} className="fa-bar-menu">
      <button ref={button} type="button" className="fa-bar-button" aria-expanded={open} onClick={() => onToggle(!open)}>
        {icon}
        {label}
        <ChevronDown size={14} aria-hidden="true" className={open ? "rotate-180" : ""} />
      </button>
      <div hidden={!open} className="fa-bar-panel">{children}</div>
    </div>
  );
}

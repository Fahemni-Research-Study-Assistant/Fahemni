"use client";

import { useId, useRef, useState, type KeyboardEvent } from "react";
import { Check, ChevronDown } from "lucide-react";

export type SectionOption = { value: string; title: string; page?: number };

type Props = {
  label: string;
  options: SectionOption[];
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
};

/** "2. Methods" is a main section (0), "2.1. Data" is inside it (1), "2.1.3 Birds" is 2. */
export function sectionDepth(title: string): number {
  const number = /^\d+(?:\.\d+)*/.exec(title)?.[0] ?? "";
  return Math.min(number.split(".").length - 1, 2);
}

/** A list of the paper's sections, with subsections indented and page numbers on the right. */
export default function SectionPicker({ label, options, value, disabled, onChange }: Props) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const selected = Math.max(0, options.findIndex(option => option.value === value));

  function close() {
    setOpen(false);
    button.current?.focus();
  }

  function choose(index: number) {
    onChange(options[index].value);
    close();
  }

  function move(index: number) {
    const next = Math.min(Math.max(index, 0), options.length - 1);
    setActive(next);
    document.getElementById(`${id}-${next}`)?.scrollIntoView({ block: "nearest" });
  }

  function onKeyDown(event: KeyboardEvent) {
    const actions: Record<string, () => void> = {
      ArrowDown: () => move(active + 1),
      ArrowUp: () => move(active - 1),
      Home: () => move(0),
      End: () => move(options.length - 1),
      Enter: () => choose(active),
      " ": () => choose(active),
      Escape: close,
    };
    if (!actions[event.key]) return;
    event.preventDefault();
    actions[event.key]();
  }

  return (
    <div onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}>
      <span id={`${id}-label`} className="mb-1 block font-medium">{label}</span>
      <button ref={button} type="button" disabled={disabled} aria-haspopup="listbox" aria-expanded={open}
        aria-labelledby={`${id}-label ${id}-value`} onClick={() => { setActive(selected); setOpen(!open); }}
        className="flex w-full items-center gap-2 rounded-xl border border-[#d8cde8] bg-white px-3 py-2.5 text-left hover:border-[#665185] disabled:opacity-50">
        <span id={`${id}-value`} className="min-w-0 flex-1 truncate">{options[selected].title}</span>
        <ChevronDown aria-hidden="true" className={`h-4 w-4 shrink-0 text-[#665185] ${open ? "rotate-180" : ""}`} />
      </button>
      {open && !disabled && (
        <ul role="listbox" tabIndex={-1} aria-labelledby={`${id}-label`} aria-activedescendant={`${id}-${active}`}
          ref={list => {
            if (!list || list.contains(document.activeElement)) return;
            list.focus({ preventScroll: true });
            const row = list.children[selected] as HTMLElement;
            list.scrollTop = row.offsetTop - list.offsetTop - list.clientHeight / 2;
          }}
          onKeyDown={onKeyDown}
          // The coloured row already shows where the keyboard is.
          style={{ outline: "none", scrollbarWidth: "thin", scrollbarColor: "#c9bbdf transparent" }}
          className="mt-1 max-h-72 overflow-y-auto rounded-xl border border-[#d8cde8] bg-white p-1 shadow-lg">
          {options.map((option, index) => {
            const depth = sectionDepth(option.title);
            return (
              <li key={option.value} id={`${id}-${index}`} role="option" aria-selected={index === selected}
                onClick={() => choose(index)} onMouseMove={() => setActive(index)}
                style={{ paddingLeft: 12 + depth * 18 }}
                className={`flex cursor-pointer items-center gap-2 rounded-lg py-2 pr-3 ${index === active ? "bg-[#f0eaf8]" : ""} ${depth ? "fa-muted" : "font-medium"}`}>
                <span className="min-w-0 flex-1">{option.title}</span>
                {index === selected && <Check aria-hidden="true" className="h-4 w-4 shrink-0 text-[#665185]" />}
                {option.page !== undefined && <span className="fa-muted shrink-0 text-xs font-normal">p. {option.page}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

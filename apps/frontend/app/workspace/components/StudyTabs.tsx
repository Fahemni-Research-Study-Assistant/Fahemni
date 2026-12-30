"use client";

import type { KeyboardEvent, ReactNode } from "react";
import { BookMarked, Headphones, MessageCircle, Network, NotebookPen } from "lucide-react";

const TABS = [
  { id: "chat", label: "Chat", icon: MessageCircle },
  { id: "notes", label: "Notes", icon: NotebookPen },
  { id: "terms", label: "Terms", icon: BookMarked },
  { id: "concepts", label: "Concepts", icon: Network },
  { id: "audio", label: "Audio", icon: Headphones },
] as const;

export type StudyTab = (typeof TABS)[number]["id"];

/** One feature at a time. The others are hidden, not removed, so their work (and a podcast) continues. */
export default function StudyTabs({ tab, onTab, counts, panels }: {
  tab: StudyTab;
  onTab: (tab: StudyTab) => void;
  counts: Partial<Record<StudyTab, number>>;
  panels: Record<StudyTab, ReactNode>;
}) {
  function onKeyDown(event: KeyboardEvent) {
    const now = TABS.findIndex(({ id }) => id === tab);
    const next = { ArrowRight: now + 1, ArrowLeft: now - 1, Home: 0, End: TABS.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const { id } = TABS[(next + TABS.length) % TABS.length];
    onTab(id);
    document.getElementById(`tab-${id}`)?.focus();
  }

  return (
    <>
      <div role="tablist" aria-label="Study tools" className="fa-study-assistant-header" onKeyDown={onKeyDown}>
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} id={`tab-${id}`} type="button" role="tab" aria-selected={id === tab} aria-controls={`panel-${id}`}
            tabIndex={id === tab ? 0 : -1} className="fa-study-tab" onClick={() => onTab(id)}>
            <span className="relative">
              <Icon size={19} strokeWidth={1.7} aria-hidden="true" />
              {!!counts[id] && <span className="fa-study-tab-count">{counts[id]}</span>}
            </span>
            {label}
          </button>
        ))}
      </div>
      <div className="fa-study-assistant-body">
        {TABS.map(({ id }) => (
          <div key={id} id={`panel-${id}`} role="tabpanel" aria-labelledby={`tab-${id}`} tabIndex={0} hidden={id !== tab} className="fa-study-tabpanel">
            {panels[id]}
          </div>
        ))}
      </div>
    </>
  );
}

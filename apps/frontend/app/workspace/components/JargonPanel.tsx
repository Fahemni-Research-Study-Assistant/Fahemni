"use client";

import { useState } from "react";
import { ArrowUp, BookMarked, X } from "lucide-react";

import type { Jargon } from "../useJargon";

/** The difficult words of the paper: found by the AI, typed, or selected in the PDF. */
export default function JargonPanel({ paperId, jargon }: { paperId: string | null; jargon: Jargon }) {
  const [term, setTerm] = useState("");
  const { entries, working, error, notice } = jargon;

  async function explainTyped() {
    const typed = term.trim();
    if (typed && await jargon.explain(typed)) setTerm("");
  }

  return (
    <section id="jargon-card" className="fa-study-card min-w-0" aria-labelledby="jargon-heading">
      <div className="flex items-center gap-2">
        <BookMarked size={19} className="text-[#94664c]" aria-hidden="true" />
        <h3 id="jargon-heading" className="fa-heading flex-1 text-lg">Jargon</h3>
        {entries.length > 0 && <span className="fa-study-count">{entries.length}</span>}
      </div>
      <p className="fa-muted mt-2 text-xs leading-5">
        {paperId
          ? "Difficult terms in simple words. You can also select a term in the PDF and choose “Explain term”."
          : "Open a paper to get its difficult terms explained in simple words."}
      </p>

      {paperId && (
        <>
          <button type="button" disabled={working !== null} onClick={() => void jargon.explain(null)}
            className="mt-3 w-full rounded-xl bg-[#665185] px-3 py-2.5 text-sm font-semibold text-white hover:bg-[#54416f] disabled:bg-[#d8cde8]">
            {entries.length > 0 ? "Find more key terms" : "Find key terms"}
          </button>

          <div className="relative mt-2">
            <input type="text" dir="auto" aria-label="Term to explain" placeholder="Or type a term…" value={term} maxLength={100}
              className="block w-full min-w-0 rounded-full border border-[#d8cde8] bg-white py-2 pl-4 pr-12 text-sm text-gray-900"
              onChange={(event) => setTerm(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
                event.preventDefault();
                void explainTyped();
              }} />
            <button type="button" aria-label="Explain this term" title="Explain this term" disabled={working !== null || !term.trim()}
              onClick={() => void explainTyped()}
              className="absolute right-1 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full bg-[#665185] text-white hover:bg-[#54416f] disabled:bg-[#d8cde8]">
              <ArrowUp size={16} strokeWidth={2.4} aria-hidden="true" />
            </button>
          </div>
        </>
      )}

      {working && (
        <p role="status" className="fa-muted mt-3 flex items-center gap-3 text-sm">
          <span className="min-w-0 animate-pulse break-words">
            {working.term === null ? "Finding the key terms… this takes about a minute." : `Explaining “${working.term}”…`}
          </span>
          <button type="button" className="text-xs text-[#665185] underline" onClick={jargon.cancel}>Cancel</button>
        </p>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-red-800">{error}</p>}
      {notice && <p role="status" className="fa-muted mt-3 text-sm">{notice}</p>}

      {entries.length > 0 && (
        <ul aria-label="Explained terms" className="mt-3 max-h-[420px] space-y-2 overflow-y-auto pr-1"
          style={{ scrollbarWidth: "thin", scrollbarColor: "#c9bbdf transparent" }}>
          {entries.map((entry) => (
            <li key={entry.id} className="rounded-xl border border-[#d8cde8] bg-white px-3 py-2.5">
              <div className="flex items-start gap-2">
                <p dir="auto" className="min-w-0 flex-1 break-words text-sm font-semibold text-[#665185]">{entry.term}</p>
                <button type="button" aria-label={`Remove ${entry.term}`} title="Remove" onClick={() => void jargon.remove(entry.id)}
                  className="rounded-full p-1 text-[#8b7ca5] hover:bg-[#efe9f7] hover:text-[#54416f]">
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
              <p dir="auto" className="mt-1 break-words text-sm leading-6">{entry.definition}</p>
              {entry.quote ? (
                <details className="mt-1 text-xs">
                  <summary className="cursor-pointer font-medium text-[#665185]">
                    {entry.origin === "paper" ? "From" : "General explanation, used on"} page {entry.pageNumber}
                  </summary>
                  <p className="fa-muted mt-1 break-words">{entry.quote}</p>
                </details>
              ) : (
                <p className="fa-muted mt-1 text-xs">
                  {entry.pageNumber ? `General explanation, used on page ${entry.pageNumber}` : "General explanation, not in this paper"}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

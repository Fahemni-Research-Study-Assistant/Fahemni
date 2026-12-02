
"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import PDFReader, {
  type StudyNote,
} from "./components/PDFReader";

const MIN_PANEL_WIDTH = 280;
const MAX_PANEL_WIDTH = 560;
const INITIAL_PANEL_WIDTH = 380;

export default function WorkspacePage() {
  const [paperId, setPaperId] = useState<string | null>(null);
  const [notes, setNotes] = useState<StudyNote[]>([]);
  const [panelWidth, setPanelWidth] = useState(INITIAL_PANEL_WIDTH);
  const [isDragging, setIsDragging] = useState(false);

  const workspaceRef = useRef<HTMLElement>(null);

  function handleSaveNote(note: StudyNote) {
    setNotes((previous) => [note, ...previous]);
  }

  function handleClearNotes() {
    setNotes([]);
  }

  function handleDividerPointerDown(
    event: React.PointerEvent<HTMLDivElement>
  ) {
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    setIsDragging(true);
  }

  function handleDividerPointerMove(
    event: React.PointerEvent<HTMLDivElement>
  ) {
    if (!isDragging || !workspaceRef.current) return;

    const workspaceRect =
      workspaceRef.current.getBoundingClientRect();

    const availableWidth = workspaceRect.right - event.clientX;

    setPanelWidth(
      Math.min(
        MAX_PANEL_WIDTH,
        Math.max(MIN_PANEL_WIDTH, availableWidth)
      )
    );
  }

  function handleDividerPointerUp(
    event: React.PointerEvent<HTMLDivElement>
  ) {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }

    setIsDragging(false);
  }

  function handleDividerKeyDown(
    event: React.KeyboardEvent<HTMLDivElement>
  ) {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setPanelWidth((previous) =>
        Math.min(MAX_PANEL_WIDTH, previous + 20)
      );
    }

    if (event.key === "ArrowRight") {
      event.preventDefault();
      setPanelWidth((previous) =>
        Math.max(MIN_PANEL_WIDTH, previous - 20)
      );
    }
  }

  return (
    <main className="min-h-screen bg-[#11121a] text-[#eeeaf4]">
      {/* Navigation */}
      <header className="sticky top-0 z-20 flex h-[68px] items-center justify-between border-b border-white/[0.07] bg-[#171722]/95 px-5 backdrop-blur-sm md:px-8">
        <div className="flex items-center gap-4">
          <Link href="/" className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-500/15 text-lg font-bold text-violet-300">
              F
            </div>

            <span className="text-lg font-semibold tracking-wide">
              Fahemni
            </span>
          </Link>

          <div className="hidden h-6 w-px bg-white/10 sm:block" />

          <span className="hidden text-sm text-slate-400 sm:block">
            Study Workspace
          </span>
        </div>

        <div className="flex items-center gap-3">
          <Link
            href="/collections"
            className="rounded-lg border border-violet-400/30 bg-violet-500/10 px-3 py-2 text-xs font-medium text-violet-300 transition-colors hover:bg-violet-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300"
          >
            Open Collections
          </Link>
          <div className="hidden items-center gap-2 rounded-full sm:flex border border-white/[0.08] bg-white/[0.03] px-3 py-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            <span className="text-xs text-slate-300">
              Research Workspace
            </span>
          </div>
        </div>
      </header>

      {/* Workspace Introduction */}
      <div className="px-5 pb-2 pt-6 md:px-8">
        <p className="text-xs font-medium uppercase tracking-[0.2em] text-violet-300/80">
          Your research space
        </p>

        <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">
              Study Workspace
            </h1>

            <p className="mt-1 text-sm text-slate-400">
              Read, organize, and understand your research papers.
            </p>
          </div>

          <span className="text-xs text-slate-500">
            PDF Study Assistant
          </span>
        </div>
      </div>

      {/* Main Workspace */}
      <section
        ref={workspaceRef}
        className={`flex min-h-[calc(100vh-170px)] flex-col gap-3 px-5 pb-6 pt-4 md:px-8 lg:flex-row ${
          isDragging ? "select-none" : ""
        }`}
      >
        {/* PDF Reader */}
        <div className="flex h-[max(550px,calc(100dvh-210px))] min-h-[550px] min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-white/[0.08] bg-[#1b1b27] shadow-[0_12px_40px_rgba(0,0,0,0.15)]">
          <PDFReader
            onSaveNote={handleSaveNote}
            onClearNotes={handleClearNotes}
            paperId={paperId}
            onPaperChange={setPaperId}
          />
        </div>

        {/* Resizable Divider */}
        <div
          role="separator"
          aria-label="Resize PDF reader and AI panel"
          aria-orientation="vertical"
          aria-valuemin={MIN_PANEL_WIDTH}
          aria-valuemax={MAX_PANEL_WIDTH}
          aria-valuenow={panelWidth}
          tabIndex={0}
          onPointerDown={handleDividerPointerDown}
          onPointerMove={handleDividerPointerMove}
          onPointerUp={handleDividerPointerUp}
          onPointerCancel={handleDividerPointerUp}
          onKeyDown={handleDividerKeyDown}
          className={`hidden w-2 shrink-0 cursor-col-resize items-center justify-center rounded-full transition-colors lg:flex ${
            isDragging
              ? "bg-violet-500"
              : "bg-transparent hover:bg-violet-500/40"
          }`}
          title="Drag to resize the AI panel"
        >
          <div className="h-12 w-1 rounded-full bg-slate-600 transition-colors hover:bg-violet-300" />
        </div>

        {/* AI Study Panel */}
        <aside
          style={{ width: `min(100%, ${panelWidth}px)` }}
          className="flex min-h-[550px] w-full shrink-0 flex-col overflow-hidden rounded-2xl border border-white/[0.08] bg-[#1b1b27] shadow-[0_12px_40px_rgba(0,0,0,0.15)] lg:w-auto"
        >
          {/* Panel Header */}
          <div className="border-b border-white/[0.07] px-5 py-5">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-violet-400/15 bg-violet-400/10 text-violet-300">
                ✦
              </div>

              <div>
                <h2 className="font-semibold text-white">
                  AI Study Assistant
                </h2>

                <p className="mt-1 text-xs text-slate-400">
                  Your research companion
                </p>

                {paperId && (
                  <p className="mt-1 break-all text-xs text-slate-400">
                    Paper ID: {paperId}
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-1 flex-col gap-4 overflow-y-auto p-4">
            {/* Notes */}
            <div className="rounded-xl border border-white/[0.07] bg-[#222230] p-4">
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-[#f0eaf7]">
                    Notes
                  </h3>

                  <p className="mt-1 text-xs text-slate-500">
                    Your saved highlights
                  </p>
                </div>

                <span className="rounded-lg border border-violet-400/15 bg-violet-400/10 px-2.5 py-1 text-xs font-medium text-violet-300">
                  {notes.length}
                </span>
              </div>

              {notes.length === 0 ? (
                <div className="rounded-lg border border-dashed border-white/10 px-3 py-6 text-center">
                  <p className="text-sm text-slate-400">
                    No notes yet
                  </p>

                  <p className="mt-1 text-xs text-slate-500">
                    Select text in your PDF and click Save Note.
                  </p>
                </div>
              ) : (
                <div className="max-h-[350px] space-y-3 overflow-y-auto">
                  {notes.map((note) => (
                    <div
                      key={note.id}
                      className="rounded-lg border border-white/[0.07] bg-[#191923] p-3"
                    >
                      <p className="whitespace-pre-wrap text-sm leading-6 text-slate-200">
                        {note.text}
                      </p>

                      <div className="mt-3 flex items-center justify-between border-t border-white/[0.06] pt-2 text-xs text-slate-500">
                        <span>Page {note.pageNumber}</span>
                        <span>{note.createdAt}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Jargon */}
            <div className="rounded-xl border border-white/[0.07] bg-[#222230] p-4">
              <div className="flex items-center gap-2">
                <span className="text-sm text-amber-300">
                  ◇
                </span>

                <h3 className="text-sm font-semibold text-[#f0eaf7]">
                  Jargon
                </h3>
              </div>

              <p className="mt-2 text-xs leading-5 text-slate-400">
                Important terminology from your research paper
                will appear here.
              </p>

              <p className="mt-3 text-[11px] text-slate-600">
                Waiting for AI integration
              </p>
            </div>

            {/* Concepts */}
            <div className="rounded-xl border border-white/[0.07] bg-[#222230] p-4">
              <div className="flex items-center gap-2">
                <span className="text-sm text-violet-300">
                  ✧
                </span>

                <h3 className="text-sm font-semibold text-[#f0eaf7]">
                  Concepts
                </h3>
              </div>

              <p className="mt-2 text-xs leading-5 text-slate-400">
                Key ideas and concepts extracted from your
                document will appear here.
              </p>

              <p className="mt-3 text-[11px] text-slate-600">
                Waiting for AI integration
              </p>
            </div>
          </div>
        </aside>
      </section>
    </main>
  );
}

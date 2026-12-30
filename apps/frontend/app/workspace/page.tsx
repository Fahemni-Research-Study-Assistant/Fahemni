"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { BookOpen, Layers, NotebookPen, Network, PanelRightClose, PanelRightOpen } from "lucide-react";
import PDFReader, {
  type StudyNote,
} from "./components/PDFReader";
import ConceptsPanel from "./components/ConceptsPanel";
import AudioPanel from "./components/AudioPanel";
import FolderImport from "../../components/FolderImport";
import RemoteImport from "./components/RemoteImport";
import StudyChat from "./components/StudyChat";
import JargonPanel from "./components/JargonPanel";
import useJargon from "./useJargon";
import type { AudioSelection } from "./audioSelection";

import PaperLibrary from "./components/PaperLibrary";
import { forgetLastPaper, lastPaper, rememberPaper } from "./lastPaper";
import { paperName } from "./papersApi";
import { createNote, listNotes, type NoteDraft } from "./notesApi";

const MIN_PANEL_WIDTH = 280;
const MAX_PANEL_WIDTH = 560;
const INITIAL_PANEL_WIDTH = 346;

export default function WorkspacePage() {
  const [paperId, setPaperId] = useState<string | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [notes, setNotes] = useState<StudyNote[]>([]);
  const [panelWidth, setPanelWidth] = useState(INITIAL_PANEL_WIDTH);
  const [isDragging, setIsDragging] = useState(false);
  const [panelCollapsed, setPanelCollapsed] = useState(false);
  const panelToggleLabel = panelCollapsed ? "Expand study panel" : "Shrink study panel";

  const workspaceRef = useRef<HTMLElement>(null);

  const activePaper = useRef<string | null>(null);
  const loadController = useRef<AbortController | null>(null);
  const [loadingNotes, setLoadingNotes] = useState(false);
  const [notesError, setNotesError] = useState("");
  const [audioSelection, setAudioSelection] =
  useState<AudioSelection | null>(null);
  const jargon = useJargon();
  const [saved, setSaved] = useState<{ id: string; name: string } | null>(null);
  const [libraryOpen, setLibraryOpen] = useState(false);
  // A new key empties the reader.
  const [readerKey, setReaderKey] = useState(0);

  useEffect(() => () => loadController.current?.abort(), []);

  // After a refresh, or coming back from another page, continue with the same paper.
  useEffect(() => {
    const controller = new AbortController();
    async function reopen() {
      const id = lastPaper();
      let name: string | null = null;
      try {
        name = id && await paperName(id, controller.signal);
        // Not a paper of this account, for example after somebody else signed in.
        if (id && !name && !controller.signal.aborted) forgetLastPaper();
      } catch {
        // My papers opens below and says what is wrong.
      }
      if (controller.signal.aborted || activePaper.current) return;
      if (id && name) setSaved({ id, name });
      else setLibraryOpen(true);
    }
    void reopen();
    return () => controller.abort();
  }, []);

  async function loadSavedNotes(id: string) {
    loadController.current?.abort();
    const controller = new AbortController();
    loadController.current = controller;
    setLoadingNotes(true);
    setNotesError("");
    try {
      const saved = await listNotes(id, controller.signal);
      if (controller.signal.aborted || activePaper.current !== id) return;
      // Keep any successful POST that completed while GET was in flight.
      setNotes((previous) => {
        const merged = new Map(saved.map((note) => [note.id, note]));
        for (const note of previous) {
          if (note.paperId === id) merged.set(note.id, note);
        }
        return [...merged.values()].sort((a, b) =>
          Date.parse(b.createdAt) - Date.parse(a.createdAt));
      });
    } catch (error) {
      if (!controller.signal.aborted && activePaper.current === id) {
        setNotesError(error instanceof Error ? error.message : "Unable to load notes.");
      }
    } finally {
      if (!controller.signal.aborted && activePaper.current === id) setLoadingNotes(false);
    }
  }

function handlePaperChange(id: string, url: string | null) {
  rememberPaper(id);
  setLibraryOpen(false);
  setFileUrl(url);
  activePaper.current = id;
  setAudioSelection(null);
  setPaperId(id);
  void loadSavedNotes(id);
  void jargon.open(id);
}

  function handlePaperDeleted(id: string) {
    if (lastPaper() === id) forgetLastPaper();
    // The deleted paper may be the open one, or still opening.
    if (activePaper.current !== id && saved?.id !== id) return;
    setSaved(null);
    setReaderKey((key) => key + 1);
    if (activePaper.current !== id) return;
    activePaper.current = null;
    jargon.close();
    handleClearNotes();
    setLoadingNotes(false);
    setAudioSelection(null);
    setPaperId(null);
    setFileUrl(null);
  }

  function handleExplainTerm(term: string) {
    setPanelCollapsed(false);
    void jargon.explain(term);
    // After the panel has opened, so that the reader sees the answer arrive.
    requestAnimationFrame(() => document.getElementById("jargon-card")?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  }

  async function handleSaveNote(draft: NoteDraft) {
    const saved = await createNote(draft);
    if (activePaper.current !== saved.paperId) return;
    setNotes((previous) => [saved, ...previous.filter((note) => note.id !== saved.id)]);
  }

  function handleClearNotes() {
    loadController.current?.abort();
    setNotes([]);
    setNotesError("");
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
    <main id="main-content" tabIndex={-1} className="fa-study">
      <header className="fa-panel fa-study-heading">
        <div className="fa-icon-tile bg-[#dce6f0] text-[#29445f]">
          <BookOpen size={25} strokeWidth={1.6} aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="fa-study-kicker">Single-paper research workspace</p>
          <h1 className="fa-heading text-2xl">Study Workspace</h1>
          <p className="fa-muted mt-1 text-sm">
            Read, organize, and understand your research papers.
          </p>
        </div>
        <Link href="/collections" className="fa-button fa-button-secondary">
          <Layers size={17} aria-hidden="true" />
          Open Collections
        </Link>
      </header>

      <PaperLibrary paperId={paperId} open={libraryOpen} onToggle={setLibraryOpen} onOpen={setSaved} onDeleted={handlePaperDeleted} />

      <details className="fa-panel p-4">
        <summary className="cursor-pointer font-semibold">Import research papers</summary>
        <div className="mt-3 grid gap-3">
          <RemoteImport />
          <FolderImport />
        </div>
      </details>

      <section
        ref={workspaceRef}
        className={`fa-study-grid ${isDragging ? "select-none" : ""}`}
      >
        <div className="fa-study-reader">
<PDFReader
  key={readerKey}
  onSaveNote={handleSaveNote}
  onClearNotes={handleClearNotes}
  paperId={paperId}
  saved={saved}
  onPaperChange={handlePaperChange}
  onAudioSelection={setAudioSelection}
  onExplainTerm={handleExplainTerm}
  explaining={jargon.working !== null}
/>
        </div>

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
          className={`fa-study-divider ${isDragging ? "fa-study-divider-active" : ""} ${panelCollapsed ? "invisible" : ""}`}
          title="Drag to resize the study panel"
        >
          <span aria-hidden="true" />
        </div>

        <aside
          style={{
            "--panel-width": `${panelWidth}px`,
            width: panelCollapsed ? "50px" : `${panelWidth}px`,
          } as React.CSSProperties}
          className={`fa-study-assistant ${panelCollapsed ? "fa-study-assistant-collapsed" : ""} ${isDragging ? "" : "fa-study-assistant-animated"}`}
        >
          <button
            type="button"
            className="fa-collapse-button fa-study-assistant-toggle"
            aria-label={panelToggleLabel}
            aria-expanded={!panelCollapsed}
            title={panelToggleLabel}
            onClick={() => setPanelCollapsed(!panelCollapsed)}
          >
            {panelCollapsed
              ? <PanelRightOpen size={18} strokeWidth={1.7} aria-hidden="true" />
              : <PanelRightClose size={18} strokeWidth={1.7} aria-hidden="true" />}
          </button>

          <div className="fa-study-assistant-header">
            <div className="fa-icon-tile bg-[#dcd4ed] text-[#665185]">
              <NotebookPen size={24} strokeWidth={1.6} aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <h2 className="fa-heading text-xl">AI Study Assistant</h2>
              <p className="fa-muted mt-1 text-xs">Your research companion</p>
              {paperId && (
                <p className="fa-muted mt-2 break-all text-xs">
                  Paper ID: {paperId}
                </p>
              )}
            </div>
          </div>

          {/* Hidden, not removed, so work in progress in the panel continues. */}
          <div className="fa-study-assistant-body">
            <StudyChat key={paperId ?? "general"} paperId={paperId} fileUrl={fileUrl} />
            <section className="fa-study-card">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <NotebookPen size={19} className="text-[#94664c]" aria-hidden="true" />
                  <h3 className="fa-heading text-lg">Notes</h3>
                </div>
                <span className="fa-study-count">{notes.length}</span>
              </div>
              <p className="fa-muted mt-1 text-xs">Your saved highlights · database</p>
              {loadingNotes && <p role="status" className="fa-muted mt-2 text-xs">Loading saved notes...</p>}
              {notesError && (
                <div role="alert" className="mt-2 text-sm text-red-800">
                  {notesError}
                  <button type="button" className="ml-2 underline" onClick={() => paperId && void loadSavedNotes(paperId)}>Retry</button>
                </div>
              )}
              {notes.length === 0 ? (!loadingNotes && !notesError && (
                <div className="fa-study-empty mt-3">
                  <NotebookPen size={25} strokeWidth={1.4} aria-hidden="true" />
                  <p className="mt-2 text-sm font-medium">No notes yet</p>
                  <p className="fa-muted mt-1 text-xs">
                    Select text in your PDF and click Save Note.
                  </p>
                </div>
              )) : (
                <div className="mt-3 max-h-[350px] space-y-3 overflow-y-auto">
                  {notes.map((note) => (
                    <div key={note.id} className="fa-study-note">
                      <p className="whitespace-pre-wrap break-words text-sm leading-6">
                        {note.text}
                      </p>
                      <div className="fa-study-note-meta">
                        <span>{note.pageNumber === null ? "No page" : `Page ${note.pageNumber}`}</span>
                        <span>{new Date(note.createdAt).toLocaleString()}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <JargonPanel key={`jargon-${paperId}`} paperId={paperId} jargon={jargon} />

            {paperId ? (
              <>
  <ConceptsPanel key={paperId} paperId={paperId} />
<AudioPanel
  key={`audio-${paperId}`}
  paperId={paperId}
  selection={
    audioSelection?.paperId === paperId
      ? audioSelection
      : null
  }
  onClearSelection={() => setAudioSelection(null)}
/>
</>
            ) : (
              <section className="fa-study-card">
                <div className="flex items-center gap-2">
                  <Network size={19} className="text-[#665185]" aria-hidden="true" />
                  <h3 className="fa-heading text-lg">Concepts</h3>
                </div>
                <p className="fa-muted mt-2 text-xs leading-5">
                  Upload a paper to build its concept map.
                </p>
              </section>
            )}
          </div>
        </aside>
      </section>
    </main>
  );
}

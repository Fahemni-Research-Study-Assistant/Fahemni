"use client";

import { useEffect, useRef, useState } from "react";
import { FilePlus2, LibraryBig, PanelRightClose, PanelRightOpen } from "lucide-react";
import AccountMenu from "../../components/account/AccountMenu";
import BarMenu from "../../components/layout/BarMenu";
import StudyTabs, { type StudyTab } from "./components/StudyTabs";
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
import { listPapers, paperName } from "./papersApi";
import { createNote, listNotes, type NoteDraft } from "./notesApi";

const MIN_PANEL_WIDTH = 320;
const MAX_PANEL_WIDTH = 560;
const INITIAL_PANEL_WIDTH = 380;

export default function WorkspacePage() {
  const [paperId, setPaperId] = useState<string | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [notes, setNotes] = useState<StudyNote[]>([]);
  const [panelWidth, setPanelWidth] = useState(INITIAL_PANEL_WIDTH);
  const [isDragging, setIsDragging] = useState(false);
  const [panelCollapsed, setPanelCollapsed] = useState(false);
  const panelToggleLabel = panelCollapsed ? "Expand study panel" : "Shrink study panel";

  const workspaceRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  const activePaper = useRef<string | null>(null);
  const loadController = useRef<AbortController | null>(null);
  const [loadingNotes, setLoadingNotes] = useState(false);
  const [notesError, setNotesError] = useState("");
  const [audioSelection, setAudioSelection] =
  useState<AudioSelection | null>(null);
  const jargon = useJargon();
  const [saved, setSaved] = useState<{ id: string; name: string } | null>(null);
  const [menu, setMenu] = useState<"papers" | "import" | null>(null);
  const [tab, setTab] = useState<StudyTab>("chat");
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
        // My papers opens and says what is wrong.
      }
      if (controller.signal.aborted || activePaper.current) return;
      if (id && name) {
        setSaved({ id, name });
        return;
      }
      // Offer the saved papers, but not an empty list. An error is shown in the list itself.
      const empty = await listPapers("", 0, controller.signal).then(({ total }) => total === 0, () => false);
      if (!controller.signal.aborted && !activePaper.current && !empty) setMenu((open) => open ?? "papers");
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
  setMenu((open) => open === "papers" ? null : open);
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

  function showTab(next: StudyTab) {
    setPanelCollapsed(false);
    setTab(next);
    // On a small screen the panel is below the paper.
    requestAnimationFrame(() => panelRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  }

  function handleExplainTerm(term: string) {
    showTab("terms");
    void jargon.explain(term);
  }

  function handleAudioSelection(selection: AudioSelection) {
    showTab("audio");
    setAudioSelection(selection);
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
    <div className="fa-study">
      <header className="fa-topbar">
        <h1 className="fa-topbar-title">Study Workspace</h1>
        <BarMenu label="My papers" icon={<LibraryBig size={17} aria-hidden="true" />}
          open={menu === "papers"} onToggle={(open) => setMenu(open ? "papers" : null)}>
          <PaperLibrary paperId={paperId} open={menu === "papers"} onDeleted={handlePaperDeleted}
            onOpen={(paper) => { setMenu(null); setSaved(paper); }} />
        </BarMenu>
        <BarMenu label="Import" icon={<FilePlus2 size={17} aria-hidden="true" />}
          open={menu === "import"} onToggle={(open) => setMenu(open ? "import" : null)}>
          <div className="grid gap-6 sm:grid-cols-2">
            <RemoteImport />
            <FolderImport />
          </div>
        </BarMenu>
        <AccountMenu />
      </header>

      <main id="main-content" tabIndex={-1}>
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
  onAudioSelection={handleAudioSelection}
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
          ref={panelRef}
          aria-label="Study tools"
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

          <StudyTabs tab={tab} onTab={setTab} counts={{ notes: notes.length, terms: jargon.entries.length }} panels={{
            chat: <StudyChat key={paperId ?? "general"} paperId={paperId} fileUrl={fileUrl} visible={tab === "chat"} />,
            notes: (
              <section className="fa-study-card">
                {loadingNotes && <p role="status" className="fa-muted text-xs">Loading saved notes...</p>}
                {notesError && (
                  <div role="alert" className="text-sm text-red-800">
                    {notesError}
                    <button type="button" className="ml-2 underline" onClick={() => paperId && void loadSavedNotes(paperId)}>Retry</button>
                  </div>
                )}
                {notes.length === 0 && !loadingNotes && !notesError && (
                  <p className="fa-study-empty">{paperId ? "Select text in the PDF and click Save Note." : "Open a paper to save notes."}</p>
                )}
                <div className="space-y-3">
                  {notes.map((note) => (
                    <div key={note.id} className="fa-study-note">
                      <p className="whitespace-pre-wrap break-words text-sm leading-6">{note.text}</p>
                      <div className="fa-study-note-meta">
                        <span>{note.pageNumber === null ? "No page" : `Page ${note.pageNumber}`}</span>
                        <span>{new Date(note.createdAt).toLocaleDateString()}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            ),
            terms: <JargonPanel key={`jargon-${paperId}`} paperId={paperId} jargon={jargon} />,
            concepts: paperId
              ? <ConceptsPanel key={paperId} paperId={paperId} visible={tab === "concepts" && !panelCollapsed} />
              : <p className="fa-study-empty">Open a paper to build its concept map.</p>,
            audio: paperId
              ? <AudioPanel key={`audio-${paperId}`} paperId={paperId}
                  selection={audioSelection?.paperId === paperId ? audioSelection : null}
                  onClearSelection={() => setAudioSelection(null)} />
              : <p className="fa-study-empty">Open a paper to listen to it.</p>,
          }} />
        </aside>
      </section>
      </main>
    </div>
  );
}

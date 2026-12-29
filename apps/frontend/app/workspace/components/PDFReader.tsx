"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import type { NoteDraft } from "../notesApi";
import { FileText, BookOpen, Upload } from "lucide-react";
import type { AudioSelection } from "../audioSelection";

const PDFViewer = dynamic(
  () => import("./PDFViewer"),
  {
    ssr: false,
    loading: () => (
      <div className="flex justify-center py-10">
        <p className="text-sm text-[#526174]">
          Loading PDF viewer...
        </p>
      </div>
    ),
  }
);

export interface StudyNote {
  id: string;
  text: string;
  pageNumber: number | null;
  createdAt: string;
  paperId: string;
}

interface PDFReaderProps {
  pageRequest: {page: number; revision: number} | null;
  onStudySelection: (
    selection: import("../studyApi").StudySelection
  ) => void;
  onSaveNote: (note: NoteDraft) => Promise<void>;
  onClearNotes: () => void;
  paperId: string | null;
  onPaperChange: (id: string) => void;
  onAudioSelection: (selection: AudioSelection) => void;
}

export default function PDFReader({
  pageRequest,
  onSaveNote,
  onClearNotes,
  paperId,
  onPaperChange,
  onAudioSelection,
  onStudySelection,
}: PDFReaderProps) {
  const [file, setFile] = useState<File | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);

  const [numPages, setNumPages] = useState(0);
  const [pageNumber, setPageNumber] = useState(1);
  const [scale, setScale] = useState(1);

  const [uploadError, setUploadError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pending, setPending] = useState<{ file: File; url: string } | null>(null);
  const pendingRef = useRef<string | null>(null);
  const [copyMessage, setCopyMessage] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  const savingRef = useRef(false);
  const [noteError, setNoteError] = useState("");

  const readerRef = useRef<HTMLDivElement>(null);

  const [selectedText, setSelectedText] = useState("");
  const [toolbarPosition, setToolbarPosition] = useState<{
    top: number;
    left: number;
  } | null>(null);

  // Clean up temporary PDF URLs
  useEffect(() => {
    if (!fileUrl) return;

    return () => {
      URL.revokeObjectURL(fileUrl);
    };
  }, [fileUrl]);

  // Handle PDF upload and replacement
  async function handleFileChange(
    event: React.ChangeEvent<HTMLInputElement>
  ) {
    const selectedFile = event.target.files?.[0];

    event.target.value = "";
    if (!selectedFile || savingRef.current) return;

    requestRef.current?.abort();
    if (pendingRef.current) {
      URL.revokeObjectURL(pendingRef.current);
      pendingRef.current = null;
    }
    setPending(null);
    setUploadError(null);
    setLoadError(null);
    setApiError(null);

    const isPdf = selectedFile.name.toLowerCase().endsWith(".pdf");

    if (!isPdf) {
      setUploadError(
        "Invalid file type. Please select a PDF document (.pdf)."
      );
      setCopyMessage("");
      return;
    }

    if (selectedFile.size === 0) {
      setUploadError(
        "This PDF file is empty. Please select another document."
      );
      setCopyMessage("");
      return;
    }

    const newFileUrl = URL.createObjectURL(selectedFile);
    pendingRef.current = newFileUrl;
    setPending({ file: selectedFile, url: newFileUrl });
    let count: number;
    try {
      const { validatePDF } = await import("./PDFViewer");
      if (pendingRef.current !== newFileUrl) return;
      count = await validatePDF(newFileUrl);
    } catch {
      rejectReplacement(newFileUrl);
      return;
    }
    if (pendingRef.current !== newFileUrl) return;

    const controller = new AbortController();
    requestRef.current = controller;
    try {
      const endpoint =
        process.env.NEXT_PUBLIC_PAPER_UPLOAD_URL ?? "/backend/papers";
      const body = new FormData();
      body.append(process.env.NEXT_PUBLIC_PAPER_FILE_FIELD || "file", selectedFile);
      const response = await fetch(endpoint, {
        method: "POST",
        body,
        signal: controller.signal,
      });
      if (!response.ok) throw new Error(`Paper upload failed (HTTP ${response.status}).`);
      const result = await response.json();
      const id: unknown = result.paper_id ?? result.id;
      if (typeof id !== "string" || !id.trim()) {
        throw new Error("The API did not return a valid paper ID.");
      }
      commitReplacement({ file: selectedFile, url: newFileUrl }, count, id);
    } catch {
      if (pendingRef.current !== newFileUrl) return;
      pendingRef.current = null;
      URL.revokeObjectURL(newFileUrl);
      setPending(null);
      setApiError("Unable to store this paper in the API. Any previously loaded PDF and notes have been preserved.");
    } finally {
      if (requestRef.current === controller) requestRef.current = null;
    }
  }

  useEffect(() => () => {
    requestRef.current?.abort();
    if (pendingRef.current) URL.revokeObjectURL(pendingRef.current);
    pendingRef.current = null;
  }, []);

  function commitReplacement(candidate: { file: File; url: string }, numPages: number, storedPaperId: string) {
    if (pendingRef.current !== candidate.url) return;
    pendingRef.current = null;
    setPending(null);
    setFile(candidate.file);
    setFileUrl(candidate.url);
    setNumPages(numPages);
    setPageNumber(1);
    setScale(1);
    setSelectedText("");
    setToolbarPosition(null);
    setCopyMessage("");
    setNoteError("");
    setLoadError(null);
    window.getSelection()?.removeAllRanges();
    onClearNotes();
    onPaperChange(storedPaperId);
  }

  function rejectReplacement(url: string) {
    if (pendingRef.current !== url) return;
    pendingRef.current = null;
    URL.revokeObjectURL(url);
    setPending(null);
    setLoadError("We couldn't open this PDF. It may be corrupted or password-protected. Any previously loaded document and notes have been preserved.");
  }

  useEffect(() => {
    if (!pageRequest || pageRequest.page < 1 || pageRequest.page > numPages) return;
    const frame = requestAnimationFrame(() => {
      setPageNumber(pageRequest.page);
      setSelectedText("");
      setToolbarPosition(null);
      window.getSelection()?.removeAllRanges();
    });
    return () => cancelAnimationFrame(frame);
  }, [pageRequest, numPages]);

  // Page navigation
  function goToPreviousPage() {
    setPageNumber((previous) => Math.max(previous - 1, 1));
    setSelectedText("");
    setToolbarPosition(null);
    window.getSelection()?.removeAllRanges();
  }

  function goToNextPage() {
    setPageNumber((previous) =>
      Math.min(previous + 1, numPages)
    );
    setSelectedText("");
    setToolbarPosition(null);
    window.getSelection()?.removeAllRanges();
  }

  // Zoom controls
  function zoomIn() {
    setScale((previous) =>
      Math.min(Number((previous + 0.2).toFixed(1)), 2)
    );
  }

  function zoomOut() {
    setScale((previous) =>
      Math.max(Number((previous - 0.2).toFixed(1)), 0.6)
    );
  }

  function resetZoom() {
    setScale(1);
  }

  // Detect selected text inside the PDF
  function handleTextSelection() {
    if (savingRef.current) return;
    const selection = window.getSelection();
    const text = selection?.toString().trim();

    if (!text || !readerRef.current) {
      setSelectedText("");
      setToolbarPosition(null);
      return;
    }

    const range = selection?.getRangeAt(0);

    if (
      !range ||
      !readerRef.current.contains(range.commonAncestorContainer) ||
      !(range.commonAncestorContainer.parentElement?.closest(".react-pdf__Page__textContent") ||
        (range.commonAncestorContainer instanceof Element && range.commonAncestorContainer.closest(".react-pdf__Page__textContent")))
    ) {
      setSelectedText("");
      setToolbarPosition(null);
      return;
    }

    const rect = range.getBoundingClientRect();
    const container = readerRef.current.getBoundingClientRect();

    setSelectedText(text);

    setToolbarPosition({
      top:
        rect.top -
        container.top +
        readerRef.current.scrollTop -
        48,
      left: Math.max(
        8,
        Math.min(
          rect.left -
            container.left +
            rect.width / 2 -
            90,
          Math.max(8, container.width - 188)
        ) + readerRef.current.scrollLeft
      ),
    });
  }

  function handleAudioSelection(
  kind: "selection" | "section"
) {
  if (
    !paperId ||
    !selectedText.trim() ||
    pendingRef.current ||
    savingRef.current
  ) {
    return;
  }

  onAudioSelection({
    paperId,
    pageNumber,
    text: selectedText,
    kind,
  });

  window.getSelection()?.removeAllRanges();
  setSelectedText("");
  setToolbarPosition(null);
}


  // Copy selected text
  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(selectedText);
      setCopyMessage("Copied!");
    } catch {
      setCopyMessage("Unable to copy text");
    }
  }

  // Save selected text as a note
  async function handleSaveNote() {
    if (!selectedText || !paperId || savingRef.current || pendingRef.current) return;
    savingRef.current = true;
    setSavingNote(true);
    setNoteError("");
    setCopyMessage("");
    try {
      await onSaveNote({ paperId, text: selectedText, pageNumber });
      setCopyMessage("Note saved!");
      window.getSelection()?.removeAllRanges();
      setSelectedText("");
      setToolbarPosition(null);
    } catch (error) {
      setNoteError(error instanceof Error ? error.message : "Unable to save note.");
    } finally {
      savingRef.current = false;
      setSavingNote(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* PDF Reader Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#d5dce5] bg-[#fffcf9]/80 px-4 py-3">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#d8cde8] bg-[#e6dff0] text-sm font-semibold text-[#665185]">
            <FileText size={21} strokeWidth={1.5} aria-hidden="true" />
          </div>

          <div className="min-w-0">
            <h2 className="fa-heading text-lg">
              PDF Reader
            </h2>

            <p className="mt-1 max-w-[180px] truncate sm:max-w-[240px] text-xs text-[#526174]">
              {file ? file.name : "No document uploaded"}
            </p>
          </div>
        </div>

        {/* Keyboard-accessible PDF upload */}
        <label className="flex cursor-pointer has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-50 items-center gap-2 rounded-lg border border-[#d8cde8] bg-[#29445f] px-4 py-2.5 text-sm font-medium text-white shadow-sm shadow-[#172b43]/10 transition hover:bg-[#172b43] focus-within:outline-none focus-within:ring-2 focus-within:ring-[#8e80ad] focus-within:ring-offset-2 focus-within:ring-offset-[#fffcf9]">
          <Upload size={16} aria-hidden="true" />

          {file ? "Replace PDF" : "Upload PDF"}

          <input
            type="file"
            accept="application/pdf,.pdf"
            onChange={handleFileChange}
            disabled={pending !== null || savingNote}
            aria-label="Upload a PDF document"
            className="sr-only"
          />
        </label>
      </div>

      {/* Keep upload feedback visible above the scrolling document. */}
      {uploadError && (
        <div role="alert" className="mx-5 my-2 rounded-lg border border-amber-400/20 bg-[#fffbeb] px-4 py-3 text-sm text-[#854d0e]">
          {uploadError}
        </div>
      )}
      {loadError && (
        <div role="alert" className="mx-5 my-2 rounded-lg border border-red-400/20 bg-[#fff1f2] px-4 py-3 text-sm text-[#991b1b]">
          {loadError}
        </div>
      )}
      {apiError && (
        <div role="alert" className="mx-5 my-2 rounded-lg border border-red-400/20 bg-[#fff1f2] px-4 py-3 text-sm text-[#991b1b]">
          {apiError}
        </div>
      )}
      {pending && (
        <p role="status" className="px-5 py-2 text-sm text-[#526174]">
          Validating and storing PDF: {pending.file.name}...
        </p>
      )}

      {noteError && (
        <div role="alert" className="mx-4 my-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
          {noteError}
        </div>
      )}
        {/* Copy / Note Feedback */}
        {copyMessage && (
          <div
            role="status"
            aria-live="polite"
            className="mx-auto mt-4 w-fit rounded-full border border-emerald-400/15 bg-[#ecfdf5] px-4 py-2 text-xs font-medium text-[#166534]"
          >
            {copyMessage}
          </div>
        )}

      {/* Page and Zoom Controls */}
      {fileUrl && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#d5dce5] bg-[#edf1f5]/85 px-3 py-2">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={goToPreviousPage}
              disabled={savingNote || pageNumber <= 1}
              className="rounded-lg border border-[#cbd5e1] bg-white/90 px-3 py-2 text-xs font-medium text-[#29445f] transition hover:border-[#91a4b9] hover:bg-[#dce6f0] hover:text-[#172b43] disabled:cursor-not-allowed disabled:opacity-30"
            >
              ← Previous
            </button>

            <div
              className="flex items-center gap-1.5 rounded-lg border border-[#d5dce5] bg-white/80 px-3 py-2"
              aria-live="polite"
              aria-label={`Page ${pageNumber} of ${numPages || "loading"}`}
            >
              <span className="text-sm font-semibold tabular-nums text-[#665185]">
                {pageNumber}
              </span>

              <span className="text-xs text-[#596779]">
                /
              </span>

              <span className="text-xs tabular-nums text-[#526174]">
                {numPages || "..."}
              </span>
            </div>

            <button
              type="button"
              onClick={goToNextPage}
              disabled={savingNote || pageNumber >= numPages || numPages === 0}
              className="rounded-lg border border-[#cbd5e1] bg-white/90 px-3 py-2 text-xs font-medium text-[#29445f] transition hover:border-[#91a4b9] hover:bg-[#dce6f0] hover:text-[#172b43] disabled:cursor-not-allowed disabled:opacity-30"
            >
              Next →
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={zoomOut}
              disabled={scale <= 0.6}
              aria-label="Zoom out"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#cbd5e1] bg-white/90 text-lg text-[#29445f] transition hover:border-[#91a4b9] hover:text-[#172b43] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8e80ad] disabled:opacity-30"
            >
              −
            </button>

            <button
              type="button"
              onClick={resetZoom}
              className="min-w-[70px] rounded-lg border border-[#d8cde8] bg-[#e6dff0] px-3 py-2 text-xs font-semibold tabular-nums text-[#665185] transition hover:bg-[#d9cfea] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8e80ad]"
              aria-label={`Reset zoom (current ${Math.round(scale * 100)}%)`}
              title="Reset zoom"
            >
              {Math.round(scale * 100)}%
            </button>

            <button
              type="button"
              onClick={zoomIn}
              disabled={scale >= 2}
              aria-label="Zoom in"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#cbd5e1] bg-white/90 text-lg text-[#29445f] transition hover:border-[#91a4b9] hover:text-[#172b43] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8e80ad] disabled:opacity-30"
            >
              +
            </button>
          </div>
        </div>
      )}

      {/* PDF Display Area */}
      <div
        ref={readerRef}
        onMouseUp={handleTextSelection}
        onTouchEnd={handleTextSelection}
        onKeyUp={(event) => {
          if (event.shiftKey || event.key === "Shift") handleTextSelection();
        }}
        tabIndex={0}
        role="region"
        aria-label="PDF reading area. Use browser caret browsing to select text with the keyboard."

        className="relative min-h-0 min-w-0 flex-1 overflow-auto bg-[#e1e7ee] p-4 md:p-6"
      >
        {/* Selection Toolbar */}

{selectedText && paperId && !pending && (
  <div
    className="flex flex-wrap gap-2 border-t border-slate-300 bg-white p-2"
    aria-label="Study selected PDF text"
  >
    {([
      ["ask", "Ask about selection"],
      ["jargon/explain", "Explain terminology"],
      ["section-summary", "Summarize selected heading"],
      ["background", "Explain background"],
    ] as const).map(([mode, label]) => (
      <button
        key={mode}
        type="button"
        className="fa-button fa-button-secondary min-h-11"
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => {
          onStudySelection({
            paperId,
            pageNumber,
            text: selectedText,
            mode,
          });
        }}
      >
        {label}
      </button>
    ))}
  </div>
)}
{selectedText && toolbarPosition && (
  <div
    className="absolute z-50 grid grid-cols-2 gap-1.5 rounded-xl border border-[#d8cde8] bg-[#fffcf9] p-1.5 shadow-xl shadow-[#172b43]/20"
    style={{
      top: toolbarPosition.top,
      left: toolbarPosition.left,
    }}
    onMouseUp={(event) => event.stopPropagation()}
    onTouchEnd={(event) => event.stopPropagation()}
  >
    <button
      type="button"
      onMouseDown={(event) => event.preventDefault()}
      onClick={handleCopy}
      className="rounded-lg px-3 py-2 text-xs font-medium text-[#29445f] hover:bg-[#e2eaf3] focus-visible:ring-2 focus-visible:ring-[#8e80ad]"
    >
      Copy
    </button>

    <button
      type="button"
      onMouseDown={(event) => event.preventDefault()}
      onClick={handleSaveNote}
      disabled={savingNote || pending !== null}
      className="rounded-lg bg-[#29445f] px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
    >
      {savingNote ? "Saving..." : "Save Note"}
    </button>

    <button
      type="button"
      onMouseDown={(event) => event.preventDefault()}
      onClick={() => handleAudioSelection("selection")}
      disabled={!paperId || savingNote || pending !== null}
      className="rounded-lg bg-[#665185] px-3 py-2 text-xs font-medium text-white disabled:opacity-50"
    >
      Read selection
    </button>

    <button
      type="button"
      onMouseDown={(event) => event.preventDefault()}
      onClick={() => handleAudioSelection("section")}
      disabled={!paperId || savingNote || pending !== null}
      className="rounded-lg border border-[#665185] px-3 py-2 text-xs font-medium text-[#665185] disabled:opacity-50"
    >
      Read section
    </button>
  </div>
)}

        {/* Empty State */}
        {!fileUrl && (
          <div className="flex h-full min-h-[260px] flex-col items-center justify-center px-4 text-center">
            <div className="mb-5 flex h-20 w-20 items-center justify-center rounded-2xl border border-[#d8cde8] bg-[#e6dff0] text-xl font-semibold tracking-wider text-[#665185]">
              <BookOpen size={36} strokeWidth={1.35} aria-hidden="true" />
            </div>

            <h3 className="fa-heading text-xl">
              Your document will appear here
            </h3>

            <p className="mt-2 max-w-sm text-sm leading-6 text-[#596779]">
              Upload a research paper to start reading and
              exploring its concepts with Fahemni.
            </p>

            <p className="mt-5 text-xs text-[#596779]">
              Supported format: PDF
            </p>
          </div>
        )}

        {/* PDF Viewer */}
        {fileUrl && (
          <div className="flex w-full min-w-0 flex-col items-center gap-4">
            <div className="w-full min-w-0 rounded-sm bg-white p-1 shadow-[0_8px_25px_rgba(23,43,67,0.12)]">
              <PDFViewer
                fileUrl={fileUrl}
                pageNumber={pageNumber}
                scale={scale}
                key={fileUrl}
                onLoadSuccess={({ numPages }) => setNumPages(numPages)}
                onLoadError={() => setLoadError("Unable to render the current PDF.")}
              />
            </div>
          </div>
        )}


      </div>
    </div>
  );
}

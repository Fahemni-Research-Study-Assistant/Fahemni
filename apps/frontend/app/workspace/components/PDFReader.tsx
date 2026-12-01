
"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";

const PDFViewer = dynamic(
  () => import("./PDFViewer"),
  {
    ssr: false,
    loading: () => (
      <div className="flex justify-center py-10">
        <p className="text-sm text-slate-400">
          Loading PDF viewer...
        </p>
      </div>
    ),
  }
);

export interface StudyNote {
  id: string;
  text: string;
  pageNumber: number;
  createdAt: string;
}

interface PDFReaderProps {
  onSaveNote: (note: StudyNote) => void;
  onClearNotes: () => void;
}

export default function PDFReader({
  onSaveNote,
  onClearNotes,
}: PDFReaderProps) {
  const [file, setFile] = useState<File | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);

  const [numPages, setNumPages] = useState(0);
  const [pageNumber, setPageNumber] = useState(1);
  const [scale, setScale] = useState(1);

  const [error, setError] = useState<string | null>(null);
  const [copyMessage, setCopyMessage] = useState("");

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
  function handleFileChange(
    event: React.ChangeEvent<HTMLInputElement>
  ) {
    const selectedFile = event.target.files?.[0];

    if (!selectedFile) return;

    const isPdf =
      selectedFile.type === "application/pdf" ||
      selectedFile.name.toLowerCase().endsWith(".pdf");

    if (!isPdf) {
      setError(
        "Invalid file type. Please select a PDF document (.pdf)."
      );
      setCopyMessage("");
      event.target.value = "";
      return;
    }

    if (selectedFile.size === 0) {
      setError(
        "This PDF file is empty. Please select another document."
      );
      setCopyMessage("");
      event.target.value = "";
      return;
    }

    const newFileUrl = URL.createObjectURL(selectedFile);



    setError(null);
    setCopyMessage("");
    setNumPages(0);
    setPageNumber(1);
    setScale(1);
    setSelectedText("");
    setToolbarPosition(null);

    window.getSelection()?.removeAllRanges();

    setFile(selectedFile);
    setFileUrl(newFileUrl);

    event.target.value = "";
  }

  // PDF loading success
function handleLoadSuccess({ numPages }: { numPages: number }) {
    onClearNotes();
    setNumPages(numPages);
    setPageNumber(1);
    setError(null);
}

  // PDF loading error
  function handleLoadError(loadError: Error) {
    console.error("PDF loading failed:", loadError);

    setNumPages(0);
    setSelectedText("");
    setToolbarPosition(null);

    setError(
      "We couldn't open this PDF. It may be corrupted, password-protected, or not a valid PDF document. Please try another file."
    );
  }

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
      !readerRef.current.contains(range.commonAncestorContainer)
    ) {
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
        )
      ),
    });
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
  function handleSaveNote() {
    if (!selectedText) return;

    const note: StudyNote = {
      id: crypto.randomUUID(),
      text: selectedText,
      pageNumber,
      createdAt: new Date().toLocaleString(),
    };

    onSaveNote(note);

    setCopyMessage("Note saved!");

    window.getSelection()?.removeAllRanges();
    setSelectedText("");
    setToolbarPosition(null);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* PDF Reader Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.07] bg-[#1d1c29] px-5 py-4">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-violet-400/15 bg-violet-400/10 text-sm font-semibold text-violet-300">
            PDF
          </div>

          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-white">
              PDF Reader
            </h2>

            <p className="mt-1 max-w-[240px] truncate text-xs text-slate-400">
              {file ? file.name : "No document uploaded"}
            </p>
          </div>
        </div>

        {/* Keyboard-accessible PDF upload */}
        <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-violet-400/20 bg-violet-500 px-4 py-2.5 text-sm font-medium text-white shadow-sm shadow-violet-950/20 transition hover:bg-violet-400 focus-within:outline-none focus-within:ring-2 focus-within:ring-violet-300 focus-within:ring-offset-2 focus-within:ring-offset-[#1d1c29]">
          <span className="text-base" aria-hidden="true">
            +
          </span>

          {file ? "Replace PDF" : "Upload PDF"}

          <input
            type="file"
            accept="application/pdf,.pdf"
            onChange={handleFileChange}
            aria-label="Upload a PDF document"
            className="sr-only"
          />
        </label>
      </div>

      {/* Page and Zoom Controls */}
      {fileUrl && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.07] bg-[#191923] px-5 py-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={goToPreviousPage}
              disabled={pageNumber <= 1}
              className="rounded-lg border border-white/10 bg-[#242431] px-3 py-2 text-xs font-medium text-slate-300 transition hover:border-violet-400/30 hover:bg-violet-500/10 hover:text-white disabled:cursor-not-allowed disabled:opacity-30"
            >
              ← Previous
            </button>

            <div
              className="flex items-center gap-1.5 rounded-lg border border-white/[0.07] bg-[#222230] px-3 py-2"
              aria-live="polite"
              aria-label={`Page ${pageNumber} of ${numPages || "loading"}`}
            >
              <span className="text-sm font-semibold tabular-nums text-violet-300">
                {pageNumber}
              </span>

              <span className="text-xs text-slate-500">
                /
              </span>

              <span className="text-xs tabular-nums text-slate-400">
                {numPages || "..."}
              </span>
            </div>

            <button
              type="button"
              onClick={goToNextPage}
              disabled={pageNumber >= numPages || numPages === 0}
              className="rounded-lg border border-white/10 bg-[#242431] px-3 py-2 text-xs font-medium text-slate-300 transition hover:border-violet-400/30 hover:bg-violet-500/10 hover:text-white disabled:cursor-not-allowed disabled:opacity-30"
            >
              Next →
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={zoomOut}
              disabled={scale <= 0.6}
              aria-label="Zoom out"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 bg-[#242431] text-lg text-slate-300 transition hover:border-violet-400/30 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300 disabled:opacity-30"
            >
              −
            </button>

            <button
              type="button"
              onClick={resetZoom}
              className="min-w-[70px] rounded-lg border border-violet-400/15 bg-violet-400/[0.07] px-3 py-2 text-xs font-semibold tabular-nums text-violet-300 transition hover:bg-violet-400/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300"
              title="Reset zoom"
            >
              {Math.round(scale * 100)}%
            </button>

            <button
              type="button"
              onClick={zoomIn}
              disabled={scale >= 2}
              aria-label="Zoom in"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 bg-[#242431] text-lg text-slate-300 transition hover:border-violet-400/30 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300 disabled:opacity-30"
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
        className="relative min-h-0 flex-1 overflow-auto bg-[#15151f] p-4 md:p-6"
      >
        {/* Selection Toolbar */}
        {selectedText && toolbarPosition && (
          <div
            className="absolute z-50 flex items-center gap-1.5 rounded-xl border border-violet-400/20 bg-[#242331] p-1.5 shadow-xl shadow-black/30"
            style={{
              top: toolbarPosition.top,
              left: toolbarPosition.left,
            }}
          >
            <button
              type="button"
              onMouseDown={(event) => event.preventDefault()}
              onClick={handleCopy}
              className="rounded-lg px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/[0.07] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300"
            >
              Copy
            </button>

            <div className="h-5 w-px bg-white/10" />

            <button
              type="button"
              onMouseDown={(event) => event.preventDefault()}
              onClick={handleSaveNote}
              className="rounded-lg bg-violet-500 px-3 py-2 text-xs font-semibold text-white transition hover:bg-violet-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300"
            >
              Save Note
            </button>
          </div>
        )}

        {/* Empty State */}
        {!fileUrl && (
          <div className="flex h-full min-h-[400px] flex-col items-center justify-center px-4 text-center">
            <div className="mb-5 flex h-20 w-20 items-center justify-center rounded-2xl border border-violet-400/15 bg-violet-400/[0.07] text-xl font-semibold tracking-wider text-violet-300">
              PDF
            </div>

            <h3 className="text-lg font-semibold text-slate-200">
              Your document will appear here
            </h3>

            <p className="mt-2 max-w-sm text-sm leading-6 text-slate-500">
              Upload a research paper to start reading and
              exploring its concepts with Fahemni.
            </p>

            <p className="mt-5 text-xs text-slate-600">
              Supported format: PDF
            </p>
          </div>
        )}

        {/* PDF Viewer */}
        {fileUrl && !error && (
          <div className="flex w-full min-w-0 flex-col items-center gap-4">
            <div className="w-full min-w-0 rounded-sm bg-white p-1 shadow-[0_8px_35px_rgba(0,0,0,0.3)]">
              <PDFViewer
                fileUrl={fileUrl}
                pageNumber={pageNumber}
                scale={scale}
                onLoadSuccess={handleLoadSuccess}
                onLoadError={handleLoadError}
              />
            </div>
          </div>
        )}

        {/* Accessible Error Message */}
        {error && (
          <div
            role="alert"
            aria-live="assertive"
            className="mx-auto mt-4 max-w-lg rounded-lg border border-red-400/15 bg-red-400/[0.07] px-4 py-3 text-center text-sm text-red-300"
          >
            {error}
          </div>
        )}

        {/* Copy / Note Feedback */}
        {copyMessage && (
          <div
            role="status"
            aria-live="polite"
            className="mx-auto mt-4 w-fit rounded-full border border-emerald-400/15 bg-emerald-400/[0.07] px-4 py-2 text-xs font-medium text-emerald-300"
          >
            {copyMessage}
          </div>
        )}
      </div>
    </div>
  );
}

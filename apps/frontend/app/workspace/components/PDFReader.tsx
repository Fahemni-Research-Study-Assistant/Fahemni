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
  paperId: string;
}

interface PDFReaderProps {
  onSaveNote: (note: StudyNote) => void;
  onClearNotes: () => void;
  paperId: string | null;
  onPaperChange: (id: string) => void;
}

export default function PDFReader({
  onSaveNote,
  onClearNotes,
  paperId,
  onPaperChange,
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
    if (!selectedFile) return;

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
      const endpoint = process.env.NEXT_PUBLIC_PAPER_UPLOAD_URL;
      if (!endpoint) throw new Error("Paper upload API is not configured.");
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
    if (!selectedText || !paperId) return;

    const note: StudyNote = {
      id: crypto.randomUUID(),
      paperId,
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
            disabled={pending !== null}
            aria-label="Upload a PDF document"
            className="sr-only"
          />
        </label>
      </div>

      {/* Keep upload feedback visible above the scrolling document. */}
      {uploadError && (
        <div role="alert" className="mx-5 my-2 rounded-lg border border-amber-400/20 bg-amber-400/10 px-4 py-3 text-sm text-amber-300">
          {uploadError}
        </div>
      )}
      {loadError && (
        <div role="alert" className="mx-5 my-2 rounded-lg border border-red-400/20 bg-red-400/10 px-4 py-3 text-sm text-red-300">
          {loadError}
        </div>
      )}
      {apiError && (
        <div role="alert" className="mx-5 my-2 rounded-lg border border-red-400/20 bg-red-400/10 px-4 py-3 text-sm text-red-300">
          {apiError}
        </div>
      )}
      {pending && (
        <p role="status" className="px-5 py-2 text-sm text-slate-400">
          Validating and storing PDF: {pending.file.name}...
        </p>
      )}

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
        onKeyUp={(event) => {
          if (event.shiftKey || event.key === "Shift") handleTextSelection();
        }}
        tabIndex={0}
        aria-label="PDF reading area. Use browser caret browsing to select text with the keyboard."

        className="relative min-h-0 min-w-0 flex-1 overflow-auto bg-[#15151f] p-4 md:p-6"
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
        {fileUrl && (
          <div className="flex w-full min-w-0 flex-col items-center gap-4">
            <div className="w-full min-w-0 rounded-sm bg-white p-1 shadow-[0_8px_35px_rgba(0,0,0,0.3)]">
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

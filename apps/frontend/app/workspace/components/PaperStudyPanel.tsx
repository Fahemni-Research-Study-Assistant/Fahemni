"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  buildStudyRequest,
  selectionStudyInput,
  type StudySelection,
  requestStudy,
  type StudyMode,
  type StudyResult,
} from "../studyApi";

import { inspectCitation, saveJargon } from "../jargonApi";

const MODES: {
  value: StudyMode;
  label: string;
  prompt: string;
}[] = [
  {
    value: "ask",
    label: "Ask a question",
    prompt: "Question about this paper",
  },
  {
    value: "summary",
    label: "Full-paper summary",
    prompt: "",
  },
  {
    value: "section-summary",
    label: "Section summary",
    prompt: "Section title",
  },
  {
    value: "jargon/explain",
    label: "Explain terminology",
    prompt: "Academic term",
  },
  {
    value: "background",
    label: "Background explanation",
    prompt: "Topic or term",
  },
];

export default function PaperStudyPanel({
  paperId,
  selection,
  onPage,
  onJargonSaved,
}: {
  paperId: string | null;
  selection?: StudySelection;
  onPage: (page: number) => void;
  onJargonSaved: () => void;
}) {
  const id = useId();

  const [mode, setMode] = useState<StudyMode>(selection?.mode ?? "ask");
  const [input, setInput] = useState(() => {
    if (!selection) return "";

    try {
      return selectionStudyInput(selection);
    } catch {
      // Keep oversized selections editable rather than truncating them.
      return selection.mode === "ask"
        ? `Explain the following selected text from page ${selection.pageNumber}:\n${selection.text}`
        : selection.text;
    }
  });
  const [result, setResult] = useState<StudyResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  const [sourceText, setSourceText] = useState("");
  const [sourceBusy, setSourceBusy] = useState(false);
  const sourceRequest = useRef<AbortController | null>(null);
  const active = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      sourceRequest.current?.abort();
      active.current?.abort();
      active.current = null;
    };
  }, []);

  const selected = MODES.find((item) => item.value === mode)!;

  const limit =
    mode === "ask" ? 2000 :
    mode === "section-summary" ? 200 : 300;

  const length = Array.from(input.trim()).length;

  const valid =
    mode === "summary" ||
    (length > 0 && length <= limit);

  function cancel() {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setStatus("Request cancelled.");
  }

  function clearSource() {
    sourceRequest.current?.abort();
    sourceRequest.current = null;
    setSourceBusy(false);
    setSourceText("");
  }

  async function inspect(index: number, save = false) {
    if (!paperId || !result || sourceRequest.current) return;
    const controller = new AbortController();
    sourceRequest.current = controller;
    setSourceBusy(true);
    setSourceText("");
    try {
      const source = await inspectCitation(paperId, result.citations[index], controller.signal);
      if (controller.signal.aborted) return;
      if (save && result.term) {
        await saveJargon(paperId, result.term, result.content, source, controller.signal);
        if (controller.signal.aborted) return;
        onJargonSaved();
        setSourceText("Jargon saved to database.");
      } else {
        setSourceText(source.quote);
        onPage(source.page_number);
      }
    } catch (e) {
      if (!controller.signal.aborted) setSourceText(e instanceof Error ? e.message : "Source request failed.");
    } finally {
      if (sourceRequest.current === controller) { sourceRequest.current = null; setSourceBusy(false); }
    }
  }

  function changeMode(next: StudyMode) {
    clearSource();
    active.current?.abort();
    active.current = null;
    setMode(next);
    setInput("");
    setResult(null);
    setError("");
    setStatus("");
    setBusy(false);
  }

  async function run() {
    if (!paperId || active.current) return;

    try {
      buildStudyRequest(mode, input);
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Invalid study request."
      );
      return;
    }

    const controller = new AbortController();
    active.current = controller;

    clearSource();
    setBusy(true);
    setError("");
    setResult(null);
    setStatus("Generating a response from the paper...");

    try {
      const response = await requestStudy(
        paperId,
        mode,
        input,
        controller.signal,
      );

      if (
        controller.signal.aborted ||
        active.current !== controller
      ) return;

      setResult(response);
      setStatus("Study response ready.");
    } catch (failure) {
      if (
        controller.signal.aborted ||
        active.current !== controller
      ) return;

      setError(
        failure instanceof Error
          ? failure.message
          : "The study request failed."
      );

      setStatus("");
    } finally {
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <section
      aria-labelledby={`${id}-heading`}
      className="min-w-0 space-y-3 rounded-xl border border-slate-300 bg-white/70 p-3"
    >
      <h2
        id={`${id}-heading`}
        className="font-semibold text-slate-900"
      >
        Paper Study
      </h2>

      {!paperId ? (
        <p className="text-sm text-slate-600">
          Upload a PDF to study its contents.
        </p>
      ) : (
        <form
          className="min-w-0 space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run();
          }}
        >
          <p className="text-sm text-slate-600">
            Study the currently opened research paper.
          </p>

          {selection && (
            <p className="text-xs text-slate-600">
              Selected text from PDF page {selection.pageNumber}.
              Review the request before submitting.
            </p>
          )}

          <Label htmlFor={`${id}-mode`}>
            Study operation
          </Label>

          <select
            id={`${id}-mode`}
            value={mode}
            disabled={busy}
            onChange={(event) =>
              changeMode(event.target.value as StudyMode)
            }
            className="min-h-11 w-full rounded-md border border-input bg-white px-2 text-sm"
          >
            {MODES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>

          {mode !== "summary" && (
            <>
              <Label htmlFor={`${id}-input`}>
                {selected.prompt}
              </Label>

              <Textarea
                id={`${id}-input`}
                value={input}
                disabled={busy}
                onChange={(event) =>
                  setInput(event.target.value)
                }
                aria-describedby={`${id}-length`}
                className="min-h-24 bg-white"
              />

              <p
                id={`${id}-length`}
                className="text-xs text-slate-600"
              >
                {length}/{limit} characters
              </p>
            </>
          )}

          {mode === "section-summary" && (
            <p className="text-xs text-slate-600">
              Enter a section title as it appears in the paper.
            </p>
          )}

          <Button
            type="submit"
            variant="secondary"
            disabled={busy || !valid}
            className="min-h-11 w-full whitespace-normal"
          >
            {busy ? "Generating..." : selected.label}
          </Button>

          {busy && (
            <Button
              type="button"
              variant="outline"
              onClick={cancel}
              className="min-h-11 w-full"
            >
              Cancel study request
            </Button>
          )}

          <p
            role="status"
            className="text-sm text-slate-600"
          >
            {status}
          </p>

          {error && (
            <div
              role="alert"
              className="space-y-2 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900"
            >
              <p className="break-words">{error}</p>
              <Button
                type="button"
                variant="outline"
                disabled={busy || !valid}
                onClick={() => void run()}
                className="min-h-11"
              >
                Retry study request
              </Button>
            </div>
          )}

          {result && (
            <article
              aria-label="Paper study response"
              className="min-w-0 space-y-3 border-t border-slate-300 pt-3"
            >
              <h3 className="text-sm font-semibold">
                {result.generalBackground
                  ? "Paper evidence"
                  : selected.label}
              </h3>

              <p className="whitespace-pre-wrap break-words text-sm [overflow-wrap:anywhere]">
                {result.content}
              </p>

              {result.citations.length > 0 ? (
                <div className="space-y-2">
                  <h4 className="text-sm font-semibold">
                    Supporting citations
                  </h4>

                  <ol className="space-y-2">
                    {result.citations.map((citation, index) => (
                      <li
                        key={`${citation.passage_id}-${index}`}
                        className="rounded-md border border-slate-300 p-2 text-xs [overflow-wrap:anywhere]"
                      >
                        <p className="font-medium">
                          Source {index + 1}
                          {citation.page_number !== null
                            ? ` - Page ${citation.page_number}`
                            : " - Page unavailable"}
                        </p>

                        {citation.section_title && (
                          <p>{citation.section_title}</p>
                        )}

                        <p>
                          Passage: {citation.passage_id}
                        </p>
                        <Button type="button" variant="outline" disabled={sourceBusy} onClick={() => void inspect(index)} className="min-h-11">Inspect source {index + 1}</Button>
                        {result.mode === "jargon/explain" && result.term && <Button type="button" variant="outline" disabled={sourceBusy} onClick={() => void inspect(index, true)} className="min-h-11 whitespace-normal">Save jargon using source {index + 1}</Button>}
                      </li>
                    ))}
                  </ol>
                </div>
              ) : (
                <p className="text-xs text-slate-600">
                  No supporting citations were returned.
                </p>
              )}

              {sourceText && <p role="status" className="whitespace-pre-wrap break-words text-sm">{sourceText}</p>}
              {result.generalBackground && (
                <div className="space-y-2 rounded-md border border-slate-300 bg-slate-50 p-3">
                  <h3 className="text-sm font-semibold">
                    General background
                  </h3>

                  <p className="text-xs text-slate-600">
                    Additional knowledge, not evidence from this paper.
                  </p>

                  <p className="whitespace-pre-wrap break-words text-sm [overflow-wrap:anywhere]">
                    {result.generalBackground}
                  </p>
                </div>
              )}

              {result.modelName && (
                <p className="text-xs text-slate-600 [overflow-wrap:anywhere]">
                  Model: {result.modelName}
                </p>
              )}

              {result.passageCount !== undefined && (
                <p className="text-xs text-slate-600">
                  Passages processed: {result.passageCount}
                  {" | "}
                  Batches: {result.batchCount}
                </p>
              )}
            </article>
          )}
        </form>
      )}
    </section>
  );
}

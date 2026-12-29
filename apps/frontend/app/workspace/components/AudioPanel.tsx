"use client";

import { useEffect, useRef, useState } from "react";
import { Headphones } from "lucide-react";

import AudioPlayer from "./AudioPlayer";
import SectionPicker from "./SectionPicker";
import { describeScript, generatePodcastScript, preparePodcastRequest, podcastModes, type PodcastMode, type PodcastPart, type PodcastScript } from "../podcastApi";
import {
  resolvePdfAudioSelection,
  type AudioSelection,
} from "../audioSelection";

import type {
  ResolvedAudioSource,
} from "../audioApi";

import {
  AudioApiError,
  createAudioRecord,
  getAudioProgress,
  getAudioRecord,
  listAudioRecords,
  loadPaperSections,
  loadWholePaperSource,
  makeAudioRequest,
  newAudioRequestKey,
  resolveAudioSource,
  retryAudio,
  runAudio,
  type AudioProgress,
  type AudioRecord,
  type AudioWrite,
  type PaperSection,
} from "../audioApi";

type Props = {
  paperId: string;
  selection: AudioSelection | null;
  onClearSelection: () => void;
};

type SourcePreview = {
  selection: AudioSelection;
  source?: ResolvedAudioSource;
  error?: string;
};

const POLL_INTERVAL = 1500;

function errorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "An unexpected audio error occurred.";
}

/** A few choices side by side. Radio buttons, so the keyboard works as usual. */
function Choices({ label, options, value, disabled, onChange }: {
  label: string; options: [string, string][]; value: string; disabled: boolean; onChange: (value: string) => void;
}) {
  return (
    <fieldset disabled={disabled} className="disabled:opacity-50">
      <legend className="mb-1 font-medium">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([option, name]) => (
          <label key={option} className={`relative cursor-pointer rounded-full border px-4 py-1.5 focus-within:ring-2 focus-within:ring-[#665185] focus-within:ring-offset-1 ${option === value ? "border-[#665185] bg-[#665185] text-white" : "border-[#d8cde8] bg-white hover:border-[#665185]"}`}>
            <input type="radio" name={`podcast-${label}`} value={option} checked={option === value} className="sr-only"
              onChange={() => onChange(option)} />
            {name}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export default function AudioPanel({
  paperId,
  selection,
  onClearSelection,
}: Props) {
  const [kind, setKind] = useState<"read_aloud" | "podcast">("read_aloud");
  const [mode, setMode] = useState<PodcastMode>("two_host");
  const [duration, setDuration] = useState(3);
  const [script, setScript] = useState<{ part: string; script: PodcastScript } | null>(null);
  const [sections, setSections] = useState<PaperSection[]>([]);
  // The reader's choice counts until other PDF text is highlighted.
  const [partChoice, setPartChoice] =
    useState<{ selection: AudioSelection | null; value: string } | null>(null);
  const [records, setRecords] = useState<AudioRecord[]>([]);
  const [selected, setSelected] = useState<AudioRecord | null>(null);
  const [progress, setProgress] = useState<AudioProgress | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshCount, setRefreshCount] = useState(0);
  const [pollVersion, setPollVersion] = useState(0);

  const lifecycle = useRef<AbortController | null>(null);
  const [pendingRequest, setPendingRequest] =
  useState<AudioWrite | null>(null);
  const actionLock = useRef(false);
  const [preview, setPreview] =
  useState<SourcePreview | null>(null);

// "paper", "selection" (the highlighted PDF text) or the position in `sections`.
const part = partChoice?.selection === selection
  ? partChoice.value
  : selection ? "selection" : "paper";

// A script is only reused for the part it was written about.
const scriptPart = part === "selection"
  ? `${selection!.kind} ${selection!.pageNumber} ${selection!.text}`
  : part;
// These wait until the highlighted text is found in the stored paper.
const needsSelection = kind === "read_aloud" ? selection !== null : part === "selection";

const currentPreview =
  preview?.selection === selection
    ? preview
    : null;

  useEffect(() => {
    const controller = new AbortController();

    lifecycle.current = controller;

    return () => controller.abort();
  }, [paperId]);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      try {
        const saved: AudioRecord[] = [];
        for (let offset = 0; ; offset += 100) {
          const page = await listAudioRecords(paperId, controller.signal, offset);
          if (controller.signal.aborted) return;
          saved.push(...page);
          if (page.length < 100) break;
        }

        if (controller.signal.aborted) return;

        setRecords(
          saved.filter(
            (record) =>
              record.paper_id === paperId
          )
        );
      } catch (error) {
        if (!controller.signal.aborted) {
          setError(errorMessage(error));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void load();

    return () => controller.abort();
  }, [paperId, refreshCount]);

  useEffect(() => {
    const controller = new AbortController();

    // Without the list, a podcast about the whole paper or highlighted text still works.
    loadPaperSections(paperId, controller.signal)
      .then((found) => {
        if (!controller.signal.aborted) setSections(found);
      })
      .catch(() => undefined);

    return () => controller.abort();
  }, [paperId]);

  const audioId = selected?.audio_id;
  const status = selected?.job.status;

  useEffect(() => {
    if (
      !audioId ||
      status === "finished" ||
      status === "failed"
    ) {
      return;
    }

    const controller = new AbortController();

    let timer: ReturnType<typeof setTimeout>;

    async function poll() {
      try {
        const update = await getAudioProgress(
          audioId!,
          controller.signal
        );

        if (controller.signal.aborted) return;

        if (update.audio_id !== audioId) {
          throw new Error("Unexpected audio progress response.");
        }

        setProgress(update);

        if (
          update.status === "finished" ||
          update.status === "failed"
        ) {
          const record = await getAudioRecord(
            audioId!,
            controller.signal
          );

          if (controller.signal.aborted) return;

          if (
            record.paper_id !== paperId ||
            record.audio_id !== audioId
          ) {
            throw new Error("Unexpected audio recording.");
          }

          setSelected(record);

          setRecords((previous) =>
            previous.map((item) =>
              item.audio_id === record.audio_id
                ? record
                : item
            )
          );

          return;
        }

        timer = setTimeout(poll, POLL_INTERVAL);
      } catch (error) {
        if (!controller.signal.aborted) {
          setError(errorMessage(error));
        }
      }
    }

    void poll();

    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [audioId, status, paperId, pollVersion]);

  useEffect(() => {
    if (!selection || selection.paperId !== paperId) return;
    const controller = new AbortController();

  async function resolve() {
    try {
      const source = await resolvePdfAudioSelection(
        selection!,
        controller.signal
      );

      if (controller.signal.aborted) return;

      setPreview({
        selection: selection!,
        source,
      });
    } catch (error) {
      if (controller.signal.aborted) return;

      setPreview({
        selection: selection!,
        error: errorMessage(error),
      });
    }
  }

  void resolve();

  return () => controller.abort();
}, [selection, paperId]);

  function rememberRecord(record: AudioRecord) {
    if (record.paper_id !== paperId) {
      throw new Error("Recording belongs to another paper.");
    }

    setSelected(record);

    setRecords((previous) => [
      record,
      ...previous.filter(
        (item) => item.audio_id !== record.audio_id
      ),
    ]);
  }


/** The chosen part with its exact stored text, or undefined for the whole paper. */
async function podcastPart(signal: AbortSignal): Promise<PodcastPart | undefined> {
  if (part === "paper") return undefined;
  if (part === "selection") {
    return {
      kind: selection!.kind,
      title: selection!.kind === "section" ? selection!.text : "the highlighted text",
      sources: currentPreview!.source!.sources,
    };
  }
  const { title, page_number, heading_offset } = sections[Number(part)];
  const source = await resolveAudioSource(
    paperId,
    { kind: "section", page_number, heading_offset },
    signal
  );
  return { kind: "section", title, sources: source.sources };
}

async function generate() {
  const signal = lifecycle.current?.signal;

  if (!signal || signal.aborted || actionLock.current) {
    return;
  }

  if (
    !pendingRequest &&
    needsSelection &&
    !currentPreview?.source
  ) {
    return;
  }

  actionLock.current = true;
  setBusy(true);
  setError(null);
  setProgress(null);

  try {
    let request = pendingRequest;

    if (!request && kind === "podcast") {
      // One click makes the whole podcast. The script is kept, so if a later step fails,
      // the next click does not write it again.
      const chosen = await podcastPart(signal);
      if (signal.aborted) return;
      let written = script?.part === scriptPart ? script.script : null;
      if (!written) {
        written = await generatePodcastScript(paperId, mode, duration, signal, chosen);
        if (signal.aborted) return;
        setScript({ part: scriptPart, script: written });
      }
      request = await preparePodcastRequest(paperId, written, newAudioRequestKey(), signal, chosen?.kind);
      if (signal.aborted) return;
      setPendingRequest(request);
    }

    if (!request) {
      const source = selection
        ? currentPreview!.source!
        : await loadWholePaperSource(paperId, signal);

      if (signal.aborted) return;

      request = makeAudioRequest(
        source,
        selection?.kind ?? "paper",
        newAudioRequestKey()
      );

      setPendingRequest(request);
    }

    const record = await createAudioRecord(
      paperId,
      request,
      signal
    );

    if (signal.aborted) return;

    rememberRecord(record);
    setPendingRequest(null);
    setScript(null);

    if (record.job.status === "queued") {
      await runAudio(record.audio_id, signal);
    }

    if (!signal.aborted) {
      setPollVersion((previous) => previous + 1);
    }
  } catch (error) {
    if (signal.aborted) return;

    if (
      error instanceof AudioApiError &&
      [400, 404, 409, 413, 415, 422].includes(error.status)
    ) {
      setPendingRequest(null);
    }

    setError(errorMessage(error));
  } finally {
    if (!signal.aborted) {
      actionLock.current = false;
      setBusy(false);
    }
  }
}


  async function resumeOrRetry() {
    const signal = lifecycle.current?.signal;

    if (
      !selected ||
      !signal ||
      signal.aborted ||
      actionLock.current
    ) {
      return;
    }

    actionLock.current = true;
    setBusy(true);
    setError(null);

    try {
      // Read fresh durable state before choosing an action.
      const current = await getAudioRecord(
        selected.audio_id,
        signal
      );

      if (signal.aborted) return;

      if (current.paper_id !== paperId) {
        throw new Error("Recording belongs to another paper.");
      }

      if (current.job.status === "failed") {
        await retryAudio(current.audio_id, signal);
      } else if (current.job.status === "queued") {
        await runAudio(current.audio_id, signal);
      }

      if (signal.aborted) return;

      const updated = await getAudioRecord(
        current.audio_id,
        signal
      );

      if (signal.aborted) return;

      rememberRecord(updated);
      setProgress(null);
      setPollVersion((previous) => previous + 1);
    } catch (error) {
      if (!signal.aborted) {
        setError(errorMessage(error));
      }
    } finally {
      if (!signal.aborted) {
        actionLock.current = false;
        setBusy(false);
      }
    }
  }

  const active =
    selected?.job.status === "queued" ||
    selected?.job.status === "started";

  const percent = Math.max(
    0,
    Math.min(100, progress?.percent ?? 0)
  );

  return (
    <section className="fa-study-card">
      <div className="flex items-center gap-2">
        <Headphones size={18} />
        <h3 className="fa-heading font-semibold">
          Research audio
        </h3>
      </div>

      <p className="fa-muted mt-2 text-sm">
        Generate spoken audio from your research paper
        and listen while studying.
      </p>


<div className="mt-3 flex flex-wrap gap-2">
  {(["read_aloud", "podcast"] as const).map(value => (
    <button key={value} type="button" className={`fa-button ${kind === value ? "fa-button-primary" : "fa-button-secondary"}`}
      aria-pressed={kind === value} disabled={busy || active || Boolean(pendingRequest)}
      onClick={() => { setKind(value); setScript(null); setError(null); }}>
      {value === "read_aloud" ? "Read aloud" : "Podcast"}
    </button>
  ))}
</div>

{kind === "podcast" && (busy || !pendingRequest) ? (
  <div className="mt-3 space-y-4 rounded-xl border border-[#d8cde8] p-4 text-sm">
    <SectionPicker label="Podcast about" value={part} disabled={busy || active}
      onChange={value => { setPartChoice({ selection, value }); setScript(null); }}
      options={[
        { value: "paper", title: "Whole paper" },
        ...(selection ? [{ value: "selection", title: selection.kind === "section" ? "Highlighted section" : "Highlighted text", page: selection.pageNumber }] : []),
        ...sections.map((section, index) => ({ value: String(index), title: section.title, page: section.page_number })),
      ]} />
    {part === "selection" && (currentPreview?.error
      ? <p role="alert" className="text-xs text-red-700">{currentPreview.error}</p>
      : <p className="fa-muted line-clamp-3 text-xs">{currentPreview?.source ? currentPreview.source.text : "Finding the highlighted text…"}</p>)}
    <Choices label="Format" options={Object.entries(podcastModes)} value={mode} disabled={busy || active}
      onChange={value => { setMode(value as PodcastMode); setScript(null); }} />
    <Choices label="Length" options={[3, 5, 10, 15].map(value => [String(value), `${value} min`])} value={String(duration)} disabled={busy || active}
      onChange={value => { setDuration(Number(value)); setScript(null); }} />
    <p className="fa-muted text-xs">Short sections make shorter podcasts. While listening, you can pause and ask the hosts a question.</p>
  </div>
) : (
<div className="mt-3 rounded-lg border border-[#d8cde8] p-3 text-sm">
  <p className="fa-muted text-xs">Audio source</p>

  {pendingRequest && !busy ? (
    <>
      <p className="font-medium">
        Pending audio request
      </p>

      <p className="mt-1 text-xs">
        Retry the previous request before generating
        audio from a different source.
      </p>

      <p className="mt-2 max-h-40 overflow-y-auto whitespace-pre-wrap text-xs">
        {pendingRequest.kind === "podcast"
          ? (pendingRequest.generation.podcast_script as PodcastScript).transcript
          : pendingRequest.text}
      </p>
    </>
  ) : selection ? (
    <>
      <p className="font-medium">
        {selection.kind === "selection"
          ? "Selected text"
          : "Selected section"}
        {" - Page "}
        {selection.pageNumber}
      </p>

      {!currentPreview && (
        <p role="status" className="mt-2 text-xs">
          Resolving selected source...
        </p>
      )}

      {currentPreview?.error && (
        <p role="alert" className="mt-2 text-xs text-red-700">
          {currentPreview.error}
        </p>
      )}

      {currentPreview?.source && (
        <>
          <p className="fa-muted mt-2 text-xs">
            Source preview
          </p>

          <div className="mt-1 max-h-48 overflow-y-auto whitespace-pre-wrap rounded-md bg-[#f3eff8] p-2 text-xs leading-5">
            {currentPreview.source.text}
          </div>

          {selection.kind === "section" && (
            <p className="fa-muted mt-2 text-xs">
              Section boundaries are detected
              automatically. Review the preview before
              generating audio.
            </p>
          )}
        </>
      )}

      <button
        type="button"
        disabled={busy}
        onClick={onClearSelection}
        className="mt-2 text-xs font-medium text-[#665185] underline disabled:opacity-50"
      >
        Use entire paper instead
      </button>
    </>
  ) : (
    <>
      <p className="font-medium">Entire paper</p>

      <p className="fa-muted mt-1 text-xs">
        Highlight PDF text to read a selection, or
        highlight a heading, such as Abstract or
        1. Introduction, to read a section.
      </p>
    </>
  )}
</div>
)}

<button
  type="button"
  disabled={
    busy ||
    active ||
    loading ||
    Boolean(
      !pendingRequest &&
      needsSelection &&
      !currentPreview?.source
    )
  }
  onClick={() => void generate()}
  className="mt-3 w-full rounded-lg bg-[#665185] px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
>
  {busy
    ? kind === "podcast" && !script && !pendingRequest && !active ? "Writing the podcast… (about a minute)" : "Creating the audio…"
    : pendingRequest
      ? "Retry audio request"
      : kind === "podcast"
        ? "Create podcast"
        : "Create audio"}
</button>


      {loading && (
        <p role="status" className="fa-muted mt-2 text-xs">
          Loading saved recordings...
        </p>
      )}

      {error && (
        <div
          role="alert"
          className="mt-3 rounded-lg bg-red-50 p-2 text-sm text-red-800"
        >
          <p>{error}</p>

          <button
            type="button"
            className="mt-1 underline"
            onClick={() => {
              setError(null);
              setRefreshCount((previous) => previous + 1);
            }}
          >
            Refresh recordings
          </button>
        </div>
      )}

      {active && (
        <div
          role="status"
          className="mt-3 space-y-2 rounded-lg border border-[#d8cde8] p-3"
        >
          <div className="flex justify-between text-sm">
            <span>
              {progress?.status === "started"
                ? "Generating speech..."
                : "Waiting for audio worker..."}
            </span>

            <span>{percent}%</span>
          </div>

          <progress
            value={percent}
            max={100}
            aria-label="Audio generation progress"
            className="w-full accent-[#665185]"
          />

          {progress && (
            <p className="fa-muted text-xs">
              Steps: {progress.done}/{progress.total}
              {" · "}
              Attempts: {progress.attempts}
            </p>
          )}

          {progress?.synthesizer && (
            <p className="fa-muted text-xs">
              Engine: {progress.synthesizer}
            </p>
          )}

          <button
            type="button"
            disabled={busy}
            onClick={() => void resumeOrRetry()}
            className="text-xs font-medium text-[#665185] underline"
          >
            Resume / check status
          </button>
        </div>
      )}

      {selected?.job.status === "failed" && (
        <div
          role="alert"
          className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800"
        >
          <p>
            {progress?.error ??
              selected.job.error_message ??
              "Audio generation failed."}
          </p>

          <button
            type="button"
            disabled={busy}
            onClick={() => void resumeOrRetry()}
            className="mt-2 font-medium underline"
          >
            Retry generation
          </button>
        </div>
      )}

      {records.length > 0 && (
        <div className="mt-4">
          <h4 className="mb-2 text-sm font-semibold">
            Saved recordings
          </h4>

          <div className="max-h-48 space-y-2 overflow-y-auto">
            {records.map((record) => (
              <button
                key={record.audio_id}
                type="button"
                disabled={busy}
                aria-pressed={
                  selected?.audio_id === record.audio_id
                }
                onClick={() => {
                  setSelected(record);
                  setProgress(null);
                  setError(null);
                  setPollVersion((previous) => previous + 1);
                }}
                className={`w-full rounded-lg border p-2 text-left text-sm ${
                  selected?.audio_id === record.audio_id
                    ? "border-[#665185] bg-[#e6dff0]"
                    : "border-[#d8cde8] bg-[#fffdf8]"
                }`}
              >
                <span className="block font-medium">
                  {new Date(record.created_at).toLocaleString()}
                </span>

                <span className="fa-muted text-xs">
                  {record.kind === "podcast" ? `Podcast · ${podcastModes[record.podcast_mode as PodcastMode] ?? record.podcast_mode} · ${(record.generation?.podcast_script as PodcastScript | undefined)?.section ?? "Whole paper"}` : record.source_kind}
                  {" · "}
                  {record.job.status}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {selected?.job.status === "finished" && selected.kind === "podcast" && (
        <p className="fa-muted mt-3 text-xs">
          {selected.generation.podcast_script
            ? describeScript(selected.generation.podcast_script as PodcastScript)
            : "Podcast"}
        </p>
      )}
      {selected?.job.status === "finished" && (
        <AudioPlayer
          key={selected.audio_id}
          record={selected}
        />
      )}
    </section>
  );
}

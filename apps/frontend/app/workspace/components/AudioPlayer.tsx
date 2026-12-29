
"use client";

import { useRef, useState } from "react";
import { Headphones } from "lucide-react";

import {
  audioContentUrl,
  type AudioRecord,
  type AudioSegment,
} from "../audioApi";
import { segmentSpeaker, type PodcastScript } from "../podcastApi";
import AskHosts from "./AskHosts";

type Props = {
  record: AudioRecord;
};

function formatTime(milliseconds: number): string {
  const seconds = Math.floor(milliseconds / 1000);

  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;

  return `${minutes}:${String(remainder).padStart(2, "0")}`;
}

export default function AudioPlayer({ record }: Props) {
  const audioRef = useRef<HTMLAudioElement>(null);

  const [currentTime, setCurrentTime] = useState(0);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  if (
    record.job.status !== "finished" ||
    !record.content_url
  ) {
    return null;
  }

  const segments = record.segments ?? [];

  const script = record.kind === "podcast"
    ? record.generation.podcast_script as PodcastScript | undefined
    : undefined;

  const contentUrl = audioContentUrl(
    record.audio_id,
    record.content_url
  );

  function seekToSegment(segment: AudioSegment) {
    const audio = audioRef.current;

    if (
      !audio ||
      segment.start_ms == null ||
      audio.readyState < 1
    ) {
      return;
    }

    const target = segment.start_ms / 1000;

    audio.currentTime = Number.isFinite(audio.duration)
      ? Math.min(target, audio.duration)
      : target;

    setCurrentTime(audio.currentTime * 1000);
  }

  function retryPlayback() {
    const audio = audioRef.current;

    if (!audio) return;

    setError(null);
    setLoading(true);
    setCurrentTime(0);

    audio.load();
  }

  function segmentPages(segment: AudioSegment): number[] {
    const pages = segment.source_positions.flatMap(
      (position) => {
        const source = record.sources.find(
          (item) => item.position === position
        );

        return source ? [source.page_number] : [];
      }
    );

    return [...new Set(pages)].sort((a, b) => a - b);
  }

  return (
    <div className="mt-3 space-y-3 rounded-xl border border-[#d8cde8] bg-[#fffdf8] p-3">
      <div className="flex items-center gap-2">
        <Headphones size={18} />

        <h3 className="font-semibold">
          Research audio
        </h3>
      </div>

      {record.job.cursor?.synthesizer === "fake-silent" && (
        <p role="status" className="rounded bg-amber-50 p-2 text-xs text-amber-900">
          Test recording: the configured fake speech engine produces silence, not audible speech.
        </p>
      )}

      {record.byte_count != null && (
        <p className="fa-muted text-xs">
          {record.media_type ?? "Audio"} ·{" "}
          {(record.byte_count / 1024).toFixed(1)} KiB
        </p>
      )}

      <audio
        ref={audioRef}
        src={contentUrl}
        controls
        preload="metadata"
        className="w-full"
        aria-label="Research audio recording"
        onLoadStart={() => setLoading(true)}
        onLoadedMetadata={() => {
          setLoading(false);

          if (audioRef.current) {
            audioRef.current.playbackRate = playbackRate;
          }
        }}
        onCanPlay={() => setLoading(false)}
        onWaiting={() => setLoading(true)}
        onPlaying={() => setLoading(false)}
        onPause={() => setLoading(false)}
        onEnded={() => setLoading(false)}
        onTimeUpdate={(event) => {
          setCurrentTime(
            event.currentTarget.currentTime * 1000
          );
        }}
        onError={() => {
          setLoading(false);

          setError(
            "The audio recording could not be loaded."
          );
        }}
      >
        Your browser does not support audio playback.
      </audio>

      {loading && !error && (
        <p
          role="status"
          className="fa-muted text-xs"
        >
          Loading audio…
        </p>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg bg-red-50 p-2 text-sm text-red-800"
        >
          {error}

          <button
            type="button"
            className="ml-2 underline"
            onClick={retryPlayback}
          >
            Retry playback
          </button>
        </div>
      )}

      {script && (
        <AskHosts
          audioId={record.audio_id}
          pause={() => {
            audioRef.current?.pause();
            return (audioRef.current?.currentTime ?? 0) * 1000;
          }}
          resume={() => void audioRef.current?.play().catch(() => undefined)}
        />
      )}

      <label className="flex items-center justify-between gap-2 text-sm">
        Playback speed

        <select
          value={playbackRate}
          aria-label="Playback speed"
          className="rounded-md border border-[#d8cde8] bg-white px-2 py-1"
          onChange={(event) => {
            const rate = Number(event.target.value);

            setPlaybackRate(rate);

            if (audioRef.current) {
              audioRef.current.playbackRate = rate;
            }
          }}
        >
          {[0.75, 1, 1.25, 1.5, 2].map((rate) => (
            <option key={rate} value={rate}>
              {rate}x
            </option>
          ))}
        </select>
      </label>

      <div className="border-t border-[#d8cde8] pt-3">
        <h4 className="mb-2 text-sm font-semibold">
          Transcript
        </h4>

        {segments.length === 0 ? (
          <p className="whitespace-pre-wrap text-sm">
            {record.transcript ??
              "No transcript is available."}
          </p>
        ) : (
          <div className="max-h-72 space-y-2 overflow-y-auto">
            {segments.map((segment, index) => {
              const pages = segmentPages(segment);
              const speaker = segmentSpeaker(script, segments.length, index, segment.text);

              const timed =
                segment.start_ms != null &&
                segment.end_ms != null;

              const active =
                timed &&
                currentTime >= segment.start_ms! &&
                currentTime < segment.end_ms!;

              return (
                <div
                  key={index}
                  aria-current={active ? "true" : undefined}
                  className={`rounded-lg border p-2 ${
                    active
                      ? "border-[#665185] bg-[#e6dff0]"
                      : "border-[#d8cde8] bg-[#fffdf8]"
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                    <span className="fa-muted">
                      {speaker && <strong className="mr-2 text-[#665185]">{speaker}</strong>}
                      {pages.length > 0
                        ? `Page${pages.length > 1 ? "s" : ""} ${pages.join(", ")}`
                        : "Source unavailable"}
                    </span>

                    {timed && (
                      <button
                        type="button"
                        disabled={loading || Boolean(error)}
                        onClick={() =>
                          seekToSegment(segment)
                        }
                        className="font-medium text-[#665185] underline disabled:opacity-50"
                        aria-label={`Seek to transcript segment ${index + 1}`}
                      >
                        {formatTime(segment.start_ms!)}
                      </button>
                    )}
                  </div>

                  <p className="whitespace-pre-wrap break-words text-sm">
                    {segment.text}
                  </p>
                  {segment.evidence && segment.evidence.length > 0 && (
                    <details className="mt-1 text-xs">
                      <summary className="cursor-pointer font-medium">Source quotations</summary>
                      {segment.evidence.map((item, n) => {
                        const source = record.sources.find(value => value.position === item.source_position);
                        return <p key={n} className="fa-muted mt-1 break-words">Page {source?.page_number ?? "unknown"}: {item.quote}</p>;
                      })}
                    </details>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

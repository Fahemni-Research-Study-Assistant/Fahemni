"use client";

import { useEffect, useRef, useState } from "react";
import { MessageCircleQuestion } from "lucide-react";

import { askHosts, type PodcastAnswer } from "../podcastApi";

type Props = {
  audioId: string;
  /** Pauses the recording and returns the position in milliseconds. */
  pause: () => number;
  resume: () => void;
};

/** Lets the listener stop the podcast, ask about what was just said, and carry on. */
export default function AskHosts({ audioId, pause, resume }: Props) {
  const [position, setPosition] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<PodcastAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);

  function stop() {
    request.current?.abort();
    window.speechSynthesis?.cancel();
  }

  useEffect(() => stop, []);

  async function ask() {
    const text = question.trim();
    if (text.length < 3 || busy || position == null) return;
    stop();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError(null);
    setAnswer(null);
    try {
      const reply = await askHosts(audioId, text, position, controller.signal);
      if (!controller.signal.aborted) setAnswer(reply);
    } catch (reason) {
      if (!controller.signal.aborted) {
        setError(reason instanceof Error ? reason.message : "The hosts could not answer.");
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function speak(text: string) {
    window.speechSynthesis.cancel();
    const speech = new SpeechSynthesisUtterance(text);
    speech.lang = "en-US";
    window.speechSynthesis.speak(speech);
  }

  if (position == null) {
    return (
      <button
        type="button"
        className="fa-button fa-button-secondary flex w-full items-center justify-center gap-2"
        onClick={() => setPosition(pause())}
      >
        <MessageCircleQuestion size={16} aria-hidden="true" />
        Pause and ask a question
      </button>
    );
  }

  return (
    <div className="space-y-2 rounded-lg border border-[#d8cde8] bg-[#f3eff8] p-3 text-sm">
      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          void ask();
        }}
      >
        <label className="block font-medium">
          Ask about what you just heard
          <input
            autoFocus
            value={question}
            maxLength={500}
            placeholder="For example: What does that mean?"
            className="mt-1 block w-full rounded border border-[#d8cde8] bg-white p-2 font-normal"
            onChange={(event) => setQuestion(event.target.value)}
          />
        </label>
        <button
          type="submit"
          disabled={busy || question.trim().length < 3}
          className="w-full rounded-lg bg-[#665185] px-3 py-2 font-medium text-white disabled:opacity-50"
        >
          {busy ? "The host is thinking…" : "Ask"}
        </button>
      </form>

      {error && <p role="alert" className="text-red-800">{error}</p>}

      {answer && (
        <div role="status" className="space-y-1 rounded-lg bg-[#fffdf8] p-2">
          <p className="whitespace-pre-wrap break-words">{answer.answer}</p>
          {answer.sources.length > 0 && (
            <details className="text-xs" open={!answer.answered}>
              <summary className="cursor-pointer font-medium">
                From page {[...new Set(answer.sources.map((item) => item.page_number))].join(", ")}
              </summary>
              {answer.sources.map((item, index) => (
                <p key={index} className="fa-muted mt-1 break-words">
                  Page {item.page_number}: {item.quote}
                </p>
              ))}
            </details>
          )}
          {"speechSynthesis" in window && (
            <button type="button" className="text-xs text-[#665185] underline" onClick={() => speak(answer.answer)}>
              Hear the answer
            </button>
          )}
        </div>
      )}

      <button
        type="button"
        className="fa-button fa-button-secondary w-full"
        onClick={() => {
          stop();
          setBusy(false);
          setPosition(null);
          setQuestion("");
          setAnswer(null);
          setError(null);
          resume();
        }}
      >
        Continue listening
      </button>
    </div>
  );
}

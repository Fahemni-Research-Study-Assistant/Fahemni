"use client";

import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

type GeneralStudyAnswer = {
  mode: "general_knowledge";
  answer: string;
  citations: [];
  model_name: string;
};

function isGeneralStudyAnswer(
  value: unknown,
): value is GeneralStudyAnswer {
  if (!value || typeof value !== "object") return false;

  const data = value as Record<string, unknown>;

  return (
    data.mode === "general_knowledge" &&
    typeof data.answer === "string" &&
    data.answer.trim().length > 0 &&
    Array.isArray(data.citations) &&
    data.citations.length === 0 &&
    typeof data.model_name === "string" &&
    data.model_name.trim().length > 0
  );
}

export default function GeneralStudyPanel() {
  const [question, setQuestion] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [answer, setAnswer] =
    useState<GeneralStudyAnswer | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const request = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => request.current?.abort();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const normalized = question.trim();

    if (request.current) return;

    if (!normalized || Array.from(normalized).length > 2000) {
      setError("Enter a question between 1 and 2,000 characters.");
      return;
    }

    const controller = new AbortController();

    request.current = controller;
    setLoading(true);
    setError("");
    setAnswer(null);
    setSubmitted(normalized);

    try {
      const response = await fetch("/backend/study/ask", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          question: normalized,
        }),
        signal: controller.signal,
        cache: "no-store",
      });

      if (!response.ok) {
        const messages: Record<number, string> = {
          422: "Please enter a valid study question.",
          500: "The language model configuration is invalid.",
          502: "A valid answer could not be generated. Please retry.",
          503: "The language model is unavailable. Please retry.",
        };

        throw new Error(
          messages[response.status] ??
            `General study request failed (HTTP ${response.status}).`,
        );
      }

      const data: unknown = await response.json();

      if (!isGeneralStudyAnswer(data)) {
        throw new Error(
          "The API returned an invalid general study response.",
        );
      }

      if (!controller.signal.aborted) {
        setAnswer(data);
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(
          cause instanceof Error
            ? cause.message
            : "Unable to generate an answer.",
        );
      }
    } finally {
      if (request.current === controller) {
        request.current = null;
        setLoading(false);
      }
    }
  }

  function cancel() {
    request.current?.abort();
    request.current = null;
    setLoading(false);
    setError("");
  }

  return (
    <section
      className="fa-study-card min-w-0"
      aria-labelledby="general-study-heading"
    >
      <h3
        id="general-study-heading"
        className="fa-heading text-lg"
      >
        General Study
      </h3>

      <p className="fa-muted mt-2 text-xs leading-5">
        Ask educational questions without uploading a paper.
        Answers are general knowledge, not verified paper
        evidence, and may contain inaccuracies.
      </p>

      <form onSubmit={submit} className="mt-3 space-y-3">
        <Label
          htmlFor="general-study-question"
          className="block text-sm font-medium"
        >
          General study question
        </Label>

        <Textarea
          id="general-study-question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          maxLength={2000}
          rows={4}
          required
          disabled={loading}
          className="min-h-24 bg-white p-3 text-sm"
          placeholder="Explain a concept..."
        />

        <p className="fa-muted text-xs">
          {question.length}/2000 characters
        </p>

        <Button
          type="submit"
          disabled={loading || !question.trim()}
          variant="secondary" className="min-h-11 w-full whitespace-normal"
        >
          {loading ? "Generating answer..." : "Ask general question"}
        </Button>

        {loading && (
          <Button
            type="button"
            onClick={cancel}
            variant="outline" className="min-h-11 w-full whitespace-normal"
          >
            Cancel request
          </Button>
        )}
      </form>

      {loading && (
        <p role="status" className="fa-muted mt-3 text-sm">
          Generating a general knowledge answer.
        </p>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-red-800">
          {error}
        </p>
      )}

      {answer && (
        <div
          role="region"
          aria-label="General study answer"
          aria-live="polite"
          className="mt-4 min-w-0 space-y-2"
        >
          <p className="text-xs font-semibold">
            General knowledge — no verified citations
          </p>

          <p className="break-words text-sm font-medium">
            {submitted}
          </p>

          <p className="whitespace-pre-wrap break-words text-sm leading-6">
            {answer.answer}
          </p>

          <p className="fa-muted break-all text-xs">
            Model: {answer.model_name}
          </p>
        </div>
      )}
    </section>
  );
}

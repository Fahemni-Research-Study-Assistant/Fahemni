// Questions about the open paper, or general study questions without a paper.

import type { EquationPicture } from "./equation";

export type ChatSource = { page_number: number; quote: string };

export type ChatAnswer = {
  /** "equation" is read by the model from the picture of an equation. */
  kind: "paper" | "general" | "equation";
  /** False when the paper does not contain the answer. */
  answered: boolean;
  text: string;
  sources: ChatSource[];
  /** Numbers of equations of this paper that the reader could ask about. */
  equations: string[];
  picture?: EquationPicture;
};

export type ChatMessage = { id: number; question: string; answer: ChatAnswer };

const MAX_HISTORY = 4;

async function post(url: string, body: unknown, signal?: AbortSignal): Promise<Record<string, unknown>> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
    cache: "no-store",
  });

  if (!response.ok) {
    const messages: Record<number, string> = {
      404: "This paper is no longer stored. Upload it again.",
      422: "Please enter a valid question.",
      500: "The language model configuration is invalid.",
      502: "A valid answer could not be generated. Please try again.",
      503: "The language model is unavailable. Please try again.",
    };
    throw new Error(messages[response.status] ?? `The question failed (HTTP ${response.status}).`);
  }

  const data: unknown = await response.json();
  return data && typeof data === "object" ? data as Record<string, unknown> : {};
}

/** Earlier answers, so that "explain it more simply" works. */
export function chatHistory(messages: ChatMessage[]) {
  return messages
    .filter(({ answer }) => answer.answered)
    .slice(-MAX_HISTORY)
    .map(({ question, answer }) => ({ question, answer: Array.from(answer.text).slice(0, 4000).join(""), general: answer.kind !== "paper" }));
}

export async function askPaper(
  paperId: string, question: string, messages: ChatMessage[], signal?: AbortSignal, picture?: EquationPicture,
): Promise<ChatAnswer> {
  const data = await post(
    `/backend/papers/${encodeURIComponent(paperId)}/chat`, {
      question, history: chatHistory(messages),
      ...(picture && { equation: picture.label, picture: picture.url.slice(picture.url.indexOf(",") + 1) }),
    }, signal,
  );
  if (typeof data.answer !== "string" || !data.answer.trim() || !Array.isArray(data.sources)) {
    throw new Error("The API returned an invalid answer.");
  }
  return {
    kind: picture ? "equation" : data.general === true ? "general" : "paper", answered: data.answered === true, text: data.answer,
    sources: data.sources as ChatSource[], equations: Array.isArray(data.equations) ? data.equations as string[] : [],
    ...(picture && { picture }),
  };
}

export async function askGeneral(question: string, signal?: AbortSignal): Promise<ChatAnswer> {
  const data = await post("/backend/study/ask", { question }, signal);
  // General answers must never look as if they came from a paper.
  if (
    data.mode !== "general_knowledge" || typeof data.answer !== "string" || !data.answer.trim() ||
    !Array.isArray(data.citations) || data.citations.length > 0
  ) {
    throw new Error("The API returned an invalid general study response.");
  }
  return { kind: "general", answered: true, text: data.answer, sources: [], equations: [] };
}

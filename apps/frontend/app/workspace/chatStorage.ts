// Keeps the chat of each paper in this browser. The app has no accounts, so a chat in the
// shared database would be visible to everyone.

import type { ChatMessage } from "./chatApi";

const MAX_SAVED = 50;
const key = (paperId: string) => `fahemni-chat:${paperId}`;

function isMessage(value: unknown): value is ChatMessage {
  const message = value as ChatMessage | null;
  return typeof message?.id === "number" && typeof message.question === "string" &&
    typeof message.answer?.text === "string" && ["paper", "general", "equation"].includes(message.answer.kind) &&
    Array.isArray(message.answer.sources) && Array.isArray(message.answer.equations);
}

export function loadChat(paperId: string | null): ChatMessage[] {
  if (paperId === null) return [];
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key(paperId)) ?? "[]");
    return Array.isArray(saved) ? saved.filter(isMessage) : [];
  } catch {
    return []; // blocked storage or a damaged entry must not break the chat
  }
}

export function saveChat(paperId: string | null, messages: ChatMessage[]) {
  if (paperId === null) return;
  const recent = messages.slice(-MAX_SAVED);
  // The pictures of equations take the most space; without room for them the text is still saved.
  const textOnly = recent.map((message) => ({ ...message, answer: { ...message.answer, picture: undefined } }));
  for (const version of [recent, textOnly]) {
    try {
      if (version.length) localStorage.setItem(key(paperId), JSON.stringify(version));
      else localStorage.removeItem(key(paperId));
      return;
    } catch {
      // Storage is full or blocked.
    }
  }
}

// The chat of each paper is saved in the account of the reader.

import type { ChatMessage } from "./chatApi";

const MAX_SAVED = 50;
const url = (paperId: string) => `/backend/papers/${encodeURIComponent(paperId)}/saved-chat`;
/** Before there were accounts, chats were kept in the browser. */
const oldKey = (paperId: string) => `fahemni-chat:${paperId}`;

function isMessage(value: unknown): value is ChatMessage {
  const message = value as ChatMessage | null;
  return typeof message?.id === "number" && typeof message.question === "string" &&
    typeof message.answer?.text === "string" && ["paper", "general", "equation"].includes(message.answer.kind) &&
    Array.isArray(message.answer.sources) && Array.isArray(message.answer.equations);
}

function oldChat(paperId: string): ChatMessage[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(oldKey(paperId)) ?? "[]");
    return Array.isArray(saved) ? saved.filter(isMessage) : [];
  } catch {
    return []; // blocked storage or a damaged entry must not break the chat
  }
}

function forgetOldChat(paperId: string) {
  try { localStorage.removeItem(oldKey(paperId)); } catch { /* blocked storage */ }
}

export async function loadChat(paperId: string): Promise<ChatMessage[]> {
  const response = await fetch(url(paperId), { cache: "no-store" });
  if (!response.ok) throw new Error("Unable to load the saved chat.");
  const saved = ((await response.json()).messages as unknown[]).filter(isMessage);
  if (saved.length) return saved;
  const old = oldChat(paperId);
  if (old.length) await saveChat(paperId, old).catch(() => {}); // stays in the browser until it is moved
  return old;
}

export async function saveChat(paperId: string, messages: ChatMessage[]): Promise<void> {
  const recent = messages.slice(-MAX_SAVED);
  // The pictures of equations take the most space; without room for them the text is still saved.
  const textOnly = recent.map((message) => ({ ...message, answer: { ...message.answer, picture: undefined } }));
  for (const version of [recent, textOnly]) {
    const response = await fetch(url(paperId), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: version }),
    });
    if (response.ok) {
      forgetOldChat(paperId);
      return;
    }
    if (response.status !== 413) break;
  }
  throw new Error("Unable to save the chat.");
}

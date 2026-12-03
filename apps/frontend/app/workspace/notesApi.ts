import type { StudyNote } from "./components/PDFReader";

export type NoteDraft = {
  paperId: string;
  text: string;
  pageNumber: number;
};

type NoteResponse = {
  note_id: string;
  paper_id: string;
  text: string;
  page_number: number | null;
  created_at: string;
};

function endpoint(paperId: string) {
  return `/backend/papers/${encodeURIComponent(paperId)}/notes`;
}

async function checkResponse(response: Response, action: string) {
  if (response.ok) return;
  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? ` ${body.detail}` : "";
  throw new Error(`${action} failed (HTTP ${response.status}).${detail}`);
}

function mapNote(row: NoteResponse, paperId: string): StudyNote {
  if (!row || row.paper_id !== paperId || typeof row.note_id !== "string" ||
      typeof row.text !== "string" || typeof row.created_at !== "string" ||
      (row.page_number !== null && (!Number.isInteger(row.page_number) || row.page_number < 1))) {
    throw new Error("The API returned an invalid note.");
  }
  return {
    id: row.note_id,
    paperId: row.paper_id,
    text: row.text,
    pageNumber: row.page_number,
    createdAt: row.created_at,
  };
}

export async function createNote(draft: NoteDraft): Promise<StudyNote> {
  const text = draft.text.trim();
  if (!text || Array.from(text).length > 20000) {
    throw new Error("Select between 1 and 20,000 characters.");
  }
  const response = await fetch(endpoint(draft.paperId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, page_number: draft.pageNumber }),
  });
  await checkResponse(response, "Saving note");
  return mapNote(await response.json(), draft.paperId);
}

export async function listNotes(paperId: string, signal: AbortSignal): Promise<StudyNote[]> {
  const notes: StudyNote[] = [];
  const limit = 100;
  for (let offset = 0; ; offset += limit) {
    const response = await fetch(`${endpoint(paperId)}?offset=${offset}&limit=${limit}`, {
      method: "GET",
      cache: "no-store",
      signal,
    });
    await checkResponse(response, "Loading notes");
    const rows: NoteResponse[] = await response.json();
    if (!Array.isArray(rows)) throw new Error("The API returned an invalid notes list.");
    notes.push(...rows.map((row) => mapNote(row, paperId)));
    if (rows.length < limit) return notes;
  }
}

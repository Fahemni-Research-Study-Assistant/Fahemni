// Difficult terms of the open paper, explained by the AI and saved in the database.

export type JargonEntry = {
  id: string;
  term: string;
  definition: string;
  /** "paper": the explanation follows the paper; otherwise it is general knowledge. */
  origin: "paper" | "additional_background";
  pageNumber: number | null;
  quote: string | null;
};

type JargonResponse = {
  jargon_id: string; paper_id: string; term: string; definition: string;
  explanation_origin: JargonEntry["origin"]; page_number: number | null; quote: string | null;
};

const PAGE_SIZE = 100;

function endpoint(paperId: string) {
  return `/backend/papers/${encodeURIComponent(paperId)}/jargon`;
}

function mapEntry(row: JargonResponse, paperId: string): JargonEntry {
  if (!row || row.paper_id !== paperId || typeof row.jargon_id !== "string" || typeof row.term !== "string" ||
      typeof row.definition !== "string") {
    throw new Error("The API returned an invalid term.");
  }
  return {
    id: row.jargon_id, term: row.term, definition: row.definition, origin: row.explanation_origin,
    pageNumber: row.page_number ?? null, quote: row.quote ?? null,
  };
}

async function entries(response: Response, paperId: string) {
  const rows: unknown = await response.json();
  if (!Array.isArray(rows)) throw new Error("The API returned an invalid list of terms.");
  return rows.map((row) => mapEntry(row as JargonResponse, paperId));
}

export async function listJargon(paperId: string, signal?: AbortSignal): Promise<JargonEntry[]> {
  const all: JargonEntry[] = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const response = await fetch(`${endpoint(paperId)}?offset=${offset}&limit=${PAGE_SIZE}`, { cache: "no-store", signal });
    if (!response.ok) throw new Error(`Your saved terms could not be loaded (HTTP ${response.status}).`);
    const rows = await entries(response, paperId);
    all.push(...rows);
    if (rows.length < PAGE_SIZE) return all;
  }
}

/** Explains one term, or finds and explains the important terms of the paper. */
export async function explainJargon(paperId: string, term: string | null, signal?: AbortSignal): Promise<JargonEntry[]> {
  const response = await fetch(`${endpoint(paperId)}/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(term === null ? {} : { term: Array.from(term).slice(0, 2000).join("") }),
    cache: "no-store",
    signal,
  });
  if (!response.ok) {
    const messages: Record<number, string> = {
      404: "This paper is no longer stored. Upload it again.",
      422: "Choose one term of at most eight words.",
      502: term === null ? "The key terms could not be explained. Please try again." : `“${term}” could not be explained.`,
      503: "The language model is unavailable. Please try again.",
    };
    throw new Error(messages[response.status] ?? `The explanation failed (HTTP ${response.status}).`);
  }
  return entries(response, paperId);
}

export async function deleteJargon(paperId: string, id: string): Promise<void> {
  const response = await fetch(`${endpoint(paperId)}/${encodeURIComponent(id)}`, { method: "DELETE" });
  // Already gone is what the reader wanted.
  if (!response.ok && response.status !== 404) throw new Error(`The term could not be removed (HTTP ${response.status}).`);
}

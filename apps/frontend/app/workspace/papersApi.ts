export type SavedPaper = {
  paper_id: string;
  filename: string;
  title: string | null;
  page_count: number;
  created_at: string;
  has_file: boolean;
};

export const PAGE_SIZE = 50;

async function failure(response: Response) {
  const body = await response.json().catch(() => null);
  return new Error(typeof body?.detail === "string" ? body.detail : `The server had a problem (HTTP ${response.status}).`);
}

export async function listPapers(search = "", offset = 0, signal?: AbortSignal): Promise<{ total: number; papers: SavedPaper[] }> {
  const query = new URLSearchParams({ search, offset: String(offset), limit: String(PAGE_SIZE) });
  const response = await fetch(`/backend/papers?${query}`, { cache: "no-store", signal });
  if (!response.ok) throw await failure(response);
  const data = await response.json();
  if (!Array.isArray(data?.papers) || typeof data.total !== "number") throw new Error("The server sent an unexpected answer.");
  return data;
}

/** The PDF of a saved paper; null when it was added before PDFs were kept. */
export async function loadPdf(paperId: string, signal?: AbortSignal): Promise<Blob | null> {
  const response = await fetch(`/backend/papers/${encodeURIComponent(paperId)}/file`, { cache: "no-store", signal });
  if (response.status === 404) return null;
  if (!response.ok) throw await failure(response);
  return response.blob();
}

/** The names of the comparisons that contain a paper. */
export async function paperCollections(paperId: string): Promise<string[]> {
  const response = await fetch(`/backend/papers/${encodeURIComponent(paperId)}/collections`, { cache: "no-store" });
  if (!response.ok) throw await failure(response);
  return response.json();
}

export async function deletePaper(paperId: string): Promise<void> {
  const response = await fetch(`/backend/papers/${encodeURIComponent(paperId)}`, { method: "DELETE" });
  // 404: already deleted, for example in another tab.
  if (!response.ok && response.status !== 404) throw await failure(response);
}

/** The name of a paper that is no longer in the list on screen; null when it is not this person's. */
export async function paperName(paperId: string, signal?: AbortSignal): Promise<string | null> {
  const response = await fetch(`/backend/papers/${encodeURIComponent(paperId)}`, { cache: "no-store", signal });
  if (response.status === 404 || response.status === 422) return null;
  if (!response.ok) throw await failure(response);
  return (await response.json()).filename;
}

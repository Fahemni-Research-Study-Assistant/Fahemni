import { api, type Evidence } from './liveApi';

type StoredPassage = {
  passage_id: string;
  page_number: number;
  passage_number: number;
  text: string;
};

type StoredPaper = {
  paper_id: string;
  filename: string;
  title: string | null;
  page_count: number;
  passages: StoredPassage[];
};

export type EvidencePage = {
  paperName: string;
  page: number;
  pageCount: number;
  passages: StoredPassage[];
  citedPassageId: string;
  quoteMatches: boolean;
};

const compact = (value: string) => value.replace(/\s+/g, ' ').trim();

// Resolve the exact stored paper, page and passage; never silently substitute
// another page when an evidence reference is stale or invalid.
export async function loadEvidencePage(
  evidence: Evidence,
  signal?: AbortSignal,
): Promise<EvidencePage> {
  const paper = await api<StoredPaper>(
    `/papers/${encodeURIComponent(evidence.paper_id)}`,
    { signal },
  );
  if (paper.paper_id !== evidence.paper_id) {
    throw new Error('The stored paper does not match the evidence reference.');
  }
  if (!Number.isInteger(evidence.page) || evidence.page < 1 || evidence.page > paper.page_count) {
    throw new Error('The referenced page is outside the stored paper.');
  }
  const passages = paper.passages.filter(passage => passage.page_number === evidence.page);
  const cited = passages.find(passage => passage.passage_id === evidence.passage_id);
  if (!cited) {
    throw new Error('The referenced passage was not found on this page.');
  }
  const quote = compact(evidence.quote);
  return {
    paperName: paper.title || paper.filename || paper.paper_id,
    page: evidence.page,
    pageCount: paper.page_count,
    passages,
    citedPassageId: cited.passage_id,
    quoteMatches: quote.length > 0 && compact(cited.text).includes(quote),
  };
}

// The user gives the page and the sentence; the passage that holds it is found here.
export async function findPassage(evidence: Evidence): Promise<Evidence> {
  const paper = await api<StoredPaper>(`/papers/${encodeURIComponent(evidence.paper_id)}`);
  const quote = compact(evidence.quote);
  const found = paper.passages.filter(({ page_number, text }) =>
    page_number === evidence.page && quote && compact(text).includes(quote));
  const passage = found.find(({ passage_id }) => passage_id === evidence.passage_id) ?? found[0];
  if (!passage) {
    throw new Error(`This sentence was not found on page ${evidence.page}. Copy it exactly from the paper.`);
  }
  return { ...evidence, passage_id: passage.passage_id };
}

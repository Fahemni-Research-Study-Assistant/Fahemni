import type { StudyCitation } from './studyApi';

export type Source = { passage_id: string; page_number: number; source_id: string; text: string; start_offset: number | null; end_offset: number | null };
export type Jargon = { jargon_id: string; paper_id: string; term: string; definition: string; explanation_origin: 'paper' | 'additional_background'; page_number: number | null; passage_id: string | null; quote: string | null };

export function resolveCitation(paperId: string, citation: StudyCitation, paper: {paper_id: string; passages: Source[]}) {
  if (paper.paper_id !== paperId || citation.paper_id !== paperId) throw new Error('Source belongs to another paper.');
  const matches = paper.passages.filter(p => p.page_number === citation.page_number && p.source_id === citation.source_id && (p.passage_id === citation.passage_id || /^\d+$/.test(citation.passage_id.slice(p.passage_id.length + 2)) && citation.passage_id.startsWith(`${p.passage_id}-c`)));
  if (matches.length !== 1) throw new Error('The cited passage could not be resolved.');
  const passage = matches[0];
  const start = citation.start_offset, end = citation.end_offset;
  const base = passage.start_offset ?? 0;
  const limit = passage.end_offset ?? (base + Array.from(passage.text).length);
  if (start === null || end === null || start < base || end > limit || end <= start) throw new Error('Citation offsets are unavailable or invalid.');
  const quote = Array.from(passage.text).slice(start - base, end - base).join('');
  if (!quote.trim() || Array.from(quote).length !== end - start) throw new Error('Citation text is unavailable.');
  return { passage_id: passage.passage_id, page_number: passage.page_number, quote };
}
async function json(url: string, options: RequestInit = {}) {
  const response = await fetch(url, {cache:'no-store', ...options});
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (HTTP ${response.status}).`);
  return body;
}
const endpoint = (id: string) => `/backend/papers/${encodeURIComponent(id)}`;
export async function inspectCitation(id: string, citation: StudyCitation, signal: AbortSignal) {
  return resolveCitation(id, citation, await json(endpoint(id), {signal}));
}
function checked(row: Jargon, id: string): Jargon {
  if (!row || row.paper_id !== id || typeof row.jargon_id !== 'string' || typeof row.term !== 'string' || typeof row.definition !== 'string' || !['paper','additional_background'].includes(row.explanation_origin)) throw new Error('Invalid saved jargon response.');
  return row;
}
export async function listJargon(id: string, signal: AbortSignal) {
  const rows: Jargon[] = [];
  for (let offset = 0;; offset += 100) {
    const page = await json(`${endpoint(id)}/jargon?offset=${offset}&limit=100`, {signal});
    if (!Array.isArray(page)) throw new Error('Invalid jargon list.');
    rows.push(...page.map(row => checked(row,id)));
    if (page.length < 100) return rows;
  }
}
export async function saveJargon(id: string, term: string, definition: string, source: Awaited<ReturnType<typeof inspectCitation>>, signal: AbortSignal) {
  return checked(await json(`${endpoint(id)}/jargon`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({term,definition,explanation_origin:'paper',...source}),signal}),id);
}

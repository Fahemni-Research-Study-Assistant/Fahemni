import { api, json } from './liveApi';

export type ImportKind = 'doi' | 'arxiv_id' | 'url';
export type ImportedPaper = { paper_id: string; status: 'stored' | 'duplicate'; page_count: number };
export type ImportPreview = { title?: string; authors?: string[]; access?: string; pdf_url?: string | null; status?: number | string };

export function importPayload(kind: ImportKind, value: string) {
  const trimmed = value.trim();
  if (!trimmed) throw new Error('Enter an identifier or PDF URL.');
  if (kind === 'url') {
    let url: URL;
    try { url = new URL(trimmed); } catch { throw new Error('Enter a valid public HTTPS PDF URL.'); }
    if (url.protocol !== 'https:' || url.username || url.password || (url.port && url.port !== '443')) {
      throw new Error('Enter a public HTTPS PDF URL without credentials or a custom port.');
    }
  }
  return { [kind]: trimmed };
}

export async function previewImport(kind: ImportKind, value: string, signal?: AbortSignal) {
  const payload = importPayload(kind, value);
  if (kind === 'url') {
    return api<ImportPreview>('/papers/fulltext/check', { ...json('POST', payload), signal });
  }
  const route = kind === 'doi' ? 'doi' : 'arxiv';
  const identifier = value.trim().split('/').map(encodeURIComponent).join('/');
  const metadata = await api<ImportPreview>(`/papers/lookup/${route}/${identifier}`, { signal });
  if (!metadata.pdf_url) return { ...metadata, access: 'No PDF link available' };
  const check = await api<{ status: string }>('/papers/fulltext/check', {
    ...json('POST', { url: metadata.pdf_url }), signal,
  });
  return { ...metadata, access: check.status };
}

export function importRemote(kind: ImportKind, value: string, signal?: AbortSignal) {
  return api<ImportedPaper>('/papers/import', { ...json('POST', importPayload(kind, value)), signal });
}

export function folderFiles(files: File[]): { eligible: File[]; excluded: number } {
  const eligible = files.filter(file =>
    /\.pdf$/i.test(file.name) && file.size > 0 && file.size <= 25 * 1024 * 1024
  );
  return { eligible, excluded: files.length - eligible.length };
}

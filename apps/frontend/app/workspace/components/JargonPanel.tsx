'use client';
import {useEffect, useState} from 'react';
import {listJargon, type Jargon} from '../jargonApi';
export default function JargonPanel({paperId, revision, onPage}: {paperId: string | null; revision: number; onPage: (page: number) => void}) {
  const [rows,setRows] = useState<Jargon[]>([]);
  const [error,setError] = useState('');
  const [loading,setLoading] = useState(false);
  const [retry,setRetry] = useState(0);
  useEffect(() => {
    if (!paperId) return;
    const controller = new AbortController();
    // Defer state updates until the asynchronous load starts.
    Promise.resolve().then(async () => {
      if (controller.signal.aborted) return;
      setLoading(true); setError('');
      try { const data = await listJargon(paperId,controller.signal); if (!controller.signal.aborted) setRows(data); }
      catch (e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to load jargon.'); }
      finally { if (!controller.signal.aborted) setLoading(false); }
    });
    return () => controller.abort();
  },[paperId,revision,retry]);
  return <section className="fa-study-card" aria-label="Saved jargon"><h3 className="fa-heading text-lg">Jargon</h3>
    {!paperId ? <p>Upload a paper to save terminology.</p> : <>
      {loading && <p role="status">Loading saved jargon...</p>}
      {error && <p className="text-sm text-red-800">{error} <button type="button" className="underline" onClick={()=>setRetry(n=>n+1)}>Retry jargon load</button></p>}
      {!loading && !error && !rows.length && <p>No saved jargon yet.</p>}
      {rows.map(row=><article key={row.jargon_id} className="mt-3 break-words border-t pt-2 text-sm"><h4 className="font-semibold">{row.term}</h4><p className="whitespace-pre-wrap">{row.definition}</p><p>{row.explanation_origin === 'paper' ? 'Paper evidence' : 'Additional background'}</p>{row.quote && <blockquote className="text-xs">{row.quote}</blockquote>}{row.page_number && <button type="button" className="min-h-11 underline" onClick={()=>onPage(row.page_number!)}>Open page {row.page_number}</button>}</article>)}
    </>}
  </section>;
}

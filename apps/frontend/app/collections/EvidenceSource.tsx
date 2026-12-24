'use client';

import { useEffect, useState } from 'react';
import { loadEvidencePage, type EvidencePage } from './evidenceApi';
import type { Evidence } from './liveApi';

type LoadState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; page: EvidencePage };

export default function EvidenceSource({ evidence }: { evidence: Evidence }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-3">
      <button
        type="button"
        className="fa-button fa-button-secondary"
        aria-expanded={open}
        onClick={() => setOpen(value => !value)}
      >
        {open ? 'Hide source page' : `Open source page ${evidence.page}`}
      </button>
      {open && <SourcePage evidence={evidence} />}
    </div>
  );
}

function SourcePage({ evidence }: { evidence: Evidence }) {
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const { paper_id, passage_id, page, quote } = evidence;

  useEffect(() => {
    const controller = new AbortController();
    loadEvidencePage({ paper_id, passage_id, page, quote }, controller.signal)
      .then(result => {
        if (!controller.signal.aborted) setState({ status: 'ready', page: result });
      })
      .catch(error => {
        if (!controller.signal.aborted) {
          setState({ status: 'error', message: error instanceof Error ? error.message : String(error) });
        }
      });
    return () => controller.abort();
  }, [paper_id, passage_id, page, quote, attempt]);

  if (state.status === 'loading') {
    return <p role="status" className="mt-3 text-sm">Loading stored source page…</p>;
  }
  if (state.status === 'error') {
    return (
      <div className="mt-3 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-900">
        <p role="alert">Unable to open source page: {state.message}</p>
        <button
          type="button"
          className="fa-button fa-button-secondary mt-2"
          onClick={() => {
            setState({ status: 'loading' });
            setAttempt(value => value + 1);
          }}
        >
          Retry source page
        </button>
      </div>
    );
  }

  const source = state.page;
  return (
    <section aria-label={`Stored source page ${source.page}`} className="mt-3 rounded-xl border border-[#ccd6e1] bg-white/80 p-4">
      <h3 className="break-words text-sm font-semibold text-[#25364a]">{source.paperName}</h3>
      <p className="mt-1 text-xs text-[#596779]">Page {source.page} of {source.pageCount} · Extracted text (not original PDF layout)</p>
      <p role={source.quoteMatches ? 'status' : 'alert'} className={`mt-2 text-sm ${source.quoteMatches ? 'text-green-800' : 'text-amber-800'}`}>
        {source.quoteMatches
          ? 'Evidence quotation matches the stored passage.'
          : 'Evidence quotation does not match the stored passage. Review before accepting this result.'}
      </p>
      <div className="mt-3 space-y-3">
        {source.passages.map(passage => {
          const cited = passage.passage_id === source.citedPassageId;
          return (
            <div key={passage.passage_id} className={`rounded-lg border p-3 ${cited ? 'border-[#7695b5] bg-[#edf1f6]' : 'border-[#d5dfe9]'}`}>
              <p className="mb-2 break-all text-xs font-medium text-[#345577]">
                {cited ? 'Cited passage' : 'Page context'} · {passage.passage_id}
              </p>
              <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-[#25364a]">{passage.text}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

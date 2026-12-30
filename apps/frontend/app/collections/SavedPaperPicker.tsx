'use client';

import { useEffect, useState } from 'react';

import { listPapers, type SavedPaper } from '../workspace/papersApi';

/** Adds a paper the user already has, chosen by its name. `inCollection` are left out. */
export default function SavedPaperPicker({ inCollection, disabled, onAdd }: {
  inCollection: string[];
  disabled: boolean;
  onAdd: (paperId: string) => void;
}) {
  const [papers, setPapers] = useState<SavedPaper[] | null>(null);
  const [chosen, setChosen] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const found: SavedPaper[] = [];
      for (;;) {
        const page = await listPapers('', found.length, controller.signal);
        found.push(...page.papers);
        if (!page.papers.length || found.length >= page.total) return found;
      }
    }
    load()
      .then((found) => { if (!controller.signal.aborted) setPapers(found); })
      .catch((e) => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to load your papers.'); });
    return () => controller.abort();
  }, []);

  if (error) return <p role="alert" className="mt-2 text-sm text-red-800">{error}</p>;
  if (!papers) return <p role="status" className="fa-muted mt-2 text-sm">Loading your papers...</p>;

  const others = papers.filter(({ paper_id }) => !inCollection.includes(paper_id));
  if (!others.length) return <p className="fa-muted mt-2 text-sm">All your saved papers are already here.</p>;
  // The chosen paper leaves the list once it was added.
  const value = others.some(({ paper_id }) => paper_id === chosen) ? chosen : '';

  return (
    <div className="mt-2 flex gap-2">
      <select aria-label="Saved paper" value={value} disabled={disabled} onChange={(e) => setChosen(e.target.value)}
        className="min-w-0 flex-1 rounded-xl border border-[#ccd6e1] bg-white/80 px-3 py-2 text-sm">
        <option value="">Choose a paper</option>
        {others.map((paper) => <option key={paper.paper_id} value={paper.paper_id}>{paper.title || paper.filename}</option>)}
      </select>
      <button type="button" className="fa-button fa-button-primary" disabled={disabled || !value} onClick={() => onAdd(value)}>
        Add
      </button>
    </div>
  );
}

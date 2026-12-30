"use client";

import { useEffect, useState } from "react";
import { FileText, LibraryBig, Trash2 } from "lucide-react";

import { useConfirm } from "../../../components/ConfirmDialog";
import { deletePaper, listPapers, PAGE_SIZE, paperCollections, type SavedPaper } from "../papersApi";

const SEARCH_FROM = 6;

/** Every paper of this account. `paperId` is the open one; opening another closes the list. */
export default function PaperLibrary({ paperId, open, onToggle, onOpen, onDeleted }: {
  paperId: string | null;
  open: boolean;
  onToggle: (open: boolean) => void;
  onOpen: (paper: { id: string; name: string }) => void;
  onDeleted: (paperId: string) => void;
}) {
  const [papers, setPapers] = useState<SavedPaper[] | null>(null);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [again, setAgain] = useState(0);
  const [canSearch, setCanSearch] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const { ask, dialog } = useConfirm();

  // Read again each time the list opens or another paper is open: imports add papers too.
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const found = await listPapers(search, 0, controller.signal);
        if (controller.signal.aborted) return;
        setPapers(found.papers);
        setTotal(found.total);
        if (!search && found.total >= SEARCH_FROM) setCanSearch(true);
        setError("");
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Unable to load your papers.");
      }
    }, search ? 250 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [open, paperId, search, again]);

  async function showMore() {
    try {
      const found = await listPapers(search, papers?.length ?? 0);
      setPapers((shown) => {
        const known = new Set(shown?.map((paper) => paper.paper_id));
        return [...(shown ?? []), ...found.papers.filter((paper) => !known.has(paper.paper_id))];
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load your papers.");
    }
  }

  async function remove(paper: SavedPaper) {
    const name = paper.title || paper.filename;
    setDeleting(paper.paper_id);
    setError("");
    setNotice("");
    try {
      const used = await paperCollections(paper.paper_id);
      const confirmed = await ask({
        title: `Delete "${name}"?`,
        lost: "The PDF, its notes, terms, concept map, chat and recordings." +
          (used.length ? ` It is also removed from ${used.length === 1 ? "this comparison" : "these comparisons"}, with its results: ${used.join(", ")}.` : ""),
        kept: "All your other papers.",
        note: "This cannot be undone.",
        confirmLabel: "Delete paper",
        tone: "danger",
      });
      if (!confirmed) return;
      await deletePaper(paper.paper_id);
      setPapers((shown) => shown?.filter(({ paper_id }) => paper_id !== paper.paper_id) ?? null);
      setTotal((count) => Math.max(0, count - 1));
      setNotice(`"${name}" was deleted.`);
      onDeleted(paper.paper_id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The paper could not be deleted.");
    } finally {
      setDeleting(null);
    }
  }

  return (
    <details className="fa-panel p-4" open={open} onToggle={(event) => onToggle(event.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">
        <LibraryBig size={18} className="mx-2 inline text-[#665185]" aria-hidden="true" />
        My papers
      </summary>
      <div className="mt-3">
        {dialog}
        {notice && <p role="status" className="mb-2 break-words text-sm text-[#166534]">{notice}</p>}
        {canSearch && (
          <input type="search" value={search} onChange={(event) => setSearch(event.target.value)}
            aria-label="Search my papers" placeholder="Search by name"
            className="mb-3 w-full max-w-sm rounded-lg border border-[#91a4b9] bg-white px-3 py-2 text-sm" />
        )}
        {error && (
          <p role="alert" className="mb-2 text-sm text-red-800">
            {error} <button type="button" className="underline" onClick={() => setAgain(again + 1)}>Try again</button>
          </p>
        )}
        {papers === null && !error && <p role="status" className="fa-muted text-sm">Loading your papers...</p>}
        {papers?.length === 0 && (
          <p className="fa-muted text-sm">
            {search ? "No paper has this name." : "Papers you upload are saved here, so you can open them again anytime."}
          </p>
        )}
        {papers !== null && papers.length > 0 && (
          <ul aria-label="Saved papers" className="grid max-h-[300px] gap-2 overflow-y-auto sm:grid-cols-2 xl:grid-cols-3">
            {papers.map((paper) => {
              const current = paper.paper_id === paperId;
              return (
                <li key={paper.paper_id} className="relative">
                  <button type="button" aria-current={current || undefined}
                    onClick={() => onOpen({ id: paper.paper_id, name: paper.filename })}
                    className={`flex h-full w-full items-start gap-3 rounded-xl border p-3 pr-12 text-left ${current ? "border-[#665185] bg-[#eee9f6]" : "border-[#d5dce5] bg-white hover:border-[#665185]"}`}>
                    <FileText size={19} className="mt-0.5 shrink-0 text-[#665185]" aria-hidden="true" />
                    <span className="min-w-0">
                      <span className="line-clamp-2 break-words text-sm font-medium">{paper.title || paper.filename}</span>
                      <span className="fa-muted mt-1 block text-xs">
                        {paper.page_count} {paper.page_count === 1 ? "page" : "pages"} · {new Date(paper.created_at).toLocaleDateString()}
                        {current && " · open now"}
                      </span>
                    </span>
                  </button>
                  <button type="button" disabled={deleting !== null} onClick={() => void remove(paper)}
                    aria-label={`Delete ${paper.title || paper.filename}`} title="Delete paper"
                    className="absolute right-2 top-2 rounded-lg p-2 text-[#a63f49] hover:bg-[#fdf0f0] disabled:opacity-40">
                    <Trash2 size={17} aria-hidden="true" />
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        {papers !== null && papers.length >= PAGE_SIZE && papers.length < total && (
          <button type="button" className="mt-3 text-sm text-[#665185] underline" onClick={() => void showMore()}>
            Show more ({total - papers.length} left)
          </button>
        )}
      </div>
    </details>
  );
}

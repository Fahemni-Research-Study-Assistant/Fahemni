"use client";

import { useEffect, useRef, useState } from "react";

import { deleteJargon, explainJargon, listJargon, type JargonEntry } from "./jargonApi";

/** `term: null` finds the key terms of the whole paper. */
export type JargonWork = { term: string | null };

export type Jargon = {
  entries: JargonEntry[];
  working: JargonWork | null;
  error: string;
  notice: string;
  open: (paperId: string) => Promise<void>;
  /** No paper is open any more. */
  close: () => void;
  explain: (term: string | null) => Promise<boolean>;
  cancel: () => void;
  remove: (id: string) => Promise<void>;
};

/** Newly explained terms come first; explaining a known term moves it to the top. */
export function withEntries(saved: JargonEntry[], added: JargonEntry[]) {
  const ids = new Set(added.map(({ id }) => id));
  return [...added, ...saved.filter(({ id }) => !ids.has(id))];
}

export default function useJargon(): Jargon {
  const [entries, setEntries] = useState<JargonEntry[]>([]);
  const [working, setWorking] = useState<JargonWork | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const paper = useRef<string | null>(null);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  function start(paperId: string | null) {
    request.current?.abort();
    request.current = null;
    paper.current = paperId;
    setEntries([]);
    setWorking(null);
    setError("");
    setNotice("");
  }

  async function open(paperId: string) {
    start(paperId);
    try {
      const saved = await listJargon(paperId);
      // Newest first; a term explained while this was loading stays.
      if (paper.current === paperId) setEntries((added) => withEntries(saved.reverse(), added));
    } catch (cause) {
      if (paper.current === paperId) setError(cause instanceof Error ? cause.message : "Your saved terms could not be loaded.");
    }
  }

  async function explain(term: string | null) {
    const paperId = paper.current;
    if (!paperId || request.current) return false;
    const controller = new AbortController();
    request.current = controller;
    setWorking({ term });
    setError("");
    setNotice("");
    try {
      const added = await explainJargon(paperId, term, controller.signal);
      if (controller.signal.aborted) return false;
      setEntries((saved) => withEntries(saved, added));
      if (added.length === 0) setNotice("No more key terms found. Type a term, or select one in the PDF.");
      return true;
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "The term could not be explained.");
      return false;
    } finally {
      if (request.current === controller) {
        request.current = null;
        setWorking(null);
      }
    }
  }

  function cancel() {
    request.current?.abort();
    request.current = null;
    setWorking(null);
  }

  async function remove(id: string) {
    const paperId = paper.current;
    if (!paperId) return;
    setError("");
    try {
      await deleteJargon(paperId, id);
      if (paper.current === paperId) setEntries((saved) => saved.filter((entry) => entry.id !== id));
    } catch (cause) {
      if (paper.current === paperId) setError(cause instanceof Error ? cause.message : "The term could not be removed.");
    }
  }

  return { entries, working, error, notice, open, close: () => start(null), explain, cancel, remove };
}

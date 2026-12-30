'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import {
  ArrowUpRight,
  BookOpen,
  Download,
  FileText,
  FolderOpen,
  Layers,
  ListChecks,
  ShieldCheck,
  Table2,
  PencilLine,
  Quote,
} from 'lucide-react';

import {
  api,
  all,
  json,
  upload,
  paperName,
  collectionPath,
  fieldPath,
  batchPath,
  batchSummary,
  extractionHint,
  dispatchError,
  papersInExtraction,
  removeError,
  validateRequestedFields,
  retainBatchRequest,
  ApiError,
  type RequestedField,
  type BatchRequest,
  type DispatchResult,
  type Collection,
  type Detail,
  type Extraction,
  type Field,
  type Evidence,
  type Batch,
  type FieldStatus,
  deleteQuestion,
} from './liveApi';

import { xlsxFile } from './xlsx';
import { csvFile } from './csv';
import { folderFiles, importRemote, previewImport, type ImportKind, type ImportPreview } from './importApi';

import {
  cellColors,
  cellStatus,
  cellValue,
  comparisonExportRows,
  comparisonTable,
  hasExperiments,
  possibleAnswer,
  type ComparisonCell,
} from './comparison';
import EvidenceSource from './EvidenceSource';
import { useConfirm } from '../../components/ConfirmDialog';

const panel =
  'fa-panel min-w-0 !p-5 sm:!p-6';

const input =
  'mt-1 w-full min-w-0 rounded-xl border border-[#ccd6e1] bg-white/80 px-3 py-2.5 text-sm text-[#25364a] placeholder:text-[#687789] outline-none focus:border-[#7695b5] focus:ring-2 focus:ring-[#a9c3dc]/40 disabled:cursor-not-allowed disabled:opacity-60';

const button =
  'fa-button fa-button-primary';

const secondary =
  'fa-button fa-button-secondary';

const message = (e: unknown) =>
  e instanceof Error ? e.message : String(e);

const storageKey = (id: string) =>
  `fahemni:collection-batch:${id}`;

function storedBatch(id: string): string {
  try {
    return localStorage.getItem(storageKey(id)) || '';
  } catch {
    return '';
  }
}

function rememberBatch(id: string, batch: string) {
  try {
    localStorage.setItem(storageKey(id), batch);
  } catch {
    // Manual batch ID remains available.
  }
}

const activeKey = 'fahemni:active-collection';

function storedActive(): string {
  try {
    return localStorage.getItem(activeKey) || '';
  } catch {
    return '';
  }
}

function rememberActive(id: string) {
  try {
    if (id) {
      localStorage.setItem(activeKey, id);
    } else {
      localStorage.removeItem(activeKey);
    }
  } catch {
    // Selection remains available.
  }
}

export default function CollectionsPage() {
  const [collections, setCollections] =
    useState<Collection[]>([]);

  const [active, setActive] = useState('');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    all<Collection>('/collections', controller.signal)
      .then((rows) => {
        if (controller.signal.aborted) return;

        setCollections(rows);

        const saved = storedActive();

        setActive((old) =>
          rows.some((row) => row.collection_id === old)
            ? old
            : rows.some(
                  (row) => row.collection_id === saved
                )
              ? saved
              : rows[0]?.collection_id || ''
        );
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setError(message(e));
        }
      });

    return () => controller.abort();
  }, [refresh]);

  async function create() {
    if (!name.trim() || busy) return;

    setBusy(true);
    setError('');

    try {
      const row = await api<Collection>(
        '/collections',
        json('POST', {
          name: name.trim(),
        })
      );

      setCollections((old) => [...old, row]);
      setActive(row.collection_id);
      rememberActive(row.collection_id);
      setName('');
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  const { ask, dialog } = useConfirm();
  const asking = useRef(false);

  async function remove() {
    if (!active || busy || asking.current) return;

    // Not "busy" yet: a disabled button could not take the focus back on Cancel.
    asking.current = true;
    setError('');
    setNotice('');

    try {
      const path = collectionPath(active);
      const [detail, results] = await Promise.all([
        api<Detail>(path),
        all<Extraction>(path + '/extractions'),
      ]);

      if (
        !(await ask(
          deleteQuestion(
            detail.name,
            detail.paper_ids.length,
            results.length
          )
        ))
      ) {
        return;
      }

      setBusy(true);

      await api<void>(path + '?include_results=true', {
        method: 'DELETE',
      });

      setCollections((old) =>
        old.filter(
          (row) => row.collection_id !== active
        )
      );

      setActive('');
      rememberActive('');
      setNotice('Collection deleted.');
      setRefresh((n) => n + 1);
    } catch (e) {
      setError(message(e));
    } finally {
      asking.current = false;
      setBusy(false);
    }
  }

  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full min-w-0 max-w-[1600px] space-y-4">
      {dialog}

      <header className="fa-panel flex flex-wrap items-center justify-between gap-5">
        <div className="min-w-0">
          <div className="fa-home-eyebrow flex items-center gap-2">
            <Layers size={16} strokeWidth={1.7} aria-hidden="true" />
            Multi-paper research workspace
          </div>
          <h1 className="fa-heading mt-3 text-3xl sm:text-4xl">
            Research collections
          </h1>
          <p className="fa-muted mt-2 text-sm leading-relaxed">
            Organize, extract and compare research papers.
          </p>
        </div>
        <Link href="/workspace" className="fa-button fa-button-secondary">
          <BookOpen size={17} aria-hidden="true" />
          PDF workspace
          <ArrowUpRight size={14} aria-hidden="true" />
        </Link>
      </header>

      <div className="min-w-0 space-y-4">
        <div className="flex items-start gap-3 rounded-2xl border border-[#d0dce5] bg-[#eef4f5]/90 p-4 text-[#29445f] shadow-sm">
          <ShieldCheck size={21} className="mt-0.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
          <div className="min-w-0">
            <p className="text-sm font-semibold">AI answers from your papers</p>
            <p className="mt-1 text-xs leading-relaxed">
              The local AI model reads each paper and quotes its source. It can make mistakes, so open the evidence to see where an answer comes from.
            </p>
          </div>
        </div>

        {error && (
          <p
            role="alert"
            className="whitespace-pre-wrap rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-sm text-[#943743]"
          >
            {error}
          </p>
        )}

        {notice && <p role="status" className="rounded-xl border border-[#c5dcd4] bg-[#edf6f1] p-3 text-sm text-[#245c4a]">{notice}</p>}

        <section className={panel}>
          <div className="mb-5 flex items-center gap-3">
            <div className="fa-icon-tile bg-[#dce6f0] text-[#29445f]">
              <FolderOpen size={24} strokeWidth={1.6} aria-hidden="true" />
            </div>
            <div>
              <h2 className="fa-heading text-xl">Collection manager</h2>
              <p className="fa-muted mt-1 text-xs">Create or select a group of research papers.</p>
            </div>
          </div>

          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void create();
            }}
          >
            <label
              className="sr-only"
              htmlFor="collection-name"
            >
              New collection name
            </label>

            <input
              id="collection-name"
              className={`${input} max-w-sm`}
              placeholder="New collection name"
              value={name}
              maxLength={200}
              onChange={(e) => setName(e.target.value)}
              required
            />

            <button
              className={button}
              disabled={busy || !name.trim()}
            >
              Create
            </button>
          </form>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <label
              className="sr-only"
              htmlFor="active-collection"
            >
              Active collection
            </label>

            <select
              id="active-collection"
              className={`${input} max-w-sm`}
              value={active}
              disabled={busy}
              onChange={(e) => {
                setActive(e.target.value);
                rememberActive(e.target.value);
                setError('');
                setNotice('');
              }}
            >
              <option value="">
                Select a collection
              </option>

              {collections.map((collection) => (
                <option
                  key={collection.collection_id}
                  value={collection.collection_id}
                >
                  {collection.name}
                </option>
              ))}
            </select>

            <button
              className={secondary}
              disabled={!active || busy}
              onClick={() => void remove()}
            >
              Delete collection
            </button>

            <button
              className={secondary}
              disabled={busy}
              onClick={() => setRefresh((n) => n + 1)}
            >
              Refresh collections
            </button>
          </div>
        </section>

        {active && (
          <CollectionView key={active} id={active} />
        )}
      </div>
    </main>
  );
}

function CollectionView({ id }: { id: string }) {
  const [detail, setDetail] =
    useState<Detail | null>(null);

  const [names, setNames] =
    useState<Record<string, string>>({});

  const [results, setResults] =
    useState<Extraction[]>([]);

  const [batch, setBatch] =
    useState<Batch | null>(null);

  const [batchId, setBatchId] = useState('');

  const [attached, setAttached] = useState(
    () => storedBatch(id)
  );

  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState('');
  const [pollError, setPollError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const [edit, setEdit] = useState<{
    extraction: Extraction;
    field: Field;
  } | null>(null);

  // The answer whose evidence the user opened.
  const [opened, setOpened] = useState<{
    extraction: Extraction;
    cell: ComparisonCell;
    name: string;
  } | null>(null);

  const evidencePanel = useRef<HTMLElement>(null);
  const reviewPanel = useRef<HTMLDivElement>(null);

  // Both panels open below the table, often off screen.
  useEffect(() => {
    if (opened) {
      evidencePanel.current?.focus({ preventScroll: true });
      evidencePanel.current?.scrollIntoView({ block: 'center', behavior: 'instant' });
    }
  }, [opened]);

  useEffect(() => {
    if (edit) {
      reviewPanel.current?.focus({ preventScroll: true });
      reviewPanel.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
    }
  }, [edit]);

  const { ask, dialog } = useConfirm();

  const [pendingRequest, setPendingRequest] =
    useState<BatchRequest | null>(null);

  const [fields, setFields] =
    useState<RequestedField[]>([
      {
        field_id: '',
        description: '',
      },
    ]);

  const [loading, setLoading] = useState(true);
  const [existing, setExisting] = useState('');
  const [importKind, setImportKind] = useState<ImportKind>('doi');
  const [identifier, setIdentifier] = useState('');
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [importProgress, setImportProgress] = useState('');
  const folderInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    folderInput.current?.setAttribute('webkitdirectory', '');
  }, []);

  const path = collectionPath(id);

  // Load collection membership and saved extraction results.
  useEffect(() => {
    const controller = new AbortController();

    Promise.all([
      api<Detail>(path, {
        signal: controller.signal,
      }),
      all<Extraction>(
        path + '/extractions',
        controller.signal
      ),
    ])
      .then(async ([collection, extractions]) => {
        if (controller.signal.aborted) return;

        setDetail(collection);
        setResults(extractions);
        setLoading(false);

        const entries = await Promise.all(
          collection.paper_ids.map(
            async (paperId) =>
              [
                paperId,
                await paperName(
                  paperId,
                  controller.signal
                ).catch(() => paperId),
              ] as const
          )
        );

        if (!controller.signal.aborted) {
          setNames(Object.fromEntries(entries));
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setError(message(e));
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [path, refresh]);

  // Poll the tracked batch and its saved results.
  useEffect(() => {
    if (!attached) return;

    const controller = new AbortController();

    let timer: ReturnType<typeof setTimeout>;

    async function poll() {
      try {
        const currentBatch = await api<Batch>(
          `${path}/batches/${encodeURIComponent(attached)}`,
          {
            signal: controller.signal,
          }
        );

        if (controller.signal.aborted) return;

        setBatch(currentBatch);
        setPollError('');

        const extractions = await all<Extraction>(
          path + '/extractions',
          controller.signal
        );

        if (!controller.signal.aborted) {
          setResults(extractions);
        }
      } catch (e) {
        if (controller.signal.aborted) return;
        if (e instanceof ApiError && e.status === 404) {
          // Its papers were deleted, so there is no progress to show any more.
          setAttached('');
          setBatch(null);
          rememberBatch(id, '');
          setPollError('This extraction no longer exists.');
          return;
        }
        setPollError(message(e));
      } finally {
        if (!controller.signal.aborted) {
          timer = setTimeout(poll, 3000);
        }
      }
    }

    void poll();

    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, path, attached, refresh]);

  async function action(fn: () => Promise<void>) {
    if (busy) return;

    setBusy(true);
    setError('');
    setNotice('');

    try {
      await fn();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
      setRefresh((n) => n + 1);
    }
  }

  async function addFiles(files: File[], excluded = 0) {
    if (!files.length) {
      if (excluded) setError('No eligible PDFs (non-empty, up to 25 MB) were selected.');
      return;
    }
    await action(async () => {
      const errors: string[] = [];
      let count = 0;

      for (const [index, file] of files.entries()) {
        setImportProgress(`Importing ${index + 1} of ${files.length}: ${file.name}`);
        let storedId = '';

        try {
          const response = await upload(file);

          storedId = response.paper_id;

          await api(
            path + '/papers',
            json('POST', {
              paper_ids: [storedId],
            })
          );

          count++;
        } catch (e) {
          errors.push(
            `${file.name}: ${message(e)}${
              storedId
                ? ` (stored paper ID: ${storedId}; membership not confirmed, use Add stored paper ID.)`
                : ''
            }`
          );
        }
      }

      setImportProgress('');
      setNotice(
        `${count} PDF upload(s) and membership requests succeeded; duplicates reuse stored IDs.${excluded ? ` ${excluded} non-PDF, empty or oversized file(s) excluded.` : ''}`
      );

      if (errors.length) {
        setError(errors.join('\n'));
      }
    });
  }

  async function addRemote() {
    await action(async () => {
      const imported = await importRemote(importKind, identifier);
      try {
        await api(path + '/papers', json('POST', { paper_ids: [imported.paper_id] }));
      } catch (error) {
        throw new Error(`${message(error)} (stored paper ID: ${imported.paper_id}; membership not confirmed, use Add stored paper ID.)`);
      }
      setNotice(imported.status === 'duplicate' ? 'Existing paper added to the collection.' : 'Imported paper added to the collection.');
      setIdentifier('');
      setPreview(null);
    });
  }

  const paperIds = detail?.paper_ids ?? [];

  // Distinguish different papers sharing the same filename.
  const displayName = (paperId: string) => {
    const label = names[paperId] || paperId;

    const duplicates = paperIds.filter(
      (other) => (names[other] || other) === label
    );

    return duplicates.length > 1
      ? `${label} (${paperId.slice(0, 8)})`
      : label;
  };

  const { columns, rows } = comparisonTable(
    paperIds,
    results
  );

  const showExperiments = hasExperiments(rows);

  // Storage currently supports one extraction per collection/paper.
  const eligibleIds = paperIds.filter(
    (paperId) =>
      !results.some(
        (result) => result.paper_id === paperId
      )
  );

  const inExtraction = papersInExtraction(results, batch);

  const fieldError = validateRequestedFields(fields);

  // Do not allow edits to an uncertain creation request.
  const locked = busy || !!pendingRequest;

  const startHint = extractionHint(
    paperIds.length,
    eligibleIds.length
  );

  // Dispatch an existing durable batch using the worker endpoint.
  // batchSaved: the server has confirmed that the batch exists.
  async function runBatch(
    batchId: string,
    batchSaved: boolean
  ) {
    try {
      const result = await api<DispatchResult>(
        batchPath(id, batchId) + '/run',
        {
          method: 'POST',
        }
      );

      setNotice(
        result.enqueued.length
          ? `Extraction started for ${result.enqueued.length} paper(s). Watch the progress below.`
          : 'No papers are waiting in this batch.'
      );
    } catch (e) {
      throw new Error(
        dispatchError(e, 'start', batchSaved)
      );
    }
  }

  // Create the batch with its requested fields, then dispatch it.
  async function createBatch() {
    if (busy || attached) return;

    let request = pendingRequest;

    if (!request) {
      if (!detail || !eligibleIds.length) return;

      if (eligibleIds.length > 500) {
        setError('Batch limit is 500 papers.');
        return;
      }

      if (fieldError) {
        setError(fieldError);
        return;
      }

      request = {
        request_key: crypto.randomUUID(),
        paper_ids: [...eligibleIds],
        fields: fields.map((field) => ({
          field_id: field.field_id.trim(),
          description: field.description.trim(),
        })),
      };
    }

    const payload = request;

    setPendingRequest(payload);

    await action(async () => {
      let createdBatch: Batch;

      try {
        createdBatch = await api<Batch>(
          path + '/batches',
          json('POST', payload)
        );
      } catch (e) {
        // A definitive rejection clears the stale payload.
        // Network and server failures retain the same key.
        if (!retainBatchRequest(e)) {
          setPendingRequest(null);
        }

        throw e;
      }

      // Preserve the batch before dispatch, because dispatch
      // may fail even though database creation succeeded.
      setBatch(createdBatch);
      setAttached(createdBatch.batch_id);
      rememberBatch(id, createdBatch.batch_id);
      setPendingRequest(null);

      await runBatch(createdBatch.batch_id, true);
    });
  }

  // Reset and dispatch failed papers through the worker endpoint.
  async function retryFailed() {
    if (!attached) return;

    await action(async () => {
      try {
        await api(
          batchPath(id, attached) + '/retry-failed',
          {
            method: 'POST',
          }
        );

        setNotice(
          'Trying the failed papers again. Finished papers are not repeated.'
        );
      } catch (e) {
        throw new Error(
          dispatchError(e, 'retry', true)
        );
      }
    });
  }

  function exportComparison(format: 'csv' | 'xlsx') {
    const exported = comparisonExportRows(columns, rows, displayName);
    const url = URL.createObjectURL(new Blob(
      [format === 'csv' ? csvFile(exported) : xlsxFile(exported)],
      { type: format === 'csv' ? 'text/csv;charset=utf-8' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }
    ));

    const anchor = document.createElement('a');

    anchor.href = url;
    anchor.download = `collection-${id}.${format}`;

    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();

    setTimeout(
      () => URL.revokeObjectURL(url),
      1000
    );
  }

  const jobColors = {
    queued: 'bg-[#9aaabd]',
    started: 'bg-[#9c88ba]',
    finished: 'bg-[#5a9e89]',
    failed: 'bg-[#c86e77]',
  };

  const jobCardColors = {
    queued: 'bg-[#e8edf3] text-[#455b73]',
    started: 'bg-[#eee6f6] text-[#675186]',
    finished: 'bg-[#e1f1e9] text-[#25634f]',
    failed: 'bg-[#fae6e7] text-[#943743]',
  };

  const jobLabels = {
    queued: 'Waiting',
    started: 'Reading',
    finished: 'Done',
    failed: 'Failed',
  };

  const batchDone =
    !!batch &&
    batch.counts.finished + batch.counts.failed >=
      batch.total;

  const jobStatuses = [
    'queued',
    'started',
    'finished',
    'failed',
  ] as const;

  return (
    <div className="space-y-4">
      {dialog}

      {error && (
        <p
          role="alert"
          className="whitespace-pre-wrap rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-sm text-[#943743]"
        >
          {error}
        </p>
      )}

      {notice && (
        <p
          role="status"
          className="rounded-xl border border-[#c5dcd4] bg-[#edf6f1] p-3 text-sm text-[#245c4a]"
        >
          {notice}
        </p>
      )}

      {loading && (
        <p role="status">Loading collection...</p>
      )}

      <div className="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.55fr)]">
        {/* Collection papers */}
        <section className={panel}>
          <div className="flex items-start gap-3">
            <div className="fa-icon-tile bg-[#dce6f0] text-[#29445f]">
              <FileText size={23} strokeWidth={1.6} aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <p className="fa-home-eyebrow !tracking-wider">Collection papers</p>
              <h2 className="fa-heading mt-1 break-words text-xl">
                {detail?.name || 'Collection papers'}
              </h2>
              <p className="fa-muted mt-1 text-xs">{paperIds.length} paper(s) in this collection</p>
            </div>
          </div>

          <label className="mt-5 block rounded-2xl border border-dashed border-[#b1c1d2] bg-white/45 p-4 text-sm font-medium">
            Add PDFs (25 MB each)

            <input
              type="file"
              multiple
              accept="application/pdf,.pdf"
              disabled={locked || !detail}
              className="mt-3 block w-full min-w-0 text-xs text-[#596779] file:mr-3 file:cursor-pointer file:rounded-lg file:border-0 file:bg-[#29445f] file:px-3 file:py-2.5 file:font-medium file:text-white disabled:opacity-50"
              onChange={(e) => {
                const files = Array.from(
                  e.target.files || []
                );

                e.target.value = '';

                void addFiles(files);
              }}
            />
          </label>

          <label className="mt-3 block rounded-2xl border border-dashed border-[#b1c1d2] bg-white/45 p-4 text-sm font-medium">
            Add a folder of PDFs
            <input
              ref={folderInput}
              type="file"
              multiple
              disabled={locked || !detail}
              className="mt-2 block w-full min-w-0 text-xs"
              onChange={event => {
                const { eligible, excluded } = folderFiles(Array.from(event.target.files ?? []));
                event.target.value = '';
                void addFiles(eligible, excluded);
              }}
            />
            <span className="fa-muted mt-1 block text-xs">Nested PDFs are included; use Add PDFs if your browser does not support folder selection.</span>
          </label>
          {importProgress && <p role="status" className="mt-2 break-words text-sm">{importProgress}</p>}

          <form className="mt-4 space-y-2" onSubmit={event => {
            event.preventDefault();
            if (!locked && detail && identifier.trim()) void addRemote();
          }}>
            <label htmlFor="remote-kind" className="block text-sm font-medium">Import from an identifier or URL</label>
            <select id="remote-kind" className={input} value={importKind} disabled={locked || !detail}
              onChange={event => { setImportKind(event.target.value as ImportKind); setPreview(null); setIdentifier(''); }}>
              <option value="doi">DOI (Crossref)</option>
              <option value="arxiv_id">arXiv ID</option>
              <option value="url">Public HTTPS PDF URL</option>
            </select>
            <label htmlFor="remote-identifier" className="block text-xs fa-muted">Identifier or PDF address</label>
            <input id="remote-identifier" className={input} required value={identifier} disabled={locked || !detail}
              onChange={event => { setIdentifier(event.target.value); setPreview(null); }}
              placeholder={importKind === 'doi' ? '10.1234/example' : importKind === 'arxiv_id' ? '2401.12345' : 'https://example.org/paper.pdf'} />
            <div className="flex flex-wrap gap-2">
              <button type="button" className={secondary} disabled={locked || !detail || !identifier.trim()}
                onClick={() => void action(async () => {
                  setPreview(null);
                  setPreview(await previewImport(importKind, identifier));
                })}>{importKind === 'url' ? 'Check access' : 'Look up metadata'}</button>
              <button type="submit" className={button} disabled={locked || !detail || !identifier.trim()}>Import paper</button>
            </div>
            {preview && <div role="status" className="rounded-lg bg-[#edf1f6] p-2 text-sm break-words">
              {preview.title && <p className="font-medium">{preview.title}</p>}
              {importKind === 'url' ? <p>Access check: {String(preview.status ?? 'completed')}. Import validates the PDF.</p> :
                <p>{`Full-text availability: ${preview.access ?? 'Unknown'}. Import validates the PDF.`}</p>}
            </div>}
          </form>

          <form
            className="mt-4 space-y-2"
            onSubmit={(e) => {
              e.preventDefault();

              if (locked) return;

              void action(async () => {
                await api(
                  path + '/papers',
                  json('POST', {
                    paper_ids: [existing.trim()],
                  })
                );

                setExisting('');
              });
            }}
          >
            <label
              className="block text-sm font-medium text-[#29445f]"
              htmlFor="existing-paper"
            >
              Add stored paper ID
            </label>

            <input
              id="existing-paper"
              className={input}
              value={existing}
              disabled={locked}
              onChange={(e) =>
                setExisting(e.target.value)
              }
              required
            />

            <button
              className={secondary}
              disabled={
                locked || !detail || !existing.trim()
              }
            >
              Add paper
            </button>
          </form>

          <div className="mt-4 space-y-2">
            {paperIds.map((paperId) => (
              <div
                key={paperId}
                className="flex items-start justify-between gap-2 rounded-lg bg-[#edf1f6]/80 p-3"
              >
                <span
                  className="min-w-0 break-words text-sm"
                  title={paperId}
                >
                  {displayName(paperId)}
                </span>

                {inExtraction.has(paperId) ? (
                  <span className="fa-muted shrink-0 text-xs">In extraction</span>
                ) : (
                  <button
                    className="shrink-0 text-xs text-[#a63f49] disabled:opacity-40"
                    disabled={locked}
                    onClick={() =>
                      void action(async () => {
                        try {
                          await api(
                            `${path}/papers/${encodeURIComponent(paperId)}`,
                            {
                              method: 'DELETE',
                            }
                          );
                        } catch (e) {
                          throw removeError(e);
                        }
                      })
                    }
                  >
                    Remove
                  </button>
                )}
              </div>
            ))}

            {paperIds.length > 0 && (
              <p className="fa-muted text-xs leading-relaxed">
                {paperIds.some((paperId) => inExtraction.has(paperId))
                  ? 'Papers in an extraction stay here so every result can be traced to its source. To leave one out, create a new collection.'
                  : 'Remove unwanted papers before you start. Once an extraction starts, its papers cannot be removed.'}
              </p>
            )}
          </div>
        </section>

        <div className="min-w-0 space-y-4">
          {/* Extraction configuration and progress */}
          <section className={panel}>
            <div className="flex items-center gap-3">
              <div className="fa-icon-tile bg-[#e3dbef] text-[#665185]">
                <ListChecks size={24} strokeWidth={1.6} aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <h2 className="fa-heading text-xl">Extraction setup &amp; progress</h2>
                <p className="fa-muted mt-1 text-xs leading-relaxed">
                  Choose what to find in each paper, then follow the progress.
                </p>
              </div>
            </div>

            {/* Custom extraction fields */}
            <fieldset
              disabled={locked || !!attached}
              className="mt-5 min-w-0 space-y-3"
            >
              <legend className="mb-2 text-sm font-semibold text-[#29445f]">
                Extraction fields ({fields.length}/8)
              </legend>

              <p className="fa-muted text-xs leading-relaxed">
                Each field becomes a column in the table: the name is its title, and the
                description tells the model what to look for. Short facts work best, such
                as a model, dataset or accuracy.
              </p>

              {fields.map((field, index) => (
                <div
                  key={index}
                  className="space-y-3 rounded-xl border border-[#d5dfe9] bg-white/55 p-4"
                >
                  <label className="block text-sm font-medium text-[#29445f]">
                    Field name

                    <input
                      className={input}
                      maxLength={200}
                      value={field.field_id}
                      placeholder="e.g. dataset"
                      onChange={(e) =>
                        setFields((old) =>
                          old.map((item, i) =>
                            i === index
                              ? {
                                  ...item,
                                  field_id: e.target.value,
                                }
                              : item
                          )
                        )
                      }
                    />
                  </label>

                  <label className="block text-sm font-medium text-[#29445f]">
                    Description

                    <textarea
                      className={input}
                      maxLength={2000}
                      rows={2}
                      value={field.description}
                      placeholder="e.g. The dataset the model was tested on."
                      onChange={(e) =>
                        setFields((old) =>
                          old.map((item, i) =>
                            i === index
                              ? {
                                  ...item,
                                  description:
                                    e.target.value,
                                }
                              : item
                          )
                        )
                      }
                    />
                  </label>

                  <button
                    type="button"
                    className={secondary}
                    disabled={fields.length === 1}
                    onClick={() =>
                      setFields((old) =>
                        old.filter(
                          (_, i) => i !== index
                        )
                      )
                    }
                  >
                    Remove field
                  </button>
                </div>
              ))}

              <button
                type="button"
                className={secondary}
                disabled={fields.length >= 8}
                onClick={() =>
                  setFields((old) => [
                    ...old,
                    {
                      field_id: '',
                      description: '',
                    },
                  ])
                }
              >
                Add extraction field
              </button>
            </fieldset>

            {startHint &&
              !pendingRequest &&
              (!attached || batchDone) && (
                <p
                  role="status"
                  className="mt-2 rounded-lg border border-[#ead8b7] bg-[#fff6e5] p-3 text-sm text-[#80551f]"
                >
                  {startHint}
                </p>
              )}

            {!attached &&
              !pendingRequest &&
              (!startHint || eligibleIds.length > 0) &&
              fieldError && (
                <p className="mt-2 rounded-lg border border-[#ead8b7] bg-[#fff6e5] p-3 text-sm text-[#80551f]">
                  {fieldError}
                </p>
              )}

            {pendingRequest && (
              <p
                role="status"
                className="mt-2 rounded-lg border border-[#ead8b7] bg-[#fff6e5] p-3 text-sm text-[#80551f]"
              >
                The previous creation outcome is
                uncertain. Retry uses the same request
                key, {pendingRequest.paper_ids.length}{' '}
                paper(s) and {pendingRequest.fields.length}{' '}
                field(s). Inputs are locked until
                creation succeeds or is definitively
                rejected.
              </p>
            )}

            {/* Batch controls */}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                className={button}
                disabled={
                  busy ||
                  !!attached ||
                  (!pendingRequest &&
                    (!detail ||
                      !eligibleIds.length ||
                      !!fieldError ||
                      eligibleIds.length > 500))
                }
                onClick={() => void createBatch()}
              >
                {pendingRequest
                  ? 'Retry same batch request'
                  : 'Start extraction'}
              </button>

              {attached && !batchDone && (
                <button
                  className={secondary}
                  disabled={busy}
                  onClick={() =>
                    void action(() =>
                      // An ID typed by hand may not exist.
                      runBatch(
                        attached,
                        batch?.batch_id === attached
                      )
                    )
                  }
                >
                  Resume extraction
                </button>
              )}

              {attached &&
                !!batch?.counts.failed && (
                  <button
                    className={secondary}
                    disabled={busy}
                    onClick={() => void retryFailed()}
                  >
                    Retry failed papers
                  </button>
                )}

              <button
                className={secondary}
                disabled={busy}
                onClick={() =>
                  setRefresh((n) => n + 1)
                }
              >
                Refresh
              </button>
            </div>

            {pollError && (
              <p
                role="alert"
                className="mt-2 whitespace-pre-wrap rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-sm text-[#943743]"
              >
                {pollError}
              </p>
            )}

            {batch && (
              <>
                <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {jobStatuses.map((status) => (
                    <div
                      key={status}
                      className={`rounded-xl p-3 ${jobCardColors[status]}`}
                    >
                      <p className="text-xs font-medium">
                        {jobLabels[status]}
                      </p>

                      <p className="mt-1 text-2xl font-semibold tabular-nums">
                        {batch.counts[status]}
                      </p>
                    </div>
                  ))}
                </div>

                <p role="status" className="mt-3 text-sm">
                  {batchSummary(batch.counts, batch.total)}
                </p>

                {/* Segmented progress bar */}
                <div
                  role="img"
                  aria-label={`Progress: ${batch.counts.finished} done, ${batch.counts.failed} failed, ${batch.counts.started} being read, ${batch.counts.queued} waiting`}
                  className="mt-2 flex h-3 w-full overflow-hidden rounded-full bg-[#dde4ec]"
                >
                  {(
                    [
                      'finished',
                      'failed',
                      'started',
                      'queued',
                    ] as const
                  ).map((status) => (
                    <div
                      key={status}
                      className={jobColors[status]}
                      style={{
                        width: `${
                          (100 * batch.counts[status]) /
                          (batch.total || 1)
                        }%`,
                      }}
                    />
                  ))}
                </div>

                {/* Per-paper progress */}
                {batch.jobs.map((job) => (
                  <div
                    key={job.job_id}
                    className="mt-2 rounded-lg border border-[#d5dfe9] bg-[#edf1f6]/80 p-3 text-xs"
                  >
                    <p className="break-words">
                      {displayName(job.paper_id)}:{' '}
                      {jobLabels[job.status]}
                    </p>

                    {job.error_message && (
                      <p className="mt-1 text-[#a63f49]">
                        {job.error_message}
                      </p>
                    )}
                  </div>
                ))}
              </>
            )}

            {attached && (
              <button
                className={`${secondary} mt-3`}
                disabled={busy}
                onClick={async () => {
                  if (
                    batch &&
                    !batchDone &&
                    !(await ask({
                      title: 'Close the progress?',
                      message:
                        'Some papers are not done yet. They keep processing, but you will not see their progress here.',
                      note: 'Do not start another extraction for them: it would do the same work twice.',
                      confirmLabel: 'Close progress',
                      cancelLabel: 'Keep watching',
                      tone: 'warning',
                    }))
                  ) {
                    return;
                  }

                  setAttached('');
                  setBatch(null);
                  setPollError('');
                  rememberBatch(id, '');
                }}
              >
                {batchDone
                  ? 'Close progress'
                  : 'Close progress (papers keep processing)'}
              </button>
            )}

            <details className="mt-4 text-sm text-[#29445f]">
              <summary className="cursor-pointer">
                Advanced: open an earlier extraction by its ID
              </summary>

              {/* Track an existing batch */}
              <form
                className="mt-3 flex flex-wrap items-center gap-2"
                onSubmit={(e) => {
                  e.preventDefault();

                  if (locked) return;

                  setBatch(null);
                  setAttached(batchId.trim());

                  rememberBatch(
                    id,
                    batchId.trim()
                  );
                }}
              >
                <label
                  htmlFor="batch-id"
                  className="sr-only"
                >
                  Extraction ID
                </label>

                <input
                  id="batch-id"
                  className={`${input} max-w-sm`}
                  placeholder="Extraction ID"
                  value={batchId}
                  disabled={locked}
                  onChange={(e) =>
                    setBatchId(e.target.value)
                  }
                  required
                />

                <button
                  className={secondary}
                  disabled={locked}
                >
                  Open
                </button>
              </form>

              {attached && (
                <p className="mt-2 break-all text-xs text-[#596779]">
                  Current extraction ID: {attached}
                </p>
              )}
            </details>
          </section>

        </div>
      </div>

      {/* Comparison table — full width for experiment-specific columns */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-3">
            <div className="fa-icon-tile bg-[#dfeee8] text-[#326c58]">
              <Table2 size={24} strokeWidth={1.6} aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h2 className="fa-heading text-xl">Comparison table</h2>
              <p className="fa-muted mt-1 text-xs">{paperIds.length} paper(s) · {columns.length} field(s) · open the evidence to see the source or to correct an answer</p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
          <button className={secondary} disabled={!paperIds.length} onClick={() => exportComparison('csv')}>
            <Download size={16} aria-hidden="true" />
            Download CSV
          </button>
          <button
            className={button}
            disabled={!paperIds.length}
            onClick={() => exportComparison('xlsx')}
          >
            <Download size={16} aria-hidden="true" />
            Download Excel
          </button>
          </div>
        </div>

        {!columns.length && (
          <p className="mt-3 text-sm text-[#596779]">
            No saved extractions yet. Columns
            appear when the worker saves results.
          </p>
        )}

        <div className="mt-4 max-w-full overflow-x-auto rounded-xl border border-[#d5dfe9] bg-white/80">
          <table className="w-full border-separate border-spacing-0 text-left text-sm">
            <thead>
              <tr className="bg-[#e8eef5] text-[#29445f]">
                <th className="sticky left-0 z-10 min-w-40 border-r border-[#d5dfe9] bg-[#e8eef5] p-3 font-semibold">
                  Paper
                </th>

                {showExperiments && (
                  <th className="p-3 font-semibold">
                    Experiment
                  </th>
                )}

                {columns.map((column) => (
                  <th
                    key={column}
                    className="min-w-48 max-w-80 break-words border-l border-[#d5dfe9] p-3 font-semibold text-[#29445f]"
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>

            <tbody>
              {rows.map((row) => {
                const { paperId, experiment } = row;
                const result = row.extraction;

                return (
                  <tr
                    key={`${paperId}-${experiment}`}
                    className="border-b border-[#d5dfe9] align-top"
                  >
                    <th
                      scope="row"
                      className="sticky left-0 z-10 min-w-40 max-w-56 break-words border-b border-r border-[#d5dfe9] bg-[#f6f8fa] p-3 font-medium text-[#29445f]"
                      title={paperId}
                    >
                      {displayName(paperId)}
                    </th>

                    {showExperiments && (
                      <td className="border-b border-[#d5dfe9] p-3 tabular-nums">
                        {experiment ?? '—'}
                      </td>
                    )}

                    {columns.map((column) => {
                      const cell = row.cells[column];
                      const field = cell?.field;

                      return (
                        <td
                          key={column}
                          className="min-w-48 max-w-80 border-b border-l border-[#d5dfe9] p-3"
                        >
                          {field && result ? (
                            <>
                              <p className={`whitespace-pre-wrap break-words ${cellColors[field.status]}`}>
                                {cellValue(cell)}
                              </p>

                              <button
                                type="button"
                                className="mt-2 rounded-md border border-[#cbd8e4] bg-white/80 px-2 py-1 text-xs font-medium text-[#345577] hover:bg-[#e8eef5]"
                                onClick={() =>
                                  // A new object, so a repeated click scrolls again.
                                  setOpened({ extraction: result, cell, name: column })
                                }
                              >
                                {/* Without a quote, the panel explains the answer. */}
                                {field.evidence.length ? 'Evidence' : 'Details'}
                              </button>
                            </>
                          ) : (
                            <span className="text-[#687789]">
                              {result
                                ? '—'
                                : 'No results yet'}
                            </span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Where the opened answer comes from */}
      {opened && (
        <section
          ref={evidencePanel}
          tabIndex={-1}
          aria-label="About this answer"
          className={panel}
        >
          <div className="flex flex-wrap justify-between gap-2">
            <h2 className="fa-heading flex min-w-0 items-center gap-2 break-words text-xl">
              <Quote size={21} strokeWidth={1.6} className="shrink-0" aria-hidden="true" />
              {opened.name}
            </h2>

            <div className="flex gap-2">
              <button
                className={secondary}
                disabled={busy}
                onClick={() => setEdit({ extraction: opened.extraction, field: opened.cell.field })}
              >
                Review / edit
              </button>

              <button
                className={secondary}
                onClick={() => setOpened(null)}
              >
                Close
              </button>
            </div>
          </div>

          <p className="mt-2 whitespace-pre-wrap break-words text-sm font-medium">
            {cellValue(opened.cell)}
          </p>

          <p className="mt-1 text-xs text-[#596779]">
            {displayName(opened.extraction.paper_id)} · {cellStatus(opened.cell)}
          </p>

          {opened.cell.field.value === null && opened.cell.field.reason && (
            <p className="mt-2 break-words text-sm">
              {opened.cell.field.reason}
            </p>
          )}

          {opened.cell.field.evidence.map((item, index) => (
            <div
              key={`${item.passage_id}-${index}`}
              className="mt-3 rounded-xl border border-[#d5dfe9] bg-[#edf1f6]/80 p-4"
            >
              <p className="text-sm">
                Page {item.page}
              </p>

              <blockquote className="mt-2 whitespace-pre-wrap text-sm leading-relaxed">
                {item.quote}
              </blockquote>

              <p className="mt-2 break-all text-xs text-[#596779]">
                Passage ID: {item.passage_id}
              </p>

              <EvidenceSource
                key={JSON.stringify([item.paper_id, item.passage_id, item.page, item.quote])}
                evidence={item}
              />
            </div>
          ))}
        </section>
      )}

      {/* Correction panel */}
      {edit && (
        <div ref={reviewPanel} tabIndex={-1}>
          <Correction
            key={`${edit.field.field_record_id}-${edit.field.version}`}
            extraction={edit.extraction}
            field={edit.field}
            onClose={() => setEdit(null)}
            onSaved={() => {
              setEdit(null);
              // It shows the answer from before the correction.
              setOpened(null);
              setRefresh((n) => n + 1);
            }}
          />
        </div>
      )}
    </div>
  );
}

function Correction({
  extraction,
  field,
  onClose,
  onSaved,
}: {
  extraction: Extraction;
  field: Field;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [status, setStatus] =
    useState<FieldStatus>(field.status);

  const [value, setValue] = useState(
    field.value || possibleAnswer(field)
  );

  const [reason, setReason] = useState(
    field.reason || ''
  );

  const [change, setChange] = useState('');
  const [confirmed, setConfirmed] = useState(false);

  const [ev, setEv] =
    useState<Evidence[]>(field.evidence);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [stale, setStale] = useState(false);

  const [history, setHistory] =
    useState<unknown[] | null>(null);

  const url = fieldPath(
    extraction.extraction_id,
    field.field_record_id
  );

  const changed =
    status !== field.status ||
    (status === 'reported' && value.trim() !== (field.value || '')) ||
    reason.trim() !== (field.reason || '') ||
    JSON.stringify(ev) !==
      JSON.stringify(field.evidence);

  async function save() {
    setBusy(true);
    setError('');

    try {
      await api(
        url,
        json('PUT', {
          field_id: field.field_id,
          status,

          value:
            status === 'reported'
              ? value.trim()
              : null,

          reason:
            status === 'reported'
              ? field.status === 'reported'
                ? field.reason
                : null
              : reason.trim(),

          evidence:
            status === 'reported'
              ? ev
              : status === field.status
                ? field.evidence
                : [],

          expected_version: field.version,

          review_state: changed
            ? 'corrected'
            : 'accepted',

          change_reason: change.trim(),
          actor: 'manual-review',
        })
      );

      onSaved();
    } catch (e) {
      setError(message(e));

      if (
        e instanceof ApiError &&
        e.status === 409
      ) {
        setStale(true);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={`${panel} space-y-3`}>
      <div className="flex justify-between gap-2">
        <h2 className="fa-heading flex min-w-0 items-center gap-2 break-words text-xl">
          <PencilLine size={20} className="shrink-0" strokeWidth={1.6} aria-hidden="true" />
          <span>Review {field.field_id} (version {field.version})</span>
        </h2>

        <button
          className={secondary}
          disabled={busy}
          onClick={onClose}
        >
          Close
        </button>
      </div>

      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <label className="block text-sm font-medium text-[#29445f]">
          Status

          <select
            className={input}
            value={status}
            onChange={(e) => {
              setStatus(
                e.target.value as FieldStatus
              );

              setConfirmed(false);
            }}
          >
            {[
              'reported',
              'not_reported',
              'not_applicable',
              'needs_review',
            ].map((item) => (
              <option key={item}>
                {item}
              </option>
            ))}
          </select>
        </label>

        {status === 'reported' ? (
          <>
            <label className="block text-sm font-medium text-[#29445f]">
              Reported value

              <textarea
                className={input}
                value={value}
                maxLength={20000}
                required
                onChange={(e) => {
                  setValue(e.target.value);
                  setConfirmed(false);
                }}
              />
            </label>

            <p className="text-sm text-[#596779]">
              Reported values require verified
              supporting evidence. Edit or add a
              real passage reference; the server
              validates the quote.
            </p>

            {ev.map((item, index) => (
              <div
                key={index}
                className="space-y-3 rounded-xl border border-[#d5dfe9] bg-white/55 p-4"
              >
                <label className="block text-xs font-medium text-[#29445f]">
                  Passage UUID

                  <input
                    className={input}
                    required
                    value={item.passage_id}
                    onChange={(e) => {
                      setEv((old) =>
                        old.map((entry, i) =>
                          i === index
                            ? {
                                ...entry,
                                passage_id:
                                  e.target.value,
                              }
                            : entry
                        )
                      );

                      setConfirmed(false);
                    }}
                  />
                </label>

                <label className="block text-xs font-medium text-[#29445f]">
                  Page

                  <input
                    type="number"
                    min={1}
                    step={1}
                    required
                    className={input}
                    value={item.page}
                    onChange={(e) => {
                      setEv((old) =>
                        old.map((entry, i) =>
                          i === index
                            ? {
                                ...entry,
                                page: Number(
                                  e.target.value
                                ),
                              }
                            : entry
                        )
                      );

                      setConfirmed(false);
                    }}
                  />
                </label>

                <label className="block text-xs font-medium text-[#29445f]">
                  Exact source quote

                  <textarea
                    required
                    className={input}
                    maxLength={20000}
                    value={item.quote}
                    onChange={(e) => {
                      setEv((old) =>
                        old.map((entry, i) =>
                          i === index
                            ? {
                                ...entry,
                                quote: e.target.value,
                              }
                            : entry
                        )
                      );

                      setConfirmed(false);
                    }}
                  />
                </label>

                <button
                  type="button"
                  className={secondary}
                  onClick={() => {
                    setEv((old) =>
                      old.filter(
                        (_, i) => i !== index
                      )
                    );

                    setConfirmed(false);
                  }}
                >
                  Remove evidence
                </button>
              </div>
            ))}

            <button
              type="button"
              className={secondary}
              disabled={ev.length >= 100}
              onClick={() => {
                setEv((old) => [
                  ...old,
                  {
                    paper_id:
                      extraction.paper_id,
                    passage_id: '',
                    page: 1,
                    quote: '',
                  },
                ]);

                setConfirmed(false);
              }}
            >
              Add evidence
            </button>

            <label className="flex gap-2 text-sm">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) =>
                  setConfirmed(e.target.checked)
                }
              />

              I verified that the evidence supports
              this value.
            </label>
          </>
        ) : (
          <label className="block text-sm font-medium text-[#29445f]">
            Reason

            <textarea
              className={input}
              required
              maxLength={20000}
              value={reason}
              onChange={(e) =>
                setReason(e.target.value)
              }
            />
          </label>
        )}

        <label className="block text-sm font-medium text-[#29445f]">
          Change / review reason

          <textarea
            className={input}
            required
            maxLength={20000}
            value={change}
            onChange={(e) =>
              setChange(e.target.value)
            }
          />
        </label>

        {error && (
          <p
            role="alert"
            className="whitespace-pre-wrap rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-sm text-[#943743]"
          >
            {error}
          </p>
        )}

        <button
          className={button}
          disabled={
            busy ||
            stale ||
            !change.trim() ||
            (status === 'reported'
              ? !confirmed ||
                !value.trim() ||
                !ev.length
              : !reason.trim())
          }
        >
          Save review
        </button>

        {stale && (
          <button
            type="button"
            className={`${secondary} ml-2`}
            onClick={onSaved}
          >
            Reload current version
          </button>
        )}
      </form>

      <button
        className={secondary}
        onClick={() =>
          void all<unknown>(url + '/history')
            .then(setHistory)
            .catch((e) => setError(message(e)))
        }
      >
        Load correction history
      </button>

      {history && (
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-xl border border-[#d5dfe9] bg-[#edf1f6] p-4 text-xs">
          {JSON.stringify(history, null, 2)}
        </pre>
      )}
    </section>
  );
}

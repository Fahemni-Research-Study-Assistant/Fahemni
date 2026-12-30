'use client';

import { useEffect, useRef, useState } from 'react';
import {
  Download,
  FolderPlus,
  PencilLine,
  Plus,
  Quote,
  Trash2,
  Upload,
  X,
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
  statusLabels,
  type ComparisonCell,
} from './comparison';
import EvidenceSource from './EvidenceSource';
import { findPassage } from './evidenceApi';
import SavedPaperPicker from './SavedPaperPicker';
import AccountMenu from '../../components/account/AccountMenu';
import BarMenu from '../../components/layout/BarMenu';
import { useConfirm } from '../../components/ConfirmDialog';

const panel =
  'fa-panel min-w-0 !p-5 sm:!p-6';

const input =
  'mt-1 w-full min-w-0 rounded-xl border border-[#ccd6e1] bg-white/80 px-3 py-2.5 text-sm text-[#25364a] placeholder:text-[#687789] outline-none focus:border-[#7695b5] focus:ring-2 focus:ring-[#a9c3dc]/40 disabled:cursor-not-allowed disabled:opacity-60';

const button =
  'fa-button fa-button-primary';

const secondary =
  'fa-button fa-button-secondary';

// A label that looks like a button; the file input inside it has the focus.
const pickFile =
  'cursor-pointer focus-within:ring-2 focus-within:ring-[#8e80ad] focus-within:ring-offset-2 has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-45';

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
    // The progress is still shown until the page is closed.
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

  const [loaded, setLoaded] = useState(false);
  const [creating, setCreating] = useState(false);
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
        setLoaded(true);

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
      setCreating(false);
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

  const newCollection = (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void create();
      }}
    >
      <input
        aria-label="New collection name"
        className={`${input} !mt-0 max-w-sm flex-1`}
        placeholder="Name, e.g. Leaf disease papers"
        value={name}
        maxLength={200}
        onChange={(e) => setName(e.target.value)}
        required
      />
      <button className={button} disabled={busy || !name.trim()}>
        Create
      </button>
    </form>
  );

  return (
    <div className="fa-study">
      {dialog}

      <header className="fa-topbar">
        <h1 className="fa-topbar-title">Comparison</h1>

        {collections.length > 0 && (
          <>
            <select
              aria-label="Active collection"
              className="fa-bar-button w-56 min-w-0 max-w-full"
              value={active}
              disabled={busy}
              onChange={(e) => {
                setActive(e.target.value);
                rememberActive(e.target.value);
                setError('');
                setNotice('');
              }}
            >
              <option value="">Select a collection</option>
              {collections.map((collection) => (
                <option key={collection.collection_id} value={collection.collection_id}>
                  {collection.name}
                </option>
              ))}
            </select>

            <button
              type="button"
              className="fa-bar-button !text-[#a63f49] disabled:opacity-40"
              aria-label="Delete collection"
              title="Delete collection"
              disabled={!active || busy}
              onClick={() => void remove()}
            >
              <Trash2 size={17} aria-hidden="true" />
            </button>

            <BarMenu label="New collection" icon={<FolderPlus size={17} aria-hidden="true" />} open={creating} onToggle={setCreating}>
              {newCollection}
            </BarMenu>
          </>
        )}

        <AccountMenu />
      </header>

      <main id="main-content" tabIndex={-1} className="min-w-0 space-y-3">
        {error && (
          <p
            role="alert"
            className="whitespace-pre-wrap rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-sm text-[#943743]"
          >
            {error}
          </p>
        )}

        {notice && <p role="status" className="rounded-xl border border-[#c5dcd4] bg-[#edf6f1] p-3 text-sm text-[#245c4a]">{notice}</p>}

        {loaded && collections.length === 0 && (
          <section className={`${panel} max-w-xl space-y-3`}>
            <h2 className="fa-heading text-xl">Compare papers side by side</h2>
            <p className="fa-muted text-sm">Start with a collection: a group of papers to compare.</p>
            {newCollection}
          </section>
        )}

        {active && (
          <CollectionView key={active} id={active} />
        )}
      </main>
    </div>
  );
}

function CollectionView({ id }: { id: string }) {
  const { ask, dialog } = useConfirm();

  const [detail, setDetail] =
    useState<Detail | null>(null);

  const [names, setNames] =
    useState<Record<string, string>>({});

  const [results, setResults] =
    useState<Extraction[]>([]);

  const [batch, setBatch] =
    useState<Batch | null>(null);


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
  const [picking, setPicking] = useState(false);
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
        setImportProgress(`Adding ${index + 1} of ${files.length}: ${file.name}`);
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
                ? ` (it is saved in My papers, but not added here)`
                : ''
            }`
          );
        }
      }

      setImportProgress('');
      setNotice(
        `${count} paper(s) added.${excluded ? ` ${excluded} file(s) skipped: not a PDF, empty, or over 25 MB.` : ''}`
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
        throw new Error(`${message(error)} (the paper is saved in My papers, but not added here)`);
      }
      setNotice('Paper added.');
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

  // Every paper has its answers: there is nothing left to fill in or start.
  const allAnswered = paperIds.length > 0 && !eligibleIds.length && !pendingRequest;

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
          : 'No papers are waiting.'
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

  // Cancel the papers that nobody is reading yet.
  async function stopBatch() {
    if (
      !attached ||
      !batch ||
      !(await ask({
        title: 'Stop the extraction?',
        message: batch.counts.started
          ? 'The paper being read now will finish. The waiting papers will not be read.'
          : 'The waiting papers will not be read.',
        kept: 'all papers, and the answers found so far. You can start again later.',
        confirmLabel: 'Stop extraction',
        cancelLabel: 'Keep reading',
        tone: 'warning',
      }))
    ) {
      return;
    }

    await action(async () => {
      const { cancelled } = await api<{ cancelled: string[] }>(
        batchPath(id, attached) + '/stop',
        { method: 'POST' }
      );

      if (cancelled.length >= batch.total) {
        // Nothing was read, so nothing of this extraction is left.
        setAttached('');
        setBatch(null);
        rememberBatch(id, '');
      }

      setNotice(
        cancelled.length
          ? `Stopped. ${cancelled.length} paper(s) will not be read.`
          : 'There was nothing left to stop.'
      );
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

  return (
    <div className="space-y-3">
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
          <h2 className="fa-heading text-xl">Papers ({paperIds.length})</h2>

          <div className="mt-3 flex flex-wrap gap-2">
            <label className={`${button} ${pickFile}`}>
              <Upload size={16} aria-hidden="true" />
              Add PDFs
              <input
                type="file"
                multiple
                accept="application/pdf,.pdf"
                disabled={locked || !detail}
                className="sr-only"
                onChange={(e) => {
                  const files = Array.from(e.target.files || []);
                  e.target.value = '';
                  void addFiles(files);
                }}
              />
            </label>

            <label className={`${secondary} ${pickFile}`}>
              <FolderPlus size={16} aria-hidden="true" />
              Add a folder
              <input
                ref={folderInput}
                type="file"
                multiple
                disabled={locked || !detail}
                className="sr-only"
                onChange={event => {
                  const { eligible, excluded } = folderFiles(Array.from(event.target.files ?? []));
                  event.target.value = '';
                  void addFiles(eligible, excluded);
                }}
              />
            </label>
          </div>
          {importProgress && <p role="status" className="mt-2 break-words text-sm">{importProgress}</p>}

          <details className="mt-4 text-sm" onToggle={(event) => setPicking(event.currentTarget.open)}>
            <summary className="cursor-pointer font-medium text-[#29445f]">Add from My papers</summary>
            {picking && (
              <SavedPaperPicker inCollection={paperIds} disabled={locked || !detail}
                onAdd={(paperId) => void action(async () => {
                  await api(path + '/papers', json('POST', { paper_ids: [paperId] }));
                })} />
            )}
          </details>

          <details className="mt-3 text-sm">
          <summary className="cursor-pointer font-medium text-[#29445f]">Add by DOI, arXiv ID or link</summary>
          <form className="mt-1 space-y-2" onSubmit={event => {
            event.preventDefault();
            if (!locked && detail && identifier.trim()) void addRemote();
          }}>
            <select aria-label="Type" className={input} value={importKind} disabled={locked || !detail}
              onChange={event => { setImportKind(event.target.value as ImportKind); setPreview(null); setIdentifier(''); }}>
              <option value="doi">DOI</option>
              <option value="arxiv_id">arXiv ID</option>
              <option value="url">Link to a PDF</option>
            </select>
            <input aria-label={importKind === 'doi' ? 'DOI' : importKind === 'arxiv_id' ? 'arXiv ID' : 'Link to a PDF'} className={input} required value={identifier} disabled={locked || !detail}
              onChange={event => { setIdentifier(event.target.value); setPreview(null); }}
              placeholder={importKind === 'doi' ? '10.1234/example' : importKind === 'arxiv_id' ? '2401.12345' : 'https://example.org/paper.pdf'} />
            <div className="flex flex-wrap gap-2">
              <button type="button" className={secondary} disabled={locked || !detail || !identifier.trim()}
                onClick={() => void action(async () => {
                  setPreview(null);
                  setPreview(await previewImport(importKind, identifier));
                })}>{importKind === 'url' ? 'Check link' : 'Look up'}</button>
              <button type="submit" className={button} disabled={locked || !detail || !identifier.trim()}>Add paper</button>
            </div>
            {preview && <div role="status" className="rounded-lg bg-[#edf1f6] p-2 text-sm break-words">
              {preview.title && <p className="font-medium">{preview.title}</p>}
              {importKind === 'url' ? <p>Link: {String(preview.status ?? 'checked')}</p> :
                <p>Full text: {preview.access ?? 'unknown'}</p>}
            </div>}
          </form>

          </details>

          <div className="mt-4 space-y-2">
            {paperIds.map((paperId) => (
              <div
                key={paperId}
                className="flex items-start justify-between gap-2 rounded-lg bg-[#edf1f6]/80 px-3 py-2"
              >
                <span
                  className="min-w-0 break-words text-sm"
                >
                  {displayName(paperId)}
                </span>

                {inExtraction.has(paperId) ? (
                  <span className="fa-muted shrink-0 text-xs" title="It stays here so its answers can be traced to it. To leave it out, create a new collection.">In use</span>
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

          </div>
        </section>

        <div className="min-w-0 space-y-4">
          {/* Extraction configuration and progress */}
          <section className={panel}>
            <h2 className="fa-heading text-xl">
              {attached ? 'Progress' : allAnswered ? 'All papers are done' : `What to find in each paper (${fields.length}/8)`}
            </h2>

            {/* Custom extraction fields */}
            {!attached && !allAnswered && (
            <fieldset disabled={locked} className="mt-3 min-w-0 space-y-2">
              <legend className="sr-only">Columns of the table</legend>

              {fields.map((field, index) => {
                const change = (values: Partial<RequestedField>) =>
                  setFields((old) => old.map((item, i) => (i === index ? { ...item, ...values } : item)));

                return (
                  <div key={index} className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
                    <input
                      aria-label={`Column ${index + 1} name`}
                      className={`${input} !mt-0 sm:!w-52 sm:shrink-0`}
                      maxLength={200}
                      value={field.field_id}
                      placeholder="Column, e.g. dataset"
                      onChange={(e) => change({ field_id: e.target.value })}
                    />
                    <textarea
                      aria-label={`Column ${index + 1}: what to look for`}
                      className={`${input} !mt-0 flex-1`}
                      maxLength={2000}
                      rows={1}
                      value={field.description}
                      placeholder="What to look for, e.g. the dataset used"
                      onChange={(e) => change({ description: e.target.value })}
                    />
                    <button
                      type="button"
                      aria-label={`Remove column ${index + 1}`}
                      title="Remove"
                      className="shrink-0 rounded-lg p-2 text-[#a63f49] hover:bg-[#fdf0f0] disabled:opacity-30"
                      disabled={fields.length === 1}
                      onClick={() => setFields((old) => old.filter((_, i) => i !== index))}
                    >
                      <X size={17} aria-hidden="true" />
                    </button>
                  </div>
                );
              })}

              <button
                type="button"
                className={secondary}
                disabled={fields.length >= 8}
                onClick={() => setFields((old) => [...old, { field_id: '', description: '' }])}
              >
                <Plus size={16} aria-hidden="true" />
                Add column
              </button>
            </fieldset>
            )}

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
              // Not before something was typed: an empty form is no mistake.
              fields.some((field) => field.field_id || field.description) &&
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
                We are not sure the extraction was created. Try again: it will not be created twice.
              </p>
            )}

            {/* Batch controls */}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {!attached && !allAnswered && <button
                className={button}
                disabled={
                  busy ||
                  (!pendingRequest &&
                    (!detail ||
                      !eligibleIds.length ||
                      !!fieldError ||
                      eligibleIds.length > 500))
                }
                onClick={() => void createBatch()}
              >
                {pendingRequest
                  ? 'Try again'
                  : 'Start extraction'}
              </button>}

              {!attached && eligibleIds.length > 0 && (
                <span className="fa-muted text-xs">Papers cannot be removed after you start.</span>
              )}

              {/* Not while a paper is being read: the recovery service restarts one that was interrupted. */}
              {attached && batch && !batchDone && !batch.counts.started && (
                <button
                  className={secondary}
                  disabled={busy}
                  onClick={() =>
                    void action(() =>
                      runBatch(
                        attached,
                        batch.batch_id === attached
                      )
                    )
                  }
                >
                  Resume extraction
                </button>
              )}

              {attached && !!batch?.counts.queued && (
                <button
                  className={secondary}
                  disabled={busy}
                  onClick={() => void stopBatch()}
                >
                  Stop extraction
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
                    className="mt-2 rounded-lg bg-[#edf1f6]/80 px-3 py-2 text-xs"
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

            {/* While papers are being read there is nothing to close: a second start would repeat the work. */}
            {attached && (batchDone || !batch) && (
              <button
                className={`${secondary} mt-3`}
                disabled={busy}
                onClick={() => {
                  setAttached('');
                  setBatch(null);
                  setPollError('');
                  rememberBatch(id, '');
                }}
              >
                Close progress
              </button>
            )}
          </section>

        </div>
      </div>

      {/* Comparison table — full width for experiment-specific columns */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <h2 className="fa-heading text-xl">Comparison table</h2>
            {columns.length > 0 && (
              <p className="fa-muted mt-1 text-xs">AI can make mistakes. Open the evidence to check or correct an answer.</p>
            )}
          </div>

          {columns.length > 0 && (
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
          )}
        </div>

        {!columns.length && (
          <p className="mt-3 text-sm text-[#596779]">
            No answers yet.
          </p>
        )}

        {columns.length > 0 && (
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
        )}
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
                Correct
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
          <CorrectionForm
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

type Correction = {
  version: number;
  after: { status: FieldStatus; value: string | null };
  change_reason: string;
  created_at: string;
};

function CorrectionForm({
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
    useState<Correction[] | null>(null);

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
      // An added or changed quote has no passage yet: find it on its page.
      const evidence = status !== 'reported' ? [] : await Promise.all(ev.map((item) =>
        field.evidence.some((old) => JSON.stringify(old) === JSON.stringify(item)) ? item : findPassage(item)));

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
              ? evidence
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
          <span>Correct: {field.field_id}</span>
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
            {([
              'reported',
              'not_reported',
              'not_applicable',
              'needs_review',
            ] as const).map((item) => (
              <option key={item} value={item}>
                {statusLabels[item]}
              </option>
            ))}
          </select>
        </label>

        {status === 'reported' ? (
          <>
            <label className="block text-sm font-medium text-[#29445f]">
              Answer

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
              An answer needs a sentence from the paper that shows it.
            </p>

            {ev.map((item, index) => (
              <div
                key={index}
                className="space-y-3 rounded-xl border border-[#d5dfe9] bg-white/55 p-4"
              >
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
                  Sentence, copied exactly from the paper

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
                  Remove sentence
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
              Add a sentence
            </button>

            <label className="flex gap-2 text-sm">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) =>
                  setConfirmed(e.target.checked)
                }
              />

              I checked that the paper supports this answer.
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
          Why is this right?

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
          Save
        </button>

        {stale && (
          <button
            type="button"
            className={`${secondary} ml-2`}
            onClick={onSaved}
          >
            Load the newest answer
          </button>
        )}
      </form>

      <button
        className={secondary}
        onClick={() =>
          void all<Correction>(url + '/history')
            .then(setHistory)
            .catch((e) => setError(message(e)))
        }
      >
        Show earlier changes
      </button>

      {history && (
        <ul aria-label="Earlier changes" className="space-y-2 text-sm">
          {history.length === 0 && <li className="fa-muted">No changes yet.</li>}
          {history.map((row) => (
            <li key={row.version} className="break-words rounded-lg bg-[#edf1f6] px-3 py-2">
              <strong>{row.after.value ?? statusLabels[row.after.status]}</strong>
              <span className="fa-muted block text-xs">{new Date(row.created_at).toLocaleString()} · {row.change_reason}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

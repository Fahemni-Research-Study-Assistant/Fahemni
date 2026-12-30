
import type { ConfirmOptions } from '../../components/ConfirmDialog';

export type Collection = {
  collection_id: string;
  name: string;
  description: string | null;
};

export type Detail = Collection & {
  paper_ids: string[];
};

export type Evidence = {
  paper_id: string;
  passage_id: string;
  page: number;
  quote: string;
};

export type FieldStatus =
  | 'reported'
  | 'not_reported'
  | 'not_applicable'
  | 'needs_review';

export type Field = {
  field_record_id: string;
  field_id: string;
  status: FieldStatus;
  value: string | null;
  reason: string | null;
  evidence: Evidence[];
  version: number;
  review_state: string;
};

export type Extraction = {
  extraction_id: string;
  paper_id: string;
  fields: Field[];
};

export type Job = {
  job_id: string;
  paper_id: string;
  status: 'queued' | 'started' | 'finished' | 'failed';
  revision: number;
  error_message: string | null;
};

export type RequestedField = {
  field_id: string;
  description: string;
};

export type BatchRequest = {
  request_key: string;
  paper_ids: string[];
  fields: RequestedField[];
};

export type DispatchResult = {
  enqueued: string[];
  rq_job_ids: string[];
};

export type Batch = {
  batch_id: string;
  total: number;
  counts: Record<Job['status'], number>;
  jobs: Job[];
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
  }
}

// No HTTP answer at all. Still a TypeError, as thrown by fetch, but no longer
// confused with a programming error.
export class NetworkError extends TypeError {}

// Support both standard FastAPI errors and validation error lists.
export function errorDetail(
  detail: unknown,
  status: number
): string {
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail.flatMap((item: unknown) => {
      if (!item || typeof item !== 'object') {
        return [];
      }

      const entry = item as {
        loc?: unknown;
        msg?: unknown;
      };

      if (typeof entry.msg !== 'string') {
        return [];
      }

      const location = Array.isArray(entry.loc)
        ? entry.loc.map(String).join('.')
        : '';

      return [
        location
          ? `${location}: ${entry.msg}`
          : entry.msg,
      ];
    });

    if (messages.length) {
      return messages.join('\n');
    }
  }

  return `Request failed (HTTP ${status}).`;
}

// Retain the original request only when its outcome is uncertain.
export function retainBatchRequest(error: unknown): boolean {
  return error instanceof ApiError
    ? error.status >= 500 && error.status < 600
    : error instanceof TypeError;
}

// The API answers 503 both when the job queue is down and when the database is.
// Only the first one means that the papers are safely stored and waiting.
function isQueueDown(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 503 &&
    /job queue is unavailable/i.test(error.message)
  );
}

// Explains a failed "start" (also "resume") or "retry" without guessing.
// batchSaved: the server has confirmed that this batch exists.
export function dispatchError(
  error: unknown,
  action: 'start' | 'retry',
  batchSaved: boolean
): string {
  if (isQueueDown(error)) {
    // The API reaches the queue only after its database changes are committed.
    const saved =
      action === 'start'
        ? 'Your batch is saved.'
        : 'The failed papers are saved as waiting.';

    return `The extraction service is offline right now. ${saved} When the service is back, click "Resume extraction".`;
  }

  const reason =
    error instanceof Error ? error.message : String(error);

  // The API refused the request, so nothing was changed.
  if (
    error instanceof ApiError &&
    error.status >= 400 &&
    error.status < 500
  ) {
    if (action === 'retry') {
      return `The failed papers were not retried: ${reason}`;
    }

    return batchSaved && error.status !== 404
      ? `Your batch is saved, but the extraction could not start: ${reason}`
      : `The extraction could not start: ${reason}`;
  }

  // Anything else may have happened before or after the change was made.
  const cause =
    error instanceof NetworkError
      ? 'Fahemni did not answer. Check your connection and that the app is running.'
      : error instanceof ApiError
        ? `The server had a problem: ${reason}`
        : `Something unexpected went wrong: ${reason}`;

  if (action === 'retry') {
    return `${cause} We could not confirm whether the failed papers were put back in the queue. Check the progress below: click "Resume extraction" if they are waiting, or "Retry failed papers" if they still show as failed.`;
  }

  return `${cause} ${
    batchSaved ? 'Your batch is saved, but we' : 'We'
  } could not confirm whether the extraction started. Check the progress below and click "Resume extraction" if papers are still waiting. Finished papers are not repeated.`;
}

// Asked before a collection is deleted, with exactly what will be lost.
export function deleteQuestion(
  name: string,
  paperCount: number,
  resultCount: number
): ConfirmOptions {
  const question = {
    title: `Delete "${name}"?`,
    confirmLabel: 'Delete collection',
    tone: 'danger' as const,
  };

  if (!paperCount) {
    return { ...question, message: 'This collection is empty.' };
  }

  return {
    ...question,
    ...(resultCount
      ? {
          lost: `the results, evidence and corrections of ${resultCount} paper(s) in this collection.`,
          note: 'This cannot be undone. To keep a copy, cancel and download the CSV or Excel file first.',
        }
      : {
          message: 'This collection has no saved results.',
          note: 'This cannot be undone.',
        }),
    kept: `the ${paperCount} paper(s), in Fahemni and in your other collections.`,
  };
}

// One plain sentence describing where a batch is.
export function batchSummary(
  counts: Batch['counts'],
  total: number
): string {
  const done = counts.finished + counts.failed;

  if (done >= total) {
    return counts.failed
      ? `Finished: ${counts.finished} of ${total} paper(s) read, ${counts.failed} failed.`
      : `All ${total} paper(s) are done. See the comparison table below.`;
  }

  if (!counts.started) {
    return `${done} of ${total} paper(s) done. The rest are waiting to start. If this does not change, the extraction service may be offline: click "Resume extraction".`;
  }

  return `${done} of ${total} paper(s) done. This updates by itself.`;
}

// Each paper is extracted once per collection, so new fields never reach
// papers that already have results.
export function extractionHint(
  total: number,
  withoutResults: number
): string | null {
  if (!total || withoutResults === total) return null;

  if (!withoutResults) {
    return 'Every paper here already has results, and each paper can be extracted only once per collection. To find new fields, create a new collection, add the same papers, and enter all your fields before you start.';
  }

  return `Only the ${withoutResults} paper(s) without results will be read. New fields are not added to papers that already have results.`;
}

// The API keeps papers that have results or an extraction job, even a failed one.
export function papersInExtraction(
  results: Pick<Extraction, 'paper_id'>[],
  batch: Pick<Batch, 'jobs'> | null
): Set<string> {
  return new Set(
    [...results, ...(batch?.jobs ?? [])].map((item) => item.paper_id)
  );
}

// An older batch is not always loaded here, so the API may still refuse a removal.
export function removeError(error: unknown): Error {
  if (error instanceof ApiError && error.status === 409) {
    return new Error(
      'This paper cannot be removed because it is part of an extraction. To leave it out, create a new collection without it.'
    );
  }

  return error instanceof Error ? error : new Error(String(error));
}

// Match the storage constraints and the worker's eight-field limit.
export function validateRequestedFields(
  fields: RequestedField[]
): string | null {
  if (fields.length < 1 || fields.length > 8) {
    return 'Enter between 1 and 8 extraction fields.';
  }

  const names = fields.map((field) =>
    field.field_id.trim()
  );

  if (names.some((name) => !name)) {
    return 'Give every field a name. It becomes the column title in the table.';
  }

  if (names.some((name) => name.length > 200)) {
    return 'Field names must contain 1–200 characters.';
  }

  if (names.some((name) => /^exp\d+\./.test(name))) {
    return 'Use base field names, without exp<N>. prefixes.';
  }

  if (new Set(names).size !== names.length) {
    return 'Field names must be unique.';
  }

  if (
    fields.some(
      (field) =>
        !field.description.trim() ||
        field.description.trim().length > 2000
    )
  ) {
    return 'Descriptions must contain 1–2,000 characters.';
  }

  return null;
}

export async function api<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const response = await fetch('/backend' + path, {
    cache: 'no-store',
    ...init,
  }).catch((error: unknown) => {
    // A cancelled request is not a network failure.
    throw error instanceof TypeError
      ? new NetworkError(error.message)
      : error;
  });

  if (!response.ok) {
    const data = await response.json().catch(() => null);

    throw new ApiError(
      response.status,
      errorDetail(data?.detail, response.status)
    );
  }

  return (
    response.status === 204
      ? undefined
      : await response.json()
  ) as T;
}

export function json(
  method: string,
  body: unknown
): RequestInit {
  return {
    method,
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  };
}

export async function all<T>(
  path: string,
  signal?: AbortSignal
): Promise<T[]> {
  const result: T[] = [];

  for (let offset = 0; ; offset += 100) {
    const rows = await api<T[]>(
      `${path}?offset=${offset}&limit=100`,
      { signal }
    );

    result.push(...rows);

    if (rows.length < 100) {
      return result;
    }
  }
}

export const collectionPath = (id: string) =>
  `/collections/${encodeURIComponent(id)}`;

export const batchPath = (
  collection: string,
  batch: string
) =>
  `${collectionPath(collection)}/batches/${encodeURIComponent(batch)}`;

export const fieldPath = (
  extraction: string,
  field: string
) =>
  `/extractions/${encodeURIComponent(extraction)}/fields/${encodeURIComponent(field)}`;

export async function upload(file: File) {
  if (
    !/\.pdf$/i.test(file.name) ||
    file.size === 0 ||
    file.size > 25 * 1024 * 1024
  ) {
    throw new Error(
      'Select a non-empty PDF up to 25 MB.'
    );
  }

  if (
    !(await file.slice(0, 1024).text()).includes('%PDF-')
  ) {
    throw new Error('PDF header missing.');
  }

  const body = new FormData();

  body.append(
    'file',
    file.type === 'application/pdf'
      ? file
      : new File([file], file.name, {
          type: 'application/pdf',
        })
  );

  return api<{
    paper_id: string;
    status: 'stored' | 'duplicate';
    page_count: number;
  }>('/papers', {
    method: 'POST',
    body,
  });
}

export async function paperName(
  id: string,
  signal?: AbortSignal
) {
  const paper = await api<Record<string, unknown>>(
    `/papers/${encodeURIComponent(id)}`,
    { signal }
  );

  for (const key of [
    'title',
    'filename',
    'file_name',
    'original_filename',
    'source_filename',
  ]) {
    if (
      typeof paper[key] === 'string' &&
      paper[key]
    ) {
      return paper[key] as string;
    }
  }

  return id;
}

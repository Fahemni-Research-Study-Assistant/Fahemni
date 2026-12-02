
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

  if (names.some((name) => !name || name.length > 200)) {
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

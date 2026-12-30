
// Audio API integration for the Fahemni study workspace.

export type AudioStatus =
  | "queued"
  | "started"
  | "finished"
  | "failed";

export type AudioSourceKind =
  | "selection"
  | "section"
  | "paper";

export type AudioSource = {
  page_number: number;
  source_id: string;
  start_offset: number;
  end_offset: number;
};

export type ResolvedAudioSource = {
  text: string;
  sources: AudioSource[];
};

export type AudioSourceRequest =
  | {
      kind: "selection";
      page_number: number;
      start_offset: number;
      end_offset: number;
    }
  | {
      kind: "section";
      page_number: number;
      heading_offset: number;
    };

export type AudioWrite = {
  request_key: string;
  kind: "read_aloud" | "podcast";
  podcast_mode?: "two_host" | "interview" | "lecture";
  source_kind: AudioSourceKind;
  text: string;
  sources: AudioSource[];
  generation: Record<string, unknown>;
};

export type AudioSegment = {
  text: string;
  source_positions: number[];
  evidence?: { source_position: number; quote: string }[];
  start_ms?: number | null;
  end_ms?: number | null;
};

export type AudioSourceSnapshot = AudioSource & {
  source_record_id: string;
  audio_id: string;
  paper_id: string;
  passage_id: string;
  position: number;
  text: string;
  passage_sha256: string;
};

export type AudioJob = {
  job_id: string;
  status: AudioStatus;
  cursor?: { synthesizer?: string } | null;
  error_message?: string | null;
};

export type AudioRecord = {
  audio_id: string;
  paper_id: string;
  job_id: string;
  kind: "read_aloud" | "podcast";
  podcast_mode: string | null;
  source_kind: AudioSourceKind;
  input_text: string;
  input_sha256: string;
  generation: Record<string, unknown>;
  transcript: string | null;
  segments: AudioSegment[] | null;
  media_type: "audio/wav" | "audio/mpeg" | "audio/ogg" | null;
  audio_sha256: string | null;
  byte_count: number | null;
  created_at: string;
  completed_at: string | null;
  sources: AudioSourceSnapshot[];
  job: AudioJob;
  content_url: string | null;
};


export type AudioProgress = {
  audio_id: string;
  job_id: string;
  status: AudioStatus;
  stage: string | null;
  done: number;
  total: number;
  percent: number;
  attempts: number;
  synthesizer: string | null;
  error: string | null;
  lease_expires_at: string | null;
  content_url: string | null;
  checked_at: string;
};

export type AudioDispatch = {
  audio_id: string;
  job_id: string;
  status: AudioStatus;
  enqueued: boolean;
  rq_job_ids: string[];
};

export type PaperPassage = {
  page_number: number;
  source_id: string;
  text: string;
};

export class AudioApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "AudioApiError";
    this.status = status;
  }
}

const paperPath = (paperId: string) =>
  `/backend/papers/${encodeURIComponent(paperId)}`;

const audioPath = (audioId: string) =>
  `/backend/audio-records/${encodeURIComponent(audioId)}`;

async function readResponse<T>(
  response: Response,
  action: string
): Promise<T> {
  if (!response.ok) {
    const body = await response.json().catch(() => null);

    throw new AudioApiError(
      typeof body?.detail === "string"
        ? body.detail
        : `${action} failed (HTTP ${response.status}).`,
      response.status
    );
  }

  return response.json() as Promise<T>;
}

async function postJson<T>(
  url: string,
  body: unknown,
  action: string,
  signal?: AbortSignal
): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
    signal,
  });

  return readResponse<T>(response, action);
}

/** Resolve a selection or section through the backend. */
export async function resolveAudioSource(
  paperId: string,
  request: AudioSourceRequest,
  signal?: AbortSignal
): Promise<ResolvedAudioSource> {
  return postJson<ResolvedAudioSource>(
    `${paperPath(paperId)}/audio-source`,
    request,
    "Resolving audio source",
    signal
  );
}

export type PaperSection = {
  title: string;
  page_number: number;
  heading_offset: number;
};

/** The section headings found in the stored paper. */
export async function loadPaperSections(
  paperId: string,
  signal?: AbortSignal
): Promise<PaperSection[]> {
  const response = await fetch(`${paperPath(paperId)}/sections`, {
    cache: "no-store",
    signal,
  });

  return readResponse<PaperSection[]>(response, "Loading sections");
}

/** Build a whole-paper request using exact stored text. */
export function wholePaperSource(
  passages: PaperPassage[]
): ResolvedAudioSource {
  const pages = [...passages].sort(
    (a, b) => a.page_number - b.page_number
  );

  const readable = pages.filter(
    (page) => page.text.trim().length > 0
  );

  if (readable.length === 0) {
    throw new Error("This paper has no readable text.");
  }

  if (
    new Set(readable.map((page) => page.page_number))
      .size !== readable.length
  ) {
    throw new Error("Duplicate paper pages were returned.");
  }

  const text = readable
    .map((page) => page.text)
    .join("\n");

  if (Array.from(text).length > 200000) {
    throw new Error(
      "This paper exceeds the audio text limit. Select a smaller section."
    );
  }

  if (readable.length > 500) {
    throw new Error(
      "This paper exceeds the audio source limit."
    );
  }

  return {
    text,
    sources: readable.map((page) => ({
      page_number: page.page_number,
      source_id: page.source_id,
      start_offset: 0,
      end_offset: Array.from(page.text).length,
    })),
  };
}


/** Retrieve the original stored page passages. */
export async function loadPaperPassages(
  paperId: string,
  signal?: AbortSignal
): Promise<PaperPassage[]> {
  const response = await fetch(paperPath(paperId), {
    cache: "no-store",
    signal,
  });

  const paper = await readResponse<{
    passages: PaperPassage[];
  }>(response, "Loading paper text");

  if (!Array.isArray(paper.passages)) {
    throw new Error("Paper passages are unavailable.");
  }

  return paper.passages;
}

/** Retrieve the stored paper and prepare exact source slices. */
export async function loadWholePaperSource(
  paperId: string,
  signal?: AbortSignal
): Promise<ResolvedAudioSource> {
  const passages = await loadPaperPassages(
    paperId,
    signal
  );

  return wholePaperSource(passages);
}


/** Generate one stable key for one new user action. */
export function newAudioRequestKey(): string {
  return crypto.randomUUID();
}

/** Prepare the request without changing the resolved text. */
export function makeAudioRequest(
  source: ResolvedAudioSource,
  sourceKind: AudioSourceKind,
  requestKey: string
): AudioWrite {
  return {
    request_key: requestKey,
    kind: "read_aloud",
    source_kind: sourceKind,
    text: source.text,
    sources: source.sources,
    generation: {},
  };
}

/** Persist a new recording request. Does not enqueue it. */
export async function createAudioRecord(
  paperId: string,
  request: AudioWrite,
  signal?: AbortSignal
): Promise<AudioRecord> {
  return postJson<AudioRecord>(
    `${paperPath(paperId)}/audio-records`,
    request,
    "Creating audio request",
    signal
  );
}

/** Enqueue a saved audio request. Safe to repeat. */
export async function runAudio(
  audioId: string,
  signal?: AbortSignal
): Promise<AudioDispatch> {
  const response = await fetch(
    `${audioPath(audioId)}/run`,
    {
      method: "POST",
      signal,
    }
  );

  return readResponse<AudioDispatch>(
    response,
    "Starting audio generation"
  );
}

/** Read the durable audio generation status. */
export async function getAudioProgress(
  audioId: string,
  signal?: AbortSignal
): Promise<AudioProgress> {
  const response = await fetch(
    `${audioPath(audioId)}/progress`,
    {
      cache: "no-store",
      signal,
    }
  );

  return readResponse<AudioProgress>(
    response,
    "Loading audio progress"
  );
}

/** Retry a failed recording using the same saved inputs. */
export async function retryAudio(
  audioId: string,
  signal?: AbortSignal
): Promise<AudioDispatch> {
  const response = await fetch(
    `${audioPath(audioId)}/retry`,
    {
      method: "POST",
      signal,
    }
  );

  return readResponse<AudioDispatch>(
    response,
    "Retrying audio generation"
  );
}

/** Load recording metadata, transcript and source snapshots. */
export async function getAudioRecord(
  audioId: string,
  signal?: AbortSignal
): Promise<AudioRecord> {
  const response = await fetch(audioPath(audioId), {
    cache: "no-store",
    signal,
  });

  return readResponse<AudioRecord>(
    response,
    "Loading audio recording"
  );
}
/** List saved recordings belonging to one paper. */
export async function listAudioRecords(
  paperId: string,
  signal?: AbortSignal,
  offset = 0,
  limit = 100
): Promise<AudioRecord[]> {
  const response = await fetch(
    `${paperPath(paperId)}/audio-records?offset=${offset}&limit=${limit}`,
    {
      cache: "no-store",
      signal,
    }
  );

  return readResponse<AudioRecord[]>(
    response,
    "Loading saved recordings"
  );
}

/** Route API-relative audio URLs through the Next.js proxy. */
export function audioContentUrl(
  audioId: string,
  contentUrl?: string | null
): string {
  const expected =
    `/audio-records/${encodeURIComponent(audioId)}/content`;

  if (contentUrl && contentUrl !== expected) {
    throw new Error("Unexpected audio content URL.");
  }

  return `/backend${expected}`;
}

export function isTerminalAudioStatus(
  status: AudioStatus
): boolean {
  return status === "finished" || status === "failed";
}

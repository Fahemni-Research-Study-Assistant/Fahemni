export type StudyMode =
  | "ask"
  | "summary"
  | "section-summary"
  | "jargon/explain"
  | "background";

export type StudyCitation = {
  paper_id: string;
  passage_id: string;
  page_number: number | null;
  source_id: string | null;
  section_title: string | null;
  start_offset: number | null;
  end_offset: number | null;
};

export type StudyResult = {
  paperId: string;
  mode: StudyMode;
  content: string;
  citations: StudyCitation[];
  modelName?: string;
  question?: string;
  term?: string;
  sectionTitle?: string;
  generalBackground?: string;
  passageCount?: number;
  batchCount?: number;
};

function invalid(): never {
  throw new Error("The API returned an invalid study response.");
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return invalid();
  }
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  if (typeof value !== "string" || !value.trim()) {
    return invalid();
  }
  return value;
}

function nullableText(value: unknown): string | null {
  return value == null ? null : text(value);
}

function integer(value: unknown, minimum: number): number {
  if (
    typeof value !== "number" ||
    !Number.isSafeInteger(value) ||
    value < minimum
  ) {
    return invalid();
  }
  return value;
}

function nullableInteger(
  value: unknown,
  minimum: number,
): number | null {
  return value == null ? null : integer(value, minimum);
}

function citations(
  value: unknown,
  paperId: string,
): StudyCitation[] {
  if (!Array.isArray(value)) return invalid();

  return value.map((item) => {
    const row = record(item);

    if (row.paper_id !== paperId) {
      throw new Error("The response contains a citation from another paper.");
    }

    const start = nullableInteger(row.start_offset, 0);
    const end = nullableInteger(row.end_offset, 1);

    if (start !== null && end !== null && end <= start) {
      return invalid();
    }

    return {
      paper_id: paperId,
      passage_id: text(row.passage_id),
      page_number: nullableInteger(row.page_number, 1),
      source_id: nullableText(row.source_id),
      section_title: nullableText(row.section_title),
      start_offset: start,
      end_offset: end,
    };
  });
}

export function buildStudyRequest(
  mode: StudyMode,
  input = "",
): Record<string, string> | undefined {
  if (mode === "summary") return undefined;

  const value = input.trim();

  const limit =
    mode === "ask" ? 2000 :
    mode === "section-summary" ? 200 : 300;

  if (!value || Array.from(value).length > limit) {
    throw new Error(`Enter between 1 and ${limit} characters.`);
  }

  switch (mode) {
    case "ask":
      return { question: value };

    case "section-summary":
      return { section_title: value };

    case "jargon/explain":
    case "background":
      return { term: value };

    default:
      throw new Error("Unsupported study operation.");
  }
}

export function parseStudyResponse(
  value: unknown,
  paperId: string,
  mode: StudyMode,
): StudyResult {
  const row = record(value);

  if (row.paper_id !== paperId) {
    throw new Error("The response belongs to another paper.");
  }

  if (mode === "background") {
    const evidence = record(row.paper_evidence);
    const background = record(row.general_background);

    if (
      evidence.label !== "paper_evidence" ||
      background.label !== "general_background" ||
      !Array.isArray(background.citations) ||
      background.citations.length !== 0
    ) {
      return invalid();
    }

    return {
      paperId,
      mode,
      term: text(row.term),
      content: text(evidence.content),
      citations: citations(evidence.citations, paperId),
      generalBackground: text(background.content),
    };
  }

  const result: StudyResult = {
    paperId,
    mode,
    content: text(mode === "ask" ? row.answer : row.content),
    citations: citations(row.citations, paperId),
  };

  switch (mode) {
    case "ask":
      result.question = text(row.question);
      result.modelName = text(row.model_name);
      break;

    case "summary":
    case "section-summary":
      result.modelName = text(row.model_name);
      result.passageCount = integer(row.passage_count, 1);
      result.batchCount = integer(row.batch_count, 1);

      if (mode === "section-summary") {
        result.sectionTitle = text(row.section_title);
      }
      break;

    case "jargon/explain":
      result.term = text(row.term);
      break;

    default:
      return invalid();
  }

  return result;
}

export async function requestStudy(
  paperId: string,
  mode: StudyMode,
  input = "",
  signal?: AbortSignal,
): Promise<StudyResult> {
  if (!paperId.trim()) {
    throw new Error("Upload a paper before starting paper study.");
  }

  const payload = buildStudyRequest(mode, input);

  const response = await fetch(
    `/backend/papers/${encodeURIComponent(paperId)}/${mode}`,
    {
      method: "POST",
      cache: "no-store",
      signal,
      ...(payload === undefined
        ? {}
        : {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          }),
    },
  );

  if (!response.ok) {
    const body = await response.json().catch(() => null);

    const detail =
      typeof body?.detail === "string"
        ? ` ${body.detail}`
        : "";

    throw new Error(
      `Study request failed (HTTP ${response.status}).${detail}`,
    );
  }

  const result = parseStudyResponse(
    await response.json(),
    paperId,
    mode,
  );

  if (
    (mode === "ask" && result.question !== payload?.question) ||
    (
      mode === "section-summary" &&
      result.sectionTitle?.toLowerCase() !==
        payload?.section_title.toLowerCase()
    ) ||
    (
      (mode === "jargon/explain" || mode === "background") &&
      result.term !== payload?.term
    )
  ) {
    throw new Error("The response does not match the submitted request.");
  }

  return result;
}


export type StudySelection = {
  paperId: string;
  pageNumber: number;
  text: string;
  mode: Exclude<StudyMode, "summary">;
};

export function selectionStudyInput(
  selection: StudySelection,
): string {
  const text = selection.text.trim();

  const input = selection.mode === "ask"
    ? `Explain the following selected text from page ${selection.pageNumber}:\n${text}`
    : text;

  buildStudyRequest(selection.mode, input);
  return input;
}

# RAG Study Features API

## Overview

The RAG API provides research-paper-grounded question answering,
summaries, jargon explanations and background knowledge.

Local API base URL:

    http://127.0.0.1:8000

Interactive API documentation:

    http://127.0.0.1:8000/docs

Machine-readable API specification:

    docs/api/openapi.json

The paper must already be uploaded and stored before requesting
RAG study features.

All RAG endpoints use POST.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | /papers/{paper_id}/ask | Grounded question answering |
| POST | /papers/{paper_id}/summary | Full-paper summary |
| POST | /papers/{paper_id}/section-summary | Section summary |
| POST | /papers/{paper_id}/jargon/explain | Jargon explanation |
| POST | /papers/{paper_id}/background | Background explanation |

The paper_id path parameter identifies the stored paper.

## 1. Question Answering

POST /papers/{paper_id}/ask

Request:

```json
{
  "question": "Which embedding and search tools are used?",
  "top_k": 3
}
```

Validation:

- question: required, 1 to 2000 characters.
- top_k: optional integer, 1 to 20, default 3.

Response fields:

| Field | Type |
|---|---|
| paper_id | string |
| question | string |
| answer | string |
| citations | Citation[] |
| model_name | string |

Illustrative response:

```json
{
  "paper_id": "example-paper",
  "question": "Which embedding and search tools are used?",
  "answer": "The system uses BGE embeddings and FAISS. [example-paper:p2-c1]",
  "citations": [
    {
      "paper_id": "example-paper",
      "passage_id": "p2-c1",
      "page_number": 2,
      "source_id": "example-paper:p2",
      "section_title": "Methodology",
      "start_offset": 0,
      "end_offset": 97
    }
  ],
  "model_name": "qwen2.5:3b"
}
```

The identifiers in examples are illustrative.
Actual requests require a valid stored paper UUID.

When evidence is insufficient, the API may return:

```json
{
  "paper_id": "example-paper",
  "question": "What was the training dataset size?",
  "answer": "The available evidence is insufficient to answer this question.",
  "citations": [],
  "model_name": "qwen2.5:3b"
}
```

An insufficient-evidence response is a successful HTTP response,
not a network or server error.

## 2. Full-Paper Summary

POST /papers/{paper_id}/summary

No request body is required.

Response fields:

| Field | Type |
|---|---|
| paper_id | string |
| content | string |
| citations | Citation[] |
| passage_count | integer |
| batch_count | integer |
| model_name | string |

Illustrative response:

```json
{
  "paper_id": "example-paper",
  "content": "The study uses retrieval to ground generated answers. [example-paper:p1-c1]",
  "citations": [
    {
      "paper_id": "example-paper",
      "passage_id": "p1-c1",
      "page_number": 1
    }
  ],
  "passage_count": 1,
  "batch_count": 1,
  "model_name": "qwen2.5:3b"
}
```

The summary may combine multiple section-aware batches.

## 3. Section Summary

POST /papers/{paper_id}/section-summary

Request:

```json
{
  "section_title": "Introduction"
}
```

Validation:

- section_title: required, 1 to 200 characters.

The response contains all full-summary fields plus:

```json
{
  "section_title": "Introduction"
}
```

The requested section must exist in the prepared paper.

## 4. Jargon Explanation

POST /papers/{paper_id}/jargon/explain

Request:

```json
{
  "term": "Retrieval-augmented generation",
  "top_k": 3
}
```

Validation:

- term: required, 1 to 300 characters.
- top_k: optional integer, 1 to 20, default 3.

Response fields:

| Field | Type |
|---|---|
| paper_id | string |
| term | string |
| content | string |
| citations | Citation[] |

The explanation is grounded in the retrieved paper evidence.

## 5. Background Explanation

POST /papers/{paper_id}/background

Uses the same request schema as jargon.

Request:

```json
{
  "term": "FAISS",
  "top_k": 3
}
```

Illustrative response:

```json
{
  "paper_id": "example-paper",
  "term": "FAISS",
  "paper_evidence": {
    "label": "paper_evidence",
    "content": "Extractive paper evidence (verbatim excerpts):\nThe system uses BGE embeddings and FAISS. [example-paper:p2-c1]",
    "citations": [
      {
        "paper_id": "example-paper",
        "passage_id": "p2-c1",
        "page_number": 2
      }
    ]
  },
  "general_background": {
    "label": "general_background",
    "content": "FAISS is a library for similarity search.",
    "citations": []
  }
}
```

The frontend must display paper evidence and general background
as separate sections.

General background must not be presented as a claim from the paper.
Its citations array is empty.

## Citation Contract

TypeScript representation:

```typescript
export interface Citation {
  paper_id: string;
  passage_id: string;
  page_number?: number | null;
  source_id?: string | null;
  section_title?: string | null;
  start_offset?: number | null;
  end_offset?: number | null;
}
```

Only paper_id and passage_id are required by the Citation schema.

Page numbers are one-based.

Offsets refer to extracted page text. They are not PDF coordinates
and must not be assumed to match browser text-layer positions.

Generated content can include inline citation markers:

    [paper_id:passage_id]

Resolve these markers against the returned citations array.

Do not infer citation locations from generated prose.

Prepared chunk identifiers can differ from stored passage identifiers.
Use returned page and offset metadata for navigation where available.

## Frontend Response Types

```typescript
export interface AskRequest {
  question: string;
  top_k?: number;
}

export interface SectionSummaryRequest {
  section_title: string;
}

export interface JargonRequest {
  term: string;
  top_k?: number;
}

export interface RAGResponse {
  paper_id: string;
  question: string;
  answer: string;
  citations?: Citation[];
  model_name: string;
}

export interface SummaryResponse {
  paper_id: string;
  content: string;
  citations: Citation[];
  passage_count: number;
  batch_count: number;
  model_name: string;
}

export interface SectionSummaryResponse extends SummaryResponse {
  section_title: string;
}

export interface JargonResponse {
  paper_id: string;
  term: string;
  content: string;
  citations: Citation[];
}

export interface PaperEvidence {
  label: "paper_evidence";
  content: string;
  citations: Citation[];
}

export interface GeneralBackground {
  label: "general_background";
  content: string;
  citations?: [];
}

export interface BackgroundResponse {
  paper_id: string;
  term: string;
  paper_evidence: PaperEvidence;
  general_background: GeneralBackground;
}
```

## Example Frontend Request Helper

Adapt the API base URL to the frontend's existing configuration.

```typescript
export async function ragRequest<T>(
  apiBaseUrl: string,
  paperId: string,
  endpoint: "ask" | "summary" | "section-summary" | "jargon/explain" | "background",
  body?: object,
  signal?: AbortSignal
): Promise<T> {
  const base = apiBaseUrl.replace(/\/$/, "");
  const url = `${base}/papers/${encodeURIComponent(paperId)}/${endpoint}`;

  const response = await fetch(url, {
    method: "POST",
    headers: body === undefined
      ? undefined
      : { "Content-Type": "application/json" },
    body: body === undefined
      ? undefined
      : JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => null);
    const detail = error?.detail;

    throw new Error(
      typeof detail === "string"
        ? detail
        : `RAG request failed (${response.status})`
    );
  }

  return await response.json() as T;
}
```

This is an integration example, not an already installed frontend module.

## Error Handling

| HTTP status | Meaning |
|---|---|
| 200 | Successful response, possibly including abstention |
| 404 | Requested paper or section not found |
| 422 | Invalid request or unusable paper evidence |
| 500 | Server configuration error |
| 502 | Grounded generation or citation validation failure |
| 503 | Required service unavailable |

Display a loading state while generation is running.
Allow users to retry failed requests.
Do not display failed requests as successful generated answers.

## Extractive Recovery

Some responses may contain:

    Extractive paper evidence (verbatim excerpts):

This is an intentional grounded recovery result.

Display the label and preserve its citations.
Do not present these excerpts as an independently generated summary.

## Integration Notes

- Use the stored paper UUID in all requests.
- Use answer for Q&A and content for study features.
- Preserve citations when saving generated study material.
- Handle empty citations arrays.
- Render generated text safely without interpreting arbitrary HTML.
- Keep paper evidence separate from general background.
- Provide loading and error states.
- Allow sufficient time for full-paper summarization.
- Use the frontend's existing API base URL configuration.

The current ask request does not accept selection offsets,
selected text or page-number fields.

Selected text can be incorporated into the question string,
but this does not guarantee retrieval is restricted to the selection.

Selection-aware retrieval and the complete frontend workflow
remain integration tasks.

## Validation Results

Local regression:

- 158 unit tests passed.
- 13 RAG API tests passed.
- Seven live API requests succeeded.

Live integration was performed using a four-page synthetic paper.

The background excerpt may end mid-sentence.
The model may occasionally abstain on answerable questions.
Citation validation establishes reference integrity, not
complete semantic correctness.

See:

- docs/architecture/rag-pipeline.md
- docs/weekly-reports/week-02-rag.md
- docs/api/openapi.json

# Fahemni API Contracts

Base URL for development:
http://localhost:8000

Frontend proxy prefix:
/backend

## Implemented

GET /health

Response:
{
  "status": "ok",
  "service": "fahemni-api"
}

## Proposed contracts — not yet implemented

POST /papers
- Upload PDF
- Returns paper ID and processing status
- Owner: Wesal

GET /papers/{paper_id}
- Returns paper metadata and processing status
- Owners: Wesal, Salma

POST /jobs
- Starts an asynchronous operation
- Owner: Rama

GET /jobs/{job_id}
- Returns status, progress and error information
- Owners: Rama, Salma

## Shared rules

1. JSON request and response bodies unless uploading files.
2. UUID strings for resource identifiers.
3. Consistent HTTP status codes.
4. Explicit validation error responses.
5. Document every endpoint in FastAPI OpenAPI.
6. Never assume an endpoint exists until its owner implements it.
7. Agree on schema changes before merging integration PRs.


## PDF extraction and anchoring

`POST /papers` accepts a PDF upload and extracts its text synchronously.

The response contains:

- `paper_id`: Generated identifier for the uploaded paper.
- `status`: `extracted_not_persisted`.
- `page_count`: Number of extracted pages.

The extraction service also produces the following internal data:

### Pages

Each page contains:

- `page_number`: One-based page number.
- `source_id`: Reference formatted as `{paper_id}:p{page_number}`.
- `text`: Extracted text with normalized whitespace.
- `section`: Last detected section heading, or `null`.

The page-level `section` field is a summary, not a reliable section reference for every passage on that page.

### Sections

Each detected section contains:

- `number`: Numbered heading identifier, such as `2.1`.
- `title`: Section heading text.
- `line_number`: One-based line number within the cleaned page.
- `start_offset`: Zero-based character offset within the cleaned page.
- `page_number`: Page containing the heading.
- `source_id`: Reference to the page containing the heading.

### Selection context

`get_selection_context()` accepts extracted pages, a page number, selection start and end offsets, and an optional context size.

It returns:

- `page_number` and `source_id`
- `section`: Section containing the selection's starting position, or `null`
- `selected_text`
- `context_before`
- `context_after`

Offsets use Python string character positions within the cleaned page text. The start offset is inclusive; the end offset is exclusive.

Invalid page numbers, offsets, and context sizes raise `ValueError`.

### Current limitations

- Numbered section headings are detected heuristically. Unnumbered headings may be missed, and numbered list items may be misidentified.
- Selection context supports one page at a time.
- The extraction service does not persist PDF content or extracted pages.
- Selection context is an internal Python service, not an HTTP endpoint.
- Text cleanup may change offsets relative to the original PDF text.


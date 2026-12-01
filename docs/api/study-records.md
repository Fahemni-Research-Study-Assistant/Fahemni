# Week 2 saved study records — issue #9

## Scope and ownership

Salma owns database persistence and these APIs. Rawan connects the PDF workspace
to them; Rana supplies explanations/jargon; Rama generates concept graphs.
Saving is explicit: generating an explanation or graph never saves it automatically.
The implementation extends Week 1 without changing its models or original migration.

The demo currently has no account/user model: records and known markers are scoped
to a paper in the shared local project. They are not private per-user records or
an authorization mechanism. Multi-user authentication and ownership need a separate
agreed design before a public deployment.

## Files and migration

- `app/study_models.py`: jargon, saved concepts, concept evidence, graph metadata.
- `app/study_schemas.py`: validated writes and reads, graph 1.0/1.1 support.
- `app/services/study_store.py`: source checks, storage and atomic graph operations.
- `app/routers/study.py`: paper-scoped CRUD and known-marker endpoints.
- `app/main.py`: registers the router, preserving existing routers and CORS.
- `migrations/env.py`: registers the new model metadata for Alembic.
- `migrations/versions/c2e9a1b04f67_persist_saved_study_records.py`: adds four tables.
- `tests/test_study_api.py`: PostgreSQL API and constraint tests.
- `../../scripts/check_week2_persistence.py`: synthetic real-API CRUD/restart check.

Apply `alembic upgrade head` after rebuilding the API image. The new revision
follows `89d83822a3d7`; it does not remove existing papers/passages/jobs/notes.
Check for a newer migration head before integrating this patch. If another schema
change has already landed, reconcile the revision dependency rather than creating
multiple independent heads accidentally. The downgrade removes the four Week 2
tables and their saved data; do not run it on a working database to "test" it.
The supplied assistant migration check used a disposable database.

## Endpoints

All paths below have prefix `/papers/{paper_id}`. Paper IDs and passage IDs must
come from the current real `POST /papers` / `GET /papers/{paper_id}` responses.
Use `/backend/papers/...` from the Next.js browser proxy, or port 8000 directly.

| Resource | Create | List / read | Update | Delete |
| --- | --- | --- | --- | --- |
| Notes | POST `/notes` | GET `/notes`, `/notes/{note_id}` | PUT `/notes/{note_id}` | DELETE `/notes/{note_id}` |
| Saved jargon | POST `/jargon` | GET `/jargon`, `/jargon/{jargon_id}` | PUT `/jargon/{jargon_id}` | DELETE `/jargon/{jargon_id}` |
| Concepts | POST `/concepts` | GET `/concepts`, `/concepts/{concept_id}` | PUT `/concepts/{concept_id}` | DELETE `/concepts/{concept_id}` |
| Known marker | Defaults false on concept creation | Included in concept reads | PUT `/concepts/{concept_id}/known` | Set false to clear |
| Saved graph | PUT `/saved-concept-graph` | GET `/saved-concept-graph` | PUT `/saved-concept-graph` | Delete individual concepts |

Create returns 201. Reads/updates return 200. Delete returns 204 with no body.
Lists are paper-scoped and support `offset` (default 0) and `limit` (default 100,
maximum 500). Load subsequent pages rather than assuming the first 100 are all records.
PUT replaces the editable body: send the full editable fields, not a partial patch.
Unknown JSON fields are rejected. Record IDs, paper IDs and source IDs are server
owned. Concept keys are immutable and unique within their paper, not across papers.

### Note body

```json
{"text":"My note","passage_id":"REAL_PASSAGE_UUID","page_number":1}
```

Only `text` is required. A note may refer to the whole paper (neither optional field),
a page, or a passage. A supplied passage must belong to that paper. Its page is
filled automatically; an inconsistent supplied page is rejected. Reads include
paper ID, optional passage/page, canonical source ID, creation and update times.
Offsets, highlight geometry and retaining original PDF bytes are separate ingestion/
UI responsibilities; this API does not invent them.

### Manually saved jargon body

```json
{
  "term":"gradient",
  "definition":"Direction of increasing loss",
  "explanation_origin":"additional_background",
  "passage_id":"REAL_PASSAGE_UUID",
  "page_number":1
}
```

Term and definition are required. `explanation_origin` defaults to
`additional_background`. `paper` requires a passage and a `quote` found in that
passage. Any supplied quote requires a passage. The user may save a background
explanation linked to the page where the term occurred. Definitions are saved only
when requested; this endpoint does not run a language model or populate jargon
from every selected word. Duplicate jargon entries are allowed intentionally.

### Concept body

Same concept shape as Rama's graph, including `concept_id`, `label`, `explanation`,
`explanation_origin`, `relevance`, and at least one evidence item:

```json
{
  "concept_id":"gradient",
  "label":"Gradient",
  "explanation":"A vector describing local rates of change.",
  "explanation_origin":"additional_background",
  "relevance":"It explains how weights are updated.",
  "relevance_score":0.8,
  "evidence":[{
    "paper_id":"REAL_PAPER_UUID",
    "passage_id":"REAL_PASSAGE_UUID",
    "page":1,
    "quote":"EXACT WORDS FROM THIS PASSAGE"
  }]
}
```

Relevance score is optional for an individual concept, and must be finite and
between 0 and 1 when present. Keys accept letters, digits, underscores and hyphens,
up to 200 characters (Rama's generated slug keys are supported). Evidence is tied
to real passage UUIDs, checked page numbers, and matching quotes. Quote comparison
collapses whitespace but does not fabricate or fuzzy-match missing text. This checks
source identity and quote presence, not whether an explanation is scientifically
correct or supported by that quote. That remains part of AI evaluation.

Set/clear a known marker with `{"is_known":true}` or `{"is_known":false}`.
It belongs to a saved concept. Read it again through the individual or list endpoint;
it is intentionally excluded from the strict graph contract.

### Graph saving and compatibility

If Rama's generation endpoint has landed, the integration sequence is:

1. POST `/papers/{paper_id}/concept-graph` to generate (Rama).
2. PUT `/papers/{paper_id}/saved-concept-graph` with the returned graph to save (Salma).
3. GET `/papers/{paper_id}/saved-concept-graph` to reopen without regenerating.
4. GET `/papers/{paper_id}/concepts` for saved records and known markers.

Generation is not required to test storage: the synthetic smoke helper supplies a
validated graph without Ollama or model downloads.

Accepts Week 1 schema 1.0 and Rama's schema 1.1. Version 1.1 requires model and
relevance scores; version 1.0 omits 1.1 extensions. IDs in evidence must be the real
stored paper/passages, not IDs from a different demo or upload. Graph learning order
must contain each concept exactly once, with prerequisites before dependents;
unknown edges, duplicate edges, cycles and invalid evidence are rejected.

PUT replaces the saved concept set and topology for that paper in one transaction.
Concepts absent from the body are deleted, including their markers/evidence. The
record identity and known marker of an existing concept key are preserved. New
concept keys default to unknown. A failed save leaves the previous graph intact.
This endpoint must be an explicit Save/Replace action, not an automatic background
write that silently replaces user edits. No edit history or optimistic version
conflict handling is promised in Week 2; writes serialize on the paper row and
later accepted writes replace earlier edits.

Adding a concept individually appends it to saved learning order with no invented
edges. Deleting it removes attached edges and its order entry. Changing concept
text preserves its marker and edges. If a concept with no score is added/updated
in a 1.1 graph, the saved graph reads as 1.0 (scores remain stored on individual
records); a later full 1.1 graph save can restore 1.1 metadata. With individually
saved concepts and no graph metadata, GET returns a 1.0 graph with no edges.
Deleting the last concept makes graph GET return 404.

## Integrity and failures

- 404: paper or requested record does not exist in that paper.
- 422: invalid body, bad page/source/quote, inconsistent graph or immutable ID change.
- 409: uniqueness/database constraint conflict, including duplicate concept keys.
- 503: database operation failed; internal connection details are not returned.
- Composite foreign keys also reject jargon/concept evidence attached to another
  paper's passage, even when application validation is bypassed.
- Evidence is deleted when its saved concept is deleted.
- Study operations lock their paper to coordinate graph and individual-record access.
- Existing CORS permits PUT and DELETE; no new dependency or CI workflow is required.

## Tests and acceptance

From repository root in PowerShell, after the API/PostgreSQL are running/migrated:

```powershell
$ApiDir = Join-Path (Get-Location).Path "services\api"
docker compose run --rm --no-deps -T -v "${ApiDir}:/app" api python -m pytest tests/test_study_api.py -v
docker compose run --rm --no-deps -T -v "${ApiDir}:/app" api python -m pytest tests -v
```

The supplied baseline has 52 cases; the 41 new cases produce 93 on that baseline.
Record actual results if teammates have added more tests. Tests use PostgreSQL,
not SQLite, and the shared transaction fixture rolls them back. Run the separate
helper for real committed records, then recreate the API/PostgreSQL containers
without deleting their named volume, then verify the same IDs and response hash.
The full PowerShell transcript/evidence procedure is in the delivery walkthrough.

Week 2 database completion requires reviewed/merged code, actual passing PR checks,
your own restart evidence, and agreed API handoff. The overall Week 2 user journey
also requires frontend save/load wiring, AI responses and source-selection integration;
this database PR alone does not establish that whole-team acceptance.

# Week 1 database

## Tables

- papers: paper ID, filename, optional title, page count and creation time.
- passages: extracted text linked to its paper, page and source reference.
- jobs: fields for tracking background tasks and their status.
- notes: notes linked to a paper and optionally a passage.

The paper ID generated during extraction is preserved when saving.
Source references use the format `<paper_id>:p<page_number>`.

## Start and create the tables

Run from the repository root:

```powershell
docker compose up --build -d api
docker compose exec api alembic upgrade head
```

Apply migrations after pulling changes that introduce new migrations.

## API

- POST /papers: validate a PDF, extract its text and save its metadata and passages.
- GET /papers/{paper_id}: retrieve the saved metadata and ordered passages.

## Current scope

Each extracted page is initially stored as one passage.
Section labels and text offsets remain empty until accurate values are supplied.
Storage covers metadata and extracted text; original PDF file retention is separate.
Jobs and notes tables are prepared; their full application features come later.

## Automated tests

```powershell
docker compose run --rm --no-deps -v "${PWD}/services/api:/app" api python -m pytest tests -v
```

Verified locally against PostgreSQL:
- 41 tests passed.
- Uploaded paper metadata and text could be retrieved.
- Saved information remained available after restarting Docker Compose.
- A failed save left no partial paper or passages.

GitHub checks are configured to create a temporary PostgreSQL database,
apply migrations and run the tests. Their result is checked on the pull request.
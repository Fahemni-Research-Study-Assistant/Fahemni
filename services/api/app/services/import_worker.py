import os
from pathlib import Path
from uuid import UUID

from rq import get_current_job

from app.services.pdf_extractor import extract_pdf
from app.services.pdf_validator import MAX_FILE_SIZE, PDFValidationError
from app.services.import_progress import start_processing, complete_file
from app.services.paper_store import save_extracted_paper
from app.database import SessionLocal

IMPORT_DIR = Path(os.environ.get("IMPORT_DIR", "/data/imports"))


def process_imported_pdf(import_id: str, file_id: str, filename: str = "imported.pdf",
                         owner_id: str | None = None) -> dict:
    """Extract and persist a staged PDF, then mark its Redis status."""
    UUID(import_id)
    UUID(file_id)
    path = IMPORT_DIR / import_id / f"{file_id}.pdf"
    current_job = get_current_job()
    if current_job is None:
        raise RuntimeError("PDF processing requires an active RQ job")
    job_id = current_job.id
    if not start_processing(import_id, file_id, job_id):
        raise ValueError("File is not queued or the RQ job does not own it")

    try:
        with path.open("rb") as pdf:
            data = pdf.read(MAX_FILE_SIZE + 1)
        if len(data) > MAX_FILE_SIZE:
            raise PDFValidationError("PDF exceeds the 25 MB limit.")
        extraction = extract_pdf(data)
        with SessionLocal() as db:
            paper = save_extracted_paper(db, filename, extraction, data=data,
                                         owner_id=UUID(owner_id) if owner_id else None)
            paper_id = str(paper.paper_id)
            inserted = paper_id == extraction["paper_id"]
    except PDFValidationError:
        completed = complete_file(import_id, file_id, "failed", job_id)
        if completed:
            path.unlink(missing_ok=True)
        raise
    except Exception:
        # Preserve staged PDF for diagnosis/recovery; the job is marked failed.
        complete_file(import_id, file_id, "failed", job_id)
        raise
    else:
        status = "imported" if inserted else "duplicates"
        completed = complete_file(import_id, file_id, status, job_id, paper_id=paper_id)
        if not completed:
            raise RuntimeError("PDF was persisted, but the job no longer owns the file")
        path.unlink(missing_ok=True)
        return {
            "file_id": file_id,
            "paper_id": paper_id,
            "status": status,
            "page_count": extraction["page_count"],
        }

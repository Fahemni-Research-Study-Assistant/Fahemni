"""Store extracted PDFs transactionally; identical PDF bytes share a paper."""
import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.database import get_session_factory
from app.models import Paper, PaperPage


def save_extracted_paper(data: bytes, extraction: dict) -> tuple[str, bool]:
    """Return (paper_id, inserted). False means a byte-identical PDF already exists.

    The unique SHA-256 constraint handles concurrent uploads safely.
    """
    digest = hashlib.sha256(data).hexdigest()
    paper_id = UUID(extraction["paper_id"])
    pages = extraction["pages"]
    if extraction["page_count"] != len(pages):
        raise ValueError("Extractor page count does not match pages")

    with get_session_factory().begin() as session:
        statement = (
            insert(Paper)
            .values(id=paper_id, page_count=len(pages), content_hash=digest)
            .on_conflict_do_nothing(index_elements=[Paper.content_hash])
            .returning(Paper.id)
        )
        inserted_id = session.execute(statement).scalar_one_or_none()
        if inserted_id is None:
            existing_id = session.execute(
                select(Paper.id).where(Paper.content_hash == digest)
            ).scalar_one()
            return str(existing_id), False

        session.add_all(
            PaperPage(
                paper_id=inserted_id,
                page_number=page["page_number"],
                text=page["text"],
            )
            for page in pages
        )
        return str(inserted_id), True

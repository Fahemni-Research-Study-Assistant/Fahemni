from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Paper, Passage


def save_extracted_paper(db: Session, filename: str, extracted: dict) -> Paper:
    paper_id = UUID(extracted["paper_id"])

    paper = Paper(
        paper_id=paper_id,
        filename=filename,
        page_count=extracted["page_count"],
    )

    try:
        db.add(paper)
        db.flush()

        # Initially, save each extracted page as one passage.
        for number, page in enumerate(extracted["pages"], start=1):
            db.add(
                Passage(
                    paper_id=paper_id,
                    passage_number=number,
                    page_number=page["page_number"],
                    source_id=page["source_id"],
                    text=page["text"],
                )
            )

        db.commit()

    except Exception:
        db.rollback()
        raise

    return paper


def get_stored_paper(db: Session, paper_id: UUID) -> dict | None:
    paper = db.get(Paper, paper_id)

    if paper is None:
        return None

    statement = (
        select(Passage)
        .where(Passage.paper_id == paper_id)
        .order_by(Passage.passage_number)
    )

    passages = db.scalars(statement).all()

    return {
        "paper_id": str(paper.paper_id),
        "filename": paper.filename,
        "title": paper.title,
        "page_count": paper.page_count,
        "created_at": paper.created_at,
        "passages": [
            {
                "passage_id": str(passage.passage_id),
                "passage_number": passage.passage_number,
                "page_number": passage.page_number,
                "source_id": passage.source_id,
                "text": passage.text,
                "section_title": passage.section_title,
                "section_type": passage.section_type,
                "start_offset": passage.start_offset,
                "end_offset": passage.end_offset,
            }
            for passage in passages
        ],
    }
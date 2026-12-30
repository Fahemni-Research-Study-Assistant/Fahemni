from uuid import UUID

from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from app.services.duplicates import normalize_doi, normalize_arxiv_id, pdf_sha256
from sqlalchemy.orm import Session

from app.account_models import PaperFile
from app.models import Paper, Passage


def find_duplicate(db, *, data=None, doi=None, arxiv_id=None, owner_id=None):
    identities = {}
    if data is not None:
        identities["content_hash"] = pdf_sha256(data)
    if doi:
        identities["doi"] = normalize_doi(doi)
    if arxiv_id:
        identities["arxiv_id"] = normalize_arxiv_id(arxiv_id)
    if not identities:
        return None
    matches = db.scalars(select(Paper).where(Paper.owner_id == owner_id, or_(*[
        getattr(Paper, key) == value for key, value in identities.items()
    ]))).all()
    if len(matches) > 1:
        raise ValueError("Identifiers refer to different existing papers")
    return matches[0] if matches else None


def _enrich_duplicate(db, paper, *, data, doi, arxiv_id, title):
    # Lock before attaching metadata so simultaneous imports cannot overwrite identity.
    paper = db.scalar(select(Paper).where(Paper.paper_id == paper.paper_id)
                      .with_for_update().execution_options(populate_existing=True))
    for name, value in (("doi", normalize_doi(doi) if doi else None),
                        ("arxiv_id", normalize_arxiv_id(arxiv_id) if arxiv_id else None)):
        current = getattr(paper, name)
        if value and current and value != current:
            raise ValueError("Conflicting identity for an existing PDF")
        if value and not current:
            setattr(paper, name, value)
    if data is not None and not paper.content_hash:
        paper.content_hash = pdf_sha256(data)
    if title and not paper.title:
        paper.title = title
    # Papers from before PDFs were kept get theirs when it is uploaded again.
    if (data is not None and paper.content_hash == pdf_sha256(data)
            and db.scalar(select(PaperFile.paper_id).where(PaperFile.paper_id == paper.paper_id)) is None):
        db.add(PaperFile(paper_id=paper.paper_id, data=data))
    db.commit()
    return paper


def save_extracted_paper(db: Session, filename: str, extracted: dict,
                         *, data=None, doi=None, arxiv_id=None, title=None, owner_id=None) -> Paper:
    existing = find_duplicate(db, data=data, doi=doi, arxiv_id=arxiv_id, owner_id=owner_id)
    if existing:
        return _enrich_duplicate(db, existing, data=data, doi=doi, arxiv_id=arxiv_id, title=title)
    paper_id = UUID(extracted["paper_id"])

    paper = Paper(
        paper_id=paper_id,
        owner_id=owner_id,
        filename=filename,
        title=title,
        doi=normalize_doi(doi) if doi else None,
        arxiv_id=normalize_arxiv_id(arxiv_id) if arxiv_id else None,
        content_hash=pdf_sha256(data) if data is not None else None,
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
        if data is not None:
            db.add(PaperFile(paper_id=paper_id, data=data))

        db.commit()

    except IntegrityError:
        db.rollback()
        existing = find_duplicate(db, data=data, doi=doi, arxiv_id=arxiv_id, owner_id=owner_id)
        if existing:
            return _enrich_duplicate(db, existing, data=data, doi=doi, arxiv_id=arxiv_id, title=title)
        raise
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
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.paper_store import get_stored_paper, save_extracted_paper
from app.services.pdf_extractor import extract_pdf
from app.services.pdf_validator import MAX_FILE_SIZE, PDFValidationError

router = APIRouter(prefix="/papers", tags=["Papers"])


@router.post("")
async def upload_paper(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    try:
        if file.content_type != "application/pdf":
            raise HTTPException(
                status_code=415,
                detail="Only PDF uploads are supported.",
            )

        data = bytearray()

        while chunk := await file.read(1024 * 1024):
            data.extend(chunk)

            if len(data) > MAX_FILE_SIZE:
                raise HTTPException(
                    status_code=413,
                    detail="PDF exceeds the 25 MB limit.",
                )

        try:
            result = extract_pdf(bytes(data))
        except PDFValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc

        try:
            paper = save_extracted_paper(
                db,
                file.filename or "uploaded.pdf",
                result,
                data=bytes(data),
            )
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail="The paper could not be saved to the database.",
            ) from exc

        return {
            "paper_id": str(paper.paper_id),
            "status": "stored" if str(paper.paper_id) == result["paper_id"] else "duplicate",
            "page_count": paper.page_count,
        }

    finally:
        await file.close()


@router.get("/{paper_id}")
def read_paper(paper_id: UUID, db: Session = Depends(get_db)):
    try:
        result = get_stored_paper(db, paper_id)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="The database could not be read.",
        ) from exc

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Paper not found.",
        )

    return result
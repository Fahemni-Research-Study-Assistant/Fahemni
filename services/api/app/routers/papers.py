from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.accounts import CurrentUser
from app.database import get_db
from app.services.audio_source import list_sections, map_audio_section, map_audio_selection
from app.services.paper_store import get_stored_paper, save_extracted_paper
from app.services.pdf_extractor import extract_pdf
from app.services.pdf_validator import MAX_FILE_SIZE, PDFValidationError

router = APIRouter(prefix="/papers", tags=["Papers"])


@router.post("")
async def upload_paper(
    user: CurrentUser,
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
                owner_id=user.user_id,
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


class SelectionAudioSource(BaseModel):
    kind: Literal["selection"]
    page_number: int = Field(strict=True, ge=1)
    start_offset: int = Field(strict=True, ge=0)
    end_offset: int = Field(strict=True, gt=0)


class SectionAudioSource(BaseModel):
    kind: Literal["section"]
    page_number: int = Field(strict=True, ge=1)
    heading_offset: int = Field(strict=True, ge=0)


@router.get("/{paper_id}/sections")
def read_sections(paper_id: UUID, db: Session = Depends(get_db)):
    """Section headings found in the stored text; pass one to /audio-source to get its text."""
    return list_sections(read_paper(paper_id, db)["passages"])


@router.post("/{paper_id}/audio-source")
def resolve_audio_source(
    paper_id: UUID,
    request: Annotated[
        SelectionAudioSource | SectionAudioSource, Field(discriminator="kind")
    ],
    db: Session = Depends(get_db),
):
    pages = read_paper(paper_id, db)["passages"]
    try:
        if isinstance(request, SelectionAudioSource):
            return map_audio_selection(
                pages, request.page_number, request.start_offset, request.end_offset
            )
        return map_audio_section(pages, request.page_number, request.heading_offset)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

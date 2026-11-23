from fastapi import APIRouter, File, HTTPException, UploadFile

from app.services.pdf_extractor import extract_pdf
from app.services.pdf_validator import (
    MAX_FILE_SIZE,
    PDFValidationError,
)

router = APIRouter(prefix="/papers", tags=["Papers"])


@router.post("")
async def upload_paper(file: UploadFile = File(...)):
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=415,
            detail="Only PDF uploads are supported.",
        )

    data = bytearray()

    try:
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

        return {
            "paper_id": result["paper_id"],
            "status": "extracted_not_persisted",
            "page_count": result["page_count"],
        }
    finally:
        await file.close()

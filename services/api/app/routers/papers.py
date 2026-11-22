from fastapi import APIRouter, File, HTTPException, UploadFile
from app.services.crossref import CrossrefError, lookup_doi
from app.services.pdf_extractor import extract_pdf
from app.services.arxiv import ArxivError, lookup_arxiv
from app.services.pdf_reader import read_pdf_upload
from app.services.pdf_validator import (
    MAX_FILE_SIZE,
    PDFValidationError,
)

router = APIRouter(prefix="/papers", tags=["Papers"])


@router.post("")
async def upload_paper(file: UploadFile = File(...)):
    data = await read_pdf_upload(file)

    try:
        result = extract_pdf(data)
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

@router.get("/lookup/doi/{doi:path}")
async def lookup_paper_by_doi(doi: str):
    try:
        return await lookup_doi(doi)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CrossrefError as exc:
        status_code = 404 if str(exc) == "Paper not found" else 502
        raise HTTPException(
            status_code=status_code,
            detail=str(exc),
        ) from exc



@router.get("/lookup/arxiv/{arxiv_id}")
async def lookup_paper_by_arxiv(arxiv_id: str):
    try:
        return await lookup_arxiv(arxiv_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ArxivError as exc:
        status_code = 404 if str(exc) == "Paper not found" else 502
        raise HTTPException(
            status_code=status_code,
            detail=str(exc),
        ) from exc


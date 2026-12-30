import http.client
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from app.accounts import CurrentUser
from app.database import get_db
from app.services.crossref import CrossrefError, lookup_doi
from app.services.arxiv import ArxivError, lookup_arxiv
from app.services.fulltext import check_fulltext, acquire_pdf
from app.services.paper_store import find_duplicate, save_extracted_paper
from app.services.pdf_extractor import extract_pdf
from app.services.pdf_validator import PDFValidationError

router = APIRouter(prefix='/papers', tags=['Paper Imports'])


@router.get('/lookup/doi/{doi:path}')
async def doi_lookup(doi: str):
    try:
        return await lookup_doi(doi)
    except (ValueError, PDFValidationError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except CrossrefError as exc:
        raise HTTPException(404 if str(exc) == 'Paper not found' else 502, str(exc)) from exc


@router.get('/lookup/arxiv/{arxiv_id:path}')
async def arxiv_lookup(arxiv_id: str):
    try:
        return await lookup_arxiv(arxiv_id)
    except (ValueError, PDFValidationError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except ArxivError as exc:
        raise HTTPException(404 if str(exc) == 'Paper not found' else 502, str(exc)) from exc


class FulltextRequest(BaseModel):
    url: str


class RemoteImportRequest(BaseModel):
    doi: str | None = None
    arxiv_id: str | None = None
    url: str | None = None


@router.post('/fulltext/check')
async def fulltext_check(request: FulltextRequest):
    try:
        return await check_fulltext(request.url)
    except (ValueError, PDFValidationError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise HTTPException(502, 'Full-text connection failed') from exc


@router.post('/import')
async def import_remote(request: RemoteImportRequest, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        if sum(bool(v) for v in (request.doi, request.arxiv_id, request.url)) != 1:
            raise ValueError('Provide exactly one DOI, arXiv ID, or PDF URL')
        existing = find_duplicate(db, doi=request.doi, arxiv_id=request.arxiv_id,
                                  owner_id=user.user_id)
        if existing:
            return {'paper_id': str(existing.paper_id), 'status': 'duplicate',
                    'page_count': existing.page_count}
        metadata = (await lookup_doi(request.doi) if request.doi else
                    await lookup_arxiv(request.arxiv_id) if request.arxiv_id else {})
        url = request.url or metadata.get('pdf_url')
        if not url:
            raise ValueError('No full-text PDF link available')
        data = await acquire_pdf(url)
        extracted = extract_pdf(data)
        paper = save_extracted_paper(db, 'imported.pdf', extracted, data=data,
                                     doi=request.doi, arxiv_id=request.arxiv_id,
                                     title=metadata.get('title'), owner_id=user.user_id)
        return {'paper_id': str(paper.paper_id), 'page_count': paper.page_count,
                'status': 'stored' if str(paper.paper_id) == extracted['paper_id'] else 'duplicate'}
    except (ValueError, PDFValidationError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except (CrossrefError, ArxivError, OSError, http.client.HTTPException) as exc:
        raise HTTPException(502, 'Metadata or full-text acquisition failed') from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, 'The paper could not be saved') from exc

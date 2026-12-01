from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
from sqlalchemy import delete
from app.database import SessionLocal
from app.models import Paper, Passage
from app.services.paper_store import save_extracted_paper
from app.services.pdf_extractor import extract_pdf


def test_concurrent_doi_imports_share_paper():
    data = (Path(__file__).parents[1] / 'fixtures/sample_single_page.pdf').read_bytes()
    doi = f'10.1234/{uuid4().hex}'
    def save(_):
        with SessionLocal() as db:
            return str(save_extracted_paper(db, 'race.pdf', extract_pdf(data), doi=doi).paper_id)
    ids = []
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(save, range(4)))
        assert len(set(ids)) == 1
    finally:
        with SessionLocal.begin() as db:
            papers = db.query(Paper).filter(Paper.doi == doi).all()
            for paper in papers:
                db.execute(delete(Passage).where(Passage.paper_id == paper.paper_id))
                db.delete(paper)

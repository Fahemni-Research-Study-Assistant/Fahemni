from pathlib import Path
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Paper, Passage
from app.services.paper_store import save_extracted_paper
from app.services.pdf_extractor import extract_pdf


def test_shared_identity_and_passages():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    data = (Path(__file__).parents[1] / 'fixtures/sample_single_page.pdf').read_bytes()
    with Session(engine) as db:
        first = save_extracted_paper(db, 'a.pdf', extract_pdf(data), data=data,
                                     doi='https://doi.org/10.1234/ABC', arxiv_id='2301.12345v2')
        for identity in ({'data': data}, {'doi': '10.1234/abc'}, {'arxiv_id': '2301.12345v9'}):
            duplicate = save_extracted_paper(db, 'b.pdf', extract_pdf(data), **identity)
            assert duplicate.paper_id == first.paper_id
        assert db.scalar(select(func.count()).select_from(Paper)) == 1
        passages = db.scalars(select(Passage)).all()
        assert len(passages) == 1
        assert passages[0].source_id == f'{first.paper_id}:p1'

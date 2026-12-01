from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from rq import Queue, SimpleWorker
from app.main import app
from app.routers import imports
from app.services import import_storage, import_worker, import_progress
from app.services.redis_client import get_redis
from app.database import SessionLocal
from app.models import Paper, Passage
from sqlalchemy import delete


def test_folder_rq_persists_and_returns_duplicate_ids(monkeypatch, tmp_path):
    redis = get_redis()
    queue = Queue(f'week3-test-{uuid4()}', connection=redis)
    monkeypatch.setattr(imports, 'get_import_queue', lambda: queue)
    monkeypatch.setattr(import_storage, 'IMPORT_DIR', tmp_path)
    monkeypatch.setattr(import_worker, 'IMPORT_DIR', tmp_path)
    data = (Path(__file__).parents[1] / 'fixtures/sample_multi_page.pdf').read_bytes()
    paper_id = None
    import_id = None
    job_ids = []
    try:
        with TestClient(app) as client:
            session = client.post('/papers/imports', json={'total': 2})
            assert session.status_code == 201
            import_id = session.json()['import_id']
            for _ in range(2):
                response = client.post(f'/papers/imports/{import_id}/files',
                                       files={'file': ('research.pdf', data, 'application/pdf')})
                assert response.status_code == 202, response.text
                job_ids.append(response.json()['job_id'])
            SimpleWorker([queue], connection=redis).work(burst=True)
            progress = client.get(f'/papers/imports/{import_id}').json()
            assert progress['imported'] == 1
            assert progress['duplicates'] == 1
            files = client.get(f'/papers/imports/{import_id}/files').json()['files']
            assert len({file['paper_id'] for file in files}) == 1
            paper_id = files[0]['paper_id']
            assert paper_id
            stored = client.get(f'/papers/{paper_id}').json()
            assert stored['filename'] == 'research.pdf'
            assert len(stored['passages']) == 3
            assert all(p['source_id'].startswith(paper_id) for p in stored['passages'])
            assert not list(tmp_path.rglob('*.pdf'))
    finally:
        if paper_id:
            from uuid import UUID
            with SessionLocal.begin() as db:
                db.execute(delete(Passage).where(Passage.paper_id == UUID(paper_id)))
                db.execute(delete(Paper).where(Paper.paper_id == UUID(paper_id)))
        if import_id:
            redis.delete(*(f'import:{import_id}{suffix}' for suffix in ('', ':files', ':jobs', ':papers')))
        for job_id in job_ids:
            from rq.job import Job
            Job.fetch(job_id, connection=redis).delete()
        queue.delete()

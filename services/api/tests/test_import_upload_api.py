
from pathlib import Path
from uuid import uuid4
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError

from app.main import app
from app.routers import imports

client = TestClient(app)

FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "sample_multi_page.pdf"
)



@pytest.fixture
def upload_dependencies(monkeypatch, tmp_path):
    import_id = str(uuid4())
    staged_files = []
    queued_jobs = []
    completions = []
    assigned_jobs = []

    async def fake_stage(file, session_id, file_id):
        path = tmp_path / f"{file_id}.pdf"
        path.write_bytes(FIXTURE.read_bytes())
        staged_files.append(path)
        await file.close()
        return path

    def fake_register(session_id, file_id):
        return True

    def fake_assign_job(session_id, file_id, job_id):
        assigned_jobs.append((session_id, file_id, job_id))
        return True

    def fake_complete(session_id, file_id, status):
        completions.append((session_id, file_id, status))
        return True

    def fake_enqueue(function, *args, job_id=None):
        job = MagicMock()
        job.id = job_id
        queued_jobs.append((function, args, job_id))
        return job

    monkeypatch.setattr(imports, "stage_pdf", fake_stage)
    monkeypatch.setattr(imports, "register_file", fake_register)
    monkeypatch.setattr(imports, "assign_job", fake_assign_job)
    monkeypatch.setattr(imports, "complete_file", fake_complete)
    monkeypatch.setattr(
        imports,
        "get_import_queue",
        lambda: MagicMock(enqueue=fake_enqueue),
    )

    return {
        "import_id": import_id,
        "staged_files": staged_files,
        "queued_jobs": queued_jobs,
        "completions": completions,
        "assigned_jobs": assigned_jobs,
    }



def test_successful_upload(upload_dependencies):
    import_id = upload_dependencies["import_id"]

    response = client.post(
        f"/papers/imports/{import_id}/files",
        files={
            "file": (
                "paper.pdf",
                FIXTURE.read_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 202

    result = response.json()

    assert result["import_id"] == import_id
    assert result["status"] == "queued"
    assert result["job_id"]
    assert "file_id" in result

    assert len(upload_dependencies["queued_jobs"]) == 1
    assert upload_dependencies["queued_jobs"][0][1] == (
        import_id,
        result["file_id"],
    )
    assert upload_dependencies["completions"] == []
    assert len(upload_dependencies["assigned_jobs"]) == 1

    assert upload_dependencies["assigned_jobs"][0] == (
        import_id,
        result["file_id"],
        result["job_id"],
    )

    assert upload_dependencies["queued_jobs"][0][2] == result["job_id"]


def test_wrong_file_type(upload_dependencies):
    response = client.post(
        f"/papers/imports/{upload_dependencies['import_id']}/files",
        files={
            "file": ("notes.txt", b"hello", "text/plain")
        },
    )

    assert response.status_code == 415
    assert upload_dependencies["queued_jobs"] == []


def test_missing_import(monkeypatch, upload_dependencies):
    def missing_import(session_id, file_id):
        raise ValueError("Import session not found")

    monkeypatch.setattr(
        imports,
        "register_file",
        missing_import,
    )

    response = client.post(
        f"/papers/imports/{uuid4()}/files",
        files={
            "file": (
                "paper.pdf",
                FIXTURE.read_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 404
    assert upload_dependencies["queued_jobs"] == []


def test_queue_failure(monkeypatch, upload_dependencies):
    import_id = upload_dependencies["import_id"]

    queue = MagicMock()
    queue.enqueue.side_effect = ConnectionError(
        "Redis unavailable"
    )

    monkeypatch.setattr(
        imports,
        "get_import_queue",
        lambda: queue,
    )

    response = client.post(
        f"/papers/imports/{import_id}/files",
        files={
            "file": (
                "paper.pdf",
                FIXTURE.read_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 503
    assert queue.enqueue.call_count == 1

    assert len(upload_dependencies["completions"]) == 1
    assert upload_dependencies["completions"][0][2] == "failed"


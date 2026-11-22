
from pathlib import Path
from uuid import uuid4

import pytest

from app.services import import_worker
from services.api.app.services import import_progress


@pytest.fixture
def staged_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(import_worker, "IMPORT_DIR", tmp_path)

    import_id = str(uuid4())
    file_id = str(uuid4())

    folder = tmp_path / import_id
    folder.mkdir()

    path = folder / f"{file_id}.pdf"

    return import_id, file_id, path


@pytest.fixture(autouse=True)
def mock_rq_job(monkeypatch):
    """Simulate the RQ job executing the PDF worker."""
    from types import SimpleNamespace

    job = SimpleNamespace(id="test-rq-job")

    monkeypatch.setattr(
        import_worker,
        "get_current_job",
        lambda: job,
    )

    return job

@pytest.fixture(autouse=True)
def mock_paper_persistence(monkeypatch):
    """Prevent worker unit tests from accessing PostgreSQL."""

    def fake_save_extracted_paper(data, extraction):
        return extraction["paper_id"], True

    monkeypatch.setattr(
        import_worker,
        "save_extracted_paper",
        fake_save_extracted_paper,
    )

@pytest.fixture(autouse=True)
def mock_completion(monkeypatch):
    completed = []

    def record_completion(import_id, file_id, status):
        completed.append((import_id, file_id, status))
        return True

    monkeypatch.setattr(
        import_worker,
        "complete_file",
        record_completion,
    )

    monkeypatch.setattr(
    import_worker,
    "start_processing",
    lambda import_id, file_id, job_id: True,
    )
    return completed


def test_process_valid_pdf(staged_pdf, mock_completion):
    import_id, file_id, path = staged_pdf

    fixture = (
        Path(__file__).parent
        / "fixtures"
        / "sample_multi_page.pdf"
    )
    path.write_bytes(fixture.read_bytes())

    result = import_worker.process_imported_pdf(
        import_id, file_id
    )

    assert result["file_id"] == file_id
    assert result["status"] == "imported"
    assert result["page_count"] == 3
    assert not path.exists()

    assert mock_completion == [
        (import_id, file_id, "imported")
    ]


def test_process_invalid_pdf(staged_pdf, mock_completion):
    import_id, file_id, path = staged_pdf
    path.write_bytes(b"not a pdf")

    with pytest.raises(import_worker.PDFValidationError):
        import_worker.process_imported_pdf(import_id, file_id)

    assert not path.exists()

    assert mock_completion == [
        (import_id, file_id, "failed")
    ]


def test_process_oversized_pdf(
    staged_pdf, monkeypatch, mock_completion
):
    import_id, file_id, path = staged_pdf

    monkeypatch.setattr(
        import_worker,
        "MAX_FILE_SIZE",
        10,
    )

    path.write_bytes(b"%PDF-" + b"x" * 20)

    with pytest.raises(
        import_worker.PDFValidationError,
        match="100 MB limit",
    ):
        import_worker.process_imported_pdf(import_id, file_id)

    assert not path.exists()

    assert mock_completion == [
        (import_id, file_id, "failed")
    ]


def test_invalid_identifiers(tmp_path, monkeypatch):
    monkeypatch.setattr(
        import_worker,
        "IMPORT_DIR",
        tmp_path,
    )

    with pytest.raises(ValueError):
        import_worker.process_imported_pdf(
            "../outside",
            str(uuid4()),
        )

    with pytest.raises(ValueError):
        import_worker.process_imported_pdf(
            str(uuid4()),
            "../outside",
        )


def test_processing_not_started_preserves_file(
    staged_pdf, monkeypatch, mock_completion
):
    import_id, file_id, path = staged_pdf
    path.write_bytes(b"staged PDF data")

    monkeypatch.setattr(
    import_worker,
    "start_processing",
    lambda import_id, file_id, job_id: False,
    )

    with pytest.raises(
        ValueError,
        match="File is not in the queued state",
    ):
        import_worker.process_imported_pdf(
            import_id, file_id
        )

    assert path.exists()
    assert mock_completion == []


def test_unexpected_extraction_failure_preserves_pdf(
    staged_pdf, monkeypatch, mock_completion
):
    import_id, file_id, path = staged_pdf

    fixture = (
        Path(__file__).parent
        / "fixtures"
        / "sample_multi_page.pdf"
    )
    path.write_bytes(fixture.read_bytes())

    def failing_extractor(data):
        raise RuntimeError("Temporary extraction failure")

    monkeypatch.setattr(
        import_worker,
        "extract_pdf",
        failing_extractor,
    )

    with pytest.raises(
        RuntimeError,
        match="Temporary extraction failure",
    ):
        import_worker.process_imported_pdf(
            import_id, file_id
        )

    assert path.exists()
    assert mock_completion == [
        (import_id, file_id, "failed")
    ]


from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import import_worker


@pytest.fixture
def staged_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(import_worker, "IMPORT_DIR", tmp_path)

    import_id = str(uuid4())
    file_id = str(uuid4())

    folder = tmp_path / import_id
    folder.mkdir()

    path = folder / f"{file_id}.pdf"

    return import_id, file_id, path


@pytest.fixture(autouse=True)
def mock_rq_job(monkeypatch):
    """Simulate the RQ job executing the PDF worker."""
    job = SimpleNamespace(id="test-rq-job")

    monkeypatch.setattr(
        import_worker,
        "get_current_job",
        lambda: job,
    )

    return job


@pytest.fixture(autouse=True)
def mock_completion(monkeypatch):
    completed = []

    def record_completion(import_id, file_id, status, job_id):
        assert job_id == "test-rq-job"
        completed.append((import_id, file_id, status))
        return True

    monkeypatch.setattr(
        import_worker,
        "complete_file",
        record_completion,
    )

    monkeypatch.setattr(
        import_worker,
        "start_processing",
        lambda import_id, file_id, job_id: True,
    )

    return completed


def start_test_file(import_id, file_id):
    job_id = f"job-{file_id}"

    assert import_progress.register_file(import_id, file_id)
    assert import_progress.assign_job(import_id, file_id, job_id)
    assert import_progress.start_processing(import_id, file_id, job_id)

    return job_id
def test_process_valid_pdf(staged_pdf, mock_completion):
    import_id, file_id, path = staged_pdf

    fixture = (
        Path(__file__).parent
        / "fixtures"
        / "sample_multi_page.pdf"
    )
    path.write_bytes(fixture.read_bytes())

    result = import_worker.process_imported_pdf(
        import_id, file_id
    )

    assert result["file_id"] == file_id
    assert result["status"] == "imported"
    assert result["page_count"] == 3
    assert not path.exists()

    assert mock_completion == [
        (import_id, file_id, "imported")
    ]


def test_process_invalid_pdf(staged_pdf, mock_completion):
    import_id, file_id, path = staged_pdf
    path.write_bytes(b"not a pdf")

    with pytest.raises(import_worker.PDFValidationError):
        import_worker.process_imported_pdf(import_id, file_id)

    assert not path.exists()

    assert mock_completion == [
        (import_id, file_id, "failed")
    ]


def test_process_oversized_pdf(
    staged_pdf, monkeypatch, mock_completion
):
    import_id, file_id, path = staged_pdf

    monkeypatch.setattr(
        import_worker,
        "MAX_FILE_SIZE",
        10,
    )

    path.write_bytes(b"%PDF-" + b"x" * 20)

    with pytest.raises(
        import_worker.PDFValidationError,
        match="100 MB limit",
    ):
        import_worker.process_imported_pdf(import_id, file_id)

    assert not path.exists()

    assert mock_completion == [
        (import_id, file_id, "failed")
    ]


def test_invalid_identifiers(tmp_path, monkeypatch):
    monkeypatch.setattr(
        import_worker,
        "IMPORT_DIR",
        tmp_path,
    )

    with pytest.raises(ValueError):
        import_worker.process_imported_pdf(
            "../outside",
            str(uuid4()),
        )

    with pytest.raises(ValueError):
        import_worker.process_imported_pdf(
            str(uuid4()),
            "../outside",
        )


def test_processing_not_started_preserves_file(
    staged_pdf, monkeypatch, mock_completion
):
    import_id, file_id, path = staged_pdf
    path.write_bytes(b"staged PDF data")

    monkeypatch.setattr(
        import_worker,
        "start_processing",
        lambda import_id, file_id, job_id: False,
    )

    with pytest.raises(
        ValueError,
        match="File is not queued or the RQ job does not own it",
    ):
        import_worker.process_imported_pdf(
            import_id, file_id
        )

    assert path.exists()
    assert mock_completion == []


def test_unexpected_extraction_failure_preserves_pdf(
    staged_pdf, monkeypatch, mock_completion
):
    import_id, file_id, path = staged_pdf

    fixture = (
        Path(__file__).parent
        / "fixtures"
        / "sample_multi_page.pdf"
    )
    path.write_bytes(fixture.read_bytes())

    def failing_extractor(data):
        raise RuntimeError("Temporary extraction failure")

    monkeypatch.setattr(
        import_worker,
        "extract_pdf",
        failing_extractor,
    )

    with pytest.raises(
        RuntimeError,
        match="Temporary extraction failure",
    ):
        import_worker.process_imported_pdf(
            import_id, file_id
        )

    assert path.exists()
    assert mock_completion == [
        (import_id, file_id, "failed")
    ]


def test_stale_job_cannot_delete_valid_pdf(
    staged_pdf, monkeypatch, mock_completion
):
    """Preserve a valid PDF when job ownership is lost."""
    import_id, file_id, path = staged_pdf

    fixture = (
        Path(__file__).parent
        / "fixtures"
        / "sample_multi_page.pdf"
    )
    path.write_bytes(fixture.read_bytes())

    monkeypatch.setattr(
        import_worker,
        "complete_file",
        lambda import_id, file_id, status, job_id: False,
    )

    with pytest.raises(
        RuntimeError,
        match="no longer owns the file",
    ):
        import_worker.process_imported_pdf(
            import_id, file_id
        )

    assert path.exists()


def test_stale_job_cannot_delete_invalid_pdf(
    staged_pdf, monkeypatch, mock_completion
):
    """Preserve an invalid PDF when job ownership is lost."""
    import_id, file_id, path = staged_pdf
    path.write_bytes(b"not a pdf")

    monkeypatch.setattr(
        import_worker,
        "complete_file",
        lambda import_id, file_id, status, job_id: False,
    )

    with pytest.raises(import_worker.PDFValidationError):
        import_worker.process_imported_pdf(
            import_id, file_id
        )

    assert path.exists()

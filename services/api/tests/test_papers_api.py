from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

FIXTURES = Path(__file__).parent / "fixtures"


def test_upload_valid_pdf():
    data = (FIXTURES / "sample_multi_page.pdf").read_bytes()

    response = client.post(
        "/papers",
        files={"file": ("sample.pdf", data, "application/pdf")},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["status"] == "extracted_not_persisted"
    assert result["page_count"] == 3
    assert isinstance(result["paper_id"], str)


def test_upload_invalid_pdf():
    response = client.post(
        "/papers",
        files={"file": ("invalid.pdf", b"not a pdf", "application/pdf")},
    )

    assert response.status_code == 422


def test_upload_wrong_file_type():
    response = client.post(
        "/papers",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )

    assert response.status_code == 415


def test_upload_oversized_pdf():
    data = b"%PDF-" + b"x" * (100 * 1024 * 1024)

    response = client.post(
        "/papers",
        files={"file": ("large.pdf", data, "application/pdf")},
    )

    assert response.status_code == 413

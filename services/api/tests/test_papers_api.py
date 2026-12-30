from pathlib import Path
from uuid import UUID, uuid4

import pymupdf
import pytest
from app.models import Paper, Passage
from app.services.paper_store import save_extracted_paper
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

FIXTURES = Path(__file__).parent / "fixtures"


def test_upload_valid_pdf(client):
    data = (FIXTURES / "sample_multi_page.pdf").read_bytes()

    response = client.post(
        "/papers",
        files={"file": ("sample.pdf", data, "application/pdf")},
    )

    assert response.status_code == 200

    result = response.json()
    assert result["status"] == "stored"
    assert result["page_count"] == 3
    UUID(result["paper_id"])

    response = client.get(f"/papers/{result['paper_id']}")

    assert response.status_code == 200

    stored = response.json()
    assert stored["paper_id"] == result["paper_id"]
    assert stored["filename"] == "sample.pdf"
    assert stored["page_count"] == 3
    assert len(stored["passages"]) == 3

    for number, passage in enumerate(stored["passages"], start=1):
        UUID(passage["passage_id"])
        assert passage["passage_number"] == number
        assert passage["page_number"] == number
        assert passage["source_id"] == f"{result['paper_id']}:p{number}"
        assert passage["text"].strip()


def test_characters_the_database_cannot_store_do_not_reject_the_paper(client, monkeypatch):
    # Seen in a real paper, where an equation font maps its brackets to a null character.
    text = "E2 +\n\x00\u03b3 B\n\x012 \ud835 end"
    monkeypatch.setattr(pymupdf.Page, "get_text", lambda self, kind: text)
    with pymupdf.open() as document:
        document.new_page()
        data = document.tobytes()

    response = client.post("/papers", files={"file": ("nul.pdf", data, "application/pdf")})

    assert response.status_code == 200, response.text
    stored = client.get(f"/papers/{response.json()['paper_id']}").json()
    # Same length, so page offsets still match.
    assert stored["passages"][0]["text"] == "E2 +\n \u03b3 B\n\x012   end"


def test_upload_blank_page(client):
    data = (FIXTURES / "sample_blank_page.pdf").read_bytes()

    response = client.post(
        "/papers",
        files={"file": ("blank.pdf", data, "application/pdf")},
    )

    assert response.status_code == 200

    paper_id = response.json()["paper_id"]
    response = client.get(f"/papers/{paper_id}")

    assert response.status_code == 200
    assert response.json()["passages"][0]["text"] == ""


def test_unknown_paper(client):
    response = client.get(f"/papers/{uuid4()}")
    assert response.status_code == 404


def test_invalid_paper_id(client):
    response = client.get("/papers/not-a-uuid")
    assert response.status_code == 422


def test_upload_invalid_pdf(client):
    response = client.post(
        "/papers",
        files={"file": ("invalid.pdf", b"not a pdf", "application/pdf")},
    )

    assert response.status_code == 422


def test_upload_wrong_file_type(client):
    response = client.post(
        "/papers",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )

    assert response.status_code == 415


def test_upload_oversized_pdf(client):
    data = b"%PDF-" + b"x" * (25 * 1024 * 1024)

    response = client.post(
        "/papers",
        files={"file": ("large.pdf", data, "application/pdf")},
    )

    assert response.status_code == 413


def test_failed_save_leaves_no_partial_paper(db):
    paper_id = uuid4()

    extracted = {
        "paper_id": str(paper_id),
        "page_count": 2,
        "pages": [
            {
                "page_number": 1,
                "source_id": f"{paper_id}:p1",
                "text": "Valid page",
            },
            {
                "page_number": 0,
                "source_id": f"{paper_id}:p0",
                "text": "Invalid page",
            },
        ],
    }

    with pytest.raises(IntegrityError):
        save_extracted_paper(db, "bad-page.pdf", extracted)

    assert db.get(Paper, paper_id) is None

    count = db.scalar(
        select(func.count())
        .select_from(Passage)
        .where(Passage.paper_id == paper_id)
    )

    assert count == 0
from uuid import uuid4

import pytest

from app.services.paper_store import save_extracted_paper


@pytest.fixture
def stored_paper(db):
    paper_id = str(uuid4())
    texts = [
        "1 Introduction\nRead this.\n",
        "Continued.\n1.1 Detail\nMore facts.\n2 Methods\nOther text.\n",
    ]
    pages = [
        {"page_number": page, "source_id": f"{paper_id}:p{page}", "text": text}
        for page, text in enumerate(texts, start=1)
    ]
    save_extracted_paper(
        db, "example.pdf", {"paper_id": paper_id, "page_count": 2, "pages": pages}
    )
    return paper_id, texts


def test_selection_points_to_exact_stored_text(client, stored_paper):
    paper_id, texts = stored_paper
    start = texts[0].index("Read this.")
    end = start + len("Read this.")
    response = client.post(
        f"/papers/{paper_id}/audio-source",
        json={
            "kind": "selection",
            "page_number": 1,
            "start_offset": start,
            "end_offset": end,
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "text": "Read this.",
        "sources": [
            {
                "page_number": 1,
                "source_id": f"{paper_id}:p1",
                "start_offset": start,
                "end_offset": end,
            }
        ],
    }


def test_section_crosses_pages_and_stops_at_next_peer(client, stored_paper):
    paper_id, texts = stored_paper
    stop = texts[1].index("2 Methods")
    response = client.post(
        f"/papers/{paper_id}/audio-source",
        json={"kind": "section", "page_number": 1, "heading_offset": 0},
    )
    assert response.status_code == 200
    assert response.json() == {
        "text": "\n".join([texts[0], texts[1][:stop]]),
        "sources": [
            {
                "page_number": 1,
                "source_id": f"{paper_id}:p1",
                "start_offset": 0,
                "end_offset": len(texts[0]),
            },
            {
                "page_number": 2,
                "source_id": f"{paper_id}:p2",
                "start_offset": 0,
                "end_offset": stop,
            },
        ],
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "selection", "page_number": 1, "start_offset": 0, "end_offset": 999},
        {"kind": "section", "page_number": 1, "heading_offset": 1},
    ],
)
def test_invalid_audio_source_returns_422(client, stored_paper, payload):
    paper_id, _ = stored_paper
    response = client.post(f"/papers/{paper_id}/audio-source", json=payload)
    assert response.status_code == 422

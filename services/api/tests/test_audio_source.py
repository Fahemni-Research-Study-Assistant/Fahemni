from uuid import uuid4

import pytest
from app.services.paper_store import save_extracted_paper


@pytest.fixture
def stored_paper(db):
    paper_id = str(uuid4())
    texts = [
        "1 Introduction\nRead this.\n",
        "Continued.\n1.1 Detail\nMore facts.\n1.2 Sibling\nSibling text.\n2 Methods\nOther text.\n",
        "Document tail.\n",
    ]
    pages = [
        {"page_number": page, "source_id": f"{paper_id}:p{page}", "text": text}
        for page, text in enumerate(texts, start=1)
    ]
    save_extracted_paper(
        db, "example.pdf", {"paper_id": paper_id, "page_count": len(pages), "pages": pages}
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
        {"kind": "selection", "page_number": 1, "start_offset": 14, "end_offset": 15},
        {"kind": "selection", "page_number": 1, "start_offset": 3, "end_offset": 2},
        {"kind": "selection", "page_number": 1, "start_offset": 2, "end_offset": 2},
        {"kind": "selection", "page_number": 0, "start_offset": 0, "end_offset": 1},
        {"kind": "selection", "page_number": 4, "start_offset": 0, "end_offset": 1},
        {"kind": "section", "page_number": 1, "heading_offset": 1},
    ],
)
def test_invalid_audio_source_returns_422(client, stored_paper, payload):
    paper_id, _ = stored_paper
    response = client.post(f"/papers/{paper_id}/audio-source", json=payload)
    assert response.status_code == 422


def test_unknown_paper_returns_404(client):
    response = client.post(
        f"/papers/{uuid4()}/audio-source",
        json={"kind": "selection", "page_number": 1, "start_offset": 0, "end_offset": 1},
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("heading", "next_heading"),
    [("1.1 Detail", "1.2 Sibling"), ("2 Methods", None)],
    ids=["independent-subsection", "final-section"],
)
def test_section_returns_only_its_source_ranges(client, stored_paper, heading, next_heading):
    paper_id, texts = stored_paper
    start = texts[1].index(heading)
    end = texts[1].index(next_heading) if next_heading else len(texts[1])
    expected_text = texts[1][start:end]
    expected_sources = [
        {
            "page_number": 2,
            "source_id": f"{paper_id}:p2",
            "start_offset": start,
            "end_offset": end,
        }
    ]
    if next_heading is None:
        expected_text += "\n" + texts[2]
        expected_sources.append(
            {
                "page_number": 3,
                "source_id": f"{paper_id}:p3",
                "start_offset": 0,
                "end_offset": len(texts[2]),
            }
        )

    response = client.post(
        f"/papers/{paper_id}/audio-source",
        json={"kind": "section", "page_number": 2, "heading_offset": start},
    )

    assert response.status_code == 200
    assert response.json() == {"text": expected_text, "sources": expected_sources}


def read_section(client, db, texts, heading):
    paper_id = str(uuid4())
    pages = [
        {"page_number": number, "source_id": f"{paper_id}:p{number}", "text": text}
        for number, text in enumerate(texts, start=1)
    ]
    save_extracted_paper(
        db, "headings.pdf", {"paper_id": paper_id, "page_count": len(pages), "pages": pages}
    )
    page = next(number for number, text in enumerate(texts, start=1) if heading in text)
    return client.post(
        f"/papers/{paper_id}/audio-source",
        json={
            "kind": "section",
            "page_number": page,
            "heading_offset": texts[page - 1].index(heading),
        },
    )


@pytest.mark.parametrize(
    ("texts", "heading", "expected"),
    [
        (
            ["1 Some University\nAbstract\nWe test.\n90 Accuracy\n1. Introduction\nText.\n"],
            "Abstract\n",
            "Abstract\nWe test.\n90 Accuracy\n",
        ),
        (
            ["Abstract\u2014We test.\nIndex Terms\u2014Birds\nI. INTRODUCTION\nText.\n"],
            "Abstract",
            "Abstract\u2014We test.\n",
        ),
        (
            ["Abstract\nShort.\nIntroduction\nLong.\n", "More.\n1. Methods\nText.\n"],
            "Introduction",
            "Introduction\nLong.\n\nMore.\n",
        ),
        (
            ["II. RELATED WORK\nOthers.\n1. A list item\nIII. DATASET\nText.\n"],
            "II. RELATED",
            "II. RELATED WORK\nOthers.\n1. A list item\n",
        ),
        (
            ["6. Conclusion\nDone.\nReferences\n1. A paper\n2. Another\n"],
            "6. Conclusion",
            "6. Conclusion\nDone.\n",
        ),
        (
            ["6. Conclusion\nDone.\nReferences\n1. A paper\n2. Another\n"],
            "References",
            "References\n1. A paper\n2. Another\n",
        ),
        (
            ["1. Results\nTable:\nReferences\nMore.\n2. End\nDone.\n"],
            "1. Results",
            "1. Results\nTable:\nReferences\nMore.\n",
        ),
    ],
    ids=[
        "abstract", "run-in-abstract", "unnumbered-across-pages", "roman",
        "last-section", "numbered-references", "references-inside-a-table",
    ],
)
def test_unnumbered_and_roman_sections(client, db, texts, heading, expected):
    response = read_section(client, db, texts, heading)
    assert response.status_code == 200, response.text
    assert response.json()["text"] == expected


@pytest.mark.parametrize(
    "text", ["Alpha beta gamma.", "abstract ideas\n", "Introduction to birds\n", "I. Newton\n"]
)
def test_ordinary_text_is_not_a_section_heading(client, db, text):
    response = read_section(client, db, [text], text)
    assert response.status_code == 422
    assert "Read selection" in response.json()["detail"]


def test_section_keeps_numbered_table_rows_and_page_headers(client, db):
    paper_id = str(uuid4())
    texts = [
        "3 Results\nIntro.\n90 Accuracy\nMore results.\n",
        "91 Page header\nContinued results.\n4 End\nConclusion.\n",
    ]
    pages = [
        {
            "page_number": number,
            "source_id": f"{paper_id}:p{number}",
            "text": text,
        }
        for number, text in enumerate(texts, start=1)
    ]

    save_extracted_paper(
        db,
        "numbered-results.pdf",
        {"paper_id": paper_id, "page_count": 2, "pages": pages},
    )

    response = client.post(
        f"/papers/{paper_id}/audio-source",
        json={"kind": "section", "page_number": 1, "heading_offset": 0},
    )

    assert response.status_code == 200

    stop = texts[1].index("4 End")

    assert response.json() == {
        "text": texts[0] + "\n" + texts[1][:stop],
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


def _pages(*texts):
    return [
        {"page_number": n, "source_id": f"p{n}", "text": text} for n, text in enumerate(texts, 1)
    ]


def test_sections_are_listed_without_code_tables_or_end_matter():
    from app.services.audio_source import list_sections, map_audio_section

    body = "\n" + "Birds sing in the city every single morning. " * 8 + "\n"
    pages = _pages(
        f"Abstract{body}Keywords: birds, song\n1 Introduction{body}1.1 A short his-\ntory{body}",
        f'2 rates["a"] = kex\n2 Methods{body}Background{body}3 = x + y\n3 Results{body}',
        f"4 Notes\nToo short.\n5 Conclusion{body}References\n6 Another paper{body}",
    )
    found = list_sections(pages)
    assert [(x["title"], x["page_number"]) for x in found] == [
        ("Abstract", 1), ("1 Introduction", 1), ("1.1 A short history", 1),
        ("2 Methods", 2), ("3 Results", 2), ("5 Conclusion", 3),
    ]
    methods = map_audio_section(pages, 2, found[3]["heading_offset"])["text"]
    assert methods.startswith("2 Methods") and "3 = x + y" in methods and "3 Results" not in methods


def test_sections_endpoint(client, stored_paper):
    paper_id, _ = stored_paper
    assert isinstance(client.get(f"/papers/{paper_id}/sections").json(), list)
    assert client.get(f"/papers/{uuid4()}/sections").status_code == 404

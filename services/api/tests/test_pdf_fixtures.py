from pathlib import Path

from app.services.pdf_extractor import extract_pdf

FIXTURES = Path(__file__).parent / "fixtures"


def test_single_page_fixture():
    data = (FIXTURES / "sample_single_page.pdf").read_bytes()
    result = extract_pdf(data)

    assert result["page_count"] == 1
    assert "Fahemni research assistant" in result["pages"][0]["text"]
    assert result["pages"][0]["page_number"] == 1


def test_multi_page_fixture():
    data = (FIXTURES / "sample_multi_page.pdf").read_bytes()
    result = extract_pdf(data)

    assert result["page_count"] == 3

    expected_texts = [
        "Introduction to machine learning.",
        "Research methodology.",
        "Experimental results.",
    ]

    for index, expected in enumerate(expected_texts):
        page = result["pages"][index]

        assert expected in page["text"]
        assert page["page_number"] == index + 1
        assert page["source_id"] == (
            f"{result['paper_id']}:p{index + 1}"
        )


def test_blank_page_fixture():
    data = (FIXTURES / "sample_blank_page.pdf").read_bytes()
    result = extract_pdf(data)

    assert result["page_count"] == 1
    assert result["pages"][0]["text"].strip() == ""
    assert result["pages"][0]["page_number"] == 1

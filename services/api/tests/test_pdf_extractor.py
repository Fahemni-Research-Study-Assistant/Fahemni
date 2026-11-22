
import pymupdf

from app.services.pdf_extractor import extract_pdf


def test_extract_two_pages():
    doc = pymupdf.open()

    first = doc.new_page()
    first.insert_text((72, 72), "Introduction to AI")

    second = doc.new_page()
    second.insert_text((72, 72), "Machine learning methods")

    data = doc.tobytes()
    doc.close()

    result = extract_pdf(data)

    assert result["page_count"] == 2
    assert len(result["pages"]) == 2

    assert "Introduction to AI" in result["pages"][0]["text"]
    assert "Machine learning methods" in result["pages"][1]["text"]

    assert result["pages"][0]["page_number"] == 1
    assert result["pages"][1]["page_number"] == 2

    assert result["pages"][0]["source_id"] == (
        f"{result['paper_id']}:p1"
    )
    assert result["pages"][1]["source_id"] == (
        f"{result['paper_id']}:p2"
    )


def test_extract_pdf_removes_null_bytes(monkeypatch):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Valid PDF content")

    data = doc.tobytes()
    doc.close()

    original_get_text = pymupdf.Page.get_text

    def get_text_with_null(self, *args, **kwargs):
        text = original_get_text(self, *args, **kwargs)
        return text + "\x00Invalid\x00"

    monkeypatch.setattr(
        pymupdf.Page,
        "get_text",
        get_text_with_null,
    )

    result = extract_pdf(data)
    extracted_text = result["pages"][0]["text"]

    assert "\x00" not in extracted_text
    assert "Valid PDF content" in extracted_text
    assert "Invalid" in extracted_text

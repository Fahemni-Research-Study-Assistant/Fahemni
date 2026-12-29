import pymupdf
import pytest
from app.services.pdf_extractor import extract_pdf
from app.services.pdf_validator import (
    PDFValidationError,
    validate_pdf,
)


def test_password_protected_pdf_is_rejected():
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Protected text")
        data = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="synthetic-owner",
            user_pw="synthetic-user",
        )

    with pytest.raises(PDFValidationError, match="Password-protected"):
        validate_pdf(data)


@pytest.mark.parametrize("count", [500, 501])
def test_pdf_page_limit(count):
    with pymupdf.open() as doc:
        for _ in range(count):
            doc.new_page()
        data = doc.tobytes()

    if count == 500:
        assert validate_pdf(data) == count
    else:
        with pytest.raises(PDFValidationError, match="500-page"):
            validate_pdf(data)


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_rotated_page_preserves_text_and_source(rotation):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Fahemni rotated text")
        page.set_rotation(rotation)
        data = doc.tobytes()

    result = extract_pdf(data)
    page = result["pages"][0]

    assert result["page_count"] == 1
    assert len(result["pages"]) == 1
    assert page["page_number"] == 1
    assert page["source_id"] == f'{result["paper_id"]}:p1'
    assert "Fahemni rotated text" in page["text"]


def test_image_only_page_preserves_source_without_ocr():
    with pymupdf.open() as original:
        page = original.new_page()
        page.insert_text((72, 72), "Synthetic scanned text")
        image = page.get_pixmap().tobytes("png")

    with pymupdf.open() as scanned:
        page = scanned.new_page()
        page.insert_image(page.rect, stream=image)
        data = scanned.tobytes()

    result = extract_pdf(data)
    page = result["pages"][0]

    assert result["page_count"] == 1
    assert len(result["pages"]) == 1
    assert page["page_number"] == 1
    assert page["source_id"] == f'{result["paper_id"]}:p1'
    assert page["text"] == ""


import pymupdf
import pytest

from app.services.pdf_validator import (
    PDFValidationError,
    validate_pdf,
)


def create_sample_pdf():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Fahemni test document")

    data = doc.tobytes()
    doc.close()

    return data


def test_valid_pdf():
    data = create_sample_pdf()
    assert validate_pdf(data) == 1


def test_empty_file():
    with pytest.raises(PDFValidationError, match="empty"):
        validate_pdf(b"")


def test_non_pdf_file():
    with pytest.raises(PDFValidationError, match="not a valid PDF"):
        validate_pdf(b"This is not a PDF")


def test_oversized_file():
    data = b"%PDF-" + b"x" * (100 * 1024 * 1024)

    with pytest.raises(PDFValidationError, match="100 MB"):
        validate_pdf(data)


def test_corrupted_pdf():
    with pytest.raises(PDFValidationError, match="corrupted"):
        validate_pdf(b"%PDF-invalid-content")

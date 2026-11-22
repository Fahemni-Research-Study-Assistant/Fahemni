import pymupdf

MAX_FILE_SIZE = 100 * 1024 * 1024
MAX_PAGES = 500


class PDFValidationError(Exception):
    """Raised when an uploaded PDF fails validation."""


def validate_pdf(data: bytes) -> int:
    """Validate a PDF and return its page count."""

    if not data:
        raise PDFValidationError("The uploaded file is empty.")

    if len(data) > MAX_FILE_SIZE:
        raise PDFValidationError("PDF exceeds the 100 MB limit.")

    if not data.startswith(b"%PDF-"):
        raise PDFValidationError("File is not a valid PDF.")

    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise PDFValidationError(
                    "Password-protected PDFs are not supported."
                )

            if doc.page_count == 0:
                raise PDFValidationError("PDF contains no pages.")

            if doc.page_count > MAX_PAGES:
                raise PDFValidationError(
                    "PDF exceeds the 500-page limit."
                )

            return doc.page_count

    except PDFValidationError:
        raise
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as exc:
        raise PDFValidationError(
            "PDF is corrupted or unreadable."
        ) from exc

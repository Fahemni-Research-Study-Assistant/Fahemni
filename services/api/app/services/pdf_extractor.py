import pymupdf
from uuid import uuid4

from app.services.pdf_validator import validate_pdf


def extract_pdf(data: bytes) -> dict:
    """Validate and extract text with page-level source references."""

    validate_pdf(data)

    paper_id = str(uuid4())
    pages = []

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for index, page in enumerate(doc):
            page_number = index + 1

            pages.append({
                "page_number": page_number,
                "source_id": f"{paper_id}:p{page_number}",
                "text": page.get_text("text").replace("\x00", ""),
            })

    return {
        "paper_id": paper_id,
        "page_count": len(pages),
        "pages": pages,
    }

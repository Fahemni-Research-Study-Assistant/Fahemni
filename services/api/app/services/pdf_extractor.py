
import pymupdf
from uuid import uuid4

from app.services.pdf_validator import validate_pdf
from app.services.text_cleanup import clean_text
from app.services.section_anchor import find_sections


def extract_pdf(data: bytes) -> dict:
    """Validate and extract text with page and section references."""

    validate_pdf(data)

    paper_id = str(uuid4())
    pages = []
    sections = []
    current_section = None

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for index, page in enumerate(doc):
            page_number = index + 1
            source_id = f"{paper_id}:p{page_number}"
            text = clean_text(page.get_text("text"))

            page_sections = find_sections(text)

            for section in page_sections:
                current_section = {
                    **section,
                    "page_number": page_number,
                    "source_id": source_id,
                }
                sections.append(current_section)

            pages.append({
                "page_number": page_number,
                "source_id": source_id,
                "text": text,
                "section": current_section["title"] if current_section else None,
            })

    return {
        "paper_id": paper_id,
        "page_count": len(pages),
        "pages": pages,
        "sections": sections,
    }


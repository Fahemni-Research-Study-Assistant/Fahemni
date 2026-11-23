
from app.services.section_anchor import find_sections, section_at_offset


def get_selection_context(
    pages: list[dict],
    page_number: int,
    start_offset: int,
    end_offset: int,
    context_chars: int = 150,
) -> dict:
    """Resolve a text selection to its page, section, and context."""

    if not isinstance(page_number, int) or isinstance(page_number, bool):
        raise ValueError("Invalid page number")

    if page_number < 1 or page_number > len(pages):
        raise ValueError("Page number out of range")

    if not all(
        isinstance(value, int) and not isinstance(value, bool)
        for value in (start_offset, end_offset, context_chars)
    ):
        raise ValueError("Offsets and context size must be integers")

    page = pages[page_number - 1]
    text = page["text"]

    if not (0 <= start_offset < end_offset <= len(text)):
        raise ValueError("Invalid selection offsets")

    if context_chars < 0:
        raise ValueError("Context size cannot be negative")

    previous_section = None

    for earlier_page in pages[:page_number - 1]:
        earlier_sections = find_sections(earlier_page["text"])

        if earlier_sections:
            previous_section = earlier_sections[-1]

    sections = find_sections(text)

    section = section_at_offset(
        sections,
        start_offset,
        previous_section,
    )

    return {
        "page_number": page_number,
        "source_id": page["source_id"],
        "section": section["title"] if section else None,
        "selected_text": text[start_offset:end_offset],
        "context_before": text[max(0, start_offset - context_chars):start_offset],
        "context_after": text[end_offset:end_offset + context_chars],
    }


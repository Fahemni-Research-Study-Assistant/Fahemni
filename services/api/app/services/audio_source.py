from app.services.section_anchor import find_sections
from app.services.selection_context import get_selection_context


def _source_slice(page: dict, start: int, end: int) -> dict:
    return {
        "page_number": page["page_number"],
        "source_id": page["source_id"],
        "start_offset": start,
        "end_offset": end,
    }

def _is_next_section(current: str, candidate: str) -> bool:
    """Match the next sibling or a next section at an ancestor level."""
    try:
        current_parts = [int(part) for part in current.split(".")]
        candidate_parts = [int(part) for part in candidate.split(".")]
    except ValueError:
        return False

    for depth in range(len(current_parts), 0, -1):
        expected = current_parts[:depth]
        expected[-1] += 1

        if candidate_parts == expected:
            return True

    return False

def map_audio_selection(pages: list[dict], page: int, start: int, end: int) -> dict:
    selection = get_selection_context(pages, page, start, end, context_chars=0)
    text = selection["selected_text"]
    if not text.strip():
        raise ValueError("Selection contains no readable text")
    return {"text": text, "sources": [_source_slice(pages[page - 1], start, end)]}


def map_audio_section(pages: list[dict], page: int, heading_offset: int) -> dict:
    headings = [
        (index, heading["start_offset"], heading["number"])
        for index, stored_page in enumerate(pages)
        for heading in find_sections(stored_page["text"])
    ]
    start = (page - 1, heading_offset)
    heading_index = next(
        (index for index, heading in enumerate(headings) if heading[:2] == start),
        None,
    )
    if heading_index is None:
        raise ValueError("Section heading not found at the requested position")

    # A parent section includes its numbered subsections.
    number = headings[heading_index][2]
    stop = next(
        (
            heading[:2]
            for heading in headings[heading_index + 1:]
            if _is_next_section(number, heading[2])
        ),
        (len(pages), 0),
    )

    text_parts = []
    sources = []
    for index in range(start[0], min(stop[0] + 1, len(pages))):
        stored_page = pages[index]
        text = stored_page["text"]
        first = start[1] if index == start[0] else 0
        last = stop[1] if index == stop[0] else len(text)
        part = text[first:last]
        if part.strip():
            text_parts.append(part)
            sources.append(_source_slice(stored_page, first, last))

    return {"text": "\n".join(text_parts), "sources": sources}

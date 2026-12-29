import re

from app.services.section_anchor import find_sections
from app.services.selection_context import get_selection_context

# "IV. METHODOLOGY": capitals only, so that "I. Newton" is not a heading.
ROMAN_HEADING = re.compile(r"(?P<number>[IVX]+)\.\s+[A-Z][A-Z]")
# A well-known heading alone on its line. The first letter must be a capital.
NAMED_HEADING = re.compile(
    r"(?=[A-Z])(?P<name>(?i:abstract|(?:executive )?summary|introduction|background"
    r"|related works?|(?:materials and )?methods?|methodology|experiments?"
    r"|results(?: and discussion)?|discussion|(?:discussion and )?conclusions?|limitations"
    r"|future work|acknowledge?ments?|references|bibliography|index terms|key ?words"
    r"|appendix(?: [A-Z0-9]\b.{0,80})?|appendices))\s*[.:]?"
)
# "Abstract—We present" or "Keywords: birds": the text continues on the heading's line.
RUN_IN_HEADING = re.compile(
    r"(?=[A-Z])(?P<name>(?i:abstract|index terms|key ?words))\s*[.:\u2014\u2013-]\s*\S"
)
END_MATTER = re.compile(r"acknowledg|references|bibliography|append")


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


def _headings(text: str) -> list[tuple[int, str, str]]:
    """Return (offset, kind, value) for numbered, Roman and well-known unnumbered headings."""
    found = [(item["start_offset"], "number", item["number"]) for item in find_sections(text)]
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        start = offset + len(line) - len(line.lstrip())
        if match := ROMAN_HEADING.match(stripped):
            found.append((start, "roman", match["number"]))
        elif match := NAMED_HEADING.fullmatch(stripped) or RUN_IN_HEADING.match(stripped):
            found.append((start, "name", match["name"].lower()))
        offset += len(line)
    return sorted(found)


def _roman(number: str) -> int:
    values = [{"I": 1, "V": 5, "X": 10}[letter] for letter in number]
    return sum(
        -value if value < max(values[index:]) else value for index, value in enumerate(values)
    )


def _is_boundary(current: tuple[str, str], candidate: tuple[str, str]) -> bool:
    kind, value = current
    next_kind, next_value = candidate
    if kind == "number":
        return next_kind == "number" and _is_next_section(value, next_value)
    if kind == "roman":
        return next_kind == "roman" and _roman(next_value) == _roman(value) + 1
    # Unnumbered: the abstract or introduction ends where the numbered sections begin.
    # Later numbers are more likely table rows, and references are often numbered lists.
    return next_kind != "number" or (next_value in ("1", "2") and not END_MATTER.match(value))


def map_audio_section(pages: list[dict], page: int, heading_offset: int) -> dict:
    headings = [
        ((index, offset), (kind, value))
        for index, stored_page in enumerate(pages)
        for offset, kind, value in _headings(stored_page["text"])
    ]
    start = (page - 1, heading_offset)
    heading_index = next(
        (index for index, heading in enumerate(headings) if heading[0] == start),
        None,
    )
    if heading_index is None:
        raise ValueError(
            "This text was not recognized as a section heading. Select a heading such as "
            "Abstract, 1. Introduction or II. RELATED WORK, or use Read selection instead."
        )

    # A parent section includes its numbered subsections.
    current = headings[heading_index][1]
    later = headings[heading_index + 1:]
    stop = next((position for position, heading in later if _is_boundary(current, heading)), None)
    if stop is None:
        # The last numbered section ends before the acknowledgments, references or appendix.
        stop = next(
            (
                position
                for position, (kind, value) in later
                if kind == "name" and END_MATTER.match(value)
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

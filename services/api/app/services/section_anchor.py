
import re


SECTION_PATTERN = re.compile(
    r"^(?P<number>\d+(?:\.\d+)*\.?)\s+"
    r"(?P<title>[A-Za-z][^\n]{0,100})$"
)


def find_sections(text: str) -> list[dict]:
    sections = []
    offset = 0

    for line_number, line in enumerate(text.splitlines(keepends=True), start=1):
        stripped = line.strip()
        match = SECTION_PATTERN.fullmatch(stripped)

        if match:
            sections.append({
                "number": match.group("number").rstrip("."),
                "title": match.group("title").strip(),
                "line_number": line_number,
                "start_offset": offset + len(line) - len(line.lstrip()),
            })

        offset += len(line)

    return sections


def section_at_offset(
    sections: list[dict],
    offset: int,
    previous_section: dict | None = None,
) -> dict | None:
    """Find the section containing a character position."""

    current_section = previous_section

    for section in sections:
        if section["start_offset"] > offset:
            break

        current_section = section

    return current_section


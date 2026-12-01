
from app.services.section_anchor import find_sections
from app.services.section_anchor import find_sections, section_at_offset

def test_numbered_sections():
    text = """1 Introduction
Some introductory text.

2 Related Work
Previous research.

2.1 Existing Methods
More details."""

    assert find_sections(text) == [
    {"number": "1", "title": "Introduction", "line_number": 1, "start_offset": 0},
    {"number": "2", "title": "Related Work", "line_number": 4, "start_offset": 40},
    {"number": "2.1", "title": "Existing Methods", "line_number": 7, "start_offset": 75},
]


def test_heading_with_trailing_period():
    assert find_sections("3. Methodology") == [
        {"number": "3", "title": "Methodology", "line_number": 1, "start_offset": 0}
    ]


def test_unnumbered_heading_not_detected():
    assert find_sections("Introduction") == []


def test_no_sections():
    assert find_sections("This paper presents a new approach.") == []


def test_empty_text():
    assert find_sections("") == []


def test_section_at_offset():
    text = """1 Introduction
Some introductory text.

2 Methodology
We describe our approach."""

    sections = find_sections(text)

    intro_offset = text.index("Some introductory text.")
    method_offset = text.index("We describe our approach.")

    assert section_at_offset(sections, intro_offset)["title"] == "Introduction"
    assert section_at_offset(sections, method_offset)["title"] == "Methodology"

    assert section_at_offset([], 10, {"title": "Related Work"}) == {
        "title": "Related Work"
    }

    assert section_at_offset([], 10) is None


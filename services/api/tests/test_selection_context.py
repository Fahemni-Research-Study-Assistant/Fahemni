
import pytest

from app.services.selection_context import get_selection_context


@pytest.fixture
def pages():
    return [
        {
            "page_number": 1,
            "source_id": "paper123:p1",
            "text": (
                "1 Introduction\n"
                "Neural networks learn patterns from data.\n"
                "\n"
                "2 Methodology\n"
                "We trained a model using labeled images."
            ),
        },
        {
            "page_number": 2,
            "source_id": "paper123:p2",
            "text": "The training process continued on this page.",
        },
    ]


def test_selection_in_introduction(pages):
    text = pages[0]["text"]
    start = text.index("Neural networks")
    end = start + len("Neural networks")

    result = get_selection_context(pages, 1, start, end)

    assert result["selected_text"] == "Neural networks"
    assert result["section"] == "Introduction"
    assert result["page_number"] == 1
    assert result["source_id"] == "paper123:p1"


def test_selection_in_methodology(pages):
    text = pages[0]["text"]
    start = text.index("labeled images")
    end = start + len("labeled images")

    result = get_selection_context(pages, 1, start, end)

    assert result["selected_text"] == "labeled images"
    assert result["section"] == "Methodology"
    assert "We trained a model using " in result["context_before"]


def test_section_continues_on_next_page(pages):
    result = get_selection_context(pages, 2, 0, 12)

    assert result["section"] == "Methodology"
    assert result["source_id"] == "paper123:p2"


def test_context_size(pages):
    result = get_selection_context(pages, 2, 10, 18, context_chars=5)

    assert len(result["context_before"]) == 5
    assert len(result["context_after"]) == 5


@pytest.mark.parametrize(
    "page_number,start,end",
    [
        (0, 0, 5),
        (3, 0, 5),
        (1, -1, 5),
        (1, 10, 5),
        (1, 5, 5),
        (1, 0, 1000),
    ],
)
def test_invalid_selection(pages, page_number, start, end):
    with pytest.raises(ValueError):
        get_selection_context(pages, page_number, start, end)


def test_negative_context_size(pages):
    with pytest.raises(ValueError):
        get_selection_context(pages, 1, 0, 5, context_chars=-1)


def test_non_integer_offsets(pages):
    with pytest.raises(ValueError):
        get_selection_context(pages, 1, 0.5, 5)


def test_boolean_page_number(pages):
    with pytest.raises(ValueError):
        get_selection_context(pages, True, 0, 5)


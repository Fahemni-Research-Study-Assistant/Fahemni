"""Quote matching against the paper text."""

import pytest

from app.concepts.grounding import locate_quote, normalize

PAGES = [
    {"passage_id": "p1", "page_number": 1, "text": "Introduction. Cats are social animals."},
    {"passage_id": "p2", "page_number": 2,
     "text": "Cats can use different tones, half-\ntones or voice vibrations to give new\n"
             "meaning to a single meow. The cat’s vision is sensitive to movement."},
]


def test_normalize_keeps_index_into_original():
    text = "Half-\n  Tones   and’ X"
    normalized, index = normalize(text)
    assert normalized == "halftones and' x"
    assert text[index[0]] == "H"
    assert text[index[-1]] == "X"


@pytest.mark.parametrize("quote", [
    "cats can use different tones, halftones or voice vibrations",  # PDF line-break hyphen
    "Cats can use different tones, half-tones or voice vibrations",  # model keeps the hyphen
    "The cat's vision is sensitive to movement.",  # straight vs curly apostrophe
])
def test_exact_matches_ignore_formatting(quote):
    passage, paper_quote = locate_quote(quote, PAGES)
    assert passage["page_number"] == 2
    assert "\n" not in paper_quote


def test_returns_the_papers_words():
    _, paper_quote = locate_quote("CATS CAN USE DIFFERENT TONES", PAGES)
    assert paper_quote == "Cats can use different tones"


def test_near_match_is_widened_to_whole_words():
    _, paper_quote = locate_quote("ats can use different tones, half-tones or voice", PAGES)
    assert paper_quote.startswith("Cats can use")


def test_searches_other_pages_when_cited_page_is_wrong():
    passage, _ = locate_quote("give new meaning to a single meow", PAGES, preferred=PAGES[0])
    assert passage["page_number"] == 2


def test_small_copying_slip_is_accepted():
    passage, paper_quote = locate_quote(
        "Cats can use diferent tones, half-tones or voice vibrations to give new meaning", PAGES)
    assert passage["page_number"] == 2
    assert "different" in paper_quote  # the paper's spelling, not the model's


@pytest.mark.parametrize("quote", [
    "Dogs can use different barks to give new meaning to a single woof.",
    "This sentence is not in the paper at all.",
    "Cats",  # too short to prove anything
    "",
])
def test_paraphrases_and_inventions_are_rejected(quote):
    assert locate_quote(quote, PAGES) is None

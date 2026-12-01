"""Prompt budget validation and truncation (review findings 1 and 3)."""

import pytest

from app.concepts.builder import ExtractionError, build_concept_graph
from app.concepts.prompt import (
    CHARS_PER_TOKEN,
    MIN_NUM_CTX,
    MIN_PARTIAL_CHARS,
    MIN_PROMPT_CHARS,
    RESERVED_TOKENS,
    PromptBudgetError,
    build_user_prompt,
    prompt_char_budget,
)

EXPLANATION = "This is a real sentence explaining the idea."
RELEVANCE = "The paper relies on this idea in its method."

PASSAGES = [
    {"passage_id": "p1", "page_number": 1, "text": "Gradient descent needs derivatives. " * 20},
    {"passage_id": "p2", "page_number": 2, "text": "Attention uses a dot product. " * 20},
    {"passage_id": "p3", "page_number": 3, "text": "   "},
]


@pytest.fixture(autouse=True)
def no_override(monkeypatch):
    monkeypatch.delenv("CONCEPT_MAX_PROMPT_CHARS", raising=False)


# ---- Finding 3: budget validation ---------------------------------------------------

def maximum(num_ctx):
    return int((num_ctx - RESERVED_TOKENS) * CHARS_PER_TOKEN)


def test_budget_is_derived_from_context():
    assert prompt_char_budget(16384) == maximum(16384)
    assert prompt_char_budget(None) == 8000


def test_smallest_usable_context_is_accepted():
    assert prompt_char_budget(MIN_NUM_CTX) == MIN_PROMPT_CHARS


@pytest.mark.parametrize("num_ctx", [MIN_NUM_CTX - 1, 2048, 1, 0])
def test_context_too_small_is_rejected(num_ctx):
    with pytest.raises(PromptBudgetError, match="OLLAMA_NUM_CTX"):
        prompt_char_budget(num_ctx)


def test_override_up_to_the_context_is_accepted(monkeypatch):
    monkeypatch.setenv("CONCEPT_MAX_PROMPT_CHARS", str(maximum(8192)))
    assert prompt_char_budget(8192) == maximum(8192)
    monkeypatch.setenv("CONCEPT_MAX_PROMPT_CHARS", str(MIN_PROMPT_CHARS))
    assert prompt_char_budget(8192) == MIN_PROMPT_CHARS


@pytest.mark.parametrize("value,message", [
    (lambda: str(maximum(8192) + 1), "does not fit"),
    (lambda: str(MIN_PROMPT_CHARS - 1), "too small"),
    (lambda: "lots", "not a whole number"),
])
def test_impossible_override_is_rejected(monkeypatch, value, message):
    monkeypatch.setenv("CONCEPT_MAX_PROMPT_CHARS", value())
    with pytest.raises(PromptBudgetError, match=message):
        prompt_char_budget(8192)


def test_builder_rejects_bad_context_before_calling_the_model():
    class TinyModel:
        model_name = "tiny"
        num_ctx = 2048
        called = False

        def chat_json(self, *args):
            TinyModel.called = True
            return {}

    with pytest.raises(PromptBudgetError):
        build_concept_graph({"paper_id": "x", "passages": PASSAGES}, TinyModel())
    assert TinyModel.called is False


# ---- Finding 1: truncation -----------------------------------------------------------

def test_everything_fits():
    sent = build_user_prompt(PASSAGES, limit=10_000)
    assert list(sent.passages) == ["P1", "P2"]
    assert sent.truncated == [] and sent.skipped == 0
    assert "[passage_id=P1 page=1]" in sent.prompt


def test_prompt_never_exceeds_the_limit():
    for limit in (MIN_PARTIAL_CHARS + 50, 500, 900, 1500):
        assert len(build_user_prompt(PASSAGES, limit=limit).prompt) <= limit + len("Passages:\n\n")


def test_oversized_first_passage_is_cut_and_reported():
    sent = build_user_prompt(PASSAGES, limit=400)
    kept = sent.passages["P1"]["text"]
    assert kept in sent.prompt  # the stored text is exactly what was sent
    assert len(kept) < len(PASSAGES[0]["text"].strip())
    assert sent.truncated == [(1, len(kept), len(PASSAGES[0]["text"].strip()))]
    assert sent.skipped == 1  # page 2 was not sent


def test_second_passage_is_cut_when_partly_fitting():
    limit = len(PASSAGES[0]["text"]) + 400
    sent = build_user_prompt(PASSAGES, limit=limit)
    assert list(sent.passages) == ["P1", "P2"]
    assert [page for page, _, _ in sent.truncated] == [2]
    assert sent.passages["P1"]["text"] == PASSAGES[0]["text"].strip()


def test_tiny_remainder_is_skipped_not_cut():
    limit = len(PASSAGES[0]["text"]) + 30 + MIN_PARTIAL_CHARS // 2
    sent = build_user_prompt(PASSAGES, limit=limit)
    assert list(sent.passages) == ["P1"]
    assert sent.truncated == [] and sent.skipped == 1


def test_quote_from_the_cut_off_part_is_rejected(monkeypatch):
    """Grounding uses only the text the model received."""
    page = ("Intro text about learning. " * 80) + "The secret ending sentence is here."
    assert len(page) > MIN_PROMPT_CHARS  # longer than the budget, so page 1 is cut
    paper = {"paper_id": "cut", "passages": [{"passage_id": "p1", "page_number": 1, "text": page}]}
    monkeypatch.setenv("CONCEPT_MAX_PROMPT_CHARS", str(MIN_PROMPT_CHARS))

    class Model:
        model_name = "fake"
        num_ctx = 16384

        def chat_json(self, system, user, schema):
            assert "secret ending" not in user  # really cut off
            return {"concepts": [
                {"name": "Learning", "explanation": EXPLANATION, "relevance": RELEVANCE,
                 "explanation_origin": "paper",
                 "evidence": [{"passage_id": "P1", "quote": "Intro text about learning."}]},
                {"name": "Secret", "explanation": EXPLANATION, "relevance": RELEVANCE,
                 "explanation_origin": "paper",
                 "evidence": [{"passage_id": "P1", "quote": "The secret ending sentence is here."}]},
            ]}

    graph = build_concept_graph(paper, Model())
    assert [c["label"] for c in graph["concepts"]] == ["Learning"]
    assert any("was cut to" in w for w in graph["warnings"])
    assert any("Dropped concept 'Secret'" in w for w in graph["warnings"])


# ---- Finding 2: invalid model output -------------------------------------------------

def concept(name, explanation=None, relevance=None):
    explanation = EXPLANATION if explanation is None else explanation
    relevance = RELEVANCE if relevance is None else relevance
    return {"name": name, "explanation": explanation, "relevance": relevance,
            "explanation_origin": "paper",
            "evidence": [{"passage_id": "P1", "quote": "Gradient descent needs derivatives."}]}


class Model:
    model_name = "fake"

    def __init__(self, answer):
        self.answer = answer

    def chat_json(self, *args):
        return self.answer


PAPER = {"paper_id": "paper-1", "passages": PASSAGES}


@pytest.mark.parametrize("field", ["explanation", "relevance"])
def test_empty_text_field_drops_only_that_concept(field):
    bad = concept("Broken", **{field: "   "})
    graph = build_concept_graph(PAPER, Model({"concepts": [concept("Gradient descent"), bad]}))
    assert [c["label"] for c in graph["concepts"]] == ["Gradient descent"]
    assert any(f"Dropped concept 'Broken': {field} is empty" in w for w in graph["warnings"])


def test_all_concepts_invalid_raises_extraction_error_not_validation_error():
    answer = {"concepts": [concept("A", explanation=""), concept("B", relevance="")]}
    with pytest.raises(ExtractionError):
        build_concept_graph(PAPER, Model(answer))


def test_reply_schema_asks_ollama_for_non_empty_text():
    from app.concepts.prompt import REPLY_SCHEMA

    properties = REPLY_SCHEMA["$defs"]["DraftConcept"]["properties"]
    assert properties["explanation"]["minLength"] == 1
    assert properties["relevance"]["minLength"] == 1


@pytest.mark.parametrize("word", ["prerequisite", "Dependent", "relevance"])
def test_instruction_words_are_not_concepts(word):
    graph = build_concept_graph(PAPER, Model({"concepts": [concept("Gradient descent"), concept(word)]}))
    assert [c["label"] for c in graph["concepts"]] == ["Gradient descent"]
    assert any("word from the instructions" in w for w in graph["warnings"])

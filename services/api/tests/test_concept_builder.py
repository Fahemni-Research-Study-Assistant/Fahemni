"""Graph building with a fake model, plus the Ollama client with a fake server."""

import json

import httpx
import pytest

from app.concepts.builder import ExtractionError, build_concept_graph
from app.concepts.contract import ConceptGraph
from app.concepts.prompt import REPLY_SCHEMA, build_user_prompt, prompt_char_budget
from app.llm.ollama import LLMError, LLMUnavailableError, OllamaClient

PAPER = {
    "paper_id": "paper-1",
    "passages": [
        {"passage_id": "p1", "page_number": 1,
         "text": "We train with gradient descent.\nGradient de-\nscent needs derivatives."},
        {"passage_id": "p2", "page_number": 2,
         "text": "Attention weights use a dot product of vectors."},
        {"passage_id": "p3", "page_number": 3, "text": "   "},
    ],
}


def concept(name, passage_id, quote, importance=3):
    return {"name": name, "explanation": f"About {name}", "explanation_origin": "paper",
            "relevance": f"{name} matters here", "importance": importance,
            "evidence": [{"passage_id": passage_id, "quote": quote}]}


def reply():
    return {
        "concepts": [
            concept("Gradient descent", "p1", "gradient descent needs derivatives", 5),
            concept("Derivatives", "p1", "needs derivatives", 2),
            concept("Attention", "p2", "Attention weights", 4),
            concept("Dot product", "p2", "a dot product of vectors", 3),
        ],
        "prerequisites": [
            {"prerequisite": "derivatives", "dependent": "Gradient descent"},
            {"prerequisite": "Dot product", "dependent": "Attention"},
        ],
    }


class FakeModel:
    model_name = "fake-model"

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def chat_json(self, system, user, schema):
        self.prompts.append(user)
        return self.answer


def test_builds_valid_graph():
    model = FakeModel(reply())
    graph = build_concept_graph(PAPER, model)

    ConceptGraph.model_validate(graph)
    assert graph["model"] == "fake-model"
    order = graph["learning_order"]
    assert order.index("derivatives") < order.index("gradient-descent")
    assert order.index("dot-product") < order.index("attention")
    assert graph["concepts"][0]["evidence"][0]["page"] == 1
    assert graph["warnings"] == []
    assert "p3" not in model.prompts[0]  # empty pages are not sent


def test_ungrounded_output_is_dropped():
    answer = reply()
    answer["concepts"] += [
        concept("Invented", "p2", "this sentence is not in the paper"),
        concept("Unknown label", "p99", "nothing like this appears anywhere"),
    ]
    answer["prerequisites"] += [
        {"prerequisite": "Invented", "dependent": "Attention"},
        {"prerequisite": "Attention", "dependent": "Attention"},
        {"prerequisite": "Gradient descent", "dependent": "Derivatives"},  # cycle
    ]
    graph = build_concept_graph(PAPER, FakeModel(answer))

    ConceptGraph.model_validate(graph)
    assert len(graph["concepts"]) == 4
    warnings = " ".join(graph["warnings"])
    for text in ["quote not found in the paper", "unknown concept", "self-link",
                 "break a cycle"]:
        assert text in warnings


def test_quote_on_wrong_page_uses_real_page_and_paper_words():
    answer = {"concepts": [
        concept("Dot product", "P1", "A DOT-PRODUCT of vectors"),  # really on page 2
    ]}
    graph = build_concept_graph(PAPER, FakeModel(answer))
    evidence = graph["concepts"][0]["evidence"][0]
    assert evidence["page"] == 2
    assert evidence["passage_id"] == "p2"
    assert evidence["quote"] == "a dot product of vectors"
    assert graph["warnings"] == []


@pytest.mark.parametrize("paper,answer", [
    (PAPER, {"concepts": "not a list"}),
    (PAPER, {"concepts": [concept("Invented", "p1", "not in the paper")]}),
    ({"paper_id": "blank", "passages": [{"passage_id": "p1", "page_number": 1, "text": ""}]},
     reply()),
])
def test_unusable_input_raises(paper, answer):
    with pytest.raises(ExtractionError):
        build_concept_graph(paper, FakeModel(answer))


def test_prompt_budget():
    prompt, included = build_user_prompt(PAPER["passages"], limit=100)
    assert {label: p["passage_id"] for label, p in included.items()} == {"P1": "p1"}
    assert "[passage_id=P1 page=1]" in prompt


def test_short_labels_map_back_to_real_passage_ids():
    paper = {"paper_id": "paper-2", "passages": [
        {"passage_id": "6f1c0e2a-long-uuid:p1", "page_number": 1, "text": "   "},
        {"passage_id": "6f1c0e2a-long-uuid:p2", "page_number": 2, "text": "Dropout reduces overfitting."},
    ]}
    answer = {"concepts": [
        concept("Dropout", "[P1]", "Dropout reduces"),
        concept("Overfitting", "p1", "reduces overfitting"),
    ]}
    graph = build_concept_graph(paper, FakeModel(answer))
    evidence = [c["evidence"][0] for c in graph["concepts"]]
    assert {e["passage_id"] for e in evidence} == {"6f1c0e2a-long-uuid:p2"}
    assert {e["page"] for e in evidence} == {2}


def fake_ollama(handler):
    return OllamaClient(base_url="http://ollama", model="qwen-test",
                        client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_ollama_request_and_reply():
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": json.dumps(reply())}})

    assert fake_ollama(handler).chat_json("sys", "user", REPLY_SCHEMA) == reply()
    assert sent["model"] == "qwen-test"
    assert sent["stream"] is False
    assert sent["format"] == REPLY_SCHEMA
    assert sent["options"]["temperature"] == 0
    assert sent["options"]["num_ctx"] == 16384


def test_prompt_budget_follows_context(monkeypatch):
    monkeypatch.delenv("CONCEPT_MAX_PROMPT_CHARS", raising=False)
    assert prompt_char_budget(16384) == int((16384 - 3000) * 3.5)
    assert prompt_char_budget(16384) > prompt_char_budget(4096)
    assert prompt_char_budget(1000) == 2000
    monkeypatch.setenv("CONCEPT_MAX_PROMPT_CHARS", "500")
    assert prompt_char_budget(16384) == 500


def test_small_context_sends_less_text(monkeypatch):
    monkeypatch.delenv("CONCEPT_MAX_PROMPT_CHARS", raising=False)
    long_paper = {"paper_id": "long", "passages": [
        {"passage_id": f"p{i}", "page_number": i, "text": f"Page {i} gradient descent. " * 200}
        for i in range(1, 11)
    ]}
    answer = {"concepts": [concept("Gradient descent", "P1", "gradient descent")]}

    small, large = FakeModel(answer), FakeModel(answer)
    small.num_ctx, large.num_ctx = 4096, 16384
    build_concept_graph(long_paper, small)
    build_concept_graph(long_paper, large)
    assert len(small.prompts[0]) <= prompt_char_budget(4096) + 100
    assert len(large.prompts[0]) > len(small.prompts[0])


def test_default_model_is_rana_baseline(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert OllamaClient().model_name == "qwen2.5:3b"


@pytest.mark.parametrize("response,error", [
    (httpx.Response(404), LLMUnavailableError),
    (httpx.Response(500), LLMError),
    (httpx.Response(200, json={"message": {"content": "not json"}}), LLMError),
])
def test_ollama_errors(response, error):
    with pytest.raises(error):
        fake_ollama(lambda request: response).chat_json("sys", "user", REPLY_SCHEMA)


def test_ollama_unreachable():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(LLMUnavailableError):
        fake_ollama(handler).chat_json("sys", "user", REPLY_SCHEMA)

"""Concept graph endpoint against the test database, with a fake model."""

from uuid import uuid4

import pytest

from app.concepts.contract import ConceptGraph
from app.llm.ollama import LLMUnavailableError
from app.main import app
from app.routers.concepts import get_model
from app.services.paper_store import save_extracted_paper

TEXT = "Attention compares vectors to weight the inputs."


class FakeModel:
    model_name = "fake-model"

    def __init__(self, error=None):
        self.error = error

    def chat_json(self, system, user, schema):
        if self.error:
            raise self.error
        passage_id = user.split("passage_id=")[1].split(" ")[0]
        evidence = [{"passage_id": passage_id, "quote": "compares vectors"}]
        return {
            "concepts": [
                {"name": "Vectors", "explanation": "Vectors are ordered lists of numbers.", "importance": 2,
                 "explanation_origin": "additional_background", "relevance": "The inputs are represented as vectors.",
                 "evidence": evidence},
                {"name": "Attention", "explanation": "Attention weights each input by importance.", "importance": 5,
                 "explanation_origin": "paper", "relevance": "Attention is the core idea of the paper.", "evidence": evidence},
            ],
            "prerequisites": [{"prerequisite": "Vectors", "dependent": "Attention"}],
        }


@pytest.fixture
def paper(db):
    paper_id = str(uuid4())
    save_extracted_paper(db, "attention.pdf", {
        "paper_id": paper_id,
        "page_count": 1,
        "pages": [{"page_number": 1, "source_id": f"{paper_id}:p1", "text": TEXT}],
    })
    return paper_id


@pytest.fixture
def use_model():
    def install(model):
        app.dependency_overrides[get_model] = lambda: model

    yield install
    app.dependency_overrides.pop(get_model, None)


def test_returns_graph(client, paper, use_model):
    use_model(FakeModel())
    response = client.post(f"/papers/{paper}/concept-graph")

    assert response.status_code == 200
    graph = ConceptGraph.model_validate(response.json())
    assert graph.paper_id == paper
    assert graph.learning_order == ["vectors", "attention"]


def test_unknown_paper(client, use_model):
    use_model(FakeModel())
    assert client.post(f"/papers/{uuid4()}/concept-graph").status_code == 404


def test_model_unavailable(client, paper, use_model):
    use_model(FakeModel(error=LLMUnavailableError("Ollama is not running")))
    response = client.post(f"/papers/{paper}/concept-graph")
    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]


def test_unusable_model_reply(client, paper, use_model):
    class EmptyModel(FakeModel):
        def chat_json(self, system, user, schema):
            return {"concepts": []}

    use_model(EmptyModel())
    assert client.post(f"/papers/{paper}/concept-graph").status_code == 502


def test_empty_explanation_returns_502_not_500(client, paper, use_model):
    """Regression (review finding 2): schema-invalid model output is a controlled 502."""

    class BlankModel(FakeModel):
        def chat_json(self, system, user, schema):
            answer = super().chat_json(system, user, schema)
            for item in answer["concepts"]:
                item["explanation"] = ""
            return answer

    use_model(BlankModel())
    response = client.post(f"/papers/{paper}/concept-graph")
    assert response.status_code == 502
    assert "grounded" in response.json()["detail"]


def test_context_too_small_returns_configuration_error(client, paper, use_model):
    model = FakeModel()
    model.num_ctx = 2048
    use_model(model)
    response = client.post(f"/papers/{paper}/concept-graph")
    assert response.status_code == 500
    assert "OLLAMA_NUM_CTX" in response.json()["detail"]


def test_invalid_ollama_setting_returns_configuration_error(client, paper, monkeypatch):
    monkeypatch.setenv("OLLAMA_NUM_CTX", "big")
    response = client.post(f"/papers/{paper}/concept-graph")
    assert response.status_code == 500
    assert "OLLAMA_NUM_CTX" in response.json()["detail"]


def test_one_malformed_concept_still_returns_200(client, paper, use_model):
    """Regression (Phase 2 review finding 2): a bad item must not reject the reply."""

    class OneBadModel(FakeModel):
        def chat_json(self, system, user, schema):
            answer = super().chat_json(system, user, schema)
            answer["concepts"].append({"name": "Broken", "explanation_origin": "maybe"})
            return answer

    use_model(OneBadModel())
    response = client.post(f"/papers/{paper}/concept-graph")
    assert response.status_code == 200
    body = response.json()
    assert [c["label"] for c in body["concepts"]] == ["Vectors", "Attention"]
    assert any("Dropped concept 'Broken'" in w for w in body["warnings"])

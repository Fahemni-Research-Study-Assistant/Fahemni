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
                {"name": "Vectors", "explanation": "Lists of numbers", "importance": 2,
                 "explanation_origin": "additional_background", "relevance": "Inputs",
                 "evidence": evidence},
                {"name": "Attention", "explanation": "Weighting inputs", "importance": 5,
                 "explanation_origin": "paper", "relevance": "Core idea", "evidence": evidence},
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

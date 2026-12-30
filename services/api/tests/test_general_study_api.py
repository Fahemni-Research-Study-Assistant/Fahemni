"""Paper-independent study mode: deterministic tests without Ollama or a database."""

import pytest
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError
from app.routers import general_study
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def api():
    app = FastAPI()
    app.include_router(general_study.router)
    return TestClient(app)


class FakeTransport:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeLLM:
    def __init__(self, result=None, error=None):
        self.model_name = "test-model"
        self.client = FakeTransport()
        self.result = result if result is not None else "Gravity attracts masses."
        self.error = error
        self.calls = []

    def chat_text(self, system, user, *, num_predict):
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return self.result


def test_general_question_succeeds_without_paper(monkeypatch, api):
    llm = FakeLLM()
    monkeypatch.setattr(general_study, "ChatModel", lambda: llm)
    response = api.post("/study/ask", json={"question": "Explain gravity"})
    assert response.status_code == 200
    assert response.json() == {
        "mode": "general_knowledge", "answer": "Gravity attracts masses.",
        "citations": [], "model_name": "test-model",
    }
    assert llm.calls[0][1] == "Explain gravity"
    assert "no paper" in llm.calls[0][0].lower()
    assert llm.client.closed


def test_franco_is_answered_in_arabic(monkeypatch, api):
    llm = FakeLLM()
    monkeypatch.setattr(general_study, "ChatModel", lambda: llm)
    assert api.post("/study/ask", json={"question": "eh howa el DNA?"}).status_code == 200
    assert "simple Arabic, in Arabic letters" in llm.calls[0][0]


@pytest.mark.parametrize("body", [
    {}, {"question": ""}, {"question": "   "}, {"question": "x" * 2001},
    {"question": "Hi", "paper_id": "not-allowed"},
])
def test_general_question_validation(api, body):
    assert api.post("/study/ask", json=body).status_code == 422


def test_math_questions_ask_for_formulas(monkeypatch, api):
    llm = FakeLLM(result="$$F = ma$$")
    monkeypatch.setattr(general_study, "ChatModel", lambda: llm)
    assert api.post("/study/ask", json={"question": "Give me the formula of force"}).json()["answer"] == "$$F = ma$$"
    assert "LaTeX" in llm.calls[0][0]


@pytest.mark.parametrize("error,status", [
    (LLMUnavailableError("secret host"), 503),
    (LLMError("secret model"), 502),
])
def test_model_errors_are_safe(monkeypatch, api, error, status):
    llm = FakeLLM(error=error)
    monkeypatch.setattr(general_study, "ChatModel", lambda: llm)
    response = api.post("/study/ask", json={"question": "Explain gravity"})
    assert response.status_code == status
    assert "secret" not in response.text
    assert status != 502 or "valid general study response" in response.json()["detail"]
    assert llm.client.closed


def test_invalid_model_configuration_is_safe(monkeypatch, api):
    def fail():
        raise LLMConfigError("secret configuration")
    monkeypatch.setattr(general_study, "ChatModel", fail)
    response = api.post("/study/ask", json={"question": "Explain gravity"})
    assert response.status_code == 500
    assert "secret" not in response.text

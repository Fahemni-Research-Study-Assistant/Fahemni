"""Paper chat without Ollama or a database: what the model may say, and what a reader sees."""

from uuid import uuid4

import pytest
from app.database import get_db
from app.llm.ollama import LLMError, LLMUnavailableError
from app.paper_chat import NOT_FOUND, ChatRequest, ChatTurn, _shape, chat
from app.routers import paper_chat as routes
from fastapi import FastAPI
from fastapi.testclient import TestClient

PASSAGES = [
    {
        "page_number": 1, "source_id": "p1", "text": (
            "How City Birds Sing\nMona Adel1,2 and Omar Said2,*\nAbstract\nWe measure how city birds sing in the early morning. "
            "Birds near busy roads sing at a higher pitch than birds in parks. "
            "We recorded 40 birds with small microphones over one spring season.\n"
            "1 Introduction\nTraffic noise covers the low notes of many birds in every large city. "
            "Earlier studies looked at single species in a single town, with few recordings each.\n"
        ),
    },
    {
        "page_number": 2, "source_id": "p2", "text": (
            "2 Methods\nEach microphone recorded sound for three hours after sunrise every day. "
            "The pitch of every song was measured with open software by two trained listeners. "
            "Recordings with strong wind were removed before the analysis of the songs. "
            "Both listeners worked alone and compared their notes at the end of each week.\n"
            "3 Conclusion\nTraffic noise changes how birds sing, and quiet mornings help them. "
            "Our recordings cannot show whether the birds learn the higher pitch or are born with it. "
            "Quiet roads in the early morning would therefore help the birds in large cities.\n"
        ),
    },
]


class Model:
    model_name = "test-model"

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def chat_json(self, system, user, schema, *, num_predict=None):
        assert num_predict  # without a limit a small model can write for minutes
        self.calls.append((system, user, schema))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def ask(model, question, history=()):
    return chat(ChatRequest(question=question, history=[ChatTurn(**h) for h in history]), PASSAGES, model)


GOOD = [
    "The study measures how city birds sing in the early morning.",
    "Birds near busy roads sing at a higher pitch.",
    "Traffic noise changes how birds sing.",
]


def test_summary_covers_the_paper_and_drops_unsupported_sentences():
    model = Model({"sentences": [GOOD[0], "The team recorded 900 birds with microphones.", "Penguins dislike violins.", *GOOD[1:]]})
    result = ask(model, "summarize the paper in small paragraph")
    assert result.answered and result.answer == " ".join(GOOD)
    assert {source.page_number for source in result.sources} == {1, 2}
    _, prompt, schema = model.calls[0]
    assert "city birds" in prompt and "quiet mornings" in prompt
    assert schema["properties"]["sentences"]["minItems"] == 3


@pytest.mark.parametrize("bad", [{"sentences": ["Penguins dislike violins."]}, LLMError("cut off")])
def test_summary_falls_back_to_the_papers_words(bad):
    result = ask(Model(bad), "summarize the paper")
    assert result.answered and result.answer.startswith("In the paper's own words:")
    assert result.sources


def test_section_summary_uses_only_that_section():
    model = Model({"sentences": ["Each microphone recorded sound for three hours after sunrise."]})
    for question in ("summarize section 2", "Summarize the methods"):
        ask(model, question)
        assert "microphone recorded sound" in model.calls[-1][1]
        assert "Traffic noise" not in model.calls[-1][1]


def test_follow_ups_keep_the_topic_and_lists_are_lists():
    model = Model({"sentences": GOOD})
    history = [
        {"question": "Summarize the paper", "answer": " ".join(GOOD)},
        {"question": "make it shorter", "answer": GOOD[0]},
    ]
    result = ask(model, "as a list", history)
    assert result.answer == "\n".join(f"- {line}" for line in GOOD)
    assert "You answered" in model.calls[0][1]
    # A new question does not drag the old conversation along.
    reply = {"answered": True, "answer": "Two trained listeners measured the pitch of every song."}
    model = Model(reply)
    assert ask(model, "Who measured pitch?", history).sources[0].page_number == 2
    assert "You answered" not in model.calls[0][1]


def test_limitations_are_found_even_when_the_paper_uses_other_words():
    model = Model({"sentences": ["The recordings cannot show whether birds learn the higher pitch."]})
    result = ask(model, "What are the limitations?")
    assert "cannot show" in result.answer and result.sources[0].page_number == 2


def test_an_answer_from_the_models_own_memory_is_not_shown_as_the_papers():
    model = Model({"answered": True, "answer": "Paris is the French capital, a large metropolis on the Seine."})
    result = ask(model, "What is the capital of France?")
    assert (result.answered, result.answer, result.sources) == (False, NOT_FOUND, [])


def test_greetings_do_not_call_the_model():
    assert ask(Model(AssertionError("no call expected")), "Hello!").answered


def test_the_sentences_are_not_numbered_and_the_abstract_is_always_there():
    model = Model({"answered": True, "answer": "It helps people who plan quiet roads in large cities."})
    assert ask(model, "Who is this for?").answered  # shares no words with the paper
    prompt = model.calls[0][1]
    assert "- We measure how city birds" in prompt and "1. " not in prompt


def test_authors_come_from_the_title_page():
    model = Model({"answered": True, "answer": "Mona Adel and Omar Said"})
    result = ask(model, "Who wrote this paper?")
    assert result.answered and result.sources[0].page_number == 1
    assert "Mona Adel and Omar Said\n" in model.calls[0][1] and "city birds sing" not in model.calls[0][1]


def test_a_figure_is_explained_from_its_caption():
    passages = [*PASSAGES, {"page_number": 3, "source_id": "p3", "text": "FIG. 1: Song pitch near roads and in parks."}]
    model = Model({"answered": True, "answer": "It shows the song pitch near roads and in parks."})
    result = chat(ChatRequest(question="explain figure 1"), passages, model)
    assert result.answered and result.sources[0].page_number == 3


def test_wrong_numbers_are_not_repeated():
    result = ask(Model({"answered": True, "answer": "They recorded 900 birds."}), "How many birds were recorded?")
    assert not result.answered and "900" not in result.answer and result.sources


@pytest.mark.parametrize("question,expected", [
    ("summarize in a small paragraph", (3, False)), ("give me 4 bullet points", (4, True)),
    ("summarize in two sentences", (2, False)), ("a detailed summary", (10, False)), ("summarize", (5, False)),
])
def test_requested_length(question, expected):
    assert _shape(question) == expected


@pytest.fixture
def api(monkeypatch):
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: None
    monkeypatch.setattr(routes, "get_stored_paper", lambda db, paper_id: {"passages": PASSAGES})

    def send(model, **body):
        app.dependency_overrides[routes.get_chat_model] = lambda: model
        return TestClient(app).post(f"/papers/{uuid4()}/chat", json=body)

    return send


def test_endpoint(api, monkeypatch):
    model = Model({"sentences": GOOD})
    response = api(model, question="Summarize the paper")
    assert response.status_code == 200 and set(response.json()) == {"answered", "answer", "sources"}
    assert api(model, question="  ").status_code == 422
    assert api(model, question="x" * 2001).status_code == 422
    assert api(Model(LLMUnavailableError("secret")), question="Summarize it").status_code == 503
    response = api(Model({"wrong": 1}), question="Summarize it")
    assert response.status_code == 502 and "secret" not in response.text
    monkeypatch.setattr(routes, "get_stored_paper", lambda db, paper_id: None)
    assert api(model, question="Summarize it").status_code == 404

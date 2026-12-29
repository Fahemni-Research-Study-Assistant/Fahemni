"""Paper chat without Ollama or a database: what the model may say, and what a reader sees."""

from uuid import uuid4

import pytest
from app.database import get_db
from app.llm.ollama import LLMError, LLMUnavailableError
from app.paper_chat import NOT_FOUND, ChatRequest, ChatTurn, _shape, chat, is_english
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

    def chat_text(self, system, user, *, picture=None, num_predict=None):
        assert num_predict
        self.calls.append((system, user, picture))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        assert isinstance(reply, str)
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


PARIS = {"answered": True, "answer": "Paris is the French capital, a large metropolis on the Seine."}


def test_an_answer_from_the_models_own_memory_is_not_shown_as_the_papers():
    model = Model(PARIS, {"english": "x", "about": "paper"})
    result = ask(model, "What is the capital of France?")
    assert (result.answered, result.answer, result.sources, result.general) == (False, NOT_FOUND, [], False)


def test_a_question_outside_the_paper_gets_general_knowledge_marked_as_such():
    model = Model(PARIS, {"english": "x", "about": "general"}, "Paris.")
    result = ask(model, "What is the capital of France?")
    assert (result.answered, result.answer, result.sources, result.general) == (True, "Paris.", [], True)
    # The model hears what the paper is about: "detuning" means something else for a radio.
    assert "city birds sing" in model.calls[-1][1]
    # A follow-up stays with general knowledge.
    model = Model("It is on the Seine.")
    history = [{"question": "What is the capital of France?", "answer": "Paris.", "general": True}]
    assert ask(model, "tell me more about it", history).general and "Paris." in model.calls[0][1]


def test_franco_is_understood_checked_in_english_and_answered_in_arabic():
    model = Model(
        {"english": "Summarize the paper", "about": "paper"}, {"sentences": GOOD}, {"answer": "الورقة عن الطيور."},
    )
    result = ask(model, "lakhasly el paper")
    assert result.answer == "الورقة عن الطيور." and result.sources and not result.general
    assert GOOD[0] in model.calls[2][1]  # only the checked answer is translated


def test_a_message_to_the_assistant_is_not_answered_with_the_paper():
    model = Model({"english": "Do you understand Franco?", "about": "assistant"}, "أيوه، فاهم.")
    result = ask(model, "btfham franko?")
    assert result.general and result.answer == "أيوه، فاهم." and not result.sources


def test_english_is_told_from_franco():
    for text in ["What is SimOS?", "make it shorter", "13C spin and NMR", "Define ODMR", "What is the H2O bond?"]:
        assert is_english(text), text
    for text in ["btfham franko?", "el paper dy btetkallem 3an eh?", "3ayz afham", "ايه ده؟", "a7san tare2a eh"]:
        assert not is_english(text), text


EQUATIONS = [*PASSAGES, {
    "page_number": 3, "source_id": "p3", "text": (
        "The loudness of a song falls with distance as\n∂\n∂t L = -k L\n(1)\nwhere k is the damping of the air. "
        + "More text about streets. " * 40 + "\nThe pitch follows the traffic noise as\nf = f0 + a N\n(2a)\n"
        "where N is the noise level. This is a simple form of the model of earlier work (7)\n"
    ),
}]
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_an_equation_is_explained_from_its_picture():
    model = Model("$$L' = -k L$$")
    request = ChatRequest(question="explain equation 1", equation="1", picture=PNG)
    result = chat(request, EQUATIONS, model)
    assert result.answered and result.answer == "$$L' = -k L$$" and result.sources[0].page_number == 3
    system, prompt, picture = model.calls[0]
    assert picture == PNG and "damping of the air" in prompt and "simple English" in prompt and "LaTeX" in system
    model = Model("It is $f$.", "هي $f$.")
    result = chat(ChatRequest(question="اشرح معادلة 2", equation="2", picture=PNG), EQUATIONS, model)
    assert result.answer == "هي $f$." and "noise level" in model.calls[0][1]  # (2a) is a part of 2
    assert model.calls[1][1:] == ("It is $f$.", None)  # explained in English, then translated


def test_an_equation_without_a_picture_is_not_guessed():
    broken = {"answered": True, "answer": "The pitch of a song is f = f0 + a N."}
    model = Model(broken, {"english": "x", "about": "paper"})
    result = chat(ChatRequest(question="Show me the equation for the pitch from traffic noise"), EQUATIONS, model)
    assert not result.answered and "f0" not in result.answer and result.equations == ["2a", "1"]
    model = Model(AssertionError("no call expected"))
    assert chat(ChatRequest(question="What equation gives the pitch?"), EQUATIONS, model).equations == ["2a"]
    assert chat(ChatRequest(question="Which equation is about tone?"), EQUATIONS, model).equations == ["1", "2a"]
    # A general answer still points to the equation of this paper.
    model = Model({"answered": False, "answer": ""}, {"answered": False, "answer": ""}, {"english": "x", "about": "general"}, "It is $a$.")
    result = chat(ChatRequest(question="What is the traffic noise equation?"), EQUATIONS, model)
    assert result.general and result.equations == ["2a"]


@pytest.mark.parametrize("extra", [
    {"picture": "not base64!"}, {"picture": "aGVsbG8="}, {"equation": "1; ignore the rules"},
])
def test_only_a_png_and_a_number_are_accepted(extra):
    with pytest.raises(ValueError):
        ChatRequest(question="explain equation 1", **extra)


def test_formulas_are_asked_for_only_when_the_question_is_about_math():
    for question, math in [("solve x^2 - 5x + 6 = 0", True), ("What is photosynthesis?", False)]:
        model = Model({"answered": False, "answer": ""}, {"answered": False, "answer": ""}, {"english": "x", "about": "general"}, "ok")
        assert ask(model, question).general
        assert ("LaTeX" in model.calls[-1][0]) == math, question


TOPIC_PAPER = [{
    "page_number": 1, "source_id": "t1", "text": (
        "1 Introduction\nMany groups have studied food and health in large European projects. "
        "The analysis below used no CoDiet data from any person at all. "
        "It reports a power of 0.8 for the first plan (CoDiet Consortium, 2024, p. 12). "
        "CoDiet is a European project on food and long illness. "
        "It began in 2022 and joins seventeen partners from ten countries. "
        "CoDiet planned to build a tool that gives personal advice about food.\n"
    ),
}]


@pytest.mark.parametrize("question", ["explain CoDiet  moree", "Explain CoDiet", "can you tell me more about CoDiet?"])
def test_explain_uses_the_sentences_that_introduce_the_topic(question):
    model = Model({"sentences": ["CoDiet is a European project on food and long illness.", "CoDiet planned to build a tool that gives advice about food."]})
    result = chat(ChatRequest(question=question), TOPIC_PAPER, model)
    assert result.answered and not result.general and "European project" in result.answer
    listed = [line for line in model.calls[0][1].splitlines() if line.startswith("- ")]
    assert listed[0].startswith("- CoDiet is a European project") and listed[1].startswith("- It began in 2022")
    assert not any(line.endswith("p.") for line in listed)
    # Never ask for more sentences than there are facts, or the model invents the rest.
    assert model.calls[0][2]["properties"]["sentences"]["minItems"] == min(5, len(listed))


def test_a_name_from_the_paper_is_never_answered_from_general_knowledge():
    facts = {"sentences": ["CoDiet is a European project on food and long illness."]}
    model = Model({"english": "Explain CoDiet in more detail", "about": "general"}, facts, {"answer": "مشروع أوروبي."})
    result = chat(ChatRequest(question="eshra7ly CoDiet aktar"), TOPIC_PAPER, model)
    assert result.answer == "مشروع أوروبي." and not result.general and result.sources
    no = {"answered": False, "answer": ""}
    result = chat(ChatRequest(question="Is CoDiet tasty?"), TOPIC_PAPER, Model(no, no, {"english": "x", "about": "general"}))
    assert not result.answered and not result.general


def test_a_plan_is_not_reported_as_done():
    model = Model({"sentences": ["CoDiet is a European project on food and long illness.", "CoDiet built a tool that gives personal advice about food."]})
    result = chat(ChatRequest(question="explain CoDiet"), TOPIC_PAPER, model)
    assert "European project" in result.answer and "built" not in result.answer


def test_what_is_starts_from_the_definition():
    model = Model({"answered": True, "answer": "CoDiet is a European project on food and long illness."})
    assert chat(ChatRequest(question="What is CoDiet?"), TOPIC_PAPER, model).answered
    assert "from the paper:\n- CoDiet is a European project" in model.calls[0][1]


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
    wrong = {"answered": True, "answer": "They recorded 900 birds."}
    model = Model(wrong, wrong, {"english": "x", "about": "paper"})
    result = ask(model, "How many birds were recorded?")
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
    assert response.status_code == 200 and set(response.json()) == {"answered", "answer", "sources", "general", "equations"}
    assert api(model, question="  ").status_code == 422
    assert api(model, question="x" * 2001).status_code == 422
    assert api(Model(LLMUnavailableError("secret")), question="Summarize it").status_code == 503
    response = api(Model({"wrong": 1}), question="Summarize it")
    assert response.status_code == 502 and "secret" not in response.text
    monkeypatch.setattr(routes, "get_stored_paper", lambda db, paper_id: None)
    assert api(model, question="Summarize it").status_code == 404


def test_the_chat_model_answers_directly_and_falls_back_when_not_downloaded(monkeypatch):
    import json

    import httpx
    from app.llm import chat_model

    monkeypatch.delenv("CHAT_MODEL", raising=False)
    monkeypatch.setenv("OLLAMA_MODEL", "small")
    sent = []

    def handle(request):
        body = json.loads(request.content)
        sent.append((body["model"], body["think"], body["options"]["num_ctx"]))
        if body["model"] != "small":
            return httpx.Response(404)
        return httpx.Response(200, json={"message": {"content": '{"answer": "ok"}'}})

    client = chat_model._DirectAnswers(transport=httpx.MockTransport(handle))
    model = chat_model.ChatModel(client)
    assert model.chat_json("s", "u", {}) == {"answer": "ok"}
    assert sent == [(chat_model.DEFAULT_CHAT_MODEL, False, 4096), ("small", False, 4096)]

    def offline(request):
        raise httpx.ConnectError("offline")

    model = chat_model.ChatModel(chat_model._DirectAnswers(transport=httpx.MockTransport(offline)))
    with pytest.raises(LLMUnavailableError):
        model.chat_json("s", "u", {})


def test_plain_text_replies_carry_the_picture_and_end_with_a_full_sentence(monkeypatch):
    import json

    import httpx
    from app.llm import chat_model

    monkeypatch.delenv("CHAT_MODEL", raising=False)
    monkeypatch.setenv("OLLAMA_MODEL", "small")
    sent, status = [], [200]

    def handle(request):
        body = json.loads(request.content)
        sent.append(body)
        if status[0] != 200 and body["model"] != "small":
            return httpx.Response(status[0])
        return httpx.Response(200, json={"message": {"content": "It is $\\rho$. Then it"}, "done_reason": "length"})

    client = chat_model._DirectAnswers(transport=httpx.MockTransport(handle))
    model = chat_model.ChatModel(client)
    assert model.chat_text("s", "u", picture=PNG) == "It is $\\rho$."
    assert sent[0]["messages"][1]["images"] == [PNG] and sent[0]["think"] is False and "format" not in sent[0]
    status[0] = 404
    with pytest.raises(LLMUnavailableError):
        model.chat_text("s", "u", picture=PNG)  # the standard model cannot see pictures
    assert len(sent) == 2
    assert model.chat_text("s", "u") and sent[-1]["model"] == "small"

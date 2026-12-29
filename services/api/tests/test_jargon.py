"""Key terms and their explanations: deterministic tests with a prepared model."""

import pytest
from app.jargon import clean_term, explain_terms, find_terms, full_names, same_term
from app.llm.ollama import LLMError, LLMUnavailableError
from app.main import app
from app.models import Paper, Passage
from app.routers.paper_chat import get_chat_model
from app.study_models import JargonEntry

TEXT = (
    "Aligning Models with an Energy Score\nAbstract\n"
    "The energy score balances closeness to human answers with variety of the answers. "
    "We train with Group Relative Policy Optimization (GRPO) and compare it with supervised fine-tuning (SFT). "
    "The study uses proximal policy optimization (PPO) as an earlier method. "
    "GRPO updates the model after it compares a group of answers. GRPO needs no second model. GRPO is fast.\n"
)
PASSAGES = [{"passage_id": "11111111-1111-1111-1111-111111111111", "page_number": 1, "source_id": "p1", "text": TEXT}]
ENERGY = "Energy score is a measure that balances closeness to human answers with variety of the answers."


class Model:
    def __init__(self, terms=(), explanations=(), error=None):
        self.terms, self.explanations, self.error, self.calls = list(terms), list(explanations), error, []

    def chat_json(self, system, user, schema, *, num_predict):
        self.calls.append(user)
        if self.error:
            raise self.error
        if "terms" in schema["properties"]:
            return {"terms": self.terms}
        return {"explanations": [{"term": t, "definition": d} for t, d in self.explanations]}


def test_the_paper_gives_the_full_names():
    names = full_names(PASSAGES)
    assert names["GRPO"] == "Group Relative Policy Optimization"
    assert names["PPO"] == "proximal policy optimization"
    assert names["SFT"] == "supervised fine-tuning"
    assert full_names([{"text": "Low-Rank Adaptation (LoRA) helps - - (AB) and (2024)."}]) == {"LoRA": "Low-Rank Adaptation"}


def test_only_new_terms_of_the_paper_are_chosen():
    model = Model(["GRPO", "Group Relative Policy Optimization", "quantum foam", "energy scores", "Energy Score", "model", "SFT"])
    assert find_terms(PASSAGES, model, known=["sft"]) == ["GRPO", "energy scores"]
    assert "GRPO (Group Relative Policy Optimization)" in model.calls[0] and '"sft"' in model.calls[0]
    assert "Aligning Models" in model.calls[0]


def test_an_explanation_shows_where_it_comes_from():
    model = Model(explanations=[
        ("GRPO (Group Relative Policy Optimization)", "GRPO is a training recipe that rewards whichever reply beats its siblings."),
        ("energy score", ENERGY),
    ])
    energy, grpo = explain_terms(["energy score", "GRPO"], PASSAGES, model)
    assert energy.origin == "paper" and energy.quote in TEXT and energy.page_number == 1
    assert grpo.term == "GRPO" and grpo.origin == "additional_background" and grpo.quote in TEXT
    assert "full name: Group Relative Policy Optimization" in model.calls[0]


def test_invented_numbers_and_empty_explanations_are_left_out():
    model = Model(explanations=[("energy score", f"{ENERGY} It was invented in 1931.")])
    assert explain_terms(["energy score"], PASSAGES, model)[0].definition == ENERGY
    assert explain_terms(["energy score"], PASSAGES, Model(explanations=[("energy score", "")])) == []


def test_a_term_outside_the_paper_has_no_page():
    model = Model(explanations=[("overfitting", "Overfitting means learning the examples by heart. It is common above 90 percent.")])
    entry = explain_terms(["overfitting"], PASSAGES, model)[0]
    assert (entry.origin, entry.page_number, entry.quote) == ("additional_background", None, None)
    assert "90" in entry.definition and "from general knowledge" in model.calls[0]


def test_sentences_with_only_the_separate_words_are_not_used():
    model = Model(explanations=[("group answers", "Group answers are replies that several people agree on together.")])
    entry = explain_terms(["answers group"], PASSAGES, model)[0]
    assert entry.quote is None and "GRPO updates" not in model.calls[0]


def test_terms_selected_in_a_pdf_are_cleaned():
    assert clean_term(" “hyper-\nparameter  tuning”, ") == "hyperparameter tuning"
    assert same_term("Energy-Scores", "energy score") and not same_term("GRPO", "PPO")


@pytest.fixture
def paper(db):
    paper = Paper(filename="energy.pdf", page_count=1)
    db.add(paper)
    db.flush()
    db.add(Passage(paper_id=paper.paper_id, passage_number=1, page_number=1, source_id=f"{paper.paper_id}:p1", text=TEXT))
    db.commit()
    return paper


@pytest.fixture
def ask(client, paper):
    def post(model, body, paper_id=None):
        app.dependency_overrides[get_chat_model] = lambda: model
        return client.post(f"/papers/{paper_id or paper.paper_id}/jargon/generate", json=body)

    yield post
    app.dependency_overrides.pop(get_chat_model, None)


def test_found_terms_are_saved_once(ask, client, paper):
    model = Model(["energy score", "GRPO"], [("energy score", ENERGY), ("GRPO", "GRPO updates the model after it compares a group of answers.")])
    response = ask(model, {})
    assert response.status_code == 200 and [x["term"] for x in response.json()] == ["energy score", "GRPO"]
    saved = client.get(f"/papers/{paper.paper_id}/jargon").json()
    assert {x["term"] for x in saved} == {"energy score", "GRPO"}
    assert saved[0]["explanation_origin"] == "paper" and saved[0]["source_id"]
    # Again: nothing new, so nothing is explained or saved twice.
    assert ask(model, {}).json() == [] and len(client.get(f"/papers/{paper.paper_id}/jargon").json()) == 2


def test_a_saved_term_is_returned_without_the_model(ask, db, paper):
    assert ask(Model(explanations=[("energy score", ENERGY)]), {"term": "energy score"}).status_code == 200
    again = Model(error=AssertionError("no call expected"))
    assert ask(again, {"term": " Energy\nScores. "}).json()[0]["definition"] == ENERGY
    assert db.query(JargonEntry).filter_by(paper_id=paper.paper_id).count() == 1


@pytest.mark.parametrize("term", ["", "12.5 %", "one two three four five six seven eight nine", "x" * 101])
def test_only_a_short_term_is_accepted(ask, term):
    assert ask(Model(error=AssertionError("no call expected")), {"term": term}).status_code == 422


@pytest.mark.parametrize("error, status", [(LLMUnavailableError("off"), 503), (LLMError("broken"), 502)])
def test_model_problems_save_nothing(ask, db, paper, error, status):
    assert ask(Model(error=error), {"term": "GRPO"}).status_code == status
    assert ask(Model(explanations=[("GRPO", "")]), {"term": "GRPO"}).status_code == 502
    assert db.query(JargonEntry).filter_by(paper_id=paper.paper_id).count() == 0


def test_unknown_paper(ask):
    assert ask(Model(), {}, "00000000-0000-0000-0000-000000000000").status_code == 404

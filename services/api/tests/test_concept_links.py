"""Week 6 concept-map fixes (#28): the second question about links and the text check."""

import pytest
from app.concepts.builder import build_concept_graph
from app.concepts.links import LinkChecker
from app.concepts.prompt import LINKS_SYSTEM_PROMPT, ReplyFormatError, links_schema, parse_links
from app.llm.ollama import LLMError

TEXT = ("A derivative measures how fast a function changes. The gradient is the list of all "
        "partial derivatives. Gradient descent follows the gradient downhill. "
        "Overfitting means that a model remembers its training examples.")
PAPER = {"paper_id": "paper", "passages": [
    {"passage_id": "p1", "page_number": 1, "text": TEXT}]}
NAMES = ["Derivative", "Gradient", "Gradient descent", "Overfitting"]


class Model:
    """Answers the first question with `first` links and the second with `second`."""

    model_name = "fake"

    def __init__(self, second, first=()):
        self.second, self.first, self.calls = second, first, []

    def chat_json(self, system, user, schema):
        self.calls.append((system, user, schema))
        if system == LINKS_SYSTEM_PROMPT:
            if isinstance(self.second, Exception):
                raise self.second
            return self.second
        return {
            "concepts": [{
                "name": name, "explanation": f"{name} is an idea explained in this paper.",
                "explanation_origin": "paper", "importance": 3,
                "relevance": f"The paper depends on {name} throughout.",
                "evidence": [{"passage_id": "P1", "quote": "how fast a function changes"}],
            } for name in NAMES],
            "prerequisites": [{"prerequisite": a, "dependent": b} for a, b in self.first],
        }


def edges(graph):
    return {(e["prerequisite_id"], e["dependent_id"]) for e in graph["edges"]}


def test_second_question_adds_links():
    model = Model({"Derivative": [], "Gradient": ["Derivative"],
                   "Gradient descent": ["Gradient"], "Overfitting": []})
    graph = build_concept_graph(PAPER, model)
    assert edges(graph) == {("derivative", "gradient"), ("gradient", "gradient-descent")}
    assert graph["learning_order"].index("derivative") < graph["learning_order"].index("gradient")
    assert graph["warnings"] == []
    assert len(model.calls) == 2 and "- Gradient descent" in model.calls[1][1]


@pytest.mark.parametrize("failure", [LLMError("broken"), {}, "text", {"other": ["Gradient"]}])
def test_failed_second_question_keeps_the_first_links(failure):
    graph = build_concept_graph(PAPER, Model(failure, first=[("Derivative", "Gradient")]))
    assert edges(graph) == {("derivative", "gradient")}
    assert any("question about links" in w for w in graph["warnings"])


def test_backwards_link_is_turned_around():
    """Recorded error: 'gradient before derivative', although the paper says the opposite."""
    graph = build_concept_graph(PAPER, Model({"Derivative": ["Gradient"]}))
    assert edges(graph) == {("derivative", "gradient")}
    assert any("Turned around link 'Gradient' -> 'Derivative'" in w for w in graph["warnings"])


def test_link_the_paper_never_makes_is_dropped():
    graph = build_concept_graph(PAPER, Model({"Overfitting": ["Derivative"]}))
    assert edges(graph) == set()
    assert any("no sentence names both concepts" in w for w in graph["warnings"])


def test_second_answer_wins_over_an_opposite_first_answer():
    graph = build_concept_graph(PAPER, Model(
        {"Gradient": ["Derivative"]}, first=[("Gradient", "Derivative")]))
    assert edges(graph) == {("derivative", "gradient")}
    assert graph["warnings"] == []


def test_real_cycle_is_still_broken():
    text = "A derivative describes a gradient. A gradient holds each derivative. " + TEXT
    paper = {"paper_id": "paper", "passages": [
        {"passage_id": "p1", "page_number": 1, "text": text}]}
    graph = build_concept_graph(paper, Model(
        {"Derivative": ["Gradient"], "Gradient": ["Derivative"]}))
    assert len(graph["edges"]) == 1
    assert any("to break a cycle" in w for w in graph["warnings"])


def test_schema_only_allows_other_concepts_of_the_list():
    schema = links_schema(["A", "B"])
    assert schema["properties"]["A"]["items"]["enum"] == ["B"]
    assert schema["required"] == ["A", "B"]


def test_parse_links_ignores_unknown_names_and_self_links():
    links = parse_links({"A": ["B", "A", "X", 3], "B": "A", "X": ["A"]}, ["A", "B"])
    assert [(x.prerequisite, x.dependent) for x in links] == [("B", "A")]
    with pytest.raises(ReplyFormatError):
        parse_links({"concepts": []}, ["A", "B"])


def checker(text, *labels):
    return LinkChecker({label: label for label in labels}, [text])


def test_words_split_over_two_lines_and_plurals_match():
    c = checker("Gradient de-\nscent needs derivatives.", "gradient descent", "derivative")
    assert c.check(("derivative", "gradient descent")) == ("derivative", "gradient descent")


def test_short_form_counts_only_when_it_is_unambiguous():
    text = "Resistance limits the current."
    link = ("electric current", "resistance")
    assert checker(text, *link).check(link) == link
    assert checker(text, *link, "direct current").check(link) is None


def test_two_way_explanations_keep_the_models_direction():
    text = "A gene is a part of DNA. DNA is a molecule that holds each gene."
    assert checker(text, "gene", "DNA").check(("gene", "DNA")) == ("gene", "DNA")


# --- review of the pull request: explicit statements and negations ---------------

RIGHT = ("derivative", "gradient")  # the derivative comes first
WRONG = ("gradient", "derivative")


@pytest.mark.parametrize("text", [
    # the sentence starts with the prerequisite
    "Derivatives are required to compute gradients.",
    "Derivatives are needed for gradients.",
    "The derivative is a prerequisite for the gradient.",
    "Derivatives are the building blocks of gradients.",
    "Derivatives are used to define and compute gradients.",
    "The derivative is used by the gradient.",
    "Derivatives must be understood before gradients.",
    "Derivatives, which need limits, are required for gradients.",
    # the sentence starts with the dependent concept
    "Gradients require derivatives.",
    "The gradient depends on the derivative.",
    "The gradient is built from derivatives.",
    "Gradients cannot be computed without derivatives.",
    "The gradient is the list of all partial derivatives.",
    # neither of them comes first
    "To compute gradients, derivatives are required.",
    "A prerequisite for gradients is the derivative.",
    # a negation about something else
    "Gradients do not need labels but use derivatives.",
    "Gradients not only require derivatives, they also require limits.",
    "Gradients are not independent of derivatives.",
])
def test_direction_follows_the_statement(text):
    assert checker(text, *RIGHT).check(RIGHT) == RIGHT
    assert checker(text, *RIGHT).check(WRONG) == RIGHT


@pytest.mark.parametrize("text", [
    "Derivatives and gradients are unrelated.",
    "The gradient is unrelated to the derivative.",
    "Derivatives are not related to gradients.",
    "Gradients do not depend on derivatives.",
    "Gradients don't require derivatives.",
    "Derivatives are not required to compute gradients.",
    "The derivative is not a prerequisite for the gradient.",
    "Gradients are independent of derivatives.",
    "Derivatives and gradients are independent of each other.",
    "There is no relationship between derivatives and gradients.",
    "Derivatives have no connection to gradients.",
    "Derivatives have nothing to do with gradients.",
    "Gradients can be computed without derivatives.",
    "To compute gradients, derivatives are not required.",
])
def test_negated_relationship_is_not_a_link(text):
    assert checker(text, *RIGHT).check(RIGHT) is None
    assert checker(text, *RIGHT).check(WRONG) is None


def test_another_sentence_can_still_support_a_link():
    text = "Gradients do not need derivatives in this case. In general, gradients use derivatives."
    assert checker(text, *RIGHT).check(WRONG) == RIGHT


def test_statement_without_a_clear_direction_keeps_the_models_direction():
    text = "Derivatives appear next to gradients in this chapter."
    assert checker(text, *RIGHT).check(RIGHT) == RIGHT
    assert checker(text, *RIGHT).check(WRONG) == WRONG


def test_useful_tool_is_not_a_prerequisite():
    """From a tuning paper. The gradient comes first, although the sentence sounds opposite."""
    text = "Without backpropagation, computing the gradient would be far too slow."
    link = ("gradient", "backpropagation")
    assert checker(text, *link).check(link) == link


def test_negated_link_is_dropped_from_the_graph():
    paper = {"paper_id": "paper", "passages": [{
        "passage_id": "p1", "page_number": 1,
        "text": "It measures how fast a function changes. Overfitting is unrelated to the derivative."}]}
    graph = build_concept_graph(paper, Model({"Overfitting": ["Derivative"]}))
    assert edges(graph) == set()
    assert any("Dropped link 'Derivative' -> 'Overfitting'" in w for w in graph["warnings"])

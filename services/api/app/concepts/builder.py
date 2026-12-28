"""Turn a stored paper into a validated concept graph.

The model's reply is a draft. Quotes are matched against the whole paper
(see grounding.py) and replaced by the paper's own words. Anything that cannot
be traced back to the paper is discarded and reported in `warnings`:
- quotes not found in the text that was sent to the model
- concepts with an empty explanation or relevance, or otherwise invalid
- concepts left with no evidence
- prerequisite links to unknown concepts, and self-links
- links between concepts that no sentence names as related (see links.py)
- links dropped to break cycles
Links that contradict the paper's own explanation are turned around.
"""

import re
from typing import Protocol

from pydantic import ValidationError

from app.concepts.contract import Concept, ConceptGraph
from app.concepts.grounding import locate_quote
from app.concepts.links import LinkChecker
from app.concepts.ordering import learning_order, relevance_scores
from app.concepts.prompt import (
    LINKS_SYSTEM_PROMPT,
    REPLY_SCHEMA,
    SYSTEM_PROMPT,
    DraftPrerequisite,
    ReplyFormatError,
    build_links_prompt,
    build_user_prompt,
    links_schema,
    parse_links,
    parse_reply,
    prompt_char_budget,
)
from app.llm.ollama import LLMError

# Field names and instruction words small models sometimes return as "concepts".
INSTRUCTION_WORDS = {
    "concept", "concepts", "prerequisite", "prerequisites", "dependent", "dependents",
    "relevance", "importance", "evidence", "explanation", "quote", "passage",
}


class ExtractionError(RuntimeError):
    """No usable concept graph could be built."""


class JSONModel(Protocol):
    model_name: str

    def chat_json(self, system: str, user: str, schema: dict) -> dict: ...


# Passage labels and page references the model sometimes writes instead of text,
# e.g. "P1:1", "[P2]", "passage_id=P3 page=2", "page 4".
_REFERENCE = re.compile(
    r"\[?\s*(?:passage_id\s*=\s*)?\bP\d+(?:\s*[:.,-]\s*\d+)*\s*\]?"
    r"|\bpages?\s*=?\s*\d+",
    re.IGNORECASE,
)
MIN_TEXT_WORDS = 4


def _text_problem(text: str, name: str) -> str | None:
    """Why `text` is not a usable explanation/relevance sentence, or None if it is."""
    if not text.strip():
        return "empty"
    words = re.findall(r"[^\W\d_]+", _REFERENCE.sub(" ", text))
    if words and " ".join(words).casefold() == " ".join(name.split()).casefold():
        return "only repeats the concept name"
    if len(words) < MIN_TEXT_WORDS:
        if _REFERENCE.search(text):
            return "a passage reference, not a sentence"
        return f"too short (fewer than {MIN_TEXT_WORDS} words)"
    return None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "concept"


def _ask_links(names: list[str], paper_text: str, model: JSONModel,
               first: list[DraftPrerequisite], warnings: list[str]) -> list[DraftPrerequisite]:
    """Ask separately what each kept concept needs; add the links of the first reply.

    A failure here never costs the graph: the first reply's links are used alone.
    """
    if len(names) < 2:
        return first
    try:
        links = parse_links(model.chat_json(
            LINKS_SYSTEM_PROMPT, build_links_prompt(names, paper_text), links_schema(names)
        ), names)
    except (LLMError, ReplyFormatError):
        warnings.append("The question about links between concepts failed; "
                        "some links may be missing.")
        return first
    # The focused answer wins when the first reply says the opposite.
    said = {(x.prerequisite.casefold(), x.dependent.casefold()) for x in links}
    return links + [
        x for x in first
        if (x.dependent.strip().casefold(), x.prerequisite.strip().casefold()) not in said
    ]


def build_concept_graph(paper: dict, model: JSONModel) -> dict:
    paper_id = paper["paper_id"]
    passages = [p for p in paper["passages"] if p["text"].strip()]
    if not passages:
        raise ExtractionError("The paper has no extractable text.")

    budget = prompt_char_budget(getattr(model, "num_ctx", None))
    sent = build_user_prompt(passages, limit=budget)
    raw = model.chat_json(SYSTEM_PROMPT, sent.prompt, REPLY_SCHEMA)
    try:
        # Each concept and link is validated on its own: one malformed item is
        # dropped with a warning and never rejects the rest of the reply.
        draft_concepts, draft_links, reply_warnings = parse_reply(raw)
    except ReplyFormatError as exc:
        raise ExtractionError(str(exc)) from exc

    # Quotes are only checked against text the model actually received.
    by_label = {label.casefold(): p for label, p in sent.passages.items()}
    searchable = list(sent.passages.values())
    warnings: list[str] = list(reply_warnings)
    for page, kept, total in sent.truncated:
        warnings.append(
            f"Page {page} was cut to {kept} of {total} characters to fit the model context."
        )
    if sent.skipped:
        warnings.append(
            f"Only {len(sent.passages)} of {len(passages)} passages fit the model context; "
            f"{sent.skipped} were not sent."
        )

    concepts: list[dict] = []
    importance: dict[str, int] = {}
    id_by_name: dict[str, str] = {}

    for item in draft_concepts:
        name = item.name.strip()
        if not name or name.casefold() in id_by_name:
            continue
        if name.casefold() in INSTRUCTION_WORDS:
            warnings.append(f"Dropped concept '{name}': it is a word from the instructions.")
            continue
        problems = [
            f"{field} is {problem}"
            for field in ("explanation", "relevance")
            if (problem := _text_problem(getattr(item, field), name))
        ]
        if problems:
            warnings.append(f"Dropped concept '{name}': {'; '.join(problems)}.")
            continue

        evidence = []
        for ev in item.evidence:
            cited = by_label.get(ev.passage_id.strip().strip("[]").casefold())
            found = locate_quote(ev.quote, searchable, preferred=cited)
            if found is None:
                warnings.append(f"'{name}': quote not found in the paper.")
                continue
            passage, quote = found
            if any(e["passage_id"] == str(passage["passage_id"]) and e["quote"] == quote
                   for e in evidence):
                continue
            evidence.append({
                "paper_id": paper_id,
                "passage_id": str(passage["passage_id"]),
                "page": passage["page_number"],
                "quote": quote,
            })
        if not evidence:
            warnings.append(f"Dropped concept '{name}': no evidence found in the paper.")
            continue

        concept_id = base = _slug(name)
        suffix = 2
        while concept_id in importance:
            concept_id = f"{base}-{suffix}"
            suffix += 1
        candidate = {
            "concept_id": concept_id,
            "label": name,
            "explanation": item.explanation,
            "explanation_origin": item.explanation_origin,
            "relevance": item.relevance,
            "evidence": evidence,
        }
        try:
            # Same rules as the final graph; the real score is added later.
            Concept.model_validate({**candidate, "relevance_score": 0.0})
        except ValidationError:
            warnings.append(f"Dropped concept '{name}': it does not match the concept schema.")
            continue
        id_by_name[name.casefold()] = concept_id
        importance[concept_id] = item.importance
        concepts.append(candidate)

    if not concepts:
        raise ExtractionError("The model returned no concepts that are grounded in the paper.")

    draft_links = _ask_links([c["label"] for c in concepts], sent.prompt, model,
                             draft_links, warnings)
    checker = LinkChecker({c["concept_id"]: c["label"] for c in concepts},
                          [p["text"] for p in searchable])
    edges: list[tuple[str, str]] = []
    for link in draft_links:
        pair = (
            id_by_name.get(link.prerequisite.strip().casefold()),
            id_by_name.get(link.dependent.strip().casefold()),
        )
        if None in pair:
            warnings.append(f"Dropped link '{link.prerequisite}' -> '{link.dependent}': unknown concept.")
        elif pair[0] == pair[1]:
            warnings.append(f"Dropped self-link on '{link.dependent}'.")
        elif (checked := checker.check(pair)) is None:
            warnings.append(f"Dropped link '{link.prerequisite}' -> '{link.dependent}': "
                            "no sentence names both concepts as related.")
        else:
            if checked != pair:
                warnings.append(f"Turned around link '{link.prerequisite}' -> "
                                f"'{link.dependent}': the paper explains it the other way.")
            if checked not in edges:
                edges.append(checked)

    evidence_counts = {c["concept_id"]: len(c["evidence"]) for c in concepts}
    scores = relevance_scores(importance, evidence_counts, edges)
    order, dropped = learning_order([c["concept_id"] for c in concepts], edges, scores)
    for prerequisite, dependent in dropped:
        warnings.append(f"Dropped link '{prerequisite}' -> '{dependent}' to break a cycle.")
    for concept in concepts:
        concept["relevance_score"] = scores[concept["concept_id"]]

    try:
        graph = ConceptGraph.model_validate({
            "paper_id": paper_id,
            "model": model.model_name,
            "concepts": concepts,
            "edges": [
                {"prerequisite_id": p, "dependent_id": d}
                for p, d in edges
                if (p, d) not in dropped
            ],
            "learning_order": order,
            "warnings": list(dict.fromkeys(warnings)),  # same order, no repeats
        })
    except ValidationError as exc:
        # Safety net: each concept is already checked above, so this should not
        # happen, but a model reply must never turn into an HTTP 500.
        raise ExtractionError("The generated concept graph failed validation.") from exc
    return graph.model_dump(mode="json")

"""Turn a stored paper into a validated concept graph.

The model's reply is a draft. Quotes are matched against the whole paper
(see grounding.py) and replaced by the paper's own words. Anything that cannot
be traced back to the paper is discarded and reported in `warnings`:
- quotes not found anywhere in the paper
- concepts left with no evidence
- prerequisite links to unknown concepts, and self-links
- links dropped to break cycles
"""

import re
from typing import Protocol

from pydantic import ValidationError

from app.concepts.contract import ConceptGraph
from app.concepts.grounding import locate_quote
from app.concepts.ordering import learning_order, relevance_scores
from app.concepts.prompt import (
    REPLY_SCHEMA,
    SYSTEM_PROMPT,
    DraftReply,
    build_user_prompt,
    prompt_char_budget,
)


class ExtractionError(RuntimeError):
    """No usable concept graph could be built."""


class JSONModel(Protocol):
    model_name: str

    def chat_json(self, system: str, user: str, schema: dict) -> dict: ...


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "concept"


def build_concept_graph(paper: dict, model: JSONModel) -> dict:
    paper_id = paper["paper_id"]
    passages = [p for p in paper["passages"] if p["text"].strip()]
    if not passages:
        raise ExtractionError("The paper has no extractable text.")

    budget = prompt_char_budget(getattr(model, "num_ctx", None))
    user_prompt, included = build_user_prompt(passages, limit=budget)
    raw = model.chat_json(SYSTEM_PROMPT, user_prompt, REPLY_SCHEMA)
    try:
        draft = DraftReply.model_validate(raw)
    except ValidationError as exc:
        raise ExtractionError("The model reply did not match the expected format.") from exc

    by_label = {label.casefold(): p for label, p in included.items()}
    searchable = list(included.values())
    warnings: list[str] = []
    if len(included) < len(passages):
        warnings.append(f"Only the first {len(included)} of {len(passages)} passages were used.")

    concepts: list[dict] = []
    importance: dict[str, int] = {}
    id_by_name: dict[str, str] = {}

    for item in draft.concepts:
        name = item.name.strip()
        if not name or name.casefold() in id_by_name:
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
        id_by_name[name.casefold()] = concept_id
        importance[concept_id] = item.importance
        concepts.append({
            "concept_id": concept_id,
            "label": name,
            "explanation": item.explanation,
            "explanation_origin": item.explanation_origin,
            "relevance": item.relevance,
            "evidence": evidence,
        })

    if not concepts:
        raise ExtractionError("The model returned no concepts that are grounded in the paper.")

    edges: list[tuple[str, str]] = []
    for link in draft.prerequisites:
        pair = (
            id_by_name.get(link.prerequisite.strip().casefold()),
            id_by_name.get(link.dependent.strip().casefold()),
        )
        if None in pair:
            warnings.append(f"Dropped link '{link.prerequisite}' -> '{link.dependent}': unknown concept.")
        elif pair[0] == pair[1]:
            warnings.append(f"Dropped self-link on '{link.dependent}'.")
        elif pair not in edges:
            edges.append(pair)

    evidence_counts = {c["concept_id"]: len(c["evidence"]) for c in concepts}
    scores = relevance_scores(importance, evidence_counts, edges)
    order, dropped = learning_order([c["concept_id"] for c in concepts], edges, scores)
    for prerequisite, dependent in dropped:
        warnings.append(f"Dropped link '{prerequisite}' -> '{dependent}' to break a cycle.")
    for concept in concepts:
        concept["relevance_score"] = scores[concept["concept_id"]]

    graph = ConceptGraph.model_validate({
        "paper_id": paper_id,
        "model": model.model_name,
        "concepts": concepts,
        "edges": [
            {"prerequisite_id": p, "dependent_id": d} for p, d in edges if (p, d) not in dropped
        ],
        "learning_order": order,
        "warnings": warnings,
    })
    return graph.model_dump(mode="json")

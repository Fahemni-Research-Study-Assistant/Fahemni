"""Score a generated concept graph against a hand-labelled answer key (#18).

Answer key (`GoldGraph`, files in tests/fixtures/concept_eval/):
- concepts: `required` ones a good map must contain; optional ones are correct
  extras that are never counted as mistakes. `aliases` are other names for the
  same idea, used to match the model's labels.
- links: required prerequisite -> dependent links, each with the reason and a
  quote from the paper. `acceptable_links` are defensible alternatives (a teacher
  would not mark them wrong) that are not required.

Scoring:
- A predicted concept matches a gold concept by label, alias or ID, after
  ignoring case, hyphens and punctuation.
- A predicted link between two matched concepts is
    correct     a required link
    acceptable  an acceptable link, or implied by required links
                (A -> B -> C makes A -> C acceptable)
    reversed    the opposite direction of a correct or acceptable link
    wrong       anything else
    unscorable  one end matches no gold concept
- Precision counts correct and acceptable as right; recall counts required items
  only. Link `precision` leaves unscorable links out: how good are the links between
  known concepts? `overall_precision` counts them as not right, so links to unknown
  concepts cannot hide: how many of all predicted links are right? `reachable_recall` only counts required links whose two concepts were
  found, which separates "missed the concept" from "missed the link".
- An order violation is a required link whose dependent comes before its
  prerequisite in the predicted learning order.
"""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def normalize_label(text: str) -> str:
    """'Stochastic-Gradient Descent (SGD)' -> 'stochastic gradient descent sgd'."""
    return " ".join(re.sub(r"[^\w]+", " ", text.casefold().replace("_", " ")).split())


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GoldConcept(_Strict):
    id: Text
    label: Text
    aliases: list[Text] = Field(default_factory=list)
    required: bool = True
    page: Annotated[int, Field(ge=1)]
    evidence: Text  # a quote from the paper showing the concept is there


class GoldLink(_Strict):
    prerequisite: Text
    dependent: Text
    why: Text
    evidence: Text | None = None  # required for required links (checked below)


class GoldGraph(_Strict):
    schema_version: Literal["1.0"] = "1.0"
    paper: Text  # PDF file name in tests/fixtures
    title: Text
    labelled_by: Text
    labelled_on: Text
    concepts: list[GoldConcept] = Field(min_length=1)
    links: list[GoldLink] = Field(min_length=1)
    acceptable_links: list[GoldLink] = Field(default_factory=list)

    @model_validator(mode="after")
    def check(self):
        ids = [c.id for c in self.concepts]
        if len(ids) != len(set(ids)):
            raise ValueError("concept IDs must be unique")
        names: dict[str, str] = {}
        for concept in self.concepts:
            for name in {concept.label, concept.id, *concept.aliases}:
                key = normalize_label(name)
                if names.setdefault(key, concept.id) != concept.id:
                    raise ValueError(f"name '{name}' is used by two concepts")
        pairs = set()
        for link in [*self.links, *self.acceptable_links]:
            pair = (link.prerequisite, link.dependent)
            if link.prerequisite not in ids or link.dependent not in ids:
                raise ValueError(f"link {pair} uses an unknown concept")
            if link.prerequisite == link.dependent:
                raise ValueError(f"link {pair} links a concept to itself")
            if pair in pairs:
                raise ValueError(f"link {pair} is listed twice")
            pairs.add(pair)
        for link in self.links:
            if not link.evidence:
                raise ValueError("every required link needs evidence from the paper")
        required = {(l.prerequisite, l.dependent) for l in self.links}
        if _has_cycle(required):
            raise ValueError("required links form a cycle")
        return self

    def match_index(self) -> dict[str, str]:
        index = {}
        for concept in self.concepts:
            for name in (concept.label, concept.id, *concept.aliases):
                index[normalize_label(name)] = concept.id
        return index


def load_gold(path: Path) -> GoldGraph:
    return GoldGraph.model_validate_json(Path(path).read_text(encoding="utf-8"))


def _has_cycle(edges: set[tuple[str, str]]) -> bool:
    nodes = {n for edge in edges for n in edge}
    return any(n in _reachable(n, edges) for n in nodes)


def _reachable(start: str, edges: Iterable[tuple[str, str]]) -> set[str]:
    edges = list(edges)
    seen, todo = set(), [start]
    while todo:
        node = todo.pop()
        for a, b in edges:
            if a == node and b not in seen:
                seen.add(b)
                todo.append(b)
    return seen


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _f1(precision: float | None, recall: float | None) -> float | None:
    if not precision or not recall:
        return 0.0 if precision is not None and recall is not None else None
    return round(2 * precision * recall / (precision + recall), 3)


def evaluate(predicted: dict, gold: GoldGraph) -> dict:
    """Compare a ConceptGraph (API JSON, schema 1.0 or 1.1) with the answer key."""
    index = gold.match_index()
    required_ids = {c.id for c in gold.concepts if c.required}

    # --- concepts
    to_gold: dict[str, str] = {}  # predicted concept_id -> gold id
    matched, duplicates, unmatched = set(), [], []
    for concept in predicted.get("concepts", []):
        gold_id = index.get(normalize_label(concept["label"])) or \
            index.get(normalize_label(concept["concept_id"]))
        if gold_id is None:
            unmatched.append(concept["label"])
        elif gold_id in matched:
            duplicates.append(concept["label"])
        else:
            matched.add(gold_id)
            to_gold[concept["concept_id"]] = gold_id
    total_predicted = len(predicted.get("concepts", []))
    concept_precision = _ratio(len(matched), total_predicted)
    concept_recall = _ratio(len(matched & required_ids), len(required_ids))

    # --- links
    required = {(l.prerequisite, l.dependent) for l in gold.links}
    implied = {(a, b) for a in {x for x, _ in required} for b in _reachable(a, required)}
    acceptable = ({(l.prerequisite, l.dependent) for l in gold.acceptable_links} | implied) \
        - required
    right_way = required | acceptable
    found = {key: [] for key in ("correct", "acceptable", "reversed", "wrong", "unscorable")}
    seen_pairs = set()
    for edge in predicted.get("edges", []):
        pair = (to_gold.get(edge["prerequisite_id"]), to_gold.get(edge["dependent_id"]))
        if None in pair:
            ends = (edge["prerequisite_id"], edge["dependent_id"])
            if ends not in found["unscorable"]:  # repeats count once, as for other links
                found["unscorable"].append(ends)
            continue
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        if pair in required:
            found["correct"].append(pair)
        elif pair in acceptable:
            found["acceptable"].append(pair)
        elif pair[::-1] in right_way:
            found["reversed"].append(pair)
        else:
            found["wrong"].append(pair)
    scored = sum(len(found[k]) for k in ("correct", "acceptable", "reversed", "wrong"))
    link_precision = _ratio(len(found["correct"]) + len(found["acceptable"]), scored)
    link_overall = _ratio(len(found["correct"]) + len(found["acceptable"]),
                          scored + len(found["unscorable"]))
    link_recall = _ratio(len(found["correct"]), len(required))
    reachable = {pair for pair in required if set(pair) <= matched}
    missed = sorted(required - set(found["correct"]))

    # --- learning order
    gold_of = {to_gold[key]: i for i, key in enumerate(predicted.get("learning_order", []))
               if key in to_gold}
    violations = sorted((a, b) for a, b in required
                        if a in gold_of and b in gold_of and gold_of[a] > gold_of[b])

    return {
        "paper": gold.paper,
        "concepts": {
            "predicted": total_predicted,
            "required": len(required_ids),
            "matched_required": len(matched & required_ids),
            "matched_optional": len(matched - required_ids),
            "precision": concept_precision,
            "recall": concept_recall,
            "f1": _f1(concept_precision, concept_recall),
            "missed": sorted(required_ids - matched),
            "unmatched_predictions": unmatched,
            "duplicates": duplicates,
        },
        "links": {
            "predicted": len(predicted.get("edges", [])),
            "required": len(required),
            **{key: len(value) for key, value in found.items()},
            "precision": link_precision,
            "overall_precision": link_overall,
            "recall": link_recall,
            "f1": _f1(link_precision, link_recall),
            "overall_f1": _f1(link_overall, link_recall),
            "reachable_required": len(reachable),
            "reachable_recall": _ratio(len(reachable & set(found["correct"])), len(reachable)),
            "missed": [list(pair) for pair in missed],
            "reversed_links": [list(pair) for pair in found["reversed"]],
            "wrong_links": [list(pair) for pair in found["wrong"]],
            "unscorable_links": [list(pair) for pair in found["unscorable"]],
        },
        "order_violations": [list(pair) for pair in violations],
    }


def summarize(reports: list[dict]) -> dict:
    """Micro-averaged totals over several papers."""
    def total(section: str, key: str) -> int:
        return sum(r[section][key] for r in reports)

    concept_p = _ratio(total("concepts", "matched_required") + total("concepts", "matched_optional"),
                       total("concepts", "predicted"))
    concept_r = _ratio(total("concepts", "matched_required"), total("concepts", "required"))
    scored = sum(total("links", k) for k in ("correct", "acceptable", "reversed", "wrong"))
    right = total("links", "correct") + total("links", "acceptable")
    link_p = _ratio(right, scored)
    link_overall = _ratio(right, scored + total("links", "unscorable"))
    link_r = _ratio(total("links", "correct"), total("links", "required"))
    return {
        "papers": len(reports),
        "concept_precision": concept_p,
        "concept_recall": concept_r,
        "concept_f1": _f1(concept_p, concept_r),
        "link_precision": link_p,
        "link_overall_precision": link_overall,
        "link_recall": link_r,
        "link_f1": _f1(link_p, link_r),
        "link_overall_f1": _f1(link_overall, link_r),
        "order_violations": sum(len(r["order_violations"]) for r in reports),
    }

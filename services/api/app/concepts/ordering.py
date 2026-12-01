"""Relevance scoring and learning order. Plain Python: no model or database.

An edge is a (prerequisite_id, dependent_id) pair.
"""

Edge = tuple[str, str]

IMPORTANCE_WEIGHT = 0.6
EVIDENCE_WEIGHT = 0.25
DEPENDENTS_WEIGHT = 0.15
EVIDENCE_CAP = 3


def relevance_scores(
    importance: dict[str, int],
    evidence_counts: dict[str, int],
    edges: list[Edge],
) -> dict[str, float]:
    """Score each concept from 0 to 1.

    - importance: the model's 1-5 rating of how central the concept is
    - evidence: how many grounded quotes support it (capped at EVIDENCE_CAP)
    - dependents: how many other concepts need it first
    """
    dependents = {key: 0 for key in importance}
    for prerequisite, _ in edges:
        if prerequisite in dependents:
            dependents[prerequisite] += 1
    most = max(dependents.values(), default=0)

    scores = {}
    for key, rating in importance.items():
        rating = min(max(rating, 1), 5)
        evidence = min(evidence_counts.get(key, 0), EVIDENCE_CAP) / EVIDENCE_CAP
        reach = dependents[key] / most if most else 0.0
        scores[key] = round(
            IMPORTANCE_WEIGHT * (rating - 1) / 4
            + EVIDENCE_WEIGHT * evidence
            + DEPENDENTS_WEIGHT * reach,
            3,
        )
    return scores


def learning_order(
    concept_ids: list[str],
    edges: list[Edge],
    scores: dict[str, float],
) -> tuple[list[str], list[Edge]]:
    """Order concepts so every prerequisite comes before the concepts that need it.

    Returns (order, dropped_edges). If the edges contain a cycle (A needs B and
    B needs A), the concept with the fewest unmet prerequisites is released and
    those edges are dropped, so the result is always a valid order.
    Among ready concepts: the one that unlocks the most others goes first,
    then the more relevant one, then the original order.
    """
    position = {key: i for i, key in enumerate(concept_ids)}
    active = {e for e in edges if e[0] in position and e[1] in position}
    remaining = set(concept_ids)
    order: list[str] = []
    dropped: list[Edge] = []

    while remaining:
        blockers = {
            key: sorted(e for e in active if e[1] == key and e[0] in remaining)
            for key in remaining
        }
        ready = [key for key in remaining if not blockers[key]]
        if not ready:
            stuck = min(remaining, key=lambda k: (len(blockers[k]), -scores.get(k, 0.0), position[k]))
            for edge in blockers[stuck]:
                active.discard(edge)
                dropped.append(edge)
            ready = [stuck]

        def unlocks(key: str) -> int:
            return sum(1 for e in active if e[0] == key and e[1] in remaining)

        chosen = min(ready, key=lambda k: (-unlocks(k), -scores.get(k, 0.0), position[k]))
        order.append(chosen)
        remaining.remove(chosen)

    return order, dropped

"""Ordering and scoring: plain Python, no model or database."""

from app.concepts.ordering import learning_order, relevance_scores


def test_prerequisites_come_first():
    ids = ["attention", "vectors", "dot-product"]
    edges = [("vectors", "dot-product"), ("dot-product", "attention")]
    assert learning_order(ids, edges, {}) == (["vectors", "dot-product", "attention"], [])


def test_ready_concepts_prefer_unlocks_then_relevance():
    order, _ = learning_order(["a", "b", "c", "d"], [("b", "c"), ("b", "d")], {"a": 0.9})
    assert order[0] == "b"  # unlocks two concepts
    order, _ = learning_order(["x", "y"], [], {"x": 0.2, "y": 0.8})
    assert order == ["y", "x"]


def test_cycle_is_broken():
    ids = ["a", "b", "c"]
    edges = [("a", "b"), ("b", "c"), ("c", "a")]
    order, dropped = learning_order(ids, edges, {"a": 0.9, "b": 0.5, "c": 0.1})
    assert len(dropped) == 1
    position = {key: i for i, key in enumerate(order)}
    assert sorted(order) == ids
    assert all(position[p] < position[d] for p, d in edges if (p, d) not in dropped)


def test_relevance_scores():
    scores = relevance_scores(
        {"core": 5, "minor": 1, "odd": 9},
        {"core": 4, "minor": 1, "odd": 0},
        [("core", "minor")],
    )
    assert scores["core"] == 1.0
    assert scores["core"] > scores["minor"]
    assert scores["odd"] == 0.6  # importance clamped to 5; no evidence or dependents
    assert all(0 <= value <= 1 for value in scores.values())

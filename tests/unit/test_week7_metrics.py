from app.rag.week7_metrics import citation_metrics, coverage, matches, retrieval_metrics


def test_phrase_boundary():
    assert matches('120 samples', '120')
    assert not matches('1200 samples', '120')


def test_retrieval():
    assert retrieval_metrics(['x', 'a', 'b'], ['a', 'c']) == {
        'hit': 1, 'recall': 0.5, 'mrr': 0.5}
    assert retrieval_metrics(['x'], ['a']) == {'hit': 0, 'recall': 0, 'mrr': 0}
    assert retrieval_metrics(['x'], []) is None


def test_coverage():
    assert coverage('Ten samples', [['ten', '10'], ['baseline']]) == 0.5


def test_citations():
    assert citation_metrics(['a', 'a', 'x'], ['a', 'b']) == {'precision': 0.5, 'recall': 0.5}
    assert citation_metrics([], ['a']) == {'precision': 0, 'recall': 0}

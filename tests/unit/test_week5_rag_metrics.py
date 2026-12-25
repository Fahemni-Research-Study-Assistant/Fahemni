from dataclasses import dataclass

from app.rag.week5_metrics import BM25Retriever, answer_metrics, retrieval_metrics


@dataclass
class Passage:
    paper_id: str
    passage_id: str
    text: str


def test_bm25_scope_and_rank():
    r = BM25Retriever()
    r.build_index([Passage('a', '1', 'ATP energy'), Passage('a', '2', 'DNA'),
                   Passage('b', '3', 'ATP ATP ATP')])
    assert [x['passage_id'] for x in r.search('ATP', paper_id='a')] == ['1', '2']
    assert r.search('ATP', paper_id='missing') == []


def test_recall_deduplicates_and_excludes_unanswerable():
    assert retrieval_metrics(['a', 'a'], ['a', 'b']) == {'hit_at_5': 1, 'recall_at_5': .5}
    assert retrieval_metrics([], []) is None


def test_answer_and_source_metrics():
    m = answer_metrics('ATP energy', ['a', 'foreign'], ['a'], ['a'], ['ATP'], False)
    assert m['answer_match'] == 1
    assert m['citation_validity'] == m['citation_precision'] == .5
    assert m['citation_recall'] == 1


def test_abstention():
    assert answer_metrics('', [], [], [], [], True)['answer_match'] == 1
    assert answer_metrics('', [], [], ['a'], ['ATP'], True)['answer_match'] == 0


def test_bm25_scores_fit_production_contract():
    from app.rag.rag_schemas import RetrievedPassage

    r = BM25Retriever()
    r.build_index([Passage('a', '1', 'rare words here'), Passage('a', '2', 'other')])
    result = r.search('rare words here')[0]
    assert RetrievedPassage.model_validate(result).passage_id == '1'
    assert 0 < result['score'] < 1


def test_missing_citations_penalized():
    m = answer_metrics('ATP', [], ['a'], ['a'], ['ATP'], False)
    assert m['citation_validity'] == m['citation_precision'] == m['citation_recall'] == 0


def test_lexical_match_respects_word_boundaries():
    assert answer_metrics('proteins', [], [], ['a'], ['protein'], False)['answer_match'] == 0

import pytest
from app.extraction.builder import ExtractionError, build_extraction
from app.extraction.evidence import select_evidence

FIELDS = [{'field_id': 'accuracy', 'description': 'Reported accuracy'},
          {'field_id': 'dataset', 'description': 'Evaluation dataset'}]


def paper(pid='a', value='91.2%'):
    return {'paper_id': pid, 'passages': [
        {'passage_id': pid+'-intro', 'page_number': 1, 'text': 'Introduction. '*1000},
        {'passage_id': pid+'-result', 'page_number': 2,
         'text': f'Model Alpha achieved {value} accuracy on Dataset X.'}]}


class Retriever:
    def __init__(self):
        self.builds = 0
        self.queries = []

    def build_index(self, passages):
        self.builds += 1
        self.passages = passages

    def search(self, query, top_k, paper_id):
        self.queries.append(query)
        assert all(p.paper_id == paper_id for p in self.passages)
        p = self.passages[-1]
        return [{'paper_id': p.paper_id, 'passage_id': p.passage_id}]


class Model:
    model_name = 'fake'
    num_ctx = 4096

    def chat_json(self, system, user, schema):
        self.system, self.user = system, user
        return {'paper': {'accuracy': {'status': 'reported', 'value': '91.2%',
                'evidence': [{'passage_id': 'P1', 'quote':
                              'Model Alpha achieved 91.2% accuracy on Dataset X.'}]},
                'dataset': {'status': 'not_reported'}}, 'experiments': []}


def test_late_evidence_and_single_index():
    r = Retriever()
    result = select_evidence(paper(), FIELDS, 3000, retriever_factory=lambda: r)
    assert r.builds == 1 and len(r.queries) == 2
    assert len(result.passages) == 1
    assert result.passages[0]['passage_id'] == 'a-result'


def test_builder_grounding_and_partial_absence():
    m = Model()
    result, warnings = build_extraction(paper(), FIELDS, m, retriever_factory=Retriever)
    assert result['prompt_version'] == 'extraction-v5-evidence'
    assert result['fields'][0]['evidence'][0]['passage_id'] == 'a-result'
    assert result['fields'][0]['status'] == 'reported'
    assert result['fields'][1]['status'] == 'needs_review'
    assert warnings and '91.2%' in m.user


def test_two_papers_do_not_share_evidence():
    result, _ = build_extraction(paper('b', '82.0%'), FIELDS, Model(),
                                 retriever_factory=Retriever)
    assert result['fields'][0]['status'] == 'needs_review'
    assert all(e['paper_id'] == 'b' and '91.2%' not in e['quote']
               for e in result['fields'][0]['evidence'])


def test_foreign_input_rejected():
    p = paper()
    p['passages'][0]['paper_id'] = 'b'
    with pytest.raises(ExtractionError, match='Foreign'):
        build_extraction(p, FIELDS, Model(), retriever_factory=Retriever)


def test_foreign_hit_rejected():
    class Foreign(Retriever):
        def search(self, *args, **kwargs):
            return [{'paper_id': 'b', 'passage_id': '0'}]
    with pytest.raises(ValueError, match='Foreign'):
        select_evidence(paper(), FIELDS, 3000, retriever_factory=Foreign)


def test_short_paper_skips_embeddings():
    p = paper()
    p['passages'] = p['passages'][1:]
    def fail():
        pytest.fail('Unnecessary embedding model load')
    assert not select_evidence(p, FIELDS, 3000, retriever_factory=fail).partial


def test_baseline_and_prompt_comparison():
    m = Model()
    baseline, _ = build_extraction(paper(), FIELDS, m, evidence_mode='baseline',
                                   prompt_variant='baseline')
    assert baseline['fields'][0]['status'] == 'needs_review'
    assert '91.2%' not in m.user
    result, _ = build_extraction(paper(), FIELDS, m, prompt_variant='baseline',
                                 retriever_factory=Retriever)
    assert result['prompt_version'] == 'extraction-v5'
    assert result['fields'][0]['status'] == 'reported'


def test_partial_not_applicable_requires_review():
    class Missing(Model):
        def chat_json(self, system, user, schema):
            return {'paper': {'dataset': {'status': 'not_applicable', 'reason': 'Unknown'}},
                    'experiments': []}
    result, _ = build_extraction(paper(), FIELDS, Missing(), retriever_factory=Retriever)
    assert all(f['status'] == 'needs_review' for f in result['fields'])


def test_small_budget_fallback():
    p = paper()
    p['passages'][-1]['text'] = 'Accuracy 91.2%. ' * 80
    result = select_evidence(p, FIELDS, 300, retriever_factory=Retriever)
    assert result.partial and result.passages
    assert len(result.passages[0]['text']) < 300


def test_same_words_different_order_retained():
    class All(Retriever):
        def search(self, query, top_k, paper_id):
            return [{'paper_id': paper_id, 'passage_id': p.passage_id}
                    for p in self.passages]
    p = paper()
    p['passages'][0]['text'] = ('Alpha beats Beta. ' * 60 + 'Beta beats Alpha. ' * 60)
    result = select_evidence(p, FIELDS, 1800, retriever_factory=All, top_k=10)
    assert result.passages
    assert any('Alpha beats Beta' in x['text'] for x in result.passages)


@pytest.mark.parametrize('value', ['91.2%', '-91.2%', '1,234.56', '1.2e-5', '91.2 %', '91.2\n%', '91.2\r\n%'])
@pytest.mark.parametrize('boundary', [850, 1000])
def test_numeric_chunk_boundaries(value, boundary):
    from app.extraction.evidence import _windows

    for offset in range(1, len(value)):
        prefix = 'x ' * 600
        prefix = prefix[:boundary - offset - 1] + ' '
        text = prefix + value + ' accuracy ' + 'x ' * 1000
        chunks = list(_windows(text))
        for chunk in chunks:
            # Every window intersecting the value must contain it in full.
            assert not chunk.startswith(value[offset:] + ' accuracy')
            assert not chunk.endswith(' ' + value[:offset])
        assert any(value in chunk for chunk in chunks)


def test_numeric_suffix_is_not_reported():
    class Wrong(Model):
        def chat_json(self, system, user, schema):
            return {'paper': {'accuracy': {'status': 'reported', 'value': '1.2%',
                    'evidence': [{'passage_id': 'P1', 'quote': '1.2% accuracy on Dataset X.'}]}},
                    'experiments': []}

    result, _ = build_extraction(paper(), FIELDS, Wrong(), retriever_factory=Retriever)
    assert result['fields'][0]['status'] == 'needs_review'


def test_full_quote_cannot_support_numeric_suffix():
    from app.extraction.builder import value_in_quotes

    assert not value_in_quotes('1.2%', ['Model achieved 91.2% accuracy.'])
    assert value_in_quotes('91.2%', ['Model achieved 91.2% accuracy.'])


def test_retrieval_budget_fallback_preserves_numeric_value(monkeypatch):
    from app.extraction import evidence

    # Force a budget cut inside a long numeric token, even without a nearby space.
    monkeypatch.setattr(evidence, 'CHUNK_SIZE', 1000)
    p = paper()
    p['passages'] = [{'passage_id': 'a-result', 'page_number': 2,
                      'text': 'Accuracy ' + '9' * 400 + '.2% ' + 'text ' * 500}]
    class First(Retriever):
        def search(self, query, top_k, paper_id):
            return [{'paper_id': paper_id, 'passage_id': self.passages[0].passage_id}]

    result = select_evidence(p, FIELDS, 300, retriever_factory=First)
    assert result.passages[0]['text'].strip() == 'Accuracy'


@pytest.mark.parametrize('separator', [' ', '\n', '\r\n', '\t', '\u00a0'])
def test_percentage_spacing_equivalence(separator):
    from app.extraction.builder import value_in_quotes

    spaced = f'91.2{separator}%'
    assert value_in_quotes('91.2%', [f'Accuracy was {spaced}.'])
    assert value_in_quotes(spaced, ['Accuracy was 91.2%.'])
    assert not value_in_quotes('1.2%', [f'Accuracy was {spaced}.'])
    assert not value_in_quotes('91.2%', ['Accuracy was 91.2.'])
    assert not value_in_quotes('91.2', [f'Accuracy was {spaced}.'])


@pytest.mark.parametrize('separator', [' ', '\n', '\r\n'])
def test_percentage_budget_cut_preserves_unit(separator):
    from app.concepts.prompt import build_user_prompt

    class First(Retriever):
        def search(self, query, top_k, paper_id):
            return [{'paper_id': paper_id, 'passage_id': self.passages[0].passage_id}]

    prefix = 'word ' * 50 + 'Accuracy '
    value = f'91.2{separator}%'
    p = paper()
    p['passages'] = [{'passage_id': 'a-result', 'page_number': 2,
                      'text': prefix + value + ' text' * 500}]
    header = len('[passage_id=P1 page=2]\n')
    for offset in range(1, len(value)):
        budget = header + len(prefix) + offset
        result = select_evidence(p, FIELDS, budget, retriever_factory=First)
        assert result.partial
        assert result.passages[0]['text'].strip() == prefix.strip()
        packed = build_user_prompt(result.passages, limit=budget)
        assert not packed.truncated and not packed.skipped
        assert len(packed.prompt.removeprefix("Passages:\n\n")) <= budget
    result = select_evidence(p, FIELDS, header + len(prefix + value) + 6,
                             retriever_factory=First)
    assert value in result.passages[0]['text']

"""Live, paired synthetic extraction comparison. Run from repository root."""
import argparse
import json
import sys
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'services/api'))

from app.extraction.builder import build_extraction
from app.llm.ollama import OllamaClient


def fixture(i, accuracy):
    pid = str(uuid5(NAMESPACE_URL, f'fahemni-week3-paper-{i}'))
    return {'paper_id': pid, 'passages': [
        {'passage_id': str(uuid5(NAMESPACE_URL, pid+'intro')), 'page_number': 1,
         'text': 'This study investigates classification methodology. '*350},
        {'passage_id': str(uuid5(NAMESPACE_URL, pid+'result')), 'page_number': 2,
         'text': f'Model Alpha achieved {accuracy} accuracy on Dataset X.'}]}


def expanded_fixtures():
    specs = [('91.2%', 'Dataset X'), ('82.0%', 'Dataset Y'),
             ('94.6%', 'CIFAR-10'), ('88.3%', 'ImageNet'),
             ('76.4%', 'Dataset Z'), (None, 'Dataset W')]
    for i, (accuracy, dataset) in enumerate(specs):
        paper = fixture(i, accuracy)
        paper['passages'][0]['text'] += ' The study used 120 samples in a pilot.'
        paper['passages'][1]['text'] = (
            f'Model {i+1} achieved {accuracy} accuracy on {dataset}.' if accuracy else
            f'Model {i+1} was evaluated on {dataset}. No accuracy value is provided here.'
        )
        yield paper, [('accuracy', accuracy), ('dataset', dataset)]


def score_case(paper, expected, answers):
    sources = {p['passage_id']: p for p in paper['passages']}

    def valid(e):
        source = sources.get(e['passage_id'])
        return (e['paper_id'] == paper['paper_id'] and source is not None
                and e['page'] == source['page_number'] and bool(e['quote'])
                and e['quote'] in source['text'])

    correct = 0
    for field, value in expected:
        matches = [f for f in answers if f['field_id'].split('.')[-1] == field]
        if value is None:
            correct += bool(matches) and all(f['status'] in {'needs_review', 'not_reported'}
                                             for f in matches)
        else:
            correct += any(f['status'] == 'reported' and f.get('value') == value
                           and f['evidence'] and all(valid(e) for e in f['evidence'])
                           and any(value in e['quote'] for e in f['evidence']) for f in matches)
    foreign = sum(e['paper_id'] != paper['paper_id'] or e['passage_id'] not in sources
                  for f in answers for e in f['evidence'])
    invalid = sum(not valid(e) for f in answers for e in f['evidence'])
    return correct, foreign, invalid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='ai-models/inference/results/week3.json')
    parser.add_argument('--tracking-uri', default='sqlite:///mlruns/mlflow.db')
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    import mlflow
    mlflow.set_tracking_uri(args.tracking_uri)
    mlflow.set_experiment('fahemni-week3-extraction')
    model = OllamaClient(num_ctx=4096)
    fields = [{'field_id': 'accuracy', 'description': 'Reported classification accuracy'},
              {'field_id': 'dataset', 'description': 'Evaluation dataset'}]
    from app.extraction.evidence import _new_retriever
    _new_retriever()  # exclude initial embedding load from timed cases
    model.chat_json("Return JSON.", "Return an empty object.", {"type": "object"})
    results = []
    for mode, prompt in [('baseline', 'baseline'), ('retrieval', 'baseline'),
                         ('retrieval', 'grounded')]:
        cases = []
        with mlflow.start_run(run_name=f'{mode}-{prompt}'):
            mlflow.log_params({'evidence_mode': mode, 'prompt_variant': prompt,
                               'model': model.model_name, 'num_ctx': model.num_ctx,
                               'temperature': 0, 'embedding_model': 'BAAI/bge-small-en-v1.5',
                               'top_k': 3, 'chunk_size': 1000, 'overlap': 150,
                               'dataset': 'synthetic_week3_v2', 'repeats': args.repeats})
            for paper, expected in list(expanded_fixtures()) * args.repeats:
                start = perf_counter()
                try:
                    result, warnings = build_extraction(paper, fields, model,
                        evidence_mode=mode, prompt_variant=prompt)
                    answers = result['fields']
                    correct, foreign, invalid = score_case(paper, expected, answers)
                    case = {'correct_fields': correct, 'foreign_citations': foreign,
                            'invalid_citations': invalid, 'completed': 1, 'result': result, 'warnings': warnings}
                except Exception as exc:  # noqa: BLE001 - record failed evaluation cases
                    case = {'correct_fields': 0, 'foreign_citations': 0, 'completed': 0,
                            'error': type(exc).__name__}
                case['seconds'] = perf_counter()-start
                cases.append(case)
            metrics = {'expected_field_rate': sum(c['correct_fields'] for c in cases)/(2*len(cases)),
                       'completed_rate': sum(c['completed'] for c in cases)/len(cases),
                       'foreign_citations': sum(c['foreign_citations'] for c in cases),
                       'mean_latency_seconds': sum(c['seconds'] for c in cases)/len(cases),
                       'median_latency_seconds': median(c['seconds'] for c in cases),
                       'invalid_citations': sum(c.get('invalid_citations', 0) for c in cases)}
            mlflow.log_metrics(metrics)
            mlflow.log_dict(cases, 'evaluation/cases.json')
            results.append({'mode': mode, 'prompt': prompt, 'metrics': metrics, 'cases': cases})
            print(mode, prompt, metrics)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding='utf-8')
    if any(r['metrics']['completed_rate'] != 1 for r in results):
        raise SystemExit('Some evaluation calls failed; inspect the artifact.')


if __name__ == '__main__':
    main()

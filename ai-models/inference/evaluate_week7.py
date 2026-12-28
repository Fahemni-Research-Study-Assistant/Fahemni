"""Evaluate frozen production RAG on a pre-registered local ten-PDF dataset."""
import argparse
import hashlib
import inspect
import json
import os
import platform
import sys
import time
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'services/api'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    from app.rag.week6_review import (
        FROZEN_ENV,
        check_citations,
        read_manifest,
        verify_freeze,
        verify_identities,
        verify_retrieval,
    )
    from app.rag.week7_metrics import (
        citation_metrics,
        coverage,
        retrieval_metrics,
        verify_manifest_fingerprint,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    manifest_bytes = args.dataset.read_bytes()
    manifest_sha256 = verify_manifest_fingerprint(manifest_bytes)
    print(f"Verified normalized manifest SHA-256: {manifest_sha256}")
    freeze = read_manifest(ROOT)
    verify_freeze(ROOT, freeze)
    for key, value in FROZEN_ENV.items():
        if os.environ.get(key, value) != value:
            raise ValueError(f'Unexpected setting: {key}')
        os.environ[key] = value
    import pymupdf
    from app.rag.passage_preparation import prepare_passages
    from app.rag.week7_metrics import normalize

    manifest = json.loads(manifest_bytes.decode('utf-8-sig'))
    papers = manifest['papers']
    if len(papers) != 10 or len({p['id'] for p in papers}) != 10:
        raise ValueError('Require ten distinct paper IDs')
    if len({p['sha256'] for p in papers}) != 10:
        raise ValueError('Duplicate PDFs')
    prepared = []
    for p in papers:
        if not p['heldout_confirmed'] or not p['source_url'] or not p['license']:
            raise ValueError('Missing held-out or provenance declaration')
        pdf = args.dataset.parent / p['file']
        if digest(pdf) != p['sha256']:
            raise ValueError('PDF hash mismatch')
        with pymupdf.open(pdf) as doc:
            pages = [{'passage_id': f'p{i}', 'page_number': i,
                      'source_id': f"{p['id']}:p{i}", 'text': page.get_text()}
                     for i, page in enumerate(doc, 1)]
        paper = {'paper_id': p['id'], 'passages': pages}
        chunks = prepare_passages(paper)
        questions = p['questions']
        if len(questions) != 5 or sum(q['answerable'] is True for q in questions) != 4:
            raise ValueError('Require four answerable and one unknown question')
        if len({q['question'] for q in questions}) != 5:
            raise ValueError('Duplicate questions')
        for q in questions:
            if not q['question'].strip():
                raise ValueError('Blank question')
            q['gold'] = []
            if q['answerable']:
                if not q['answer_points'] or not q['evidence']:
                    raise ValueError('Missing answer references')
                for e in q['evidence']:
                    quote = normalize(e['quote'])
                    ids = [c.passage_id for c in chunks if c.page_number == e['page']
                           and quote and quote in normalize(c.text)]
                    if not ids:
                        raise ValueError(f"Evidence not found in chunk: {p['id']}")
                    q['gold'].extend(ids)
            elif q['answer_points'] or q['evidence']:
                raise ValueError('Unknown question must have empty references')
        if len(p['summary_points']) < 3:
            raise ValueError('Require at least three summary reference points')
        prepared.append((p, paper))
    print('Dataset and frozen sources validated')
    if args.validate_only:
        return
    import mlflow
    from app.llm.ollama import OllamaClient
    from app.rag.generation import RAGGenerator, StructuredRAGGenerator
    from app.rag.pipeline import INSUFFICIENT_EVIDENCE, RAGPipeline
    from app.rag.rag_schemas import RetrievedPassage
    from app.rag.retrieval_prototype import MODEL_NAME, SemanticRetriever
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    client = OllamaClient()
    report = {'dataset_sha256': manifest_sha256,
              'dataset_raw_sha256': hashlib.sha256(manifest_bytes).hexdigest(),
              'dataset_fingerprint_scheme': 'sha256-lf-v1', 'freeze': freeze,
              'platform': platform.platform(), 'qa': [], 'summaries': [],
              'manual_semantic_review': 'pending'}
    try:
        tags = client.client.get(f'{client.base_url}/api/tags')
        tags.raise_for_status()
        snapshot = Path(snapshot_download(MODEL_NAME, local_files_only=True))
        identities = {'ollama_digest': next(m['digest'] for m in tags.json()['models']
                                           if m['name'] == client.model_name),
                      'bge_revision': snapshot.name}
        verify_identities(identities)
        report['identities'] = identities
        retriever = SemanticRetriever(model=SentenceTransformer(str(snapshot)))
        pipeline = RAGPipeline(RAGGenerator(client), client.model_name, retriever=retriever,
                               structured_generate=StructuredRAGGenerator(client))
        for p, paper in prepared:
            with patch.object(retriever.model, 'encode', wraps=retriever.model.encode) as enc:
                pipeline.load_paper(paper)
                pipeline.retrieve(p['questions'][0]['question'])
            observed = {'model': MODEL_NAME, 'backend': 'FAISS ' + type(retriever.index).__name__,
                        'normalize_embeddings': bool(enc.call_args_list) and all(
                            c.kwargs.get('normalize_embeddings') is True for c in enc.call_args_list),
                        'default_top_k': inspect.signature(pipeline.ask).parameters['top_k'].default,
                        'max_context_chars': pipeline.max_context_chars,
                        'chunk_size': inspect.signature(prepare_passages).parameters['chunk_size'].default,
                        'overlap': inspect.signature(prepare_passages).parameters['overlap'].default}
            verify_retrieval(observed)
            report['observed_retrieval'] = observed
            all_chunks = [RetrievedPassage(**asdict(c), score=0) for c in pipeline.passages]
            for q in p['questions']:
                row = {'paper_id': p['id'], 'question': q['question'], 'answerable': q['answerable'],
                       'completed': False, 'correct_proxy': 0}
                try:
                    start = time.perf_counter()
                    ranked = pipeline.retrieve(q['question'], top_k=3)
                    row['retrieval_ms'] = (time.perf_counter() - start) * 1000
                    row['retrieval'] = retrieval_metrics([c.passage_id for c in ranked], q['gold'])
                    start = time.perf_counter()
                    answer = pipeline.ask(q['question'])
                    row['answer_ms'] = (time.perf_counter() - start) * 1000
                    row['answer'] = answer.model_dump(mode='json')
                    row['abstained'] = answer.answer == INSUFFICIENT_EVIDENCE
                    row['citation_valid'] = check_citations(answer.citations, ranked, p['id'])
                    row['citation'] = citation_metrics([c.passage_id for c in answer.citations], q['gold'])
                    row['correct_proxy'] = int((not row['abstained'] and row['citation_valid'] and
                        coverage(answer.answer, q['answer_points']) == 1) if q['answerable'] else
                        (row['abstained'] and not answer.citations))
                    row['completed'] = True
                except Exception as exc:  # noqa: BLE001
                    row['error'] = type(exc).__name__
                report['qa'].append(row)
            row = {'paper_id': p['id'], 'completed': False, 'coverage_proxy': 0}
            try:
                start = time.perf_counter()
                summary = pipeline.summarize_paper()
                row['summary_ms'] = (time.perf_counter() - start) * 1000
                row['content'] = summary['content']
                row['citation_valid'] = check_citations(summary['citations'], all_chunks, p['id'])
                row['coverage_proxy'] = coverage(summary['content'], p['summary_points'])
                row['completed'] = True
            except Exception as exc:  # noqa: BLE001
                row['error'] = type(exc).__name__
            report['summaries'].append(row)
            print('Evaluated', p['id'], flush=True)
    finally:
        client.client.close()
    qa, summaries = report['qa'], report['summaries']
    answerable = [r for r in qa if r['answerable']]
    unknown = [r for r in qa if not r['answerable']]
    metrics = {'qa_completion': mean(r['completed'] for r in qa),
               'answer_correct_proxy': mean(r['correct_proxy'] for r in answerable),
               'correct_abstention': mean(r['correct_proxy'] for r in unknown),
               'false_abstention': mean(r.get('abstained', False) for r in answerable),
               'summary_completion': mean(r['completed'] for r in summaries),
               'summary_coverage_proxy': mean(r['coverage_proxy'] for r in summaries),
               'summary_citation_valid': mean(r.get('citation_valid', False) for r in summaries),
               'qa_citation_valid': mean(r.get('citation_valid', False) for r in answerable)}
    for key in ('hit', 'recall', 'mrr'):
        metrics[f'{key}_at_3'] = mean((r.get('retrieval') or {}).get(key, 0) for r in answerable)
    for key in ('precision', 'recall'):
        metrics[f'citation_{key}'] = mean(r.get('citation', {}).get(key, 0) or 0 for r in answerable)
    for key, rows in [('retrieval_ms', qa), ('answer_ms', qa), ('summary_ms', summaries)]:
        values = [r[key] for r in rows if key in r]
        if values:
            metrics[f'mean_{key}'] = mean(values)
    report['metrics'] = metrics
    args.output.parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri('sqlite:///mlflow-week7.db')
    mlflow.set_experiment('fahemni-week7-heldout')
    with mlflow.start_run() as run:
        report['run_id'] = run.info.run_id
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        mlflow.log_params({**FROZEN_ENV, **identities,
                           'dataset_sha256': manifest_sha256,
                           'dataset_raw_sha256': report['dataset_raw_sha256'],
                           'dataset_fingerprint_scheme': 'sha256-lf-v1'})
        mlflow.log_metrics(metrics)
        mlflow.log_artifact(str(args.output), artifact_path='evaluation')
    print(json.dumps(metrics, indent=2))
    print('MLflow run:', report['run_id'])


if __name__ == '__main__':
    main()

"""Paired Week 5 benchmark. Run from the repository root."""
import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path
from statistics import mean, median
from time import perf_counter, process_time_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'services/api'))
from app.rag.week5_metrics import BM25Retriever, answer_metrics, retrieval_metrics


def aggregate(rows):
    keys = {k for row in rows for k in row['metrics']}
    return {k: mean(values) for k in sorted(keys)
            if (values := [r['metrics'][k] for r in rows if r['metrics'].get(k) is not None])}


def run(args):
    raw = Path(args.dataset).read_bytes()
    data = json.loads(raw)
    report = {'dataset': data['version'], 'sha256': hashlib.sha256(raw).hexdigest(),
              'platform': platform.platform(), 'python': platform.python_version(),
              'top_k': 5, 'repeats': args.repeats, 'runs': {}, 'errors': {},
              'answer_match_definition': 'lexical phrase coverage, not factual correctness'}
    if args.mlflow:
        import mlflow
        mlflow.set_tracking_uri(args.tracking_uri)
        mlflow.set_experiment('fahemni-week5-rag')
    for backend in args.backends:
        try:
            model = None
            if backend != 'bm25':
                from sentence_transformers import SentenceTransformer
                kwargs = {'device': 'cpu', 'local_files_only': not args.allow_download}
                if backend == 'onnx':
                    kwargs.update(backend='onnx', model_kwargs={'provider': 'CPUExecutionProvider'})
                model = SentenceTransformer(args.model, **kwargs)
                model.encode(['warmup'], normalize_embeddings=True)
            rows = []
            llm_params = {}
            for paper in data['papers']:
                from app.rag.passage_preparation import prepare_passages
                passages = prepare_passages(paper)
                available = {p.passage_id for p in passages}
                for case in data['cases']:
                    if case['paper_id'] == paper['paper_id'] and not set(case['relevant']) <= available:
                        raise ValueError(f"Unknown gold passage: {case['id']}")
                if model is None:
                    retriever = BM25Retriever()
                else:
                    from app.rag.retrieval_prototype import SemanticRetriever
                    retriever = SemanticRetriever(model=model)
                start = perf_counter()
                retriever.build_index(passages)
                index_seconds = perf_counter()-start
                pipeline = None
                if args.answers:
                    from app.llm.ollama import OllamaClient
                    from app.rag.generation import RAGGenerator
                    from app.rag.pipeline import RAGPipeline
                    client = OllamaClient()
                    llm_params = {"llm_model": client.model_name, "llm_temperature": client.temperature,
                                  "llm_num_ctx": client.num_ctx, "llm_timeout": client.timeout}
                    pipeline = RAGPipeline(RAGGenerator(client), client.model_name, retriever)
                    pipeline.paper_id = paper['paper_id']
                    pipeline.passages = passages
                try:
                    for case in data['cases']:
                        if case['paper_id'] != paper['paper_id']:
                            continue
                        wall = []
                        cpu_start = process_time_ns()
                        for _ in range(args.repeats):
                            t = perf_counter()
                            results = retriever.search(case['question'], 5, paper['paper_id'])
                            wall.append(perf_counter()-t)
                        cpu_ms = (process_time_ns()-cpu_start)/args.repeats/1e6
                        ranked = [r['passage_id'] for r in results]
                        metrics = retrieval_metrics(ranked, case['relevant']) or {}
                        metrics.update(latency_ms=median(wall)*1000, cpu_ms=cpu_ms)
                        row = {'id': case['id'], 'ranked': ranked, 'metrics': metrics,
                               'index_seconds': index_seconds, 'question': case['question'],
                               'paper_id': paper['paper_id'], 'expected': case['answers'],
                               'relevant': case['relevant'],
                               'evidence': results}
                        if pipeline:
                            from app.rag.pipeline import INSUFFICIENT_EVIDENCE
                            t = perf_counter()
                            try:
                                response = pipeline.ask(case['question'], top_k=5)
                                cited = [c.passage_id for c in response.citations]
                                row['answer'] = response.answer
                                row['cited'] = cited
                                metrics.update(answer_metrics(response.answer, cited, ranked,
                                               case['relevant'], case['answers'],
                                               response.answer == INSUFFICIENT_EVIDENCE))
                                metrics['answer_completed'] = 1
                            except Exception as exc:  # noqa: BLE001 - Record evaluation failures without aborting the benchmark.
                                row['answer_error'] = str(exc)
                                metrics.update(answer_metrics("", [], ranked, case['relevant'],
                                                              case['answers'], False))
                                metrics.update(answer_completed=0, answer_match=0,
                                               abstention_correct=0)
                            metrics['answer_latency_ms'] = (perf_counter()-t)*1000
                        rows.append(row)
                finally:
                    if pipeline:
                        client.client.close()
            result = {'metrics': aggregate(rows), 'cases': rows}
            report['runs'][backend] = result
            if args.mlflow:
                with mlflow.start_run(run_name=backend):
                    mlflow.log_params({'backend': backend, 'model': args.model, 'top_k': 5,
                                       'dataset_sha256': report['sha256'], 'repeats': args.repeats,
                                       'answers': args.answers, 'device': 'cpu', **llm_params})
                    mlflow.log_metrics(result['metrics'])
                    mlflow.log_dict(result, 'evaluation/results.json')
        except Exception as exc:  # noqa: BLE001 - Record evaluation failures without aborting the benchmark.
            report['errors'][backend] = f'{type(exc).__name__}: {exc}'
    report['onnx_decision'] = 'retain standard BGE; feasibility not established'
    if 'bge' in report['runs'] and 'onnx' in report['runs']:
        b, o = (report['runs'][k]['metrics'] for k in ('bge', 'onnx'))
        report['onnx_gate'] = {'retrieval_parity': all(o[k] >= b[k] for k in ('hit_at_5','recall_at_5')),
                               'latency_improvement': 1-o['latency_ms']/b['latency_ms'],
                               'cpu_improvement': 1-o['cpu_ms']/b['cpu_ms'] if b['cpu_ms'] else None}
        if report['onnx_gate']['retrieval_parity'] and report['onnx_gate']['latency_improvement'] > 0:
            report['onnx_decision'] = 'ONNX candidate; verify answer parity before adoption'
        else:
            report['onnx_decision'] = 'retain standard BGE; retrieval or latency gate not met'
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k:v['metrics'] for k,v in report['runs'].items()}, indent=2))
    return bool(report['errors']) or any(r['metrics'].get('answer_completed', 1) < 1
                                         for r in report['runs'].values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', default=str(ROOT/'evaluation/week5-rag/dataset.json'))
    parser.add_argument('--output', default='evaluation/week5-rag/results.json')
    parser.add_argument('--backends', nargs='+', choices=['bm25','bge','onnx'], default=['bm25','bge'])
    parser.add_argument('--model', default='BAAI/bge-small-en-v1.5')
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--allow-download', action='store_true')
    parser.add_argument('--answers', action='store_true')
    parser.add_argument('--mlflow', action='store_true')
    parser.add_argument('--tracking-uri', default='sqlite:///mlflow-week5.db')
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error('repeats must be positive')
    sys.exit(run(args))

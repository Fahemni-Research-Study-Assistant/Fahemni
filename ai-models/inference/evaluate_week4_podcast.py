"""Run real Ollama podcast evaluation; retain transcripts for human review."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'services/api'))


def main():
    from app.audio_podcast import PodcastScriptRequest, build_podcast_script
    from app.llm.ollama import OllamaClient

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf', type=Path, default=ROOT / 'services/api/tests/fixtures/sample_concept_paper.pdf')
    parser.add_argument('--output', type=Path, default=ROOT / 'evaluation/week4-podcast/live-results.json')
    parser.add_argument('--model', default='qwen2.5:3b')
    parser.add_argument('--num-ctx', type=int, default=4096)
    args = parser.parse_args()
    digest = hashlib.sha256(args.pdf.read_bytes()).hexdigest()
    pid = str(uuid5(NAMESPACE_URL, digest))
    with pymupdf.open(args.pdf) as doc:
        passages = [{'passage_id': str(uuid5(NAMESPACE_URL, f'{pid}:{i}')),
                         'passage_number': i, 'page_number': i, 'source_id': f'{pid}:p{i}',
                         'text': page.get_text()} for i, page in enumerate(doc, 1)]
    paper = {'paper_id': pid, 'title': args.pdf.stem, 'filename': args.pdf.name,
                 'page_count': len(passages), 'passages': passages}
    model = OllamaClient(model=args.model, num_ctx=args.num_ctx, temperature=0.2)
    model.client.get(f'{model.base_url}/api/tags').raise_for_status()
    report = {'pdf': args.pdf.name, 'pdf_sha256': digest, 'runs': []}
    by_id = {p['passage_id']: p for p in passages}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for mode in ('lecture', 'interview', 'two_host'):
        try:
            result = build_podcast_script(paper, PodcastScriptRequest(mode=mode, duration_minutes=3), model)
            evidence = [e for s in result['segments'] for e in s['evidence']]
            valid = sum(' '.join(e['quote'].split()) in ' '.join(by_id[e['passage_id']]['text'].split()) for e in evidence)
            g = result['generation']
            report['runs'].append({'mode': mode, 'evidence_valid': valid, 'evidence_total': len(evidence),
                                       'duration_pass': 337 <= g['word_count'] <= 562,
                                       'human_quality_review': 'pending', 'result': result})
        except Exception as exc:  # noqa: BLE001 - Record per-mode evaluation failures.
            report['runs'].append({'mode': mode, 'error': f'{type(exc).__name__}: {exc}'})
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        print(mode, report['runs'][-1].get('error', 'completed'), flush=True)
    return int(any('error' in run or not run['duration_pass'] or run['evidence_valid'] != run['evidence_total'] for run in report['runs']))


if __name__ == '__main__':
    sys.exit(main())

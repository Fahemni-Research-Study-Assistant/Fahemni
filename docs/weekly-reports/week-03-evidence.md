# Week 3 — Field-aware extraction evidence (#12)

Integrated field-aware BGE/FAISS retrieval into the existing extraction builder and
worker. Short papers bypass retrieval; long papers use overlapping 1000-character
windows (150 overlap), semantic plus lexical ranking, source diversity and
round-robin field coverage. Exact duplicate windows are removed without collapsing
word order or numerical punctuation. Context packing rejects oversized candidates
and falls back to a bounded excerpt if no complete candidate fits. Original passage
IDs are preserved. Partial absence and applicability claims require review.
A process-local embedding model is reused under a lock; indexes remain paper-local.
The worker checkpoint evidence version is bumped. No schema or frontend change.

## Observed development experiments (two synthetic papers, Qwen2.5:3b, 4096 context)

| Configuration | Expected field rate | Mean seconds |
|---|---:|---:|
| Original retrieval + v4 | 0% | 4.358 |
| Hybrid + v4 | 75% | 5.017 |
| Deduplication + v5 | 0% | 3.099 |
| Restored v4 | 75% | 4.875 |
| Model reuse + v4 | 75% | 4.259 |
| Budget-aware + v4 | 75% | 5.382 |
| Budget-aware + v3 | 100% | 10.945 |

All successful comparison runs completed all requests; no foreign citations were
observed. Model loads fell from four to one. The budget-aware experiment reduced
packed characters from 3838 to 3157 on both fixtures. These are historical results,
not measurements of the final patch. Timing is confounded by warm-up and run order.
The production default remains v4 pending broader evidence; v3 is a comparator.

## Final verification

Run from repository root with the project environment active:

    python -m pytest tests/unit/test_week3_evidence.py -v
    python ai-models/inference/evaluate_week3.py --repeats 3 --output ai-models/inference/results/week3_final.json

The expanded synthetic evaluation includes six papers, distinct datasets, a missing
accuracy and a numeric distractor. It compares three configurations with warm-up,
repeated cases, exact source/quote checks and MLflow artifacts. It is not a real-paper
benchmark. The final live results must be recorded after running locally.

Limitations: character budgets approximate tokens; top-k can miss evidence; quote
validation does not establish semantic entailment. Full API, worker, frontend and
CI verification require the project runtime. No claim of final live quality is made.

## Final local verification

- ML unit tests: 168 passed.
- Backend tests: 448 passed, 2 skipped, 1 deselected.
- Ruff and Git whitespace checks passed.
- Expanded evaluation: 6 synthetic papers, 3 repetitions,
  3 configurations, 54 completed requests.
- Model: Qwen2.5:3B.
- Context window: 4096 tokens.
- Embedding model: BAAI/bge-small-en-v1.5.

| Configuration | Expected field rate | Mean latency |
|---|---:|---:|
| Baseline V3 | 8.33% | 4.218 s |
| Retrieval V3 | 25.00% | 7.340 s |
| Retrieval V4 | 8.33% | 4.839 s |

All configurations achieved 100% request completion.
No foreign or invalid citations were observed.

Retrieval V3 extracted six correct reported values across
three repetitions. Missing-field handling contributed three
additional correct responses.

Extraction coverage remains limited. Future work should
measure evidence recall independently of generation quality
and evaluate larger context windows and real research papers.

The Windows socket watchdog test was excluded due to a
previously identified platform-specific failure.

Live frontend smoke testing and GitHub CI remain pending.

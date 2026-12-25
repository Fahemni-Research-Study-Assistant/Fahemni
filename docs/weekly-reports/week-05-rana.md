# Week 5 — RAG evaluation

## Objective and methodology

Compare BM25 keyword retrieval with BGE semantic retrieval, evaluate downstream answer and citation quality, track experiments in MLflow, and assess ONNX feasibility.

Both backends use production passage preparation. BM25 precomputes corpus statistics and maps scores monotonically into the production schema range. Retrieval metrics exclude unanswerable questions. Answer match measures lexical phrase coverage, not factual accuracy. Citation precision and recall use gold passage IDs; validity uses retrieved IDs. Missing citations on answerable cases count as zero. Failed generations count as incomplete and incorrect.

## Preliminary Windows experiments (superseded)

The initial retrieval-only comparison used synthetic-v1 with 16 answerable and two unanswerable questions, three retrieval repetitions, and no live answer generation. BM25 Hit@5 and Recall@5 were 93.75%; BGE achieved 100% for both. Mean per-query median retrieval wall times were 0.0651 ms and 15.3657 ms, respectively. Four preliminary MLflow runs and artifacts were verified locally. These measurements preceded the shared passage preparation and BM25 indexing corrections and are retained for historical context only. They are not the final benchmark.

## Final evaluation results

The corrected evaluation ran on Windows 11 with Python 3.12.13, CPU retrieval, `BAAI/bge-small-en-v1.5`, and live Ollama generation using `qwen2.5:3b` (temperature 0, context 4096). The synthetic-v1 dataset contains 18 questions (16 answerable and two unanswerable). Retrieval used top-k=5 and 20 repetitions per query. All 36 generation cases completed, and the final JSON reports no backend errors.

Source: `evaluation/week5-rag/final-results.json`.

Dataset SHA-256: `828d5ee06b1c3b46b997c7f41701682af659230e2f48908b80c62717863dac63`.

| Metric | BM25 | BGE |
| --- | ---: | ---: |
| Hit@5 | 93.75% | 100% |
| Recall@5 | 93.75% | 100% |
| Answer match (lexical) | 66.67% | 61.11% |
| Abstention correctness (all cases) | 66.67% | 61.11% |
| Citation precision | 62.50% | 56.25% |
| Citation recall | 62.50% | 56.25% |
| Citation validity | 62.50% | 56.25% |
| Answer completion | 100% | 100% |
| Retrieval wall latency (ms) | 0.0419 | 14.5340 |
| Retrieval process CPU time (ms) | 0.0000* | 116.3194 |
| Answer latency (ms) | 480.89 | 567.20 |

BGE retrieved relevant evidence for all 16 answerable questions, compared with 15 for BM25. BM25 had lower retrieval wall latency and higher lexical answer and citation scores on this dataset. These results do not establish general factual accuracy or superiority on real research papers. Answer completion indicates successful generation, not correctness. Manual evidence review and broader real-paper evaluation remain future work.

### CPU timing limitation

Retrieval wall latency is the mean of per-query median elapsed times. CPU time is measured using `process_time_ns()` over repeated retrieval calls, divided by the repetition count and averaged across queries. It is process CPU time, not CPU utilization or end-to-end generation CPU time. The reported BM25 value of 0.0000 ms reflects the observed timer measurement, likely below the effective Windows process CPU timer resolution for these lightweight calls; it does not mean BM25 consumes no CPU. BGE process CPU time can exceed wall time because CPU work may accumulate across threads. No CPU speedup ratio is inferred from the zero BM25 reading. Longer batched measurements would improve CPU timing reliability.

## Final verification and MLflow tracking

The developer's final Windows verification completed successfully:

- `python -m pip check`: no broken requirements.
- Ruff: all checks passed.
- Full unit suite (`python -m pytest tests/unit -q`): 240 passed, 1 warning in 14.12 seconds. The warning was an MLflow/SQLAlchemy deprecation warning, not a test failure.
- Both retrieval backends and all 36 live generation cases completed.
- Final MLflow runs were verified as `FINISHED`, with `answer_completed=1.0` and evaluation artifacts present.

MLflow experiment: `fahemni-week5-rag`; tracking URI: `sqlite:///mlflow-week5.db`.

| Backend | Final run ID | Status | Artifact |
| --- | --- | --- | --- |
| BM25 | `26b58cc8e2f1455aa2d805d49140f516` | FINISHED | `evaluation/results.json` |
| BGE | `81646e2d122243c4b48e328097572bb4` | FINISHED | `evaluation/results.json` |

These final runs supersede the preliminary retrieval-only runs. The earlier seven targeted tests and isolated BM25 check were development checks, not substitutes for the final full-suite and live verification.

## ONNX feasibility decision

Retain standard BGE. The attempted optimum-onnx 0.1.0 requires Transformers >=4.36,<4.58, incompatible with installed Transformers 5.24.0. The standard requirements no longer request the ONNX extra. No ONNX speed or accuracy measurement exists. Revisit in an isolated environment with compatible pinned dependencies; do not downgrade the shared environment. Adoption requires retrieval parity, latency improvement and answer parity.

## Reproduction

From the repository root with the existing virtual environment active, run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_week5_rag.ps1
```

Review `evaluation/week5-rag/final-results.json` and MLflow experiment `fahemni-week5-rag`. Do not commit the local tracking database or model caches. The final pre-commit fetch confirmed that the feature branch was synchronized with `origin/main` (0 commits ahead, 0 behind at that time).

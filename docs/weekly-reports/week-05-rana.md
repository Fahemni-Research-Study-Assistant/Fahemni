# Week 5 — RAG evaluation

## Preliminary Windows experiments

Synthetic-v1: 16 answerable and two unanswerable questions. BM25 hit/recall@5 93.75%; BGE 100%. Mean per-query median wall time 0.0651 ms and 15.3657 ms respectively. Four MLflow runs and artifacts were verified locally by the developer. These are preliminary measurements, before shared chunk preparation and BM25 indexing corrections.

## Corrected methodology

Both backends use production passage preparation. BM25 precomputes corpus statistics and maps scores monotonically into the production schema range. Retrieval metrics exclude unanswerable questions. Answer match is lexical phrase coverage, not factual accuracy. Citation precision/recall use gold passage IDs; validity uses retrieved IDs. Missing citations on answerable cases count as zero. Failed generations count as incomplete and incorrect. Review per-case answers and evidence manually for factual correctness. CPU time is average process CPU time over repeated searches, not utilization; timer resolution can still affect results.

## Verification

Seven targeted unit tests passed in the assistant environment. The corrected BM25 benchmark using the production chunker (unused ML imports stubbed because dependencies are absent) achieved 93.75% hit/recall@5. This is not a full runtime integration test. Run the supplied PowerShell verification script on the target Windows environment for BGE, live Ollama, MLflow and lint/regression checks. Do not claim these corrected live experiments passed until outputs are reviewed. Real research paper evaluation remains pending; synthetic fixtures are not real papers.

## ONNX feasibility decision

Retain standard BGE. The attempted optimum-onnx 0.1.0 requires Transformers >=4.36,<4.58, incompatible with installed Transformers 5.24.0. The standard requirements no longer request the ONNX extra. No ONNX speed or accuracy measurement exists. Revisit in an isolated environment with compatible pinned dependencies; do not downgrade the shared environment. Adoption requires retrieval parity, latency improvement and answer parity.

## Reproduction

From repository root with the existing virtual environment active, run `scripts/verify_week5_rag.ps1`. Review `evaluation/week5-rag/final-results.json` and MLflow experiment `fahemni-week5-rag`. Do not commit the local tracking database or model caches. Remote synchronization remains unverified until a successful fetch.

# Week 2 - RAG Implementation and Evaluation

## Scope

This report documents the implementation and evaluation of
Fahemni's research-paper-grounded study features.

Branch: feat/rag

Related issue: #7

Evaluation date: 2026-12-02

## Delivered Features

- Semantic passage retrieval.
- Section-aware passage preparation.
- Grounded question answering.
- Full-paper and section summaries.
- Canonical citation validation.
- Jargon explanation.
- Separate paper evidence and general background.
- Structured generation and bounded recovery.
- FastAPI integration.
- MLflow experiment tracking.

## Model Configuration

| Parameter | Value |
|---|---|
| LLM | qwen2.5:3b |
| Architecture | qwen2 |
| Parameters | 3.1B |
| Format | GGUF |
| Quantization | Q4_K_M |
| Model size | 1929912432 bytes |
| Native context length | 32768 |
| Configured context length | 4096 |
| Temperature | 0 |
| Ollama version | 0.40.17 |
| Embedding model | BAAI/bge-small-en-v1.5 |
| Retrieval index | FAISS IndexFlatIP |
| Top-k | 3 |
| Chunk size | 1000 characters |
| Chunk overlap | 150 characters |
| Context budget | 6000 characters |
| Prompt version | V3 |

Exact Ollama model digest:

    357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b

## Evaluation Environment

| Component | Value |
|---|---|
| Operating system | Windows |
| Python | 3.12.13 |
| GPU | NVIDIA RTX A3000 Laptop GPU |
| GPU memory | 6144 MiB |
| NVIDIA driver | 595.95 |
| PyTorch | 2.15.0+cpu |
| PyTorch CUDA available | False |
| Sentence Transformers | 6.3.0 |
| FAISS CPU | 1.16.0 |
| MLflow | 3.18.0 |
| Transformers | 5.24.0 |
| Pydantic | 2.14.4 |

The embedding and retrieval environment uses CPU PyTorch
and FAISS CPU. Ollama inference runs separately from PyTorch.
The Ollama runner was observed in the NVIDIA process listing.

## MLflow Experiment

Experiment: fahemni-rag-evaluation

Experiment ID: 2

Dataset: synthetic_week2_v1

Evaluation cases: 3

Tracking backend: SQLite

Final run ID:

    f401b2967b62490e981ccedb994d8d65

Run status: FINISHED

Run name: week2-grounded-qa-prompt-v3-topk3

Logged Git commit:

    98f630bd71305238bc92c435195b88285635399b

The logged commit identifies HEAD at evaluation time.
The reliability changes were still present in the working tree
and had not yet been committed.

## Prompt and Retrieval Experiments

| Configuration | Run ID | Retrieval hit rate | Validated citation rate | Completion rate | Mean latency (s) |
|---|---|---:|---:|---:|---:|
| V1 top-3 | 4ae923d0cb4a4b1f8a80fe36b04d8bea | 100% | 33.33% | 100% | 2.122 |
| V2 top-3 | 5dbd0d25d4154d80acca75e78073f6bc | 100% | 66.67% | 66.67% | 1.266 |
| V3 top-1 | 5f02be9584624b97931cb54694276407 | 100% | 0% | 100% | 0.604 |
| V3 top-3 | 8f25739aa18840f4ad7d691748a4d736 | 100% | 66.67% | 100% | 0.679 |
| Final V3 top-3 | f401b2967b62490e981ccedb994d8d65 | 100% | 66.67% | 100% | 0.676 |

V1 demonstrated weak grounding and incorrect evidence use.
V2 improved citation coverage but introduced example leakage.
V3 removed fabricated example identifiers from the prompt.
Top-1 retrieval produced poor citation coverage in this evaluation.

V3 with top-k=3 was retained as the selected configuration.

These experiments use a small synthetic dataset.
Latency differences are descriptive, not statistically
established performance improvements.

## Final Tracked Metrics

| Metric | Value |
|---|---:|
| retrieval_hit_rate | 1.0 |
| validated_citation_answer_rate | 0.6666666666666666 |
| expected_citation_rate | 0.6666666666666666 |
| completed_request_rate | 1.0 |
| average_latency_seconds | 0.6757162666569153 |
| index_build_seconds | 1.2234159000217915 |
| case_latency_seconds (last value) | 0.4400943999644369 |

## Per-Case Evaluation

| Question | Expected passage | Retrieval rank | Answer outcome | Latency (s) |
|---|---|---:|---|---:|
| What is retrieval-augmented generation? | p1-c1 | 1 | Correct, cited | 0.923 |
| Which embedding and search tools are used? | p2-c1 | 1 | Correct, cited | 0.665 |
| What accuracy was reported? | p3-c1 | 1 | False abstention | 0.440 |

Manual answer correctness: 2/3 (66.67%).

False abstention rate: 1/3 (33.33%).

All expected passages were retrieved and ranked first.
However, the model abstained on the third answerable question.

Request completion must not be interpreted as answer correctness.
The top-3 retrieval result is also limited by the dataset
containing only three passages.

## Prompt Hashes

SHA-256 hashes recorded in the final run:

| Case | Prompt hash |
|---|---|
| RAG definition | d7df3c710e328cc1301d63e0edc2342f205c181db12b14aebbea1d107566a5ec |
| Retrieval tools | a18b083bd22735c238fbd3809fc593815cd33c0cfb5d7138be7777bb24d15ef0 |
| Reported accuracy | f4f6e4928f47ac740af52f6c75c0ad84d4aa23177895af1657e33e19cb10808f |

## Automated Regression Results

| Test suite | Passed | Failed |
|---|---:|---:|
| Unit tests | 158 | 0 |
| RAG API tests | 13 | 0 |
| Total | 171 | 0 |

Unit test runtime: 13.18 seconds.

API test runtime: 0.14 seconds.

Ruff: zero remaining violations after automatic correction.

Git whitespace validation: no whitespace errors reported.

A non-blocking MLflow SQLAlchemy deprecation warning was observed.

## Live API Integration

A separate four-page synthetic PDF was used to verify
the complete API path with stored paper evidence and Ollama.

| Feature | Outcome | Latency (s) |
|---|---|---:|
| Full summary | Passed | 7.874 |
| Section summary | Passed | 2.376 |
| Jargon | Passed | 2.045 |
| Background | Passed with excerpt limitation | 1.864 |
| Retrieval tools Q&A | Passed | 2.621 |
| Accuracy Q&A | Passed | 2.534 |
| Unsupported Q&A | Correct abstention | 1.531 |

HTTP success rate: 7/7 (100%).

Mean endpoint latency: approximately 2.98 seconds.

The full-paper summary covered all four sections and
preserved citations to all four pages.

The numerical answer correctly reported 85 percent.

The unsupported training dataset question correctly returned
an insufficient-evidence response without citations.

The background response separated cited paper evidence from
uncited general knowledge, but the extractive excerpt ended
mid-sentence.

These live API measurements include overhead not represented
in the tracked Q&A latency and are not directly comparable.

## Reliability Improvements

Before the final reliability patch:

- 149 unit tests passed.
- 5 of 7 live requests succeeded.
- Full and section summaries failed.

After the patch:

- 158 unit tests passed.
- 13 API tests passed.
- 7 of 7 live requests succeeded.
- Both summary endpoints returned cited generated summaries.

## Reproduction

From the repository root, activate the project environment
and ensure Ollama is running with qwen2.5:3b available.

PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path "services/api").Path
$env:OLLAMA_URL = "http://127.0.0.1:11434"
$env:OLLAMA_MODEL = "qwen2.5:3b"
$env:OLLAMA_NUM_CTX = "4096"
$env:OLLAMA_TIMEOUT = "600"

python ai-models/inference/log_rag_experiment.py --top-k 3

Remove-Item Env:PYTHONPATH
```

Open the local MLflow interface:

```powershell
python -m mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db --port 5000
```

Evaluation artifact:

    evaluation/synthetic_results.json

Run unit tests:

```powershell
python -m pytest tests/unit -q
```

With DATABASE_URL configured for the local test environment:

```powershell
Push-Location services/api
python -m pytest tests/test_rag.py -q
Pop-Location
```

## Data and Artifact Policy

Commit reproducible evaluation source, synthetic test fixtures,
configuration metadata and aggregate results.

Do not commit downloaded model weights, local MLflow databases,
private research papers, personal notes, credentials or
environment-specific database configuration.

Raw model responses are logged for the synthetic evaluation
dataset only.

## Limitations and Future Evaluation

- Small synthetic evaluation datasets.
- False abstention on an answerable numerical question.
- Citation integrity is not equivalent to semantic entailment.
- Extractive background evidence may end mid-sentence.
- Request-local retrieval index construction adds overhead.
- Broader retrieval baselines and unseen-paper evaluation remain pending.
- Frontend selection-aware integration remains to be verified.
- Final GitHub CI and pull request acceptance remain pending.

## Conclusion

The Week 2 RAG implementation passed local automated regression
and the seven-case live API integration run.

The selected V3 top-3 configuration is retained for further
integration. The tracked evaluation demonstrates successful
retrieval and request completion, but also exposes remaining
generation-quality limitations.

These results establish a reproducible baseline for later
MLOps evaluation rather than a claim of production-level accuracy.

## Post-Merge Integration Verification

The feature branch was synchronized with origin/main at commit
0459fd1 through merge commit f04d9bc.

The incoming changes introduced paper imports, saved study records,
collections, extraction history and workflow checkpoints.

The application router conflict was resolved by preserving all
seven routers and the existing middleware configuration.

### Database Verification

- PostgreSQL and Redis reported healthy status.
- A local PostgreSQL backup was created before migration.
- All five incoming Alembic migrations completed successfully.
- Final database revision: e3140a190002.

### Post-Merge Regression

| Check | Result |
|---|---|
| Ruff | All checks passed |
| Unit tests | 158 passed |
| Unit test runtime | 12.98 seconds |
| RAG API tests | 13 passed |
| RAG API test runtime | 0.23 seconds |
| Total automated tests | 171 passed |
| Application initialization | Passed |
| RAG OpenAPI endpoints | 5 of 5 verified |
| Git whitespace validation | Passed |
| Unresolved merge conflicts | None |
| Commits behind fetched main | 0 |

The existing MLflow SQLAlchemy deprecation warning remains
non-blocking.

The local PostgreSQL host port configuration remains excluded
from version control.

The RAG regression suite passed after integration with the
incoming main changes. The full incoming persistence and import
test suites and frontend end-to-end workflow were not rerun
as part of this targeted regression.

GitHub CI and pull request review remain pending.

## Backend CI Integration Fix

### Root Cause

The RAG jargon generation endpoint and the saved jargon
creation endpoint registered the same HTTP method and path:

POST /papers/{paper_id}/jargon

The RAG router shadowed the persistence endpoint, resulting
in three backend CI failures.

### Resolution

Jargon generation:
POST /papers/{paper_id}/jargon/explain

Jargon persistence:
POST /papers/{paper_id}/jargon

The existing persistence API contract was preserved.
No changes were made to ML models, retrieval, prompts,
database schemas or migrations.

Two regression tests were added to verify route uniqueness
across the seven feature routers and separate OpenAPI
contracts for jargon generation and persistence.

The API guide, architecture documentation and OpenAPI
specification were updated.

### Final Local Validation

| Check | Result |
|---|---|
| Ruff | Passed |
| ML unit tests | 158 passed |
| RAG API and route tests | 15 passed |
| Original three CI failures | All passed |
| Study API and route regression | 43 passed |
| Full backend regression | 343 passed, 1 failed, 1 skipped |
| Filtered backend regression | 343 passed, 1 skipped, 1 deselected |
| OpenAPI export | 40 paths |
| Git whitespace validation | Passed |

Database-backed tests were executed using isolated PostgreSQL
17 and Redis 7 containers.

The unfiltered Windows backend run encountered WinError 10038
in test_watchdog_interrupts_stalled_socket.

This failure is consistent with platform-specific socket
behavior. The test passed in the previous Ubuntu CI run.

The watchdog test was deselected only for the filtered local
regression. Neither the recovery implementation nor its
tests were modified.

No existing frontend jargon API calls were identified in
the inspected main branch references.

Final Ubuntu GitHub CI verification remains pending.

# Week 6 - Model/prompt freeze and grounding review (#27)

## Objective

Harden the RAG and podcast generation pipelines, freeze release
configuration, review source grounding, and evaluate audio readiness.

## Release configuration

| Parameter | Frozen value |
|---|---|
| LLM | qwen2.5:3b |
| Context window | 16384 |
| RAG temperature | 0 |
| Podcast temperature | 0.2 |
| Timeout | 600 seconds |
| Embedding model | BAAI/bge-small-en-v1.5 |
| Retrieval backend | FAISS IndexFlatIP |
| Normalized embeddings | Enabled |
| Default top-k | 3 |
| Maximum context characters | 6000 |
| Chunk size | 1000 |
| Chunk overlap | 150 |
| Podcast prompt version | podcast-script-v6 |

Ollama model digest:

357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b

Cached BGE model revision:

5c38ec7c405ec4b44b94cc5a9bb96e735b38267a

The Compose overlay applies the frozen model settings to the API and
worker. The freeze manifest records SHA-256 hashes of 13 source files
using normalized line endings.

The freeze is a release verification gate rather than a runtime ban
on development overrides. Model identities are validated during live evaluation but their
weight revisions are not globally enforced at runtime.

Week 5 benchmark settings are distinct from production defaults.
No model upgrade or retrieval parameter tuning was introduced.

## Q&A hardening

The initial live evaluation identified a false abstention.

The correct evidence was retrieved and the model generated the
correct numerical answer, but omitted the required citation.
The existing pipeline consequently rejected the answer.

A conservative citation recovery mechanism and bounded retry were
introduced. Exact evidence matching permits recovery of missing
citations while unsupported answers and invalid citations remain
subject to rejection.

Four regression tests were added for citation recovery, retry,
partial evidence rejection and foreign-paper citation rejection.

The API response schema and retrieval configuration were preserved.

## Final verification

Week 5 was merged through PR #82 and integrated into the Week 6
branch before final verification.

| Check | Result |
|---|---|
| Dependency compatibility | Passed |
| Ruff linting | Passed |
| Frozen source inventory | Passed |
| Unit regression tests | 260 passed |
| Focused regression tests | 41 passed |
| Retrieval and model identity validation | Passed |
| Unit test failures | 0 |
| Unit test duration | 23.14 seconds |
| Answerable Q&A | Passed |
| Unsupported Q&A abstention | Passed |
| Summary evaluation | Passed |
| Lecture podcast | Passed |
| Interview podcast | Passed |
| Two-host podcast | Passed |
| Live evaluation | 6/6 passed |
| MLflow tracking | Passed |
| Git whitespace validation | Passed |

One non-blocking SQLAlchemy deprecation warning was reported.

BGE loaded successfully from the local cache in offline mode.

## Evaluation progression

| Stage | Q&A | Summary | Podcast modes | Unit tests |
|---|---|---|---|---|
| Initial evaluation | 1/2 | 1/1 | 3/3 | 238 |
| After Q&A correction | 2/2 | 1/1 | 3/3 | 242 |
| After Week 5 integration | 2/2 | 1/1 | 3/3 | 249 |
| After PR review correction | 2/2 | 1/1 | 3/3 | 260 |

The final smoke evaluation is not a general accuracy benchmark.
The unseen-paper evaluation remains part of Week 7.

## Source-grounding review

The answerable synthetic question correctly returned 120 research
questions with the canonical supporting citation.

The unsupported funding question correctly returned insufficient
evidence without inventing an answer.

The reviewed summary statements were supported by the synthetic
source passage.

Citation identity, source metadata and evidence quote validation
passed. These checks do not establish universal semantic entailment.

The manual podcast review identified residual semantic limitations,
including unsupported explanatory details about noise and outliers,
an unsupported claim about SGD reducing the risk of losing the optimal path,
and an imprecise explanation of backpropagation (output/input sensitivity
rather than loss gradients with respect to weights).

These limitations are documented rather than treated as perfect
semantic grounding.

## Podcast script quality

| Metric | Lecture | Interview | Two-host |
|---|---|---|---|
| Evidence references | 24/24 | 30/30 | 44/44 |
| Word count | 350 | 390 | 347 |
| Generation latency (s) | 53.56 | 78.25 | 32.94 |
| Estimated minutes | 2.33 | 2.60 | 2.31 |
| Speaker roles | Pass | Pass | Pass |
| Transcript consistency | Pass | Pass | Pass |
| Estimated duration | Pass | Pass | Pass |
| Generation strategy | Extractive fallback | Extractive fallback | LLM |
| Automated result | Pass | Pass | Pass |

Total validated evidence references: 98/98.

Mean script generation latency: approximately 54.92 seconds.

Latency excludes speech synthesis. Estimated duration is based
on word count and is not measured audio playback duration.

Two modes required extractive fallback. The two-host mode produced
an accepted LLM script in the final evaluation.

Generation rejection messages demonstrate safeguard activity but
do not guarantee that every accepted statement is fully grounded.

## Audible audio quality

Status: BLOCKED - pending real speech backend integration.

At the last verified main snapshot, the expected Piper
integration files were absent. The existing fake synthesizer cannot establish
audible speech quality.

The following checks remain pending:

- Actual synthesis and browser playback.
- Speech intelligibility and pronunciation.
- Speaker differentiation.
- Clipping, pauses and audio artifacts.
- Measured audio duration.
- Listening review of all three podcast modes.

Script quality checks must not be represented as audible audio
quality acceptance.

## MLflow tracking

Experiment: fahemni-week6-release-review

Initial run:
c93ec58ab6de4afcbaad9ea7646627ef

Corrected run:
bbd2a6b97b1147b9b683d5e135265847

Integrated pre-review run:
7ba81750049c4625a6b9cff2170c34cd

Final post-review run:
3bb4c9d82c9a433087bd9029b553686f

Final run status: FINISHED

Final metrics:

- qa_passed: 2.0
- summary_passed: 1.0
- podcast_passed: 3.0

The final sanitized evaluation results are retained in
evaluation/week6-rag/results.json.

## Reproduction

From the repository root, activate the development environment,
ensure local Ollama and cached BGE weights are available, and run:

    powershell -ExecutionPolicy Bypass -File scripts/verify_week6.ps1

To verify source integrity independently:

    python ai-models/inference/evaluate_week6.py --freeze-only

Release configuration overlay:

    docker compose -f compose.yaml -f compose.week6-freeze.yaml up -d

Clean staging deployment and staging model identity verification
remain release-level acceptance checks.

## Known limitations

- Exact evidence matching establishes textual provenance, not
  universal question relevance or semantic correctness.
- Citation validation does not guarantee complete factual grounding.
- Two podcast modes required extractive fallback in the final run.
- Model weight identities are validated during evaluation but not globally runtime-pinned.
- Actual audible audio acceptance remains blocked.
- Synthetic smoke tests do not replace the Week 7 evaluation.
- Single-run latency measurements do not establish a performance trend.

No private PDFs, secrets, model weights or local MLflow databases
should be committed.

## Conclusion

The Week 6 RAG hardening implementation passed all 260 unit tests
and all six live automated evaluation cases after Week 5 integration and PR review corrections.

The model and prompt configuration is documented and source
integrity verification passed. The identified Q&A false abstention
was corrected and covered by regression tests.

The implementation is ready for pull request re-review, with audible
audio acceptance and staging verification explicitly outstanding.

## PR review follow-up

The freeze gate now rejects retrieval manifest and expected model identity drift.
Live evaluation checks the Ollama digest, loads the verified cached BGE snapshot,
and observes retrieval defaults, index type and embedding normalization. This
is an evaluation gate, not global runtime pinning. Citation recovery and its
retry use a conservative lexical relevance gate; unrelated exact evidence is
rejected. Lexical relevance is not semantic entailment and can reject valid
paraphrases. The post-review run confirmed all seven observed retrieval settings and both
model identities match the freeze manifest. All 41 focused tests and 260
unit tests passed, with 11 additional tests relative to the integrated baseline.
The unrelated exact-evidence regression passed. All six live automated cases
passed; audible audio and staging acceptance remain outstanding.

## Final CI lint correction and verification

The IM905 and C405 Ruff violations were resolved by replacing
the stop-word construction with a set literal. No functional
change to citation recovery was intended.

Final verification supersedes earlier evaluation results:

- Dependency check: passed.
- Ruff linting: passed.
- Focused regression tests: 41/41 passed.
- Full unit tests: 260/260 passed.
- Frozen source inventory: verified.
- Recorded and observed retrieval settings: identical.
- Ollama digest and BGE revision: verified.
- Q&A: 2/2 passed.
- Summary: 1/1 passed, covering all three reference points.
- Podcast modes: 3/3 passed.
- Podcast evidence references: 98/98 valid.
- MLflow status: FINISHED.

Final MLflow run:
fbd9d7f65c8040bc8f9b2d9cee59a5fd

Updated pipeline SHA-256:
80d6f69f6a8275422f2110f42a36915234d120a21a0ddb1f5a9f931238258df1

### Final podcast results

| Mode | Strategy | Evidence | Words | Latency |
|---|---|---|---:|---:|
| Lecture | Extractive fallback | 24/24 | 350 | 9.3615 s |
| Interview | Extractive fallback | 30/30 | 390 | 11.1769 s |
| Two-host | LLM | 44/44 | 432 | 6.7839 s |

Mean generation latency: 9.1074 seconds.

All three modes passed automated duration, speaker role,
transcript and evidence validation checks. All available
source passages were included without truncation.

### Remaining limitations

Manual review identified mathematical imprecision in the
two-host explanation of mean squared error, additional
illustrations not present in the source, and an overstated
claim about preventing overfitting.

Citation validity does not establish semantic entailment.
Citation recovery uses a conservative lexical relevance
gate rather than a semantic verification model.

Audio listening and staging acceptance remain pending.
Latency measurements describe this run only and do not
establish a performance improvement.

The frozen configuration is retained for independent
Week 7 held-out evaluation without further tuning.

# Week 7 — Rana: held-out RAG evaluation

## Scope and status

Evaluated the frozen Week 6 RAG baseline on ten project-declared held-out public research PDFs, without tuning. The run completed; quality is poor for Q&A and summary conciseness. No numerical acceptance threshold was established here. The evaluated tracked tree was identical to merged main `a07ca23` (PR #83) according to the local Git comparison. This is a baseline-specific result, not evidence of later concept-prompt revisions or staging acceptance.

## Reproduction

Use `evaluation/week7-rag/manifest.json` with the original ten PDFs placed beside a copy of the manifest outside the repository. Verify the PDF hashes using the evaluator. Run `scripts/verify_week7.ps1 -Dataset <external manifest path> -Output <external results path> -ValidateOnly`, then repeat without `-ValidateOnly`. Keep full generated content and MLflow storage local. The manifest records held-out declarations; independent confirmation of no prior use or pretraining exposure is not established. Redistribution rights were not independently verified.

- Original evaluation manifest raw-byte SHA-256: `50e88f32b51302b10f0c46727323732545f5b6f34c118c00908dc3c2ef315aac`
- MLflow experiment: `fahemni-week7-heldout`; run: `d9a28fb0bf6b4767a2e4b187222aa347` (reported FINISHED in local verification).
- Model: Qwen2.5:3b, context 16384, temperature 0; Ollama timeout 600 s.
- BGE-small-en-v1.5, normalized embeddings, FAISS IndexFlatIP, top-k 3, 6000-character context budget, 1000-character chunks and 150-character overlap.
- Exact model identities and frozen source hashes are in `aggregate-results.json`.

## Automated results

Ten papers, 40 answerable questions, ten unanswerable cases (one shared question across ten papers) and ten summaries. Evidence matching uses annotated passage IDs; answer and summary coverage use lexical reference points. Missing citations count as zero for answerable questions.

| Metric | Result |
|---|---:|
| qa_completion | 100.00% |
| answer_correct_proxy | 10.00% |
| correct_abstention | 100.00% |
| false_abstention | 90.00% |
| summary_completion | 100.00% |
| summary_coverage_proxy | 100.00% |
| summary_citation_valid | 100.00% |
| qa_citation_valid | 10.00% |
| hit_at_3 | 25.00% |
| recall_at_3 | 22.08% |
| mrr_at_3 | 13.75% |
| citation_precision | 2.50% |
| citation_recall | 2.50% |
| mean_retrieval_ms | 28.15 ms |
| mean_answer_ms | 1681.12 ms |
| mean_summary_ms | 132199.10 ms |

## Per-paper results

| Paper | Correct proxy / 4 | False abstentions / 4 | Annotated retrieval hits / 4 | Summary words |
|---|---:|---:|---:|---:|
| paper01 | 0 | 4 | 2 | 10,546 |
| paper02 | 0 | 4 | 1 | 11,245 |
| paper03 | 0 | 4 | 2 | 9,902 |
| paper04 | 0 | 4 | 0 | 9,999 |
| paper05 | 1 | 3 | 0 | 3,675 |
| paper06 | 0 | 4 | 1 | 13,709 |
| paper07 | 2 | 2 | 2 | 8,190 |
| paper08 | 0 | 4 | 1 | 57,142 |
| paper09 | 1 | 3 | 0 | 12,672 |
| paper10 | 0 | 4 | 1 | 17,714 |

## Manual review and diagnosis

All four non-abstaining answers were checked against the cited PDF page offsets. Three answers (CheXNet training dataset, robotic grasp attempt count, robotic manipulator range) are supported. The gravitational-wave answer correctly gives the central distance of 410 Mpc but incorrectly expresses the uncertainty as symmetric ±180 Mpc; the cited source reports +160/-180 Mpc. Alternative evidence is valid even when it is not among the annotated gold passages. The original automated scores remain unchanged.

Of 36 false abstentions, eight occurred despite an annotated retrieval hit and 28 without one. A missed annotated chunk does not establish absence of all relevant evidence. The strict lexical relevance check in citation recovery is a plausible contributor, not a proven causal explanation; raw generation traces were not retained.

All ten summaries contain the extractive evidence marker; six start with it. Output lengths range from 3,675 to 57,142 whitespace-delimited words (mean 15,479.4). The fallback includes introductory material and author information. Thus perfect lexical coverage and citation metadata validity do not establish concise or semantically faithful summaries. This is a screening review of all ten outputs, not exhaustive claim-level entailment verification. The benchmark is largely factual, with limited unknown-question diversity and incomplete alternative-evidence annotations.

## Verification and next steps

Local dependency check, CI-scoped Ruff, frozen inventory and 264 unit tests passed (one SQLAlchemy deprecation warning). Git diff check passed before documentation additions. Recheck staged files and remote CI before merge. Preserve the original results; do not tune against these papers. Future work should evaluate hybrid retrieval, citation recovery relevance and bounded summary fallback on separate development data and a fresh held-out set. Rama's concept-prompt revision, audible audio quality and staging acceptance are outside the verified scope of this run and remain unconfirmed here.


## Portable manifest fingerprint

The original evaluation used raw-byte SHA-256 `50e88f32b51302b10f0c46727323732545f5b6f34c118c00908dc3c2ef315aac`. Preserve that historical hash, aggregate results and MLflow run unchanged. Reproduction now uses SHA-256 of manifest bytes with CRLF and lone CR normalized to LF (`sha256-lf-v1`): `f4dfec5a4173e36b256665c172a2d09d199085cc93dad9381008af1669b3d2f2`. All other bytes, including whitespace and BOM, remain significant. Both validation-only and full runs reject a mismatching manifest before PDF or model processing; PDF hashes remain raw-byte hashes. New runs record the normalized hash, raw hash and scheme. Copy the committed benchmark manifest beside the original PDFs; do not reserialize it.

The ten unanswerable cases repeat the same question about the first author's personal mobile phone serial number across ten different papers. The 100% abstention result is ten paper-specific cases, not ten distinct question formulations. This limits unknown-question diversity.

This review correction changes fingerprint verification and documentation only; no live evaluation was repeated and no historical metrics were revised.
